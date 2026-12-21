"""
Anthropic Claude multimodal provider adapter using the Messages API via `httpx`.
No additional SDK dependencies required.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import httpx
from pydantic import ValidationError

from backend.app.ai.base import AIAuthError, AIProvider, AIProviderError, AIRateLimitError, ProviderCallResult
from backend.app.ai.utils import (
    SYSTEM_INSTRUCTION,
    build_json_schema_prompt,
    encode_image_base64,
    extract_json_text,
)
from backend.app.core.config import get_settings, is_api_key_configured
from backend.app.schemas.schemas import AIPageAnalysisResponse

_ANTHROPIC_ENDPOINT = "https://api.anthropic.com/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"

# Approximate USD per 1M tokens (input, output) for Claude models.
_ANTHROPIC_PRICING: dict[str, tuple[float, float]] = {
    "haiku": (0.80, 4.00),
    "sonnet": (3.00, 15.00),
    "opus": (15.00, 75.00),
}


def _estimate_cost(model_name: str, input_tokens: int, output_tokens: int) -> float:
    lower = model_name.lower()
    for tier, (in_rate, out_rate) in _ANTHROPIC_PRICING.items():
        if tier in lower:
            return round((input_tokens / 1_000_000 * in_rate) + (output_tokens / 1_000_000 * out_rate), 6)
    return 0.0


class AnthropicProvider(AIProvider):
    provider_name = "anthropic"

    def __init__(self, api_key: Optional[str] = None, default_model: Optional[str] = None):
        cfg = get_settings(override_env=True)
        self.api_key = (cfg.anthropic_api_key if api_key is None else api_key).strip()
        self.default_model = (cfg.anthropic_model if default_model is None else default_model).strip()

    def analyze_drawing_page(
        self,
        image_path: Path,
        prompt: str,
        model_name: Optional[str] = None,
        crop_images: Optional[list[tuple[str, Path]]] = None,
    ) -> ProviderCallResult:
        if not is_api_key_configured(self.api_key):
            raise AIAuthError(
                "ANTHROPIC_API_KEY is not configured in `.env`. Add a valid Anthropic API key in Settings."
            )

        target_model = (model_name or self.default_model).strip()
        main_b64, main_mime = encode_image_base64(image_path)
        content_blocks: list[dict] = [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": main_mime, "data": main_b64},
            }
        ]
        if crop_images:
            for label, cpath in crop_images:
                if cpath.exists():
                    cb64, cmime = encode_image_base64(cpath, max_dim=2000, prefer_jpeg_over_bytes=900_000)
                    content_blocks.append({"type": "text", "text": f"Zoomed inspection crop ({label}):"})
                    content_blocks.append(
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": cmime, "data": cb64},
                        }
                    )
        content_blocks.append({"type": "text", "text": build_json_schema_prompt(prompt)})

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        payload = {
            "model": target_model,
            "system": SYSTEM_INSTRUCTION,
            "max_tokens": 8192,
            "temperature": 0.0,
            "messages": [{"role": "user", "content": content_blocks}],
        }

        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=120.0) as client:
                resp = client.post(_ANTHROPIC_ENDPOINT, headers=headers, json=payload)
                if resp.status_code in (401, 403):
                    raise AIAuthError(
                        "Invalid or unauthorized Anthropic API key. Check `ANTHROPIC_API_KEY` in Settings."
                    )
                if resp.status_code == 429:
                    raise AIRateLimitError(
                        "Anthropic API rate limit or quota exhausted (HTTP 429). "
                        "Wait for quota reset, switch model/provider, or enter a new API key in Settings."
                    )
                resp.raise_for_status()
                body = resp.json()
        except (AIAuthError, AIRateLimitError, AIProviderError):
            raise
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:400] if exc.response is not None else str(exc)
            raise AIProviderError(f"Anthropic API error (HTTP {exc.response.status_code}): {detail}") from exc
        except Exception as exc:
            raise AIProviderError(f"Anthropic request failed (model={target_model}): {exc}") from exc

        latency_ms = int((time.perf_counter() - t0) * 1000)
        blocks = body.get("content") or []
        raw_text = "".join(
            blk.get("text", "") for blk in blocks if isinstance(blk, dict) and blk.get("type") == "text"
        )
        json_text = extract_json_text(raw_text)
        if not json_text:
            raise AIProviderError("Anthropic returned an empty response.")

        try:
            parsed = AIPageAnalysisResponse.model_validate_json(json_text)
        except (ValidationError, ValueError) as exc:
            raise AIProviderError(f"Anthropic returned invalid structured JSON: {exc}") from exc

        usage = body.get("usage") or {}
        in_tok = int(usage.get("input_tokens", 0) or 0)
        out_tok = int(usage.get("output_tokens", 0) or 0)
        return ProviderCallResult(
            parsed=parsed,
            provider_name=self.provider_name,
            model_name=str(body.get("model") or target_model),
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=_estimate_cost(target_model, in_tok, out_tok),
            latency_ms=latency_ms,
        )
