"""
SQLAlchemy database engine and session management.
Configured for SQLite (with WAL mode & foreign keys) and compatible with PostgreSQL.
"""

from __future__ import annotations

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.app.core.config import get_settings

settings = get_settings(override_env=False)

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)

if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


_SQLITE_COLUMN_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "projects": [
        ("tracker_profile", "VARCHAR(32) DEFAULT 'GENERAL'"),
        ("profile_confirmed", "BOOLEAN DEFAULT 1"),
        ("ecr_number", "VARCHAR(80) DEFAULT ''"),
        ("ucw_rating", "FLOAT"),
        ("colour_profile_id", "INTEGER"),
    ],
    "documents": [
        ("tracker_profile", "VARCHAR(32)"),
        ("suggested_profile", "VARCHAR(32)"),
        ("profile_confirmed", "BOOLEAN DEFAULT 0"),
        ("source_folder_path", "VARCHAR(500) DEFAULT ''"),
        ("folder_contract_hint", "VARCHAR(80) DEFAULT ''"),
        ("folder_wo_hint", "VARCHAR(80) DEFAULT ''"),
        ("folder_ecr_hint", "VARCHAR(80) DEFAULT ''"),
        ("folder_date_hint", "VARCHAR(40) DEFAULT ''"),
        ("ucw_rating", "FLOAT"),
        ("uploaded_by_user_id", "INTEGER"),
    ],
    "error_categories": [
        ("profile_key", "VARCHAR(32) DEFAULT 'GENERAL'"),
        ("category_uid", "VARCHAR(64)"),
        ("category_tier", "VARCHAR(24) DEFAULT 'specific'"),
    ],
    "extracted_candidates": [
        ("profile_key", "VARCHAR(32) DEFAULT 'GENERAL'"),
        ("ecr_number", "VARCHAR(80) DEFAULT ''"),
        ("ucw_rating", "FLOAT"),
        ("scope_of_work", "VARCHAR(80) DEFAULT ''"),
        ("detected_colour", "VARCHAR(40) DEFAULT ''"),
        ("colour_rgb_json", "TEXT DEFAULT '{}'"),
        ("colour_interpreted_meaning", "VARCHAR(120) DEFAULT ''"),
        ("colour_convention_profile", "VARCHAR(120) DEFAULT ''"),
        ("colour_priority_source", "VARCHAR(80) DEFAULT ''"),
        ("semantic_classification", "VARCHAR(64) DEFAULT 'Actionable correction'"),
        ("is_actionable_error", "BOOLEAN DEFAULT 1"),
    ],
    "historical_examples": [
        ("profile_key", "VARCHAR(32) DEFAULT 'GENERAL'"),
        ("ecr_number", "VARCHAR(80) DEFAULT ''"),
        ("ucw_rating", "FLOAT"),
        ("markup_colour", "VARCHAR(40) DEFAULT ''"),
        ("annotation_type", "VARCHAR(80) DEFAULT ''"),
        ("referenced_element", "VARCHAR(160) DEFAULT ''"),
        ("colour_context", "TEXT DEFAULT ''"),
        ("feedback_kind", "VARCHAR(40) DEFAULT 'historical'"),
        ("ai_original_category", "VARCHAR(200) DEFAULT ''"),
        ("ai_original_interpretation", "TEXT DEFAULT ''"),
        ("confidence_score", "FLOAT"),
        ("evidence_crop_path", "VARCHAR(500) DEFAULT ''"),
    ],
    "similarity_groups": [
        ("profile_key", "VARCHAR(32) DEFAULT 'GENERAL'"),
        ("ecr_number", "VARCHAR(80) DEFAULT ''"),
    ],
    "export_history": [
        ("department", "VARCHAR(120) DEFAULT ''"),
    ],
}


def ensure_schema_migrations(target_engine=engine) -> None:
    """Safely add new columns to existing SQLite tables without losing existing records."""
    if not str(target_engine.url).startswith("sqlite"):
        return
    with target_engine.begin() as conn:
        for table_name, cols in _SQLITE_COLUMN_MIGRATIONS.items():
            rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            if not rows:
                continue
            existing_cols = {r[1] for r in rows}
            for col_name, col_def in cols:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
