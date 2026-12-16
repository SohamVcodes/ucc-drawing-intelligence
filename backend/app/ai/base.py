"""
Provider-independent AI abstraction layer.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from backend.app.schemas.schemas import AIPageAnalysisResponse


class AIProviderError(Exception):
    """Base error for AI provider failures."""


class AIAuthError(AIProviderError):
    """Invalid or missing credentials."""


class AIRateLimitError(AIProviderError):
    """Rate limit or quota exceeded (HTTP 429)."""


@dataclass
class ProviderCallResult:
    parsed: AIPageAnalysisResponse
    provider_name: str
    model_name: str
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: int = 0
    cached_hit: bool = False


class AIProvider(ABC):
    provider_name: str = "base"

    @abstractmethod
    def analyze_drawing_page(
        self,
        image_path: Path,
        prompt: str,
        model_name: Optional[str] = None,
        crop_images: Optional[list[tuple[str, Path]]] = None,
    ) -> ProviderCallResult:
        """Analyze a rendered drawing page image (and optional region crops) and return structured candidates."""
