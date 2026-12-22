"""
Page-wise extraction job runner with pause, cancel, resume, retry-failed-pages,
SHA-256 response caching, duplicate detection, and API usage/cost logging.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import uuid
from pathlib import Path
from typing import Optional

from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from backend.app.ai.anthropic_provider import AnthropicProvider
from backend.app.ai.base import AIAuthError, AIProvider, AIProviderError, AIRateLimitError, ProviderCallResult
from backend.app.ai.gemini_provider import GeminiProvider
from backend.app.ai.openai_compatible_provider import OpenAICompatibleProvider
from backend.app.ai.prompts import build_drawing_analysis_prompt
from backend.app.core.database import SessionLocal
from backend.app.models.db_models import (
    ApiUsageLog,
    AppSetting,
    Document,
    DrawingPage,
    EngineeringDiscipline,
    ErrorCategory,
    ExtractedCandidate,
    MarkupColourProfile,
    ProcessingJob,
    ReferenceDocument,
    ResponseCache,
    ReviewEvent,
    SymbolReference,
)
from backend.app.schemas.schemas import AICandidateExtraction, AIPageAnalysisResponse, BoundingBoxSchema
from backend.app.services.analytics_service import department_to_profile
from backend.app.services.colour_engine import resolve_markup_colour_convention
from backend.app.services.confidence import evaluate_candidate_confidence
from backend.app.services.feedback import (
    retrieve_historical_learning_context,
    retrieve_similar_historical_examples,
)
from backend.app.services.pdf_engine import (
    detect_colored_markup_regions,
    detect_colored_markup_regions_with_colours,
    extract_contextual_text_blocks,
    extract_markup_crops,
    extract_quadrant_crops,
    inspect_document_pages,
    render_page_to_png,
    run_supporting_ocr,
    sample_bbox_dominant_colour,
)

_ACTIONABLE_TEXT_RE = re.compile(
    r"\b(please|verify|check|confirm|update|change|revise|modify|correct|wrong|missing|add|added|remove|delete|"
    r"replace|rearrange|eliminat\w*|interfer\w*|clash\w*|should\s+be|need\s+to|needs?\s+\w+|no\s+need|"
    r"just\s+show|show\s+\w+|refer|see\s+[a-z0-9]|hold|suggest\w*|recommend\w*|clarif\w*|fix|move|shift|align|"
    r"this\s+line|sizing|size\s+to|as\s+per|do\s+not|don't|must\s+be|can\s+be|not\s+correct|seems?\s+correct)\b|\?",
    re.IGNORECASE,
)

_NON_COMMENT_STATUS_TOKENS = {"yes", "no", "ok", "done", "n/a", "na", "no chng", "no change", "checked", "verified"}


def _has_actionable_review_intent(text: str) -> bool:
    """Detect whether comment text carries corrective, instructional, verification, or modification intent."""
    return bool(text and _ACTIONABLE_TEXT_RE.search(text))


def _bbox_center(bbox: tuple[float, float, float, float]) -> tuple[float, float]:
    return (bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0


def _bbox_distance(b1: tuple[float, float, float, float], b2: tuple[float, float, float, float]) -> float:
    c1x, c1y = _bbox_center(b1)
    c2x, c2y = _bbox_center(b2)
    return ((c1x - c2x) ** 2 + (c1y - c2y) ** 2) ** 0.5


def _bbox_iou(b1: tuple[float, float, float, float], b2: tuple[float, float, float, float]) -> float:
    ix1, iy1 = max(b1[0], b2[0]), max(b1[1], b2[1])
    ix2, iy2 = min(b1[2], b2[2]), min(b1[3], b2[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    a1 = max(0.0, b1[2] - b1[0]) * max(0.0, b1[3] - b1[1])
    a2 = max(0.0, b2[2] - b2[0]) * max(0.0, b2[3] - b2[1])
    union = a1 + a2 - inter
    return inter / union if union > 0 else 0.0


def _is_annotation_covered_by_candidates(da, candidates: list[AICandidateExtraction]) -> bool:
    """Check whether a PyMuPDF digital annotation is already represented in AI candidates (text or spatial overlap)."""
    da_txt = re.sub(r"\s+", " ", (da.content or "").strip().lower())
    da_alnum = re.sub(r"[^a-z0-9]", "", da_txt)
    if not da_alnum:
        return True
    for c in candidates:
        ct = re.sub(r"\s+", " ", (c.original_comment_transcription or "").strip().lower())
        ct_alnum = re.sub(r"[^a-z0-9]", "", ct)
        cb = (c.bbox.x1, c.bbox.y1, c.bbox.x2, c.bbox.y2)
        dist = _bbox_distance(da.bbox, cb)
        iou = _bbox_iou(da.bbox, cb)
        # Short tag/value correction (e.g. '8"', '6"', 'gal'): only consider covered if it actually overlaps
        # OR matches an identical short candidate right at the same position (dist <= 0.035).
        # Avoid letting a sentence like 'this line is 8", see DEPAC' swallow a separate valve '8"' tag!
        if len(da_alnum) <= 4:
            if iou >= 0.35 or (da_txt == ct and dist <= 0.035):
                return True
            continue
        # Direct containment or strong overlap near the same location
        if len(da_alnum) >= 5 and ct_alnum and (da_alnum in ct_alnum or ct_alnum in da_alnum):
            if dist <= 0.16 or iou >= 0.15 or len(da_alnum) >= 15:
                return True
        if ct and fuzz.token_set_ratio(da_txt, ct) >= 78.0 and (dist <= 0.15 or iou >= 0.10 or len(da_txt) >= 20):
            return True
    return False


def _has_nearby_graphical_annot(da, all_annots: list) -> bool:
    """Return True if a text annotation sits adjacent to a drawn box/arrow/polygon/circle/line/ink markup."""
    for other in all_annots:
        if other is da or other.pre_label != "Graphical Markup":
            continue
        if _bbox_distance(da.bbox, other.bbox) <= 0.14 or _bbox_iou(da.bbox, other.bbox) > 0.0:
            return True
    return False


def _reconcile_missed_digital_annotations(
    merged_candidates: list[AICandidateExtraction],
    digital_annotations: list,
) -> list[AICandidateExtraction]:
    """
    Colour-independently recover genuine PyMuPDF digital text annotations that the vision pass missed
    (even when the AI already found other comments on the page!), without adding duplicates or status noise.
    """
    result = list(merged_candidates)
    for da in digital_annotations:
        if da.pre_label not in ("Genuine candidate", "Short Markup Tag"):
            continue
        raw = (da.content or "").strip()
        low = re.sub(r"\s+", " ", raw.lower())
        if not raw or low in _NON_COMMENT_STATUS_TOKENS:
            continue
        if _is_annotation_covered_by_candidates(da, result):
            continue

        words = raw.split()
        has_intent = _has_actionable_review_intent(raw)
        near_graphic = _has_nearby_graphical_annot(da, digital_annotations)
        is_multiword_note = len(words) >= 3 and len(raw) >= 12
        is_short_markup_with_context = da.pre_label == "Short Markup Tag" and near_graphic
        if not (has_intent or (is_multiword_note and near_graphic) or is_short_markup_with_context or (len(words) >= 5 and len(raw) >= 25)):
            continue

        reason = (
            "Recovered from PDF digital annotation missed by vision pass; verify category and actionability."
            if result
            else "Fallback from PyMuPDF digital annotation because AI returned 0 comments; verify category."
        )
        result.append(
            AICandidateExtraction(
                candidate_type="Genuine reviewer comment",
                is_genuine_comment=True,
                original_comment_transcription=raw,
                normalized_interpretation=f"Digital PDF {da.annot_type} annotation by {da.author}: {raw}",
                markup_type=f"Digital {da.annot_type}",
                reviewer_name=da.author,
                detected_colour=da.colour or "",
                semantic_classification="Actionable correction" if has_intent else "Uncertain markup",
                is_actionable_error=True,
                error_category="Notes",
                error_code=4,
                bbox=BoundingBoxSchema(x1=da.bbox[0], y1=da.bbox[1], x2=da.bbox[2], y2=da.bbox[3]),
                is_digital_annotation_match=True,
                handwriting_or_text_clarity=99.0,
                association_clarity=85.0 if near_graphic else 74.0,
                symbol_clarity=100.0,
                uncertainty_reason=reason,
            )
        )
    return result

_JOB_SIGNALS: dict[str, str] = {}
_JOB_LOCK = threading.Lock()
_DOC_RUN_LOCKS: dict[int, threading.Lock] = {}


def set_job_signal(job_uid: str, signal: str) -> None:
    with _JOB_LOCK:
        _JOB_SIGNALS[job_uid] = signal


def get_job_signal(job_uid: str) -> str:
    with _JOB_LOCK:
        return _JOB_SIGNALS.get(job_uid, "run")


def _get_setting(db: Session, key: str, default):
    row = db.query(AppSetting).filter(AppSetting.key == key).first()
    if not row:
        return default
    try:
        return json.loads(row.value_json)
    except Exception:
        return default


def _build_provider(provider_name: str, model_name: Optional[str], db: Optional[Session] = None) -> AIProvider:
    normalized = (provider_name or "gemini").strip().lower()
    if normalized == "openai":
        return OpenAICompatibleProvider(provider_name="openai", default_model=model_name)
    if normalized == "anthropic":
        return AnthropicProvider(default_model=model_name)
    if normalized == "openai_compatible":
        custom_base_url = None
        custom_model = model_name
        if db is not None:
            custom_base_url = _get_setting(db, "custom_api_base_url", None)
            if not custom_model:
                custom_model = _get_setting(db, "custom_api_model", None)
        return OpenAICompatibleProvider(
            provider_name="openai_compatible",
            base_url=custom_base_url,
            default_model=custom_model,
        )
    return GeminiProvider(default_model=model_name)


def _match_active_category(
    db: Session, raw_name: str, raw_code: Optional[int], profile_key: str = "GENERAL"
) -> Optional[dict]:
    active_cats = (
        db.query(ErrorCategory)
        .filter(ErrorCategory.is_active == True, ErrorCategory.profile_key == profile_key)  # noqa: E712
        .all()
    )
    if not active_cats:
        active_cats = db.query(ErrorCategory).filter(ErrorCategory.is_active == True).all()  # noqa: E712

    # Prefer specific tier over broad tier when numeric code overlaps (e.g. Pipe Support 19 vs 39)
    specific_first = sorted(active_cats, key=lambda c: 0 if c.category_tier == "specific" else 1)
    matched: Optional[ErrorCategory] = None
    if raw_code is not None:
        matched = next((c for c in specific_first if c.error_code == raw_code), None)
    if not matched and raw_name:
        lower = raw_name.strip().lower()
        matched = next((c for c in specific_first if c.name.lower() == lower), None)
        if not matched:
            best_score = 0.0
            for c in specific_first:
                s = fuzz.token_set_ratio(lower, c.name.lower())
                if s > best_score and s >= 70.0:
                    best_score = s
                    matched = c
    if not matched:
        return None
    return {
        "id": matched.id,
        "error_code": matched.error_code,
        "name": matched.name,
        "keywords": json.loads(matched.keywords_json or "[]"),
        "threshold_override": matched.confidence_threshold_override,
    }


def _format_colour_rules_for_prompt(db: Session, project_id: int, discipline: str) -> str:
    lines: list[str] = []
    for col in ("Green", "Red", "Blue", "Yellow", "Orange"):
        res = resolve_markup_colour_convention(db, col, project_id=project_id, discipline=discipline)
        lines.append(
            f"- {col}: {res.meaning} (semantic='{res.semantic_classification}', "
            f"requires_action={res.requires_action}, rule='{res.profile_name}' via {res.priority_source})"
        )
    return "\n".join(lines)


def _match_candidate_colour(
    cand: AICandidateExtraction,
    digital_annots: list,
    colored_regions_info: list[dict],
    png_path: Optional[Path] = None,
) -> tuple[str, dict]:
    bx1, by1, bx2, by2 = cand.bbox.x1, cand.bbox.y1, cand.bbox.x2, cand.bbox.y2
    cx, cy = (bx1 + bx2) / 2.0, (by1 + by2) / 2.0
    txt = (cand.original_comment_transcription or "").strip().lower()

    # 1. Check matching PyMuPDF digital annotation colour first
    if digital_annots:
        best_col = ""
        best_rgb: dict = {}
        best_dist = 0.08
        for da in digital_annots:
            if not da.colour:
                continue
            dcx, dcy = (da.bbox[0] + da.bbox[2]) / 2.0, (da.bbox[1] + da.bbox[3]) / 2.0
            dist = ((cx - dcx) ** 2 + (cy - dcy) ** 2) ** 0.5
            text_sim = fuzz.token_set_ratio(txt, (da.content or "").lower()) if txt and da.content else 0.0
            if text_sim >= 82.0 or dist <= best_dist:
                best_col = da.colour
                best_rgb = da.colour_rgb or {}
                best_dist = dist
                if text_sim >= 82.0:
                    return best_col, best_rgb
        if best_col:
            return best_col, best_rgb

    # 2. Sample inner core pixels directly from the candidate bounding box on the rendered drawing
    if png_path is not None and (bx2 - bx1) > 0.004 and (by2 - by1) > 0.004:
        core_col = sample_bbox_dominant_colour(png_path, (bx1, by1, bx2, by2))
        if core_col:
            return core_col, {}

    # 3. Fallback to AI-reported colour or overlapping OpenCV region colour
    if cand.detected_colour and cand.detected_colour.lower() not in ("", "none", "unknown"):
        return cand.detected_colour.strip().title(), {}
    for item in colored_regions_info:
        rx1, ry1, rx2, ry2 = item["bbox"]
        if rx1 <= cx <= rx2 and ry1 <= cy <= ry2 and item.get("colour"):
            return item["colour"], {}
    return "", {}


def _refine_candidate_bbox(
    cand: AICandidateExtraction,
    digital_annots: list,
) -> tuple[float, float, float, float, bool]:
    """Clamp normalized coords and align digital comments to exact rotated PyMuPDF coordinates."""
    bx1 = max(0.0, min(1.0, min(cand.bbox.x1, cand.bbox.x2)))
    by1 = max(0.0, min(1.0, min(cand.bbox.y1, cand.bbox.y2)))
    bx2 = max(0.0, min(1.0, max(cand.bbox.x1, cand.bbox.x2)))
    by2 = max(0.0, min(1.0, max(cand.bbox.y1, cand.bbox.y2)))
    has_ai_box = (bx2 - bx1) > 0.005 and (by2 - by1) > 0.005
    ai_cx, ai_cy = (bx1 + bx2) / 2.0, (by1 + by2) / 2.0

    txt = (cand.original_comment_transcription or "").strip().lower()
    best_da = None
    best_score = 0.0
    matched_group = []

    if txt and digital_annots:
        scored = []
        for da in digital_annots:
            da_txt = (da.content or "").strip().lower()
            if not da_txt:
                continue
            if da.pre_label in ("CAD Artifact", "Boilerplate / Status", "Punctuation / Symbol Fragment"):
                continue
            score = fuzz.token_set_ratio(txt, da_txt)
            # Prefer strong textual match; avoid matching single short words like 'holes' unless close to AI bbox
            if len(da_txt) >= 6 and (da_txt in txt or txt in da_txt):
                score = max(score, 90.0)
            if score >= 82.0:
                dx = ((da.bbox[0] + da.bbox[2]) / 2.0) - ai_cx
                dy = ((da.bbox[1] + da.bbox[3]) / 2.0) - ai_cy
                dist = (dx * dx + dy * dy) ** 0.5
                if da.pre_label == "Short Markup Tag" and has_ai_box and dist > 0.20:
                    continue
                scored.append((score, -dist, dist, da))

        if scored:
            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            best_score, _, best_dist, best_da = scored[0]
            best_cx = (best_da.bbox[0] + best_da.bbox[2]) / 2.0
            best_cy = (best_da.bbox[1] + best_da.bbox[3]) / 2.0
            for sc, _, _, da in scored:
                cx = (da.bbox[0] + da.bbox[2]) / 2.0
                cy = (da.bbox[1] + da.bbox[3]) / 2.0
                if ((cx - best_cx) ** 2 + (cy - best_cy) ** 2) ** 0.5 <= 0.10:
                    matched_group.append(da)

    if best_da is not None and matched_group:
        ux1 = min(d.bbox[0] for d in matched_group)
        uy1 = min(d.bbox[1] for d in matched_group)
        ux2 = max(d.bbox[2] for d in matched_group)
        uy2 = max(d.bbox[3] for d in matched_group)
        # If Gemini's visual box is near the PyMuPDF box (<0.09 center shift) and slightly larger (covers arrow/cloud),
        # keep a tight union; if Gemini drifted far or had no box, snap directly to exact rotated PDF coordinates.
        ucx, ucy = (ux1 + ux2) / 2.0, (uy1 + uy2) / 2.0
        center_dist = ((ai_cx - ucx) ** 2 + (ai_cy - ucy) ** 2) ** 0.5
        if has_ai_box and center_dist <= 0.08 and (bx2 - bx1) <= 0.25 and (by2 - by1) <= 0.25:
            bx1, by1 = min(bx1, ux1), min(by1, uy1)
            bx2, by2 = max(bx2, ux2), max(by2, uy2)
        else:
            bx1, by1, bx2, by2 = ux1, uy1, ux2, uy2
        return (
            round(max(0.0, bx1), 4),
            round(max(0.0, by1), 4),
            round(min(1.0, max(bx2, bx1 + 0.015)), 4),
            round(min(1.0, max(by2, by1 + 0.015)), 4),
            best_score >= 85.0,
        )

    if not has_ai_box:
        return 0.0, 0.0, 0.0, 0.0, cand.is_digital_annotation_match

    return (
        round(bx1, 4),
        round(by1, 4),
        round(min(1.0, max(bx2, bx1 + 0.015)), 4),
        round(min(1.0, max(by2, by1 + 0.015)), 4),
        cand.is_digital_annotation_match,
    )


def _process_single_page(
    db: Session,
    job: ProcessingJob,
    doc: Document,
    page_row: DrawingPage,
    page_meta,
    provider: AIProvider,
    model_name: str,
    dpi: int,
) -> dict:
    file_path = Path(doc.stored_path)
    effective_dpi = (220 if page_meta.is_scanned else 160) if dpi <= 0 else dpi
    png_path = render_page_to_png(file_path, doc.file_ext, page_row.page_number, doc.id, dpi=effective_dpi)
    page_row.render_image_path = str(png_path)

    discipline = doc.confirmed_discipline or doc.detected_discipline or "Unknown"
    proj_obj = doc.project
    if doc.confirmed_discipline and doc.confirmed_discipline != "Unknown":
        profile_key = department_to_profile(doc.confirmed_discipline)
    elif discipline != "Unknown":
        profile_key = department_to_profile(discipline)
    else:
        profile_key = doc.tracker_profile or doc.suggested_profile or (proj_obj.tracker_profile if proj_obj else "GENERAL") or "GENERAL"
    scope_of_work = proj_obj.scope_of_work if proj_obj else "2D Drawing"
    disc_obj = db.query(EngineeringDiscipline).filter(EngineeringDiscipline.name == discipline).first()
    disc_guidance = disc_obj.symbol_guidance if disc_obj else "Use drawing context and visible legends."

    active_cat_rows = (
        db.query(ErrorCategory)
        .filter(ErrorCategory.is_active == True, ErrorCategory.profile_key == profile_key)  # noqa: E712
        .all()
    )
    if not active_cat_rows:
        active_cat_rows = db.query(ErrorCategory).filter(ErrorCategory.is_active == True).all()  # noqa: E712
    # For Pipe Support, prefer specific 39 categories as primary prompt targets
    spec_cats = [c for c in active_cat_rows if c.category_tier == "specific"]
    prompt_cat_rows = spec_cats if spec_cats else active_cat_rows
    active_cats = [
        {
            "id": c.id,
            "error_code": c.error_code,
            "name": c.name,
            "tier": c.category_tier,
            "examples": c.examples,
            "keywords": json.loads(c.keywords_json or "[]"),
        }
        for c in prompt_cat_rows
    ]
    symbols = [
        {
            "discipline": s.discipline,
            "symbol_name": s.symbol_name,
            "meaning": s.meaning,
            "aliases": json.loads(s.aliases_json or "[]"),
            "legend_source": s.legend_source,
        }
        for s in db.query(SymbolReference).filter(SymbolReference.is_active == True).all()  # noqa: E712
        if discipline == "Unknown" or s.discipline.lower() == discipline.lower()
    ]
    ref_docs = [
        {
            "discipline": r.discipline,
            "title": r.title,
            "doc_type": r.doc_type,
            "file_name": r.file_name,
            "notes": r.notes,
        }
        for r in db.query(ReferenceDocument).filter(ReferenceDocument.is_active == True).all()  # noqa: E712
        if discipline == "Unknown" or r.discipline.lower() == discipline.lower()
    ]

    colored_regions_info = detect_colored_markup_regions_with_colours(png_path)
    colored_regions = [item["bbox"] for item in colored_regions_info]
    # Also include uncoloured/black/green digital annotation bboxes so crops never rely solely on colour saturation
    annot_crop_regions = [
        a.bbox for a in page_meta.digital_annotations if a.pre_label in ("Genuine candidate", "Short Markup Tag")
    ]
    is_large_or_scanned = page_meta.is_scanned or max(page_meta.width_pt, page_meta.height_pt) > 900
    crop_images: list[tuple[str, Path]] = []
    if page_meta.is_scanned or is_large_or_scanned:
        # Send overlapping quadrants + top markup/annotation detail crops so small symbols & corner edits stay crisp
        crop_images.extend(extract_quadrant_crops(png_path, doc.id, page_row.page_number))
        if colored_regions or annot_crop_regions:
            crop_images.extend(
                extract_markup_crops(
                    png_path,
                    colored_regions,
                    doc.id,
                    page_row.page_number,
                    max_crops=4,
                    extra_regions=annot_crop_regions,
                )
            )
    elif colored_regions or annot_crop_regions:
        crop_images.extend(
            extract_markup_crops(
                png_path,
                colored_regions,
                doc.id,
                page_row.page_number,
                max_crops=4,
                extra_regions=annot_crop_regions,
            )
        )

    # Run OCR on scanned AND hybrid/flattened PDFs that contain embedded raster images
    should_run_ocr = page_meta.is_scanned or getattr(page_meta, "has_embedded_images", False)
    ocr_snippet = run_supporting_ocr(png_path) if should_run_ocr else ""

    # Colour-independently scan ALL digital text blocks across the entire page (margins, corners, title block, interior)
    context_text_blocks = extract_contextual_text_blocks(file_path, doc.file_ext, page_row.page_number, max_blocks=60)

    hist_query = " ".join(
        [a.content for a in page_meta.digital_annotations if a.content]
        + [tb.text for tb in context_text_blocks[:12]]
        + [page_meta.raw_text_snippet[:350], ocr_snippet[:350]]
    )
    learning_ctx = retrieve_historical_learning_context(
        db,
        hist_query,
        discipline=discipline,
        profile_key=profile_key,
        scope_of_work=scope_of_work,
        top_k=8,
    )
    colour_rules_text = _format_colour_rules_for_prompt(db, doc.project_id, discipline)

    prompt = build_drawing_analysis_prompt(
        file_name=doc.file_name,
        page_number=page_row.page_number,
        discipline_hint=discipline,
        discipline_guidance=disc_guidance,
        categories=active_cats,
        symbols=symbols,
        historical_examples=learning_ctx["examples"],
        digital_annotations=page_meta.digital_annotations,
        colored_regions=colored_regions,
        native_text_snippet=page_meta.raw_text_snippet,
        ocr_snippet=ocr_snippet,
        reference_docs=ref_docs,
        correction_lessons=learning_ctx["correction_lessons"],
        profile_key=profile_key,
        scope_of_work=scope_of_work,
        colour_rules_text=colour_rules_text,
        colored_regions_with_colours=colored_regions_info,
        context_text_blocks=context_text_blocks,
    )

    img_hash = hashlib.sha256(png_path.read_bytes()).hexdigest()
    prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]
    cache_key = f"{provider.provider_name}:{model_name}:{img_hash}:{prompt_hash}"

    cached = db.query(ResponseCache).filter(ResponseCache.cache_key == cache_key).first()
    if cached:
        parsed = AIPageAnalysisResponse.model_validate_json(cached.response_json)
        call_result = ProviderCallResult(
            parsed=parsed,
            provider_name=provider.provider_name,
            model_name=model_name,
            cached_hit=True,
        )
    else:
        call_result = provider.analyze_drawing_page(png_path, prompt, model_name=model_name, crop_images=crop_images or None)
        db.add(
            ResponseCache(
                cache_key=cache_key,
                provider=provider.provider_name,
                model_name=call_result.model_name,
                response_json=call_result.parsed.model_dump_json(),
            )
        )

    db.add(
        ApiUsageLog(
            job_id=job.id,
            document_id=doc.id,
            page_number=page_row.page_number,
            provider=call_result.provider_name,
            model_name=call_result.model_name,
            input_tokens=call_result.input_tokens,
            output_tokens=call_result.output_tokens,
            estimated_cost_usd=call_result.estimated_cost_usd,
            cached_hit=call_result.cached_hit,
            latency_ms=call_result.latency_ms,
            status="success",
        )
    )

    parsed_resp = call_result.parsed
    page_row.drawing_number = parsed_resp.drawing_number.strip() or "Not Visible"
    page_row.drawing_title = parsed_resp.drawing_title.strip() or "Not Visible"
    page_row.revision = parsed_resp.revision.strip()
    if parsed_resp.detected_discipline and parsed_resp.detected_discipline.lower() != "uncertain":
        page_row.detected_discipline = parsed_resp.detected_discipline
        if doc.detected_discipline == "Unknown":
            doc.detected_discipline = parsed_resp.detected_discipline

    effective_disc = doc.confirmed_discipline or page_row.detected_discipline or discipline
    global_threshold = float(_get_setting(db, "auto_approval_threshold", 90.0))
    disc_thresholds = _get_setting(db, "discipline_thresholds", {}) or {}
    base_threshold = float(disc_thresholds.get(effective_disc, global_threshold))
    weights = _get_setting(db, "confidence_weights", None)

    db.query(ExtractedCandidate).filter(
        ExtractedCandidate.document_id == doc.id,
        ExtractedCandidate.page_number == page_row.page_number,
    ).delete(synchronize_session=False)

    # Reconcile ALL genuine PyMuPDF digital annotations colour-independently so missed green/black/blue
    # comments are recovered safely into Pending Review instead of being dropped when AI found other comments.
    merged_candidates = _reconcile_missed_digital_annotations(list(parsed_resp.candidates), page_meta.digital_annotations)

    created_count = 0
    excluded_count = 0
    uncertain_count = 0
    duplicate_count = 0
    seen_entries: list[tuple[str, tuple[float, float, float, float]]] = []

    for cand in merged_candidates:
        rx1, ry1, rx2, ry2, digital_match = _refine_candidate_bbox(cand, page_meta.digital_annotations)
        cand_bbox = (rx1, ry1, rx2, ry2)
        cand = cand.model_copy(
            update={
                "bbox": BoundingBoxSchema(x1=rx1, y1=ry1, x2=rx2, y2=ry2),
                "is_digital_annotation_match": digital_match,
            }
        )
        raw_txt = cand.original_comment_transcription.strip()
        # Location-aware deduplication: catch near-duplicate extraction of the same comment
        # while preserving distinct identical short tags (e.g. multiple '8"' corrections at different valves).
        is_dup = False
        if raw_txt:
            low_txt = raw_txt.lower()
            for prev_txt, prev_bbox in seen_entries:
                sim = fuzz.token_sort_ratio(low_txt, prev_txt)
                dist = _bbox_distance(cand_bbox, prev_bbox)
                iou = _bbox_iou(cand_bbox, prev_bbox)
                if (sim >= 88.0 and (dist <= 0.12 or iou >= 0.25)) or (len(low_txt) >= 25 and sim >= 94.0):
                    is_dup = True
                    break
        if is_dup:
            duplicate_count += 1
        elif raw_txt:
            seen_entries.append((raw_txt.lower(), cand_bbox))

        matched_cat = _match_active_category(db, cand.error_category, cand.error_code, profile_key=profile_key)
        cat_threshold = (
            matched_cat["threshold_override"]
            if matched_cat and matched_cat.get("threshold_override") is not None
            else base_threshold
        )

        det_colour, det_rgb = _match_candidate_colour(cand, page_meta.digital_annotations, colored_regions_info, png_path=png_path)
        colour_res = resolve_markup_colour_convention(
            db,
            det_colour,
            project_id=doc.project_id,
            discipline=effective_disc,
            reviewer_name=cand.reviewer_name,
        )

        # Colour is a SUPPORTING SIGNAL, never an automatic exclusion of genuine/actionable comments!
        sem_cls = cand.semantic_classification
        text_has_action_intent = _has_actionable_review_intent(raw_txt)
        is_actionable = (cand.is_actionable_error and cand.is_genuine_comment) or (
            cand.is_genuine_comment and text_has_action_intent
        )
        effective_genuine = cand.is_genuine_comment or (
            text_has_action_intent
            and cand.candidate_type not in (
                "Original drawing content",
                "Title or heading",
                "Legend or original engineering symbol",
                "Review status/stamp",
                "Non-comment graphical markup",
            )
        )
        if det_colour and not colour_res.conflict_detected:
            if (
                colour_res.semantic_classification == "Checked / No action required"
                and not cand.is_actionable_error
                and not cand.is_genuine_comment
                and not text_has_action_intent
            ):
                sem_cls = "Checked / No action required"
                is_actionable = False
                effective_genuine = False
            elif colour_res.semantic_classification == "Removal instruction" and colour_res.requires_action and effective_genuine:
                sem_cls = "Removal instruction"
                is_actionable = True
        if sem_cls == "Checked / No action required" and (effective_genuine and text_has_action_intent):
            # Override colour-based "checked" label when the comment itself asks for action/verification
            sem_cls = "Actionable correction"
            is_actionable = True
        elif sem_cls in ("Checked / No action required", "Review status", "Original drawing content") and (
            not text_has_action_intent or not effective_genuine
        ):
            is_actionable = False
            effective_genuine = False

        cand = cand.model_copy(
            update={
                "detected_colour": det_colour,
                "semantic_classification": sem_cls,
                "is_actionable_error": is_actionable,
                "is_genuine_comment": effective_genuine,
            }
        )

        sim_hits = retrieve_similar_historical_examples(
            db,
            raw_txt,
            discipline=effective_disc,
            profile_key=profile_key,
            scope_of_work=scope_of_work,
            markup_type=cand.markup_type,
            referenced_element=cand.drawing_element_referenced,
            top_k=1,
        )
        hist_sim = sim_hits[0]["similarity"] if sim_hits else 0.0

        # Per-candidate visual markup evidence (instead of page-level coloured region presence)
        cx, cy = _bbox_center(cand_bbox)
        cand_has_visual_evidence = bool(
            det_colour
            or any(
                item["bbox"][0] <= cx <= item["bbox"][2] and item["bbox"][1] <= cy <= item["bbox"][3]
                for item in colored_regions_info
            )
        )

        eval_res = evaluate_candidate_confidence(
            candidate=cand,
            drawing_number=page_row.drawing_number,
            matched_category=matched_cat,
            is_digital_exact=cand.is_digital_annotation_match,
            has_colored_markup_evidence=cand_has_visual_evidence,
            historical_similarity_score=hist_sim,
            is_duplicate_unresolved=is_dup,
            threshold=float(cat_threshold),
            weights=weights,
            colour_conflict=colour_res.conflict_detected,
            colour_conflict_reason=colour_res.conflict_reason,
        )

        source_label = "Digital PDF Annotation (PyMuPDF)" if cand.is_digital_annotation_match else f"{provider.provider_name.title()} Multimodal"
        reason_text = "; ".join(eval_res.safety_gate_reasons) if eval_res.safety_gate_reasons else cand.uncertainty_reason

        db_cand = ExtractedCandidate(
            candidate_uid=f"CAND-{uuid.uuid4().hex[:10].upper()}",
            project_id=doc.project_id,
            document_id=doc.id,
            page_id=page_row.id,
            page_number=page_row.page_number,
            engineering_discipline=effective_disc,
            profile_key=profile_key,
            ecr_number=doc.folder_ecr_hint or (proj_obj.ecr_number if proj_obj else ""),
            ucw_rating=doc.ucw_rating or (proj_obj.ucw_rating if proj_obj else None),
            scope_of_work=scope_of_work,
            drawing_number=page_row.drawing_number,
            drawing_title=page_row.drawing_title,
            revision=page_row.revision,
            candidate_type=cand.candidate_type,
            is_genuine_comment=effective_genuine,
            semantic_classification=sem_cls,
            is_actionable_error=is_actionable,
            detected_colour=det_colour,
            colour_rgb_json=json.dumps(det_rgb),
            colour_interpreted_meaning=colour_res.meaning,
            colour_convention_profile=colour_res.profile_name,
            colour_priority_source=colour_res.priority_source,
            original_comment=raw_txt or "[UNREADABLE]",
            normalized_interpretation=cand.normalized_interpretation.strip(),
            markup_type=cand.markup_type,
            associated_symbol=cand.associated_engineering_symbol,
            referenced_element=cand.drawing_element_referenced,
            reviewer_name=cand.reviewer_name,
            category_id=matched_cat["id"] if matched_cat else None,
            error_category_name=matched_cat["name"] if matched_cat else cand.error_category,
            error_code=matched_cat["error_code"] if matched_cat else cand.error_code,
            bbox_x1=cand.bbox.x1,
            bbox_y1=cand.bbox.y1,
            bbox_x2=cand.bbox.x2,
            bbox_y2=cand.bbox.y2,
            confidence_components_json=json.dumps(eval_res.components),
            overall_confidence=eval_res.overall_score,
            approval_status=eval_res.approval_status,
            review_required=eval_res.review_required,
            uncertainty_reason=reason_text,
            source_type=source_label,
            ai_prediction_json=cand.model_dump_json(),
        )
        db.add(db_cand)
        db.flush()

        db.add(
            ReviewEvent(
                candidate_id=db_cand.id,
                action="ai_extracted",
                previous_status="",
                new_status=db_cand.approval_status,
                new_payload_json=json.dumps(
                    {
                        "category": db_cand.error_category_name,
                        "error_code": db_cand.error_code,
                        "confidence": db_cand.overall_confidence,
                    }
                ),
                reviewer="AI Engine",
                notes=reason_text or "Passed confidence & safety gates.",
            )
        )

        # NOTE: Do NOT store unverified AI predictions into confirmed HistoricalExample learning memory;
        # only human-verified approvals/edits/rejections update Live Feedback.
        if db_cand.approval_status == "Rejected":
            excluded_count += 1
        elif db_cand.approval_status == "Pending Review":
            uncertain_count += 1
        created_count += 1

    page_row.page_status = "Processed"
    db.commit()
    return {
        "created": created_count,
        "excluded": excluded_count,
        "uncertain": uncertain_count,
        "duplicates": duplicate_count,
    }


def _is_job_cancelled(db: Session, job_uid: str) -> bool:
    if get_job_signal(job_uid) == "cancel":
        return True
    status = db.query(ProcessingJob.status).filter(ProcessingJob.job_uid == job_uid).scalar()
    return status == "cancelled"


def _mark_job_cancelled(db: Session, job_uid: str) -> None:
    job = db.query(ProcessingJob).filter(ProcessingJob.job_uid == job_uid).first()
    if job:
        job.status = "cancelled"
        doc = db.query(Document).filter(Document.id == job.document_id).first()
        if doc:
            doc.processing_status = "Cancelled"
        db.commit()


def _get_doc_lock(doc_id: int) -> threading.Lock:
    with _JOB_LOCK:
        if doc_id not in _DOC_RUN_LOCKS:
            _DOC_RUN_LOCKS[doc_id] = threading.Lock()
        return _DOC_RUN_LOCKS[doc_id]


def run_extraction_job(job_uid: str, dpi: int = 0, pages_subset: Optional[list[int]] = None) -> None:
    db = SessionLocal()
    doc_lock: Optional[threading.Lock] = None
    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.job_uid == job_uid).first()
        if not job:
            return
        if _is_job_cancelled(db, job_uid):
            _mark_job_cancelled(db, job_uid)
            return
        if get_job_signal(job_uid) == "pause" or job.status == "paused":
            job.status = "paused"
            db.commit()
            return

        doc = db.query(Document).filter(Document.id == job.document_id).first()
        if not doc:
            job.status = "failed"
            job.error_message = "Document not found."
            db.commit()
            return
        doc_lock = _get_doc_lock(doc.id)
        doc_lock.acquire()

        job.status = "running"
        doc.processing_status = "Processing"
        db.commit()

        pages_meta_list = inspect_document_pages(Path(doc.stored_path), doc.file_ext)
        meta_by_num = {m.page_number: m for m in pages_meta_list}

        provider = _build_provider(job.provider, job.model_name, db=db)
        target_pages = pages_subset or list(range(job.page_start, job.page_end + 1))

        stats = json.loads(job.stats_json or "{}")
        stats.setdefault("created", 0)
        stats.setdefault("excluded", 0)
        stats.setdefault("uncertain", 0)
        stats.setdefault("duplicates", 0)
        failed_pages: list[dict] = []
        fatal_doc_status: Optional[str] = None

        for p_num in target_pages:
            if _is_job_cancelled(db, job_uid):
                _mark_job_cancelled(db, job_uid)
                return
            if get_job_signal(job_uid) == "pause":
                job.status = "paused"
                doc.processing_status = "Paused"
                db.commit()
                return

            page_row = (
                db.query(DrawingPage)
                .filter(DrawingPage.document_id == doc.id, DrawingPage.page_number == p_num)
                .first()
            )
            page_meta = meta_by_num.get(p_num)
            if not page_row or not page_meta:
                continue

            try:
                page_stats = _process_single_page(
                    db=db,
                    job=job,
                    doc=doc,
                    page_row=page_row,
                    page_meta=page_meta,
                    provider=provider,
                    model_name=job.model_name,
                    dpi=dpi,
                )
                if _is_job_cancelled(db, job_uid):
                    db.rollback()
                    _mark_job_cancelled(db, job_uid)
                    return
                for k, v in page_stats.items():
                    stats[k] = stats.get(k, 0) + v
                job.processed_pages += 1
                job.stats_json = json.dumps(stats)
                db.commit()
            except (AIRateLimitError, AIAuthError) as exc:
                if _is_job_cancelled(db, job_uid):
                    db.rollback()
                    _mark_job_cancelled(db, job_uid)
                    return
                is_limit = isinstance(exc, AIRateLimitError)
                fatal_doc_status = "API Limit Reached" if is_limit else "API Key Error"
                prefix = "GEMINI API LIMIT REACHED" if is_limit else "GEMINI API KEY ERROR"
                page_row.page_status = "Failed"
                failed_pages.append({"page": p_num, "error": f"{prefix}: {exc}"})
                db.add(
                    ApiUsageLog(
                        job_id=job.id,
                        document_id=doc.id,
                        page_number=p_num,
                        provider=job.provider,
                        model_name=job.model_name,
                        status="quota_exhausted" if is_limit else "auth_error",
                        error_detail=str(exc),
                    )
                )
                job.failed_pages_json = json.dumps(failed_pages)
                job.error_message = f"{prefix}: {exc}"
                db.commit()
                break
            except AIProviderError as exc:
                if _is_job_cancelled(db, job_uid):
                    db.rollback()
                    _mark_job_cancelled(db, job_uid)
                    return
                page_row.page_status = "Failed"
                failed_pages.append({"page": p_num, "error": str(exc)})
                db.add(
                    ApiUsageLog(
                        job_id=job.id,
                        document_id=doc.id,
                        page_number=p_num,
                        provider=job.provider,
                        model_name=job.model_name,
                        status="error",
                        error_detail=str(exc),
                    )
                )
                job.failed_pages_json = json.dumps(failed_pages)
                job.error_message = str(exc)
                db.commit()
            except Exception as exc:
                if _is_job_cancelled(db, job_uid):
                    db.rollback()
                    _mark_job_cancelled(db, job_uid)
                    return
                page_row.page_status = "Failed"
                failed_pages.append({"page": p_num, "error": str(exc)})
                job.failed_pages_json = json.dumps(failed_pages)
                job.error_message = str(exc)
                db.commit()

        if _is_job_cancelled(db, job_uid):
            _mark_job_cancelled(db, job_uid)
            return

        job.failed_pages_json = json.dumps(failed_pages)
        job.stats_json = json.dumps(stats)
        if fatal_doc_status:
            job.status = "failed" if job.processed_pages == 0 else "completed_with_errors"
            doc.processing_status = fatal_doc_status
        elif failed_pages and job.processed_pages == 0:
            job.status = "failed"
            doc.processing_status = "Failed"
        elif failed_pages:
            job.status = "completed_with_errors"
            doc.processing_status = "Completed with Errors"
        else:
            job.status = "completed"
            doc.processing_status = "Completed"
        db.commit()
    finally:
        if doc_lock is not None:
            try:
                doc_lock.release()
            except RuntimeError:
                pass
        db.close()


def launch_job_async(job_uid: str, dpi: int = 0, pages_subset: Optional[list[int]] = None) -> None:
    t = threading.Thread(target=run_extraction_job, args=(job_uid, dpi, pages_subset), daemon=True)
    t.start()
