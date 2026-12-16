"""
Configuration module for the UCC Intelligent Drawing Comments Extraction and Analysis Tool.

Loads environment variables safely from `.env` using `python-dotenv` and defines
application-wide defaults such as supported file types and configurable error categories.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

# Supported upload formats and MIME types
SUPPORTED_EXTENSIONS: dict[str, str] = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}

# Default error categories (users can customize these in the dashboard sidebar)
DEFAULT_ERROR_CATEGORIES: list[str] = [
    "Dimension / Tolerance Error",
    "Missing Detail / Callout",
    "Tag / Equipment ID Mismatch",
    "Routing / Clash / Alignment",
    "Material / Specification Issue",
    "Title Block / Revision Control",
    "Safety / Code Compliance",
    "Drafting / Symbol / Text Clarity",
    "Unreadable / Needs Clarification",
    "Other",
]

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
MAX_DIRECT_PDF_BYTES = 15 * 1024 * 1024  # 15 MB threshold before falling back to page rendering


@dataclass(frozen=True)
class AppConfig:
    """Runtime configuration loaded from `.env` and environment variables."""

    gemini_api_key: str
    gemini_model: str


def load_app_config(override_env: bool = True) -> AppConfig:
    """
    Load configuration from the local `.env` file and process environment.

    Never logs or exposes the full API key.
    """
    load_dotenv(dotenv_path=ENV_PATH, override=override_env)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_name = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return AppConfig(gemini_api_key=api_key, gemini_model=model_name)


def is_api_key_configured(api_key: str) -> bool:
    """Return True if an API key is present and not a placeholder value."""
    if not api_key:
        return False
    placeholder_values = {
        "your_gemini_api_key_here",
        "your_api_key_here",
        "replace_me",
        "none",
        "null",
    }
    return api_key.lower() not in placeholder_values


def mask_api_key(api_key: str) -> str:
    """Return a safely masked representation of the API key for UI status display."""
    if not is_api_key_configured(api_key):
        return "Not configured"
    if len(api_key) <= 8:
        return "*" * len(api_key)
    return f"{api_key[:4]}...{api_key[-4:]}"
