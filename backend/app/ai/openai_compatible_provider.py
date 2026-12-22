"""
OpenAI & OpenAI-compatible multimodal provider adapter (OpenAI, OpenRouter, Groq, Together, Azure, etc.).
Uses `httpx` directly with no additional SDK dependencies.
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

# Approximate USD per 1M tokens (input, output) for common OpenAI vision models.
_OPENAI_PRICING: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1": (2.00, 8.00),
}


def _estimate_cost(model_name: str, input_tokens: int, output_tokens: int) -> float:
    lower = model_name.lower()
    for key, (in_rate, out_rate) in _OPENAI_PRICING.items():
        if key in lower:
            return round((input_tokens / 1_000_000 * in_rate) + (output_tokens / 1_000_000 * out_rate), 6)
    return 0.0


def _resolve_chat_completions_url(base_url: str) -> str:
    cleaned = (base_url or "").strip().rstrip("/")
    if not cleaned:
        return ""
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


class OpenAICompatibleProvider(AIProvider):
    def __init__(
        self,
        provider_name: str = "openai",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        default_model: Optional[str] = None,
    ):
        cfg = get_settings(override_env=True)
        self.provider_name = provider_name
        if provider_name == "openai":
            self.api_key = (cfg.openai_api_key if api_key is None else api_key).strip()
            self.base_url = (base_url or "https://api.openai.com/v1").strip().rstrip("/")
            self.default_model = (cfg.openai_model if default_model is None else default_model).strip()
        else:
            self.api_key = (cfg.custom_api_key if api_key is None else api_key).strip()
            self.base_url = (cfg.custom_api_base_url if base_url is None else base_url).strip().rstrip("/")
            self.default_model = (cfg.custom_api_model if default_model is None else default_model).strip()

    def analyze_drawing_page(
        self,
        image_path: Path,
        prompt: str,
        model_name: Optional[str] = None,
        crop_images: Optional[list[tuple[str, Path]]] = None,
    ) -> ProviderCallResult:
        target_model = (model_name or self.default_model).strip()
        endpoint = _resolve_chat_completions_url(self.base_url)

        if self.provider_name == "openai":
            if not is_api_key_configured(self.api_key):
                raise AIAuthError("OPENAI_API_KEY is not configured in `.env`. Add a valid OpenAI API key in Settings.")
        else:
            if not endpoint:
                raise AIProviderError("Custom API Base URL is not configured. Set it in Settings.")
            if not target_model:
                raise AIProviderError("Custom API Model is not configured. Set it in Settings.")

        if not target_model:
            raise AIProviderError(f"No model configured for provider '{self.provider_name}'.")

        main_b64, main_mime = encode_image_base64(image_path)
        user_content: list[dict] = [
            {
                "type": "image_url",
                "image_url": {"url": f"data:{main_mime};base64,{main_b64}", "detail": "high"},
            }
        ]
        if crop_images:
            for label, cpath in crop_images:
                if cpath.exists():
                    cb64, cmime = encode_image_base64(cpath, max_dim=2000, prefer_jpeg_over_bytes=900_000)
                    user_content.append({"type": "text", "text": f"Zoomed inspection crop ({label}):"})
                    user_content.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{cmime};base64,{cb64}", "detail": "high"},
                        }
                    )
        user_content.append({"type": "text", "text": build_json_schema_prompt(prompt)})

        headers = {"Content-Type": "application/json"}
        if is_api_key_configured(self.api_key):
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload: dict = {
            "model": target_model,
            "temperature": 0.0,
            "max_tokens": 8192,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {"role": "user", "content": user_content},
            ],
        }

        label = "OpenAI" if self.provider_name == "openai" else f"Custom API ({self.base_url})"
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=120.0) as client:
                resp = client.post(endpoint, headers=headers, json=payload)
                # Some compatible endpoints or reasoning models reject `response_format`
                if resp.status_code == 400 and "response_format" in resp.text.lower():
                    payload.pop("response_format", None)
                    resp = client.post(endpoint, headers=headers, json=payload)
                if resp.status_code in (401, 403):
                    raise AIAuthError(
                        f"Invalid or unauthorized API key for {label}. Check your key in Settings."
                    )
                if resp.status_code == 429:
                    raise AIRateLimitError(
                        f"{label} rate limit or quota exhausted (HTTP 429). "
                        "Wait for quota reset, switch model/provider, or enter a new API key in Settings."
                    )
                resp.raise_for_status()
                body = resp.json()
        except (AIAuthError, AIRateLimitError, AIProviderError):
            raise
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:400] if exc.response is not None else str(exc)
            raise AIProviderError(f"{label} API error (HTTP {exc.response.status_code}): {detail}") from exc
        except Exception as exc:
            raise AIProviderError(f"{label} request failed (model={target_model}): {exc}") from exc

        latency_ms = int((time.perf_counter() - t0) * 1000)
        choices = body.get("choices") or []
        raw_content = ((choices[0].get("message") or {}).get("content", "") if choices else "")
        if isinstance(raw_content, list):
            raw_content = "".join(
                part.get("text", "") for part in raw_content if isinstance(part, dict)
            )
        json_text = extract_json_text(str(raw_content))
        if not json_text:
            raise AIProviderError(f"{label} returned an empty response.")

        try:
            parsed = AIPageAnalysisResponse.model_validate_json(json_text)
        except (ValidationError, ValueError) as exc:
            raise AIProviderError(f"{label} returned invalid structured JSON: {exc}") from exc

        usage = body.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens", 0) or 0)
        out_tok = int(usage.get("completion_tokens", 0) or 0)
        return ProviderCallResult(
            parsed=parsed,
            provider_name=self.provider_name,
            model_name=str(body.get("model") or target_model),
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=_estimate_cost(target_model, in_tok, out_tok) if self.provider_name == "openai" else 0.0,
            latency_ms=latency_ms,
        )
