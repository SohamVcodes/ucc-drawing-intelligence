"""
Google Gemini multimodal provider using the official `google-genai` Python SDK.
"""

from __future__ import annotations

from io import BytesIO
import json
import time
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from PIL import Image
from pydantic import ValidationError

from backend.app.ai.base import AIAuthError, AIProvider, AIProviderError, AIRateLimitError, ProviderCallResult
from backend.app.core.config import get_settings, is_api_key_configured
from backend.app.schemas.schemas import AIPageAnalysisResponse

_INPUT_COST_PER_1M = 0.15
_OUTPUT_COST_PER_1M = 0.60

_SYSTEM_INSTRUCTION = (
    "You are UCC's senior multimodal engineering QA/QC analyst. Examine every full-page drawing and all attached "
    "zoomed quadrant/region/title-block crops carefully. Report ONLY genuine reviewer markups, redline edits, "
    "handwritten notes, dimension/weld/BOM/title-block/revision corrections, and return exact normalized [0..1] "
    "coordinates relative to the full page image."
)


_FALLBACK_GEMINI_MODELS = (
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
)


def _encode_image_part(image_path: Path, max_dim: int = 3400, prefer_jpeg_over_bytes: int = 1_500_000) -> types.Part:
    raw = image_path.read_bytes()
    if len(raw) <= prefer_jpeg_over_bytes:
        return types.Part.from_bytes(data=raw, mime_type="image/png")
    try:
        with Image.open(BytesIO(raw)) as im:
            rgb = im.convert("RGB")
            if max(rgb.size) > max_dim:
                rgb.thumbnail((max_dim, max_dim))
            buf = BytesIO()
            rgb.save(buf, format="JPEG", quality=92, optimize=True)
            return types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")
    except Exception:
        return types.Part.from_bytes(data=raw, mime_type="image/png")


def _build_gemini_config(
    target_model: str,
    include_thinking: bool = True,
    light_thinking: bool = False,
) -> types.GenerateContentConfig:
    kwargs: dict = {
        "system_instruction": _SYSTEM_INSTRUCTION,
        "response_mime_type": "application/json",
        "response_schema": AIPageAnalysisResponse,
        "temperature": 0.0,
        "max_output_tokens": 16384,
    }
    if hasattr(types, "HttpOptions"):
        kwargs["http_options"] = types.HttpOptions(timeout=70_000)
    if hasattr(types, "MediaResolution"):
        kwargs["media_resolution"] = types.MediaResolution.MEDIA_RESOLUTION_HIGH

    if include_thinking and hasattr(types, "ThinkingConfig"):
        lower_m = target_model.lower()
        if "lite" not in lower_m:
            if ("gemini-3" in lower_m or "gemini-4" in lower_m) and hasattr(types, "ThinkingLevel"):
                level = types.ThinkingLevel.MEDIUM if light_thinking else types.ThinkingLevel.HIGH
                kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=level)
            elif "gemini-2.5" in lower_m:
                kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_budget=1024 if light_thinking else 4096,
                )
    return types.GenerateContentConfig(**kwargs)


class GeminiProvider(AIProvider):
    provider_name = "gemini"

    def __init__(self, api_key: Optional[str] = None, default_model: Optional[str] = None):
        cfg = get_settings(override_env=True)
        self.api_key = (cfg.gemini_api_key if api_key is None else api_key).strip()
        self.default_model = (cfg.gemini_model if default_model is None else default_model).strip()

    def analyze_drawing_page(
        self,
        image_path: Path,
        prompt: str,
        model_name: Optional[str] = None,
        crop_images: Optional[list[tuple[str, Path]]] = None,
    ) -> ProviderCallResult:
        if not is_api_key_configured(self.api_key):
            raise AIAuthError("GEMINI_API_KEY is not configured in `.env`. Add a valid Google AI Studio key.")

        target_model = (model_name or self.default_model).strip()
        client = genai.Client(api_key=self.api_key)

        full_contents: list = [_encode_image_part(image_path)]
        if crop_images:
            for label, cpath in crop_images:
                if cpath.exists():
                    full_contents.append(f"Zoomed inspection crop ({label}):")
                    full_contents.append(_encode_image_part(cpath, max_dim=2000, prefer_jpeg_over_bytes=900_000))
        full_contents.append(prompt)

        # Compact fallback payload used if a large scan triggers 504 DEADLINE_EXCEEDED or read timeout
        compact_contents: list = [_encode_image_part(image_path, max_dim=2600, prefer_jpeg_over_bytes=600_000)]
        if crop_images:
            for label, cpath in crop_images[:2]:
                if cpath.exists():
                    compact_contents.append(f"Zoomed inspection crop ({label}):")
                    compact_contents.append(_encode_image_part(cpath, max_dim=1600, prefer_jpeg_over_bytes=500_000))
        compact_contents.append(prompt)

        model_candidates = [target_model] + [m for m in _FALLBACK_GEMINI_MODELS if m != target_model]
        last_exc: Optional[Exception] = None
        saw_rate_limit = False

        for model_idx, candidate_model in enumerate(model_candidates):
            use_thinking = True
            light_thinking = model_idx > 0
            active_contents = full_contents if model_idx == 0 else compact_contents
            max_attempts = 2

            for attempt in range(max_attempts):
                t0 = time.perf_counter()
                try:
                    response = client.models.generate_content(
                        model=candidate_model,
                        contents=active_contents,
                        config=_build_gemini_config(
                            candidate_model,
                            include_thinking=use_thinking,
                            light_thinking=light_thinking,
                        ),
                    )
                    latency_ms = int((time.perf_counter() - t0) * 1000)

                    parsed = getattr(response, "parsed", None)
                    if not isinstance(parsed, AIPageAnalysisResponse):
                        raw_text = getattr(response, "text", None)
                        if not raw_text:
                            raise AIProviderError("Gemini returned an empty response.")
                        try:
                            parsed = AIPageAnalysisResponse.model_validate_json(raw_text)
                        except (ValidationError, json.JSONDecodeError) as exc:
                            raise AIProviderError(f"Malformed JSON from Gemini: {exc}") from exc

                    usage = getattr(response, "usage_metadata", None)
                    raw_in = getattr(usage, "prompt_token_count", 0)
                    raw_out = getattr(usage, "candidates_token_count", 0)
                    raw_thoughts = getattr(usage, "thoughts_token_count", 0)
                    in_tok = raw_in if isinstance(raw_in, int) else 0
                    out_tok = (raw_out if isinstance(raw_out, int) else 0) + (
                        raw_thoughts if isinstance(raw_thoughts, int) else 0
                    )
                    est_cost = (in_tok / 1_000_000 * _INPUT_COST_PER_1M) + (out_tok / 1_000_000 * _OUTPUT_COST_PER_1M)

                    return ProviderCallResult(
                        parsed=parsed,
                        provider_name=self.provider_name,
                        model_name=candidate_model,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        estimated_cost_usd=round(est_cost, 6),
                        latency_ms=latency_ms,
                    )

                except genai_errors.APIError as exc:
                    status = getattr(exc, "code", None)
                    msg = str(exc).lower()
                    if status in (401, 403) or "api key" in msg or "api_key_invalid" in msg:
                        raise AIAuthError("Invalid or unauthorized Gemini API key. Check `GEMINI_API_KEY` in `.env`.") from exc
                    if status == 400 and use_thinking and "thinking" in msg:
                        use_thinking = False
                        continue
                    if status == 404 or "not found" in msg or "no longer available" in msg:
                        last_exc = exc
                        if model_idx + 1 < len(model_candidates):
                            break
                        raise AIProviderError(
                            f"Model '{candidate_model}' not found/supported. Check `GEMINI_MODEL` in `.env`."
                        ) from exc
                    if status in (429, 503, 504) or any(
                        k in msg for k in ("resource_exhausted", "quota", "unavailable", "deadline_exceeded", "timed out")
                    ):
                        last_exc = exc
                        is_quota = status == 429 or "resource_exhausted" in msg or "quota" in msg
                        if is_quota:
                            saw_rate_limit = True
                            if attempt + 1 < max_attempts:
                                time.sleep(2.0)
                                continue
                            # Quota limit finished — report immediately rather than burning other quotas silently
                            raise AIRateLimitError(
                                "Gemini API limit/quota exhausted (HTTP 429 RESOURCE_EXHAUSTED). "
                                "Wait for quota reset, switch Gemini model, or enter a new API key in Settings."
                            ) from exc
                        # Temporary overload (503) or timeout (504): move straight to next healthy model when overloaded
                        if status == 503 or "unavailable" in msg:
                            if model_idx + 1 < len(model_candidates):
                                break
                        # For 504 timeout on primary model, allow 1 compact light_thinking retry before switching models
                        if not light_thinking and attempt + 1 < max_attempts:
                            light_thinking = True
                            active_contents = compact_contents
                            continue
                        break
                    raise AIProviderError(f"Gemini API error (HTTP {status}): {exc}") from exc
                except AIProviderError:
                    raise
                except Exception as exc:
                    msg = str(exc).lower()
                    if any(k in msg for k in ("timed out", "timeout", "temporarily unavailable", "connection")):
                        last_exc = exc
                        if not light_thinking and attempt + 1 < max_attempts:
                            light_thinking = True
                            active_contents = compact_contents
                            continue
                        break
                    raise AIProviderError(f"Unexpected Gemini error: {exc}") from exc

        if saw_rate_limit:
            raise AIRateLimitError(
                "Gemini API limit/quota exhausted (HTTP 429 RESOURCE_EXHAUSTED). "
                "Wait for quota reset, switch Gemini model, or enter a new API key in Settings."
            )
        raise AIProviderError(
            f"Gemini servers busy or timed out across models ({', '.join(model_candidates)}): {last_exc}"
        )
