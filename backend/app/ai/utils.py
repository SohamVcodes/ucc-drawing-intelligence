"""
Shared helpers for multimodal image encoding and structured JSON extraction
across non-Gemini AI providers.
"""

from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
import re

from PIL import Image

from backend.app.schemas.schemas import AIPageAnalysisResponse

SYSTEM_INSTRUCTION = (
    "You are UCC's senior multimodal engineering QA/QC analyst. Examine every full-page drawing and all attached "
    "zoomed quadrant/region/title-block crops carefully. Report ONLY genuine reviewer markups, redline edits, "
    "handwritten notes, dimension/weld/BOM/title-block/revision corrections, and return exact normalized [0..1] "
    "coordinates relative to the full page image."
)

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def encode_image_base64(
    image_path: Path,
    max_dim: int = 3400,
    prefer_jpeg_over_bytes: int = 1_500_000,
) -> tuple[str, str]:
    """Return `(base64_str, mime_type)`, downscaling/compressing very large images to JPEG."""
    raw = image_path.read_bytes()
    if len(raw) <= prefer_jpeg_over_bytes:
        suffix = image_path.suffix.lower()
        mime = "image/jpeg" if suffix in (".jpg", ".jpeg") else "image/png"
        return base64.b64encode(raw).decode("utf-8"), mime
    try:
        with Image.open(BytesIO(raw)) as im:
            rgb = im.convert("RGB")
            if max(rgb.size) > max_dim:
                rgb.thumbnail((max_dim, max_dim))
            buf = BytesIO()
            rgb.save(buf, format="JPEG", quality=92, optimize=True)
            return base64.b64encode(buf.getvalue()).decode("utf-8"), "image/jpeg"
    except Exception:
        return base64.b64encode(raw).decode("utf-8"), "image/png"


def extract_json_text(raw: str) -> str:
    """Strip optional markdown code fences around a JSON payload."""
    text = (raw or "").strip()
    match = _FENCE_RE.match(text)
    if match:
        return match.group(1).strip()
    return text


def build_json_schema_prompt(prompt: str) -> str:
    """Append the expected Pydantic JSON schema so text-JSON APIs match Gemini structured output."""
    import json

    schema_json = json.dumps(AIPageAnalysisResponse.model_json_schema(), ensure_ascii=False)
    return (
        f"{prompt}\n\n"
        "Return ONLY strictly valid JSON matching this JSON Schema (no markdown fences or commentary):\n"
        f"{schema_json}"
    )
