"""
FastAPI application entrypoint with database initialization, seeding,
CORS configuration, and optional production SPA static serving.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.app.core.config import BASE_DIR, GPD_TEMPLATE_PATH, PIPE_SUPPORT_TEMPLATE_PATH, TEMPLATE_PATH, get_settings
from backend.app.core.database import Base, SessionLocal, engine, ensure_schema_migrations
from backend.app.models.db_models import HistoricalExample
from backend.app.routers.api import router as api_router
from backend.app.routers.auth import router as auth_router
from backend.app.services.feedback import (
    import_historical_workbook_data,
    import_profile_workbook_data,
    sync_learned_examples_from_earlier_pdfs,
)
from backend.app.services.seed_service import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations(engine)
    db = SessionLocal()
    try:
        seed_database(db)
        sync_learned_examples_from_earlier_pdfs(db)
        if db.query(HistoricalExample).filter(HistoricalExample.profile_key == "GENERAL", HistoricalExample.source_sheet == "Report Dynamic Sheet").count() == 0 and TEMPLATE_PATH.exists():
            import_historical_workbook_data(db, include_raw_pipesupport=True)
        if db.query(HistoricalExample).filter(HistoricalExample.profile_key == "PIPE_SUPPORT").count() == 0 and PIPE_SUPPORT_TEMPLATE_PATH.exists():
            import_profile_workbook_data(db, "PIPE_SUPPORT")
        if db.query(HistoricalExample).filter(HistoricalExample.profile_key == "GPD").count() == 0 and GPD_TEMPLATE_PATH.exists():
            import_profile_workbook_data(db, "GPD")
    finally:
        db.close()
    yield


app = FastAPI(
    title="UCC Intelligent Drawing Comments Extraction & Analysis API",
    version="1.0.0",
    lifespan=lifespan,
)

_settings = get_settings(override_env=False)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(api_router)


@app.get("/health")
def health_check():
    return {"status": "ok"}


_dist_dir = BASE_DIR / "frontend" / "dist"
if _dist_dir.exists():
    app.mount("/", StaticFiles(directory=str(_dist_dir), html=True), name="frontend")
