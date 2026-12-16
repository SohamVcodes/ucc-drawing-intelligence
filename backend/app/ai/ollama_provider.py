"""
Future-ready Ollama provider adapter for offline local vision models (e.g., Gemma 4).
"""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Optional
import httpx

from backend.app.ai.base import AIProvider, AIProviderError, ProviderCallResult
from backend.app.core.config import get_settings
from backend.app.schemas.schemas import AIPageAnalysisResponse


class OllamaGemmaProvider(AIProvider):
    provider_name = "ollama"

    def __init__(self, base_url: Optional[str] = None, default_model: Optional[str] = None):
        cfg = get_settings(override_env=False)
        self.base_url = (base_url or cfg.ollama_base_url).rstrip("/")
        self.default_model = default_model or cfg.ollama_model

    def analyze_drawing_page(
        self,
        image_path: Path,
        prompt: str,
        model_name: Optional[str] = None,
        crop_images: Optional[list[tuple[str, Path]]] = None,
    ) -> ProviderCallResult:
        target_model = model_name or self.default_model
        images_b64 = [base64.b64encode(image_path.read_bytes()).decode("utf-8")]
        if crop_images:
            for _lbl, cpath in crop_images:
                if cpath.exists():
                    images_b64.append(base64.b64encode(cpath.read_bytes()).decode("utf-8"))
        schema_json = AIPageAnalysisResponse.model_json_schema()

        payload = {
            "model": target_model,
            "stream": False,
            "format": schema_json,
            "messages": [
                {
                    "role": "user",
                    "content": prompt + "\nReturn strictly valid JSON matching the schema.",
                    "images": images_b64,
                }
            ],
        }

        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=180.0) as client:
                resp = client.post(f"{self.base_url}/api/chat", json=payload)
                resp.raise_for_status()
                body = resp.json()
        except Exception as exc:
            raise AIProviderError(f"Ollama ({self.base_url}, model={target_model}) is unreachable or failed: {exc}") from exc

        latency_ms = int((time.perf_counter() - t0) * 1000)
        content = (body.get("message") or {}).get("content", "")
        try:
            parsed = AIPageAnalysisResponse.model_validate_json(content)
        except Exception as exc:
            raise AIProviderError(f"Ollama returned invalid structured JSON: {exc}") from exc

        return ProviderCallResult(
            parsed=parsed,
            provider_name=self.provider_name,
            model_name=target_model,
            input_tokens=int(body.get("prompt_eval_count", 0) or 0),
            output_tokens=int(body.get("eval_count", 0) or 0),
            estimated_cost_usd=0.0,
            latency_ms=latency_ms,
        )
