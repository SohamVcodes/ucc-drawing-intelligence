"""
Google Gemini multimodal extraction module using the official `google-genai` SDK.

Responsibilities:
- Build domain-specific prompts that distinguish reviewer markups (handwritten notes,
  redlines, clouds, callouts) from original CAD engineering drawing content.
- Enforce Pydantic structured output (`GeminiExtractionResponse`) via `response_schema`.
- Classify comments into user-configured error categories.
- Merge PyMuPDF digital PDF annotations cleanly without duplicating or fabricating text.
- Provide clear, actionable error handling for missing/invalid API keys, rate limits,
  and failed/malformed API responses.
"""

from __future__ import annotations

import json
from typing import Sequence
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from config import MAX_DIRECT_PDF_BYTES, is_api_key_configured
from models import DrawingCommentRecord, GeminiExtractionResponse
from pdf_processor import DigitalAnnotation, render_drawing_previews


class GeminiConfigError(Exception):
    """Raised when GEMINI_API_KEY is missing or left as a placeholder."""


class GeminiAuthError(Exception):
    """Raised when the Gemini API rejects the API key (401/403/invalid key)."""


class GeminiRateLimitError(Exception):
    """Raised when Gemini API rate limits or quota limits (429) are hit."""


class GeminiAPIError(Exception):
    """Raised for network failures, unexpected HTTP errors, or invalid structured responses."""


def _build_extraction_prompt(
    categories: Sequence[str],
    digital_annotations: Sequence[DigitalAnnotation],
    file_name: str,
    page_hint: int | None = None,
) -> str:
    """Construct the engineering drawing analysis prompt for Gemini."""
    category_list_text = "\n".join(f"- {cat}" for cat in categories)

    if digital_annotations:
        digital_lines = [
            f"  * Page {a.page_number} [{a.annot_type} by {a.author}]: {a.content!r}"
            for a in digital_annotations
        ]
        digital_section = (
            "PRE-EXTRACTED DIGITAL PDF ANNOTATIONS (from PyMuPDF):\n"
            + "\n".join(digital_lines)
            + "\n\nFor each pre-extracted digital annotation above:\n"
            "  - Include it in `comments` with `is_digital_annotation=true`.\n"
            "  - Preserve its `original_comment` EXACTLY verbatim as provided above.\n"
            "  - Classify it into the best matching error category and provide a clear engineering `interpretation`.\n"
        )
    else:
        digital_section = (
            "PRE-EXTRACTED DIGITAL PDF ANNOTATIONS: None found on this file.\n"
        )

    page_instruction = (
        f"Note: This image corresponds to Page {page_hint} of '{file_name}'. Set `page_number` to {page_hint}."
        if page_hint is not None
        else f"File name: '{file_name}'. Use the 1-based page number where each comment appears."
    )

    return f"""You are a senior QA/QC engineering drawing reviewer analyzing an engineering drawing (e.g., PFD, P&ID, Piping GA, Structural, Mechanical, or Electrical drawing).

{page_instruction}

YOUR TASK:
Extract all **reviewer annotations/comments** (both handwritten and flattened redline/markup text) AND classify the pre-extracted digital annotations listed below.

STRICT RULES TO DISTINGUISH REVIEWER MARKUPS FROM ORIGINAL DRAWING CONTENT:
1. **Reviewer annotations** typically appear as:
   - Handwritten notes, pen/stylus markups, marker text, or tilted annotations
   - Colored callouts, revision clouds, circles, arrows, strikethroughs (often red, blue, green, magenta, or orange)
   - Added review stamps, "HOLD", "VERIFY", "CHECK", "REVISE", "DELETE", "ADD", or QA/QC notes pointing to lines, tags, or dimensions
2. **Ignore original CAD drawing content**:
   - Do NOT extract standard black/monochrome CAD geometry, dimension values (unless struck through/annotated by a reviewer), equipment tags, grid lines, legend tables, standard drawing notes, or title block metadata as reviewer comments.
   - Ignore any synthetic test banner such as "SYNTHETIC SAMPLE DATA - NOT A REAL UCC DRAWING".

STRICT ACCURACY & NO-FABRICATION RULES:
3. **Preserve exact wording**: Copy `original_comment` verbatim wherever readable (including units, tag IDs, punctuation, and symbols).
4. **Never fabricate unreadable text**: If any comment or word is smudged, blurry, cut off, or illegible, DO NOT guess what it says. Preserve only clearly readable words and mark illegible parts as `[UNREADABLE]` (or write `[UNREADABLE - <brief location>]`), and set `review_required = true`.
5. **Never fabricate drawing numbers**: Read `drawing_number` strictly verbatim character-for-character from the drawing's title block (do not expand abbreviations). If the title block has no drawing number or it is illegible, set it to `"Not Visible"` and set `review_required = true`.

CONFIGURABLE ERROR CATEGORIES (choose ONLY from this list):
{category_list_text}

{digital_section}

OUTPUT REQUIREMENTS:
- Return JSON strictly matching the response schema.
- For visual handwritten or flattened reviewer comments you detect on the drawing, set `is_digital_annotation = false`.
- Set `review_required = true` whenever a comment is handwritten, ambiguous, partially unreadable, missing a clear drawing number, or needs human verification.
"""


def _classify_and_raise_genai_error(exc: Exception, model_name: str) -> None:
    """Map google-genai SDK exceptions and status codes into clear user-facing exceptions."""
    if isinstance(exc, genai_errors.APIError):
        status = getattr(exc, "code", None)
        message = str(exc)
        lower_msg = message.lower()

        if status in (401, 403) or "api key" in lower_msg or "api_key_invalid" in lower_msg or "permission" in lower_msg:
            raise GeminiAuthError(
                "Authentication failed: Your Gemini API key is invalid or lacks permission. "
                "Please verify `GEMINI_API_KEY` in your `.env` file."
            ) from exc

        if status == 429 or "resource_exhausted" in lower_msg or "quota" in lower_msg or "rate limit" in lower_msg:
            raise GeminiRateLimitError(
                "Gemini API rate limit or quota exceeded (HTTP 429). "
                "Wait a minute and retry, or check your Google AI Studio quota."
            ) from exc

        if status == 404 or "not found" in lower_msg:
            raise GeminiAPIError(
                f"Configured model '{model_name}' was not found or is unsupported (HTTP 404). "
                "Check `GEMINI_MODEL` in `.env` (for example, `gemini-3.5-flash`)."
            ) from exc

        raise GeminiAPIError(f"Gemini API error (HTTP {status}): {message}") from exc

    raise GeminiAPIError(f"Unexpected error while calling Gemini API: {exc}") from exc


def _normalize_category(raw_category: str, allowed_categories: Sequence[str]) -> str:
    """Match the returned category case-insensitively to configured categories."""
    cleaned = raw_category.strip()
    lookup = {cat.lower(): cat for cat in allowed_categories}
    if cleaned.lower() in lookup:
        return lookup[cleaned.lower()]
    if "other" in lookup:
        return lookup["other"]
    return allowed_categories[0] if allowed_categories else cleaned


def _call_gemini_structured(
    client: genai.Client,
    model_name: str,
    file_bytes: bytes,
    mime_type: str,
    prompt: str,
) -> GeminiExtractionResponse:
    """Execute a single multimodal structured-output request against Gemini."""
    try:
        response = client.models.generate_content(
            model=model_name,
            contents=[
                types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
                prompt,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=GeminiExtractionResponse,
                temperature=0.1,
            ),
        )
    except Exception as exc:
        _classify_and_raise_genai_error(exc, model_name)

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, GeminiExtractionResponse):
        return parsed

    raw_text = getattr(response, "text", None)
    if not raw_text:
        raise GeminiAPIError(
            "Gemini returned an empty response. The content may have been blocked or timed out."
        )

    try:
        return GeminiExtractionResponse.model_validate_json(raw_text)
    except (ValidationError, json.JSONDecodeError) as exc:
        raise GeminiAPIError(
            f"Gemini returned malformed JSON that failed Pydantic validation: {exc}"
        ) from exc


def extract_comments_with_gemini(
    api_key: str,
    model_name: str,
    file_name: str,
    file_bytes: bytes,
    file_ext: str,
    mime_type: str,
    categories: Sequence[str],
    digital_annotations: Sequence[DigitalAnnotation],
    starting_id_number: int = 1,
) -> tuple[list[DrawingCommentRecord], str]:
    """
    Analyze an engineering drawing (PDF, PNG, or JPG) with Gemini multimodal + PyMuPDF context.

    Returns:
        (list of DrawingCommentRecord, detected_primary_drawing_number)
    """
    if not is_api_key_configured(api_key):
        raise GeminiConfigError(
            "GEMINI_API_KEY is not configured. Add a valid key in your local `.env` file "
            "(or enter it temporarily in the sidebar) to run AI extraction."
        )

    if not categories:
        raise ValueError("At least one error category must be configured.")

    client = genai.Client(api_key=api_key)
    combined_responses: list[GeminiExtractionResponse] = []

    is_large_pdf = file_ext == "pdf" and len(file_bytes) > MAX_DIRECT_PDF_BYTES
    if is_large_pdf:
        # Fallback for oversized PDFs: render page-by-page PNGs and analyze each page
        pages = render_drawing_previews(file_bytes, file_ext="pdf", dpi=150)
        for page_num, png_bytes in pages:
            page_digital = [a for a in digital_annotations if a.page_number == page_num]
            prompt = _build_extraction_prompt(
                categories=categories,
                digital_annotations=page_digital,
                file_name=file_name,
                page_hint=page_num,
            )
            combined_responses.append(
                _call_gemini_structured(client, model_name, png_bytes, "image/png", prompt)
            )
    else:
        prompt = _build_extraction_prompt(
            categories=categories,
            digital_annotations=digital_annotations,
            file_name=file_name,
            page_hint=1 if file_ext != "pdf" else None,
        )
        combined_responses.append(
            _call_gemini_structured(client, model_name, file_bytes, mime_type, prompt)
        )

    # Determine primary drawing number without fabricating
    detected_dwg = "Not Visible"
    for resp in combined_responses:
        candidate = (resp.drawing_number_detected or "").strip()
        if candidate and candidate.lower() not in {"not visible", "unknown", "n/a", "none"}:
            detected_dwg = candidate
            break

    records: list[DrawingCommentRecord] = []
    seen_digital_texts: set[tuple[int, str]] = set()
    next_id = starting_id_number

    for resp in combined_responses:
        for item in resp.comments:
            dwg_no = item.drawing_number.strip() or detected_dwg
            if dwg_no.lower() in {"unknown", "none", "n/a", ""}:
                dwg_no = "Not Visible"

            normalized_cat = _normalize_category(item.error_category, categories)
            source_label = (
                "Digital PDF Annotation (PyMuPDF)"
                if item.is_digital_annotation
                else "Gemini Multimodal (Handwritten/Flattened)"
            )

            if item.is_digital_annotation:
                seen_digital_texts.add((item.page_number, item.original_comment.strip()))

            review_flag = item.review_required or (
                "[UNREADABLE" in item.original_comment.upper()
            ) or (dwg_no == "Not Visible")

            records.append(
                DrawingCommentRecord(
                    error_id=f"ERR-{next_id:03d}",
                    drawing_number=dwg_no,
                    page_number=item.page_number,
                    original_comment=item.original_comment,
                    error_category=normalized_cat,
                    interpretation=item.interpretation,
                    review_required=review_flag,
                    source=source_label,
                    approval_status="Pending Review",
                    file_name=file_name,
                )
            )
            next_id += 1

    # Safety net: guarantee every PyMuPDF digital annotation is preserved even if Gemini omitted one
    for annot in digital_annotations:
        key = (annot.page_number, annot.content.strip())
        if key not in seen_digital_texts:
            records.append(
                DrawingCommentRecord(
                    error_id=f"ERR-{next_id:03d}",
                    drawing_number=detected_dwg,
                    page_number=annot.page_number,
                    original_comment=annot.content,
                    error_category=_normalize_category("Other", categories),
                    interpretation=(
                        f"Extracted directly from PDF {annot.annot_type} annotation "
                        f"by {annot.author}; please verify category and action."
                    ),
                    review_required=True,
                    source="Digital PDF Annotation (PyMuPDF)",
                    approval_status="Pending Review",
                    file_name=file_name,
                )
            )
            next_id += 1

    return records, detected_dwg
