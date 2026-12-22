"""
Backend configuration loaded from the project root `.env` file.
Supports both Google Gemini (initial primary provider) and future Ollama (Gemma 4).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

# Workspace root: c:\Users\Soham\OneDrive\Documents\TY SEM 1\UCC API VERSION
BASE_DIR = Path(__file__).resolve().parents[3]
ENV_PATH = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "uploads"
EXPORT_DIR = BASE_DIR / "exports"
RENDER_CACHE_DIR = DATA_DIR / "renders"
TEMPLATE_PATH = BASE_DIR / "reference" / "Error Tracking Sheet_Sample.xlsx"
UCC_DATASET_DIR = BASE_DIR / "UCC_DATASET"
UCC_NEW_DATASET_DIR = BASE_DIR / "ucc new dataset(gpd and pipe support)"
PIPE_SUPPORT_TEMPLATE_PATH = (
    UCC_NEW_DATASET_DIR
    / "2026 Error Tracker Data for Pipe Supports"
    / "UCCI Error Tracking Sheet_Pipe Supports.xlsx"
)
GPD_TEMPLATE_PATH = (
    UCC_NEW_DATASET_DIR
    / "2026 Error Tracker Data for GPD"
    / "GPD_UCCI Error Tracking Sheet_With Pareto chart.xlsx"
)

for _d in (DATA_DIR, UPLOAD_DIR, EXPORT_DIR, RENDER_CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)


# Canonical 7 UCC engineering departments
UCC_DEPARTMENTS: tuple[str, ...] = (
    "Electrical Engineering",
    "Piping Engineering",
    "Pipe Support Engineering",
    "Structural & Physical Design",
    "System Engineering",
    "GPD",
    "Plakon",
)

DEPARTMENT_JOIN_CODE_ENV_MAP: dict[str, str] = {
    "Electrical Engineering": "DEPT_CODE_ELECTRICAL",
    "Piping Engineering": "DEPT_CODE_PIPING",
    "Pipe Support Engineering": "DEPT_CODE_PIPE_SUPPORT",
    "Structural & Physical Design": "DEPT_CODE_STRUCTURAL",
    "System Engineering": "DEPT_CODE_SYSTEM",
    "GPD": "DEPT_CODE_GPD",
    "Plakon": "DEPT_CODE_PLAKON",
}


@dataclass
class Settings:
    gemini_api_key: str
    gemini_model: str
    ai_provider: str
    ollama_base_url: str
    ollama_model: str
    database_url: str
    default_auto_approval_threshold: float
    cors_origins: list[str]
    cookie_secure: bool
    session_ttl_days: int
    admin_email: str
    admin_password: str
    admin_name: str
    dept_join_codes: dict[str, str]


def get_settings(override_env: bool = True) -> Settings:
    load_dotenv(dotenv_path=ENV_PATH, override=override_env)
    db_url = os.getenv("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'ucc_tracker.db').as_posix()}").strip()
    if db_url.startswith("sqlite:///./"):
        rel = db_url.replace("sqlite:///./", "")
        db_url = f"sqlite:///{(BASE_DIR / rel).as_posix()}"

    raw_origins = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
    )
    cors_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    cookie_secure = os.getenv("COOKIE_SECURE", "false").strip().lower() in {"1", "true", "yes"}
    try:
        session_ttl_days = max(1, int(os.getenv("SESSION_TTL_DAYS", "7").strip() or "7"))
    except ValueError:
        session_ttl_days = 7

    dept_join_codes: dict[str, str] = {}
    for dept_name, env_key in DEPARTMENT_JOIN_CODE_ENV_MAP.items():
        val = os.getenv(env_key, "").strip()
        if val:
            dept_join_codes[dept_name] = val

    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip() or "gemini-3.5-flash",
        ai_provider=os.getenv("AI_PROVIDER", "gemini").strip().lower() or "gemini",
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip(),
        ollama_model=os.getenv("OLLAMA_MODEL", "gemma4:latest").strip(),
        database_url=db_url,
        default_auto_approval_threshold=float(os.getenv("DEFAULT_AUTO_APPROVAL_THRESHOLD", "90")),
        cors_origins=cors_origins,
        cookie_secure=cookie_secure,
        session_ttl_days=session_ttl_days,
        admin_email=os.getenv("ADMIN_EMAIL", "").strip().lower(),
        admin_password=os.getenv("ADMIN_PASSWORD", "").strip(),
        admin_name=os.getenv("ADMIN_NAME", "UCC Administrator").strip() or "UCC Administrator",
        dept_join_codes=dept_join_codes,
    )


def is_api_key_configured(api_key: str) -> bool:
    if not api_key:
        return False
    return api_key.lower() not in {
        "your_gemini_api_key_here",
        "your_key",
        "your_api_key_here",
        "replace_me",
        "none",
        "null",
    }


def mask_api_key(api_key: str) -> str:
    if not is_api_key_configured(api_key):
        return "Not configured"
    if len(api_key) <= 8:
        return "*" * len(api_key)
    return f"{api_key[:4]}...{api_key[-4:]}"


def update_env_api_key(new_api_key: str) -> None:
    """Safely update GEMINI_API_KEY in backend `.env` without logging or persisting in SQL."""
    cleaned = new_api_key.strip().replace("\r", "").replace("\n", "")
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    updated = False
    out_lines: list[str] = []
    for line in lines:
        if line.strip().startswith("GEMINI_API_KEY="):
            out_lines.append(f"GEMINI_API_KEY={cleaned}")
            updated = True
        else:
            out_lines.append(line)
    if not updated:
        out_lines.insert(0, f"GEMINI_API_KEY={cleaned}")
    ENV_PATH.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    os.environ["GEMINI_API_KEY"] = cleaned
