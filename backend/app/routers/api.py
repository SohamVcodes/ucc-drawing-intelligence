"""
FastAPI REST API routes covering all 10 workspace sections.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import json
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.core.auth import (
    assert_department_access,
    effective_candidate_department,
    effective_doc_department,
    get_current_user,
    is_admin,
    require_admin,
    resolve_scoped_department,
)
from backend.app.core.config import (
    DATA_DIR,
    RENDER_CACHE_DIR,
    UCC_DATASET_DIR,
    UCC_NEW_DATASET_DIR,
    UPLOAD_DIR,
    get_settings,
    is_api_key_configured,
    mask_api_key,
    update_env_api_key,
)
from backend.app.core.database import get_db
from backend.app.models.db_models import (
    ApiUsageLog,
    AppSetting,
    BroadClassification,
    CategoryAuditLog,
    CorrectiveActionItem,
    Document,
    DrawingPage,
    EngineeringDiscipline,
    ErrorCategory,
    ExportHistory,
    ExtractedCandidate,
    HistoricalExample,
    MarkupColourProfile,
    MarkupColourRule,
    ProcessingJob,
    Project,
    ReferenceDocument,
    ReviewEvent,
    SimilarityGroup,
    SymbolReference,
    User,
)
from backend.app.schemas.schemas import (
    BulkApproveRequest,
    CandidateReviewUpdate,
    CategoryCreate,
    CategoryUpdate,
    ColourProfileCreate,
    ColourRuleCreate,
    ColourRuleUpdate,
    CorrectiveActionCreate,
    CorrectiveActionUpdate,
    DocumentMetadataUpdate,
    ExportRequest,
    ManualCandidateCreate,
    MergeCandidatesRequest,
    PageMetadataUpdate,
    ProjectCreate,
    SettingsUpdate,
    StartExtractionRequest,
    SymbolCreate,
    SymbolUpdate,
    TrackerOverrides,
)
from backend.app.services.analytics_service import (
    compute_analytics,
    department_to_profile,
    get_analytics_filter_options,
)
from backend.app.services.colour_engine import parse_folder_metadata_and_profile
from backend.app.services.excel_service import generate_ucc_excel_export, preview_ucc_excel_export
from backend.app.services.feedback import (
    APPROVED_STATES,
    import_historical_workbook_data,
    import_profile_workbook_data,
    parse_historical_workbook_preview,
    parse_profile_workbook_preview,
    record_approved_feedback,
    retrieve_historical_learning_context,
    retrieve_similar_historical_examples,
    revoke_feedback_for_candidate,
    sync_learned_examples_from_earlier_pdfs,
)
from backend.app.services.job_runner import launch_job_async, set_job_signal
from backend.app.services.pdf_engine import (
    guess_discipline_from_context,
    inspect_document_pages,
    render_candidate_evidence_bytes,
    render_page_to_png,
)
from backend.app.services.repetition import (
    get_gpd_ecr_repetitive_summary,
    get_similarity_summary,
    rebuild_similarity_groups,
)

router = APIRouter(prefix="/api")

ALLOWED_EXTS = {"pdf", "png", "jpg", "jpeg"}


def _serialize_candidate(c: ExtractedCandidate) -> dict:
    return {
        "id": c.id,
        "candidate_uid": c.candidate_uid,
        "project_id": c.project_id,
        "document_id": c.document_id,
        "file_name": c.document.file_name if c.document else "",
        "page_number": c.page_number,
        "engineering_discipline": c.engineering_discipline,
        "profile_key": c.profile_key or "GENERAL",
        "ecr_number": c.ecr_number or "",
        "ucw_rating": c.ucw_rating,
        "scope_of_work": c.scope_of_work or "",
        "drawing_number": c.drawing_number,
        "drawing_title": c.drawing_title,
        "revision": c.revision,
        "candidate_type": c.candidate_type,
        "is_genuine_comment": c.is_genuine_comment,
        "semantic_classification": c.semantic_classification or "Actionable correction",
        "is_actionable_error": True if c.is_actionable_error is None else bool(c.is_actionable_error),
        "detected_colour": c.detected_colour or "",
        "colour_rgb": json.loads(c.colour_rgb_json or "{}"),
        "colour_interpreted_meaning": c.colour_interpreted_meaning or "",
        "colour_convention_profile": c.colour_convention_profile or "",
        "colour_priority_source": c.colour_priority_source or "",
        "original_comment": c.original_comment,
        "normalized_interpretation": c.normalized_interpretation,
        "markup_type": c.markup_type,
        "associated_symbol": c.associated_symbol,
        "referenced_element": c.referenced_element,
        "reviewer_name": c.reviewer_name,
        "category_id": c.category_id,
        "error_category_name": c.error_category_name,
        "error_code": c.error_code,
        "bbox": [c.bbox_x1, c.bbox_y1, c.bbox_x2, c.bbox_y2],
        "confidence_components": json.loads(c.confidence_components_json or "{}"),
        "overall_confidence": c.overall_confidence,
        "approval_status": c.approval_status,
        "review_required": c.review_required,
        "uncertainty_reason": c.uncertainty_reason,
        "source_type": c.source_type,
        "ai_prediction": json.loads(c.ai_prediction_json or "{}"),
        "duplicate_of_id": c.duplicate_of_id,
        "similarity_group_id": c.similarity_group_id,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


def _register_document_file(
    db: Session,
    project: Project,
    file_name: str,
    stored_path: Path,
    original_path: str = "",
    folder_hint: str = "",
    cloud_consent: bool = False,
    forced_department: Optional[str] = None,
    uploaded_by_user_id: Optional[int] = None,
) -> Document:
    ext = stored_path.suffix.lower().lstrip(".")
    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported file extension '.{ext}'. Allowed: PDF, PNG, JPG.")

    pages_meta = inspect_document_pages(stored_path, ext)
    first_text = pages_meta[0].raw_text_snippet if pages_meta else ""
    folder_meta = parse_folder_metadata_and_profile(original_path or folder_hint or file_name, file_name, "Unknown")
    detected_disc = (
        forced_department
        or project.default_discipline
        or guess_discipline_from_context(file_name, folder_hint=f"{folder_hint} {original_path}", text_snippet=first_text)
    )
    if detected_disc == "Unknown" and folder_meta["suggested_profile"] == "PIPE_SUPPORT":
        detected_disc = "Pipe Support Engineering"
    elif detected_disc == "Unknown" and folder_meta["suggested_profile"] == "GPD":
        detected_disc = "GPD"

    folder_meta = parse_folder_metadata_and_profile(original_path or folder_hint or file_name, file_name, detected_disc)
    suggested_profile = folder_meta["suggested_profile"]
    if forced_department:
        chosen_profile = department_to_profile(forced_department)
        confirmed_disc = forced_department
    else:
        chosen_profile = suggested_profile if suggested_profile != "GENERAL" else (project.tracker_profile or "GENERAL")
        confirmed_disc = detected_disc if detected_disc != "Unknown" else None

    doc = Document(
        project_id=project.id,
        file_name=file_name,
        original_path=original_path,
        stored_path=str(stored_path),
        file_ext=ext,
        file_size_bytes=stored_path.stat().st_size,
        page_count=len(pages_meta),
        detected_discipline=detected_disc,
        confirmed_discipline=confirmed_disc,
        tracker_profile=chosen_profile,
        suggested_profile=suggested_profile,
        profile_confirmed=bool(forced_department) or (suggested_profile == project.tracker_profile and project.profile_confirmed),
        source_folder_path=folder_meta["source_folder_path"],
        folder_contract_hint=folder_meta["folder_contract_hint"],
        folder_wo_hint=folder_meta["folder_wo_hint"],
        folder_ecr_hint=folder_meta["folder_ecr_hint"],
        folder_date_hint=folder_meta["folder_date_hint"],
        processing_status="Ready",
        cloud_consent_confirmed=cloud_consent,
        uploaded_by_user_id=uploaded_by_user_id,
    )
    db.add(doc)
    db.flush()

    for pm in pages_meta:
        db.add(
            DrawingPage(
                document_id=doc.id,
                page_number=pm.page_number,
                width_pt=pm.width_pt,
                height_pt=pm.height_pt,
                paper_size=pm.paper_size,
                orientation=pm.orientation,
                is_scanned=pm.is_scanned,
                text_length=pm.text_length,
                digital_annot_count=pm.digital_annot_count,
                detected_discipline=detected_disc,
                page_status="Pending",
            )
        )
    db.commit()
    db.refresh(doc)
    return doc


def _classify_job_error(error_message: str | None) -> str | None:
    msg = (error_message or "").lower()
    if not msg:
        return None
    if any(k in msg for k in ("429", "resource_exhausted", "quota", "api limit", "rate limit", "limit reached")):
        return "quota_limit"
    if any(k in msg for k in ("api_key_invalid", "invalid or unauthorized", "api key error", "401", "403", "not configured")):
        return "auth_error"
    if any(k in msg for k in ("503", "504", "unavailable", "high demand", "deadline_exceeded", "timed out", "servers busy")):
        return "service_busy"
    return "provider_error"


def _build_api_limit_alert(jobs: list[ProcessingJob], doc_names: dict[int, str]) -> dict | None:
    # Show an alert only if the most recent finished/failed run on a document failed due to API limit, key error, or 503/504 overload
    seen_docs: set[int] = set()
    for j in jobs:
        if j.document_id in seen_docs:
            continue
        seen_docs.add(j.document_id)
        if j.status in ("failed", "completed_with_errors"):
            kind = _classify_job_error(j.error_message)
            if kind in ("quota_limit", "auth_error", "service_busy"):
                return {
                    "kind": kind,
                    "job_uid": j.job_uid,
                    "document_id": j.document_id,
                    "file_name": doc_names.get(j.document_id, ""),
                    "model_name": j.model_name,
                    "message": j.error_message,
                    "updated_at": j.updated_at.isoformat() if j.updated_at else None,
                }
    return None


@router.get("/dashboard")
def get_dashboard(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    admin = is_admin(user)
    all_docs = db.query(Document).all()
    if admin:
        scoped_docs = all_docs
        total_projects = db.query(Project).count()
        cands = db.query(ExtractedCandidate).all()
    else:
        scoped_docs = [d for d in all_docs if effective_doc_department(d).lower() == (user.department or "").lower()]
        scoped_doc_ids_set = {d.id for d in scoped_docs}
        scoped_proj_ids = {d.project_id for d in scoped_docs}
        all_projs = db.query(Project).all()
        total_projects = sum(
            1
            for p in all_projs
            if p.id in scoped_proj_ids or (p.default_discipline or "").lower() == (user.department or "").lower()
        )
        cands = [
            c for c in db.query(ExtractedCandidate).all()
            if c.document_id in scoped_doc_ids_set or effective_candidate_department(c).lower() == (user.department or "").lower()
        ]

    scoped_doc_ids = {d.id for d in scoped_docs}
    total_drawings = len(scoped_docs)
    if admin:
        total_pages_processed = db.query(DrawingPage).filter(DrawingPage.page_status == "Processed").count()
    elif scoped_doc_ids:
        total_pages_processed = (
            db.query(DrawingPage)
            .filter(DrawingPage.page_status == "Processed", DrawingPage.document_id.in_(scoped_doc_ids))
            .count()
        )
    else:
        total_pages_processed = 0

    total_extracted = len(cands)
    ai_approved = sum(1 for c in cands if c.approval_status == "AI Approved")
    pending_review = sum(
        1 for c in cands if c.approval_status in {"Pending Review", "Human Modified - Pending Approval", "Reopened - Pending Review"}
    )
    human_modified = sum(1 for c in cands if "Human Modified" in c.approval_status)
    human_approved = sum(1 for c in cands if c.approval_status == "Human Approved")
    rejected = sum(1 for c in cands if c.approval_status == "Rejected")

    approved_only = [c for c in cands if c.approval_status in APPROVED_STATES and c.is_genuine_comment]
    cat_freq: dict[str, int] = {}
    for c in approved_only:
        cat_freq[c.error_category_name] = cat_freq.get(c.error_category_name, 0) + 1
    top_categories = [{"category": k, "count": v} for k, v in sorted(cat_freq.items(), key=lambda x: -x[1])[:8]]

    proj_rows = db.query(Project).order_by(Project.id.desc()).all()
    if not admin:
        dept_low = (user.department or "").lower()
        proj_rows = [
            p for p in proj_rows
            if (p.default_discipline or "").lower() == dept_low
            or any(effective_doc_department(d).lower() == dept_low for d in p.documents)
        ]
    recent_projects = [
        {
            "id": p.id,
            "project_date": p.project_date,
            "contract_number": p.contract_number,
            "plant_name": p.plant_name,
            "epod_wo_number": p.epod_wo_number,
            "scope_of_work": p.scope_of_work,
            "documents_count": len(p.documents) if admin else sum(1 for d in p.documents if d.id in scoped_doc_ids),
        }
        for p in proj_rows[:6]
    ]

    if admin:
        recent_job_rows = db.query(ProcessingJob).order_by(ProcessingJob.id.desc()).limit(12).all()
    elif scoped_doc_ids:
        recent_job_rows = (
            db.query(ProcessingJob)
            .filter(ProcessingJob.document_id.in_(scoped_doc_ids))
            .order_by(ProcessingJob.id.desc())
            .limit(12)
            .all()
        )
    else:
        recent_job_rows = []
    doc_names = {d.id: d.file_name for d in scoped_docs}
    recent_jobs = [
        {
            "job_uid": j.job_uid,
            "document_id": j.document_id,
            "file_name": doc_names.get(j.document_id, ""),
            "status": j.status,
            "processed_pages": j.processed_pages,
            "total_pages": j.total_pages,
            "model_name": j.model_name,
            "error_kind": _classify_job_error(j.error_message),
            "error_message": j.error_message,
            "updated_at": j.updated_at.isoformat() if j.updated_at else None,
        }
        for j in recent_job_rows[:8]
    ]

    api_usage = _compute_usage_summary(db, allowed_doc_ids=None if admin else scoped_doc_ids)
    api_limit_alert = _build_api_limit_alert(recent_job_rows, doc_names)

    return {
        "kpis": {
            "total_projects": total_projects,
            "total_drawings": total_drawings,
            "total_pages_processed": total_pages_processed,
            "total_extracted_comments": total_extracted,
            "ai_approved_comments": ai_approved,
            "human_approved_comments": human_approved,
            "pending_review_comments": pending_review,
            "human_modified_comments": human_modified,
            "rejected_candidates": rejected,
        },
        "api_usage": api_usage,
        "api_limit_alert": api_limit_alert,
        "top_categories": top_categories,
        "recent_projects": recent_projects,
        "recent_jobs": recent_jobs,
    }


@router.get("/projects")
def list_projects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    admin = is_admin(user)
    dept_low = (user.department or "").lower()
    projects = db.query(Project).order_by(Project.id.desc()).all()
    if not admin:
        projects = [
            p for p in projects
            if (p.default_discipline or "").lower() == dept_low
            or any(effective_doc_department(d).lower() == dept_low for d in p.documents)
        ]
    return [
        {
            "id": p.id,
            "project_date": p.project_date,
            "contract_number": p.contract_number,
            "plant_name": p.plant_name,
            "epod_wo_number": p.epod_wo_number,
            "scope_of_work": p.scope_of_work,
            "ucc_i_designer": p.ucc_i_designer,
            "ucc_i_checker": p.ucc_i_checker,
            "default_discipline": p.default_discipline,
            "tracker_profile": p.tracker_profile or "GENERAL",
            "profile_confirmed": bool(p.profile_confirmed),
            "ecr_number": p.ecr_number or "",
            "ucw_rating": p.ucw_rating,
            "colour_profile_id": p.colour_profile_id,
            "notes": p.notes,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "documents": [
                {
                    "id": d.id,
                    "file_name": d.file_name,
                    "file_ext": d.file_ext,
                    "file_size_bytes": d.file_size_bytes,
                    "page_count": d.page_count,
                    "detected_discipline": d.detected_discipline,
                    "confirmed_discipline": d.confirmed_discipline,
                    "tracker_profile": d.tracker_profile or "GENERAL",
                    "suggested_profile": d.suggested_profile or "GENERAL",
                    "profile_confirmed": bool(d.profile_confirmed),
                    "source_folder_path": d.source_folder_path or "",
                    "folder_contract_hint": d.folder_contract_hint or "",
                    "folder_wo_hint": d.folder_wo_hint or "",
                    "folder_ecr_hint": d.folder_ecr_hint or "",
                    "folder_date_hint": d.folder_date_hint or "",
                    "ucw_rating": d.ucw_rating,
                    "designer_override": d.designer_override,
                    "checker_override": d.checker_override,
                    "processing_status": d.processing_status,
                    "cloud_consent_confirmed": d.cloud_consent_confirmed,
                }
                for d in p.documents
                if admin or effective_doc_department(d).lower() == dept_low
            ],
        }
        for p in projects
    ]


@router.post("/projects")
def create_project(payload: ProjectCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = payload.model_dump()
    if not is_admin(user):
        data["default_discipline"] = user.department
        data["tracker_profile"] = department_to_profile(user.department)
        data["profile_confirmed"] = True
    proj = Project(**data)
    db.add(proj)
    db.commit()
    db.refresh(proj)
    return {"id": proj.id, "plant_name": proj.plant_name, "contract_number": proj.contract_number}


@router.patch("/projects/{project_id}")
def update_project_header(
    project_id: int,
    payload: TrackerOverrides,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = db.query(Project).filter(Project.id == project_id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not is_admin(user):
        assert_department_access(user, proj.default_discipline)
    for field, val in payload.model_dump(exclude_none=True).items():
        setattr(proj, field, val)
    db.commit()
    db.refresh(proj)
    return {
        "id": proj.id,
        "project_date": proj.project_date,
        "contract_number": proj.contract_number,
        "plant_name": proj.plant_name,
        "epod_wo_number": proj.epod_wo_number,
        "scope_of_work": proj.scope_of_work,
        "ucc_i_designer": proj.ucc_i_designer,
        "ucc_i_checker": proj.ucc_i_checker,
    }


@router.delete("/projects/{project_id}")
def delete_project(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    proj = db.query(Project).filter(Project.id == project_id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not is_admin(user):
        assert_department_access(user, proj.default_discipline)
        if any(effective_doc_department(d).lower() != (user.department or "").lower() for d in proj.documents):
            raise HTTPException(status_code=403, detail="Project contains drawings from other departments.")
    proj_dir = UPLOAD_DIR / f"project_{project_id}"
    if proj_dir.exists():
        shutil.rmtree(proj_dir, ignore_errors=True)
    db.delete(proj)
    db.commit()
    return {"deleted": project_id}


def _get_or_create_default_project(db: Session, department: Optional[str] = None) -> Project:
    if department:
        proj = (
            db.query(Project)
            .filter(Project.default_discipline == department)
            .order_by(Project.id.asc())
            .first()
        )
        if proj:
            return proj
        proj = Project(
            project_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            contract_number="GENERAL",
            plant_name=f"{department} Workspace",
            epod_wo_number="DEFAULT",
            scope_of_work="2D Drawing",
            ucc_i_designer="",
            ucc_i_checker="",
            default_discipline=department,
            tracker_profile=department_to_profile(department),
            profile_confirmed=True,
            notes=f"Auto-created upload workspace for {department}",
        )
        db.add(proj)
        db.commit()
        db.refresh(proj)
        return proj

    proj = db.query(Project).order_by(Project.id.asc()).first()
    if proj:
        return proj
    proj = Project(
        project_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        contract_number="GENERAL",
        plant_name="Drawing Upload Workspace",
        epod_wo_number="DEFAULT",
        scope_of_work="2D Drawing",
        ucc_i_designer="",
        ucc_i_checker="",
        notes="Auto-created upload workspace",
    )
    db.add(proj)
    db.commit()
    db.refresh(proj)
    return proj


def _ingest_uploaded_bytes(
    db: Session,
    proj: Project,
    file_name: str,
    content: bytes,
    cloud_consent: bool = False,
    forced_department: Optional[str] = None,
    uploaded_by_user_id: Optional[int] = None,
) -> list[dict]:
    proj_dir = UPLOAD_DIR / f"project_{proj.id}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file_name).name
    ext = Path(safe_name).suffix.lower().lstrip(".")
    created: list[dict] = []

    if ext == "zip":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                members = [m for m in zf.infolist() if not m.is_dir()]
                valid_members = []
                for m in members:
                    inner_name = Path(m.filename).name
                    if not inner_name or inner_name.startswith(".") or inner_name.lower() == "thumbs.db":
                        continue
                    if "__MACOSX" in Path(m.filename).parts:
                        continue
                    inner_ext = Path(inner_name).suffix.lower().lstrip(".")
                    if inner_ext in ALLOWED_EXTS:
                        valid_members.append(m)

                if not valid_members:
                    raise HTTPException(
                        status_code=400,
                        detail=f"ZIP archive '{safe_name}' contains no supported drawing files (PDF, PNG, JPG).",
                    )

                for m in valid_members:
                    inner_path = Path(m.filename)
                    inner_name = inner_path.name
                    folder_hint = inner_path.parts[0] if len(inner_path.parts) > 1 else ""
                    raw_bytes = zf.read(m.filename)
                    if not raw_bytes:
                        continue
                    dest = proj_dir / f"{uuid.uuid4().hex[:8]}_{inner_name}"
                    dest.write_bytes(raw_bytes)
                    doc = _register_document_file(
                        db,
                        proj,
                        inner_name,
                        dest,
                        original_path=f"{safe_name}/{m.filename}",
                        folder_hint=folder_hint,
                        cloud_consent=cloud_consent,
                        forced_department=forced_department,
                        uploaded_by_user_id=uploaded_by_user_id,
                    )
                    created.append(
                        {
                            "id": doc.id,
                            "file_name": doc.file_name,
                            "page_count": doc.page_count,
                            "detected_discipline": doc.detected_discipline,
                        }
                    )
        except zipfile.BadZipFile as exc:
            raise HTTPException(status_code=400, detail=f"Invalid or corrupted ZIP archive '{safe_name}'.") from exc
        return created

    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported file extension '.{ext}'. Allowed: PDF, PNG, JPG, ZIP.")

    dest = proj_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
    dest.write_bytes(content)
    doc = _register_document_file(
        db,
        proj,
        safe_name,
        dest,
        cloud_consent=cloud_consent,
        forced_department=forced_department,
        uploaded_by_user_id=uploaded_by_user_id,
    )
    created.append(
        {
            "id": doc.id,
            "file_name": doc.file_name,
            "page_count": doc.page_count,
            "detected_discipline": doc.detected_discipline,
        }
    )
    return created


def _serialize_doc_summary(d: Document) -> dict:
    return {
        "id": d.id,
        "project_id": d.project_id,
        "file_name": d.file_name,
        "file_ext": d.file_ext,
        "file_size_bytes": d.file_size_bytes,
        "page_count": d.page_count,
        "detected_discipline": d.detected_discipline,
        "confirmed_discipline": d.confirmed_discipline,
        "tracker_profile": d.tracker_profile or "GENERAL",
        "suggested_profile": d.suggested_profile or "GENERAL",
        "profile_confirmed": bool(d.profile_confirmed),
        "source_folder_path": d.source_folder_path or "",
        "folder_contract_hint": d.folder_contract_hint or "",
        "folder_wo_hint": d.folder_wo_hint or "",
        "folder_ecr_hint": d.folder_ecr_hint or "",
        "folder_date_hint": d.folder_date_hint or "",
        "ucw_rating": d.ucw_rating,
        "designer_override": d.designer_override,
        "checker_override": d.checker_override,
        "processing_status": d.processing_status,
        "cloud_consent_confirmed": d.cloud_consent_confirmed,
    }


@router.get("/documents")
def list_all_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs = db.query(Document).order_by(Document.id.desc()).all()
    if not is_admin(user):
        dept_low = (user.department or "").lower()
        docs = [d for d in docs if effective_doc_department(d).lower() == dept_low]
    return [_serialize_doc_summary(d) for d in docs]


def _resolve_local_dataset_file(relative_path: str) -> tuple[Path, str]:
    clean = relative_path.strip()
    roots: list[tuple[str, Path]] = []
    if clean.startswith("new::"):
        clean = clean[5:]
        roots = [("new", UCC_NEW_DATASET_DIR)]
    elif clean.startswith("original::"):
        clean = clean[10:]
        roots = [("original", UCC_DATASET_DIR)]
    else:
        roots = [("original", UCC_DATASET_DIR), ("new", UCC_NEW_DATASET_DIR)]

    for source_label, root in roots:
        if not root.exists():
            continue
        candidate = (root / clean).resolve()
        if str(candidate).startswith(str(root.resolve())) and candidate.is_file():
            return candidate, source_label
    raise HTTPException(status_code=404, detail=f"Dataset file not found: {relative_path}")


@router.post("/upload")
async def upload_drawings_direct(
    files: list[UploadFile] = File(...),
    cloud_consent: bool = Form(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    forced_dept = None if is_admin(user) else user.department
    proj = _get_or_create_default_project(db, department=forced_dept)
    created_docs: list[dict] = []
    for f in files:
        if not f.filename:
            continue
        content = await f.read()
        if not content:
            raise HTTPException(status_code=400, detail=f"Uploaded file '{Path(f.filename).name}' is empty.")
        created_docs.extend(
            _ingest_uploaded_bytes(
                db,
                proj,
                f.filename,
                content,
                cloud_consent=cloud_consent,
                forced_department=forced_dept,
                uploaded_by_user_id=user.id,
            )
        )
    return {"uploaded": created_docs, "project_id": proj.id}


@router.post("/dataset/import-local-file")
def import_local_dataset_file_direct(
    relative_path: str = Form(...),
    cloud_consent: bool = Form(False),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    proj = _get_or_create_default_project(db)
    src, source_label = _resolve_local_dataset_file(relative_path)

    proj_dir = UPLOAD_DIR / f"project_{proj.id}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    dest = proj_dir / f"{uuid.uuid4().hex[:8]}_{src.name}"
    shutil.copy2(src, dest)

    clean_rel = relative_path.split("::", 1)[-1]
    folder_hint = clean_rel if source_label == "new" else (Path(clean_rel).parts[0] if len(Path(clean_rel).parts) > 1 else "")
    doc = _register_document_file(
        db,
        proj,
        src.name,
        dest,
        original_path=str(src),
        folder_hint=folder_hint,
        cloud_consent=cloud_consent,
        uploaded_by_user_id=user.id,
    )
    return _serialize_doc_summary(doc)


@router.post("/projects/{project_id}/upload")
async def upload_project_files(
    project_id: int,
    files: list[UploadFile] = File(...),
    cloud_consent: bool = Form(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = db.query(Project).filter(Project.id == project_id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    forced_dept = None if is_admin(user) else user.department
    if not is_admin(user):
        assert_department_access(user, proj.default_discipline)

    created_docs: list[dict] = []
    for f in files:
        if not f.filename:
            continue
        content = await f.read()
        if not content:
            raise HTTPException(status_code=400, detail=f"Uploaded file '{Path(f.filename).name}' is empty.")
        created_docs.extend(
            _ingest_uploaded_bytes(
                db,
                proj,
                f.filename,
                content,
                cloud_consent=cloud_consent,
                forced_department=forced_dept,
                uploaded_by_user_id=user.id,
            )
        )

    return {"uploaded": created_docs}


@router.get("/dataset/local-files")
def list_local_ucc_dataset(
    source: str = Query("all"),
    _admin: User = Depends(require_admin),
):
    roots: list[tuple[str, Path]] = []
    if source in ("all", "original") and UCC_DATASET_DIR.exists():
        roots.append(("original", UCC_DATASET_DIR))
    if source in ("all", "new") and UCC_NEW_DATASET_DIR.exists():
        roots.append(("new", UCC_NEW_DATASET_DIR))

    if not roots:
        return {"available": False, "path": str(UCC_DATASET_DIR), "new_dataset_path": str(UCC_NEW_DATASET_DIR), "files": []}

    items = []
    for src_label, root in roots:
        for fpath in sorted(root.rglob("*")):
            if not fpath.is_file():
                continue
            ext = fpath.suffix.lower().lstrip(".")
            if ext not in ALLOWED_EXTS:
                continue
            rel = fpath.relative_to(root)
            rel_str = str(rel).replace("\\", "/")
            folder = rel.parts[0] if len(rel.parts) > 1 else "ROOT"
            meta = parse_folder_metadata_and_profile(rel_str, fpath.name)
            items.append(
                {
                    "dataset_source": src_label,
                    "relative_path": f"{src_label}::{rel_str}" if src_label == "new" else rel_str,
                    "display_path": rel_str,
                    "folder": folder,
                    "file_name": fpath.name,
                    "ext": ext,
                    "size_mb": round(fpath.stat().st_size / (1024 * 1024), 2),
                    "suggested_profile": meta["suggested_profile"],
                    "folder_contract_hint": meta["folder_contract_hint"],
                    "folder_wo_hint": meta["folder_wo_hint"],
                    "folder_ecr_hint": meta["folder_ecr_hint"],
                }
            )
    return {
        "available": True,
        "path": str(UCC_DATASET_DIR),
        "new_dataset_path": str(UCC_NEW_DATASET_DIR),
        "files": items,
    }


@router.post("/projects/{project_id}/import-local-dataset-file")
def import_local_dataset_file(
    project_id: int,
    relative_path: str = Form(...),
    cloud_consent: bool = Form(False),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    proj = db.query(Project).filter(Project.id == project_id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    src, source_label = _resolve_local_dataset_file(relative_path)

    proj_dir = UPLOAD_DIR / f"project_{project_id}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    dest = proj_dir / f"{uuid.uuid4().hex[:8]}_{src.name}"
    shutil.copy2(src, dest)

    clean_rel = relative_path.split("::", 1)[-1]
    folder_hint = clean_rel if source_label == "new" else (Path(clean_rel).parts[0] if len(Path(clean_rel).parts) > 1 else "")
    doc = _register_document_file(
        db,
        proj,
        src.name,
        dest,
        original_path=str(src),
        folder_hint=folder_hint,
        cloud_consent=cloud_consent,
        uploaded_by_user_id=user.id,
    )
    return _serialize_doc_summary(doc)


@router.patch("/documents/{doc_id}")
def update_document_metadata(
    doc_id: int,
    payload: DocumentMetadataUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    assert_department_access(user, effective_doc_department(doc))
    if payload.confirmed_discipline is not None:
        if not is_admin(user):
            assert_department_access(user, payload.confirmed_discipline)
        old_disc = doc.confirmed_discipline or doc.detected_discipline
        doc.confirmed_discipline = payload.confirmed_discipline
        if payload.tracker_profile is None:
            doc.tracker_profile = department_to_profile(payload.confirmed_discipline)
            doc.profile_confirmed = True
        # Keep document's candidates in sync if they still hold Unknown or old discipline
        for cand in db.query(ExtractedCandidate).filter(ExtractedCandidate.document_id == doc.id).all():
            if cand.engineering_discipline in ("Unknown", old_disc, "", None):
                cand.engineering_discipline = payload.confirmed_discipline
    if payload.tracker_profile is not None:
        doc.tracker_profile = payload.tracker_profile
    if payload.profile_confirmed is not None:
        doc.profile_confirmed = payload.profile_confirmed
    if payload.folder_ecr_hint is not None:
        doc.folder_ecr_hint = payload.folder_ecr_hint
    if payload.ucw_rating is not None:
        doc.ucw_rating = payload.ucw_rating
    if payload.designer_override is not None:
        doc.designer_override = payload.designer_override
    if payload.checker_override is not None:
        doc.checker_override = payload.checker_override
    if payload.cloud_consent_confirmed is not None:
        doc.cloud_consent_confirmed = payload.cloud_consent_confirmed
    db.commit()
    db.refresh(doc)
    return _serialize_doc_summary(doc)


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    assert_department_access(user, effective_doc_department(doc))
    try:
        p = Path(doc.stored_path)
        if p.exists():
            p.unlink()
    except Exception:
        pass
    shutil.rmtree(RENDER_CACHE_DIR / f"doc_{doc_id}", ignore_errors=True)
    db.delete(doc)
    db.commit()
    return {"deleted": doc_id}


@router.patch("/documents/{doc_id}/pages/{page_number}")
def update_page_metadata(
    doc_id: int,
    page_number: int,
    payload: PageMetadataUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    assert_department_access(user, effective_doc_department(doc))
    page = (
        db.query(DrawingPage)
        .filter(DrawingPage.document_id == doc_id, DrawingPage.page_number == page_number)
        .first()
    )
    if not page:
        raise HTTPException(status_code=404, detail="Drawing page not found.")

    if payload.drawing_number is not None:
        page.drawing_number = payload.drawing_number.strip() or "Not Visible"
    if payload.drawing_title is not None:
        page.drawing_title = payload.drawing_title.strip() or "Not Visible"
    if payload.revision is not None:
        page.revision = payload.revision.strip()

    updated_cands = 0
    if payload.cascade_to_candidates:
        cands = (
            db.query(ExtractedCandidate)
            .filter(
                ExtractedCandidate.document_id == doc_id,
                ExtractedCandidate.page_number == page_number,
                ExtractedCandidate.approval_status != "Rejected",
            )
            .all()
        )
        for c in cands:
            prev_snap = {"drawing_number": c.drawing_number, "drawing_title": c.drawing_title, "revision": c.revision}
            if payload.drawing_number is not None:
                c.drawing_number = page.drawing_number
            if payload.drawing_title is not None:
                c.drawing_title = page.drawing_title
            if payload.revision is not None:
                c.revision = page.revision
            db.add(
                ReviewEvent(
                    candidate_id=c.id,
                    action="page_metadata_correction",
                    previous_status=c.approval_status,
                    new_status=c.approval_status,
                    previous_payload_json=json.dumps(prev_snap),
                    new_payload_json=json.dumps(
                        {"drawing_number": c.drawing_number, "drawing_title": c.drawing_title, "revision": c.revision}
                    ),
                    reviewer=payload.reviewer,
                    notes=f"Updated drawing metadata on page {page_number}.",
                )
            )
            updated_cands += 1

    db.commit()
    return {
        "page_number": page.page_number,
        "drawing_number": page.drawing_number,
        "drawing_title": page.drawing_title,
        "revision": page.revision,
        "updated_candidates": updated_cands,
    }


@router.post("/jobs/start")
def start_extraction_job(
    payload: StartExtractionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == payload.document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    assert_department_access(user, effective_doc_department(doc))

    consent_setting = db.query(AppSetting).filter(AppSetting.key == "cloud_consent_required").first()
    consent_required = json.loads(consent_setting.value_json) if consent_setting else True

    cfg = get_settings(override_env=True)
    provider_setting = db.query(AppSetting).filter(AppSetting.key == "ai_provider").first()
    active_provider = (
        payload.provider
        or (json.loads(provider_setting.value_json) if provider_setting else cfg.ai_provider)
        or "gemini"
    ).strip().lower()
    if active_provider not in {"gemini", "openai", "anthropic", "openai_compatible"}:
        active_provider = "gemini"

    if consent_required and not (payload.cloud_consent_confirmed or doc.cloud_consent_confirmed):
        raise HTTPException(
            status_code=400,
            detail="Explicit cloud-processing confirmation is required before sending drawings to the configured AI provider API.",
        )
    if payload.cloud_consent_confirmed:
        doc.cloud_consent_confirmed = True

    stored_settings = {r.key: json.loads(r.value_json) for r in db.query(AppSetting).all()}
    if payload.model_name:
        active_model = payload.model_name.strip()
    elif active_provider == "openai":
        active_model = str(stored_settings.get("openai_model", cfg.openai_model)).strip()
    elif active_provider == "anthropic":
        active_model = str(stored_settings.get("anthropic_model", cfg.anthropic_model)).strip()
    elif active_provider == "openai_compatible":
        active_base_url = str(stored_settings.get("custom_api_base_url", cfg.custom_api_base_url)).strip()
        active_model = str(stored_settings.get("custom_api_model", cfg.custom_api_model)).strip()
        if not active_base_url or not active_model:
            raise HTTPException(
                status_code=400,
                detail="Configure both Custom API Base URL and Model in Settings before running extraction.",
            )
    else:
        active_model = str(stored_settings.get("gemini_model", cfg.gemini_model)).strip()

    active_existing = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.document_id == doc.id,
            ProcessingJob.status.in_(["queued", "running"]),
        )
        .order_by(ProcessingJob.id.desc())
        .first()
    )
    if active_existing:
        return {
            "job_uid": active_existing.job_uid,
            "status": active_existing.status,
            "total_pages": active_existing.total_pages,
            "already_running": True,
        }

    page_start = max(1, payload.page_start)
    page_end = min(doc.page_count, payload.page_end or doc.page_count)
    if page_start > page_end:
        raise HTTPException(status_code=400, detail="Invalid page range: page_start > page_end.")

    job_uid = f"JOB-{uuid.uuid4().hex[:10].upper()}"
    job = ProcessingJob(
        job_uid=job_uid,
        project_id=doc.project_id,
        document_id=doc.id,
        provider=active_provider,
        model_name=active_model,
        page_start=page_start,
        page_end=page_end,
        total_pages=(page_end - page_start + 1),
        processed_pages=0,
        status="queued",
    )
    db.add(job)
    doc.processing_status = "Queued"
    db.commit()
    db.refresh(job)

    set_job_signal(job_uid, "run")
    launch_job_async(job_uid, dpi=payload.dpi)
    return {"job_uid": job_uid, "status": "queued", "total_pages": job.total_pages, "already_running": False}


def _compute_usage_summary(
    db: Session,
    project_id: Optional[int] = None,
    document_id: Optional[int] = None,
    allowed_doc_ids: Optional[set[int]] = None,
) -> dict:
    q = db.query(ApiUsageLog)
    if document_id is not None:
        if allowed_doc_ids is not None and document_id not in allowed_doc_ids:
            logs = []
        else:
            logs = q.filter(ApiUsageLog.document_id == document_id).all()
    elif project_id is not None:
        proj_doc_ids = [r[0] for r in db.query(Document.id).filter(Document.project_id == project_id).all()]
        if allowed_doc_ids is not None:
            proj_doc_ids = [did for did in proj_doc_ids if did in allowed_doc_ids]
        proj_job_ids = [r[0] for r in db.query(ProcessingJob.id).filter(ProcessingJob.project_id == project_id).all()]
        if not proj_doc_ids and (allowed_doc_ids is not None or not proj_job_ids):
            logs = []
        else:
            from sqlalchemy import or_

            conds = []
            if proj_doc_ids:
                conds.append(ApiUsageLog.document_id.in_(proj_doc_ids))
            if allowed_doc_ids is None and proj_job_ids:
                conds.append(ApiUsageLog.job_id.in_(proj_job_ids))
            logs = q.filter(or_(*conds)).all() if conds else []
    elif allowed_doc_ids is not None:
        logs = q.filter(ApiUsageLog.document_id.in_(allowed_doc_ids)).all() if allowed_doc_ids else []
    else:
        logs = q.all()

    total_in = sum(int(l.input_tokens or 0) for l in logs)
    total_out = sum(int(l.output_tokens or 0) for l in logs)
    total_cost = sum(float(l.estimated_cost_usd or 0.0) for l in logs)
    total_cached = sum(1 for l in logs if l.cached_hit)

    active_logs = [l for l in logs if l.document_id is not None]
    active_in = sum(int(l.input_tokens or 0) for l in active_logs)
    active_out = sum(int(l.output_tokens or 0) for l in active_logs)
    active_cost = sum(float(l.estimated_cost_usd or 0.0) for l in active_logs)

    doc_names = {d.id: d.file_name for d in db.query(Document.id, Document.file_name).all()}
    by_doc_map: dict[int, dict] = {}
    for l in active_logs:
        did = l.document_id
        if did is None:
            continue
        entry = by_doc_map.setdefault(
            did,
            {
                "document_id": did,
                "file_name": doc_names.get(did, f"Document #{did}"),
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
                "api_calls": 0,
                "cached_hits": 0,
            },
        )
        entry["input_tokens"] += int(l.input_tokens or 0)
        entry["output_tokens"] += int(l.output_tokens or 0)
        entry["total_tokens"] = entry["input_tokens"] + entry["output_tokens"]
        entry["estimated_cost_usd"] = round(entry["estimated_cost_usd"] + float(l.estimated_cost_usd or 0.0), 6)
        if l.cached_hit:
            entry["cached_hits"] += 1
        else:
            entry["api_calls"] += 1

    return {
        "scope": "document" if document_id is not None else ("project" if project_id is not None else "app_workspace"),
        "project_id": project_id,
        "document_id": document_id,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_tokens": total_in + total_out,
        "total_estimated_cost_usd": round(total_cost, 6),
        "cached_hits": total_cached,
        "api_calls": len(logs) - total_cached,
        "active_drawings_input_tokens": active_in,
        "active_drawings_output_tokens": active_out,
        "active_drawings_total_tokens": active_in + active_out,
        "active_drawings_cost_usd": round(active_cost, 6),
        "by_document": sorted(by_doc_map.values(), key=lambda x: -x["total_tokens"]),
    }


@router.get("/usage")
def get_token_usage(
    project_id: Optional[int] = Query(None),
    document_id: Optional[int] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if is_admin(user):
        return _compute_usage_summary(db, project_id=project_id, document_id=document_id)
    dept_low = (user.department or "").lower()
    allowed_doc_ids = {d.id for d in db.query(Document).all() if effective_doc_department(d).lower() == dept_low}
    if document_id is not None and document_id not in allowed_doc_ids:
        raise HTTPException(status_code=403, detail=f"Access denied. Your account is scoped to '{user.department}'.")
    return _compute_usage_summary(db, project_id=project_id, document_id=document_id, allowed_doc_ids=allowed_doc_ids)


@router.get("/jobs")
def list_jobs(
    project_id: Optional[int] = Query(None),
    document_id: Optional[int] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    admin = is_admin(user)
    dept_low = (user.department or "").lower()
    all_docs = db.query(Document).all()
    scoped_docs = all_docs if admin else [d for d in all_docs if effective_doc_department(d).lower() == dept_low]
    allowed_doc_ids = None if admin else {d.id for d in scoped_docs}

    if document_id is not None and allowed_doc_ids is not None and document_id not in allowed_doc_ids:
        raise HTTPException(status_code=403, detail=f"Access denied. Your account is scoped to '{user.department}'.")

    q = db.query(ProcessingJob)
    if project_id is not None:
        q = q.filter(ProcessingJob.project_id == project_id)
    if document_id is not None:
        q = q.filter(ProcessingJob.document_id == document_id)
    if allowed_doc_ids is not None:
        jobs = q.filter(ProcessingJob.document_id.in_(allowed_doc_ids)).order_by(ProcessingJob.id.desc()).limit(30).all() if allowed_doc_ids else []
    else:
        jobs = q.order_by(ProcessingJob.id.desc()).limit(30).all()

    job_ids = [j.id for j in jobs]
    usage_by_job: dict[int, dict] = {}
    if job_ids:
        for log in db.query(ApiUsageLog).filter(ApiUsageLog.job_id.in_(job_ids)).all():
            bucket = usage_by_job.setdefault(
                log.job_id,
                {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0, "cached_hits": 0},
            )
            bucket["input_tokens"] += int(log.input_tokens or 0)
            bucket["output_tokens"] += int(log.output_tokens or 0)
            bucket["total_tokens"] = bucket["input_tokens"] + bucket["output_tokens"]
            bucket["estimated_cost_usd"] = round(bucket["estimated_cost_usd"] + float(log.estimated_cost_usd or 0.0), 6)
            if log.cached_hit:
                bucket["cached_hits"] += 1

    doc_names = {d.id: d.file_name for d in scoped_docs}

    return {
        "jobs": [
            {
                "id": j.id,
                "job_uid": j.job_uid,
                "project_id": j.project_id,
                "document_id": j.document_id,
                "file_name": doc_names.get(j.document_id, ""),
                "provider": j.provider,
                "model_name": j.model_name,
                "page_start": j.page_start,
                "page_end": j.page_end,
                "total_pages": j.total_pages,
                "processed_pages": j.processed_pages,
                "status": j.status,
                "failed_pages": json.loads(j.failed_pages_json or "[]"),
                "stats": json.loads(j.stats_json or "{}"),
                "token_usage": usage_by_job.get(
                    j.id,
                    {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0, "cached_hits": 0},
                ),
                "error_kind": _classify_job_error(j.error_message),
                "error_message": j.error_message,
                "created_at": j.created_at.isoformat() if j.created_at else None,
                "updated_at": j.updated_at.isoformat() if j.updated_at else None,
            }
            for j in jobs
        ],
        "api_limit_alert": _build_api_limit_alert(jobs, doc_names),
        "api_usage": _compute_usage_summary(db, project_id=project_id, document_id=document_id, allowed_doc_ids=allowed_doc_ids),
    }


@router.post("/jobs/{job_uid}/pause")
def pause_job(job_uid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.query(ProcessingJob).filter(ProcessingJob.job_uid == job_uid).first()
    if job:
        doc = db.query(Document).filter(Document.id == job.document_id).first()
        if doc:
            assert_department_access(user, effective_doc_department(doc))
    set_job_signal(job_uid, "pause")
    if job and job.status == "queued":
        job.status = "paused"
        doc = db.query(Document).filter(Document.id == job.document_id).first()
        if doc:
            doc.processing_status = "Paused"
        db.commit()
    return {"job_uid": job_uid, "signal": "pause", "status": job.status if job else "unknown"}


@router.post("/jobs/{job_uid}/cancel")
def cancel_job(job_uid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.query(ProcessingJob).filter(ProcessingJob.job_uid == job_uid).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    doc = db.query(Document).filter(Document.id == job.document_id).first()
    if doc:
        assert_department_access(user, effective_doc_department(doc))
    set_job_signal(job_uid, "cancel")
    if job.status in ("queued", "running", "paused"):
        job.status = "cancelled"
        if doc:
            doc.processing_status = "Cancelled"
        db.commit()
    return {"job_uid": job_uid, "signal": "cancel", "status": job.status}


@router.post("/documents/{doc_id}/cancel-jobs")
def cancel_document_jobs(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    assert_department_access(user, effective_doc_department(doc))
    active = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.document_id == doc_id,
            ProcessingJob.status.in_(["queued", "running", "paused"]),
        )
        .all()
    )
    cancelled_uids: list[str] = []
    for job in active:
        set_job_signal(job.job_uid, "cancel")
        job.status = "cancelled"
        cancelled_uids.append(job.job_uid)
    if doc and cancelled_uids:
        doc.processing_status = "Cancelled"
    db.commit()
    return {"document_id": doc_id, "cancelled_jobs": cancelled_uids}


@router.post("/jobs/{job_uid}/resume")
def resume_job(job_uid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.query(ProcessingJob).filter(ProcessingJob.job_uid == job_uid).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    doc = db.query(Document).filter(Document.id == job.document_id).first()
    if doc:
        assert_department_access(user, effective_doc_department(doc))
    done_pages = {
        p.page_number
        for p in db.query(DrawingPage)
        .filter(DrawingPage.document_id == job.document_id, DrawingPage.page_status == "Processed")
        .all()
    }
    remaining = [p for p in range(job.page_start, job.page_end + 1) if p not in done_pages]
    if not remaining:
        job.status = "completed"
        db.commit()
        return {"job_uid": job_uid, "status": "completed"}
    set_job_signal(job_uid, "run")
    launch_job_async(job_uid, pages_subset=remaining, dpi=0)
    return {"job_uid": job_uid, "resuming_pages": remaining}


@router.post("/jobs/{job_uid}/retry-failed")
def retry_failed_pages(job_uid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.query(ProcessingJob).filter(ProcessingJob.job_uid == job_uid).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    doc = db.query(Document).filter(Document.id == job.document_id).first()
    if doc:
        assert_department_access(user, effective_doc_department(doc))
    failed = [item["page"] for item in json.loads(job.failed_pages_json or "[]") if "page" in item]
    if not failed:
        raise HTTPException(status_code=400, detail="No failed pages to retry.")
    set_job_signal(job_uid, "run")
    launch_job_async(job_uid, pages_subset=failed, dpi=0)
    return {"job_uid": job_uid, "retrying_pages": failed}


@router.get("/documents/{doc_id}/file")
def stream_document_file(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    assert_department_access(user, effective_doc_department(doc))
    p = Path(doc.stored_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Stored file missing from disk.")
    media = "application/pdf" if doc.file_ext == "pdf" else f"image/{'jpeg' if doc.file_ext in ('jpg','jpeg') else 'png'}"
    return FileResponse(p, media_type=media, filename=doc.file_name)


@router.get("/documents/{doc_id}/pages/{page_number}/image")
def get_rendered_page_image(
    doc_id: int,
    page_number: int,
    dpi: int = 180,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    assert_department_access(user, effective_doc_department(doc))
    p = Path(doc.stored_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Stored file missing from disk.")
    if page_number < 1 or page_number > doc.page_count:
        raise HTTPException(status_code=404, detail="Page number out of range.")
    png_path = render_page_to_png(p, doc.file_ext, page_number, doc.id, dpi=dpi)
    return FileResponse(png_path, media_type="image/png")


@router.get("/documents/{doc_id}/pages")
def get_document_pages_and_candidates(
    doc_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    assert_department_access(user, effective_doc_department(doc))
    pages = db.query(DrawingPage).filter(DrawingPage.document_id == doc_id).order_by(DrawingPage.page_number.asc()).all()
    cands = db.query(ExtractedCandidate).filter(ExtractedCandidate.document_id == doc_id).order_by(ExtractedCandidate.page_number.asc(), ExtractedCandidate.id.asc()).all()
    latest_job = db.query(ProcessingJob).filter(ProcessingJob.document_id == doc_id).order_by(ProcessingJob.id.desc()).first()
    return {
        "document": {
            "id": doc.id,
            "file_name": doc.file_name,
            "file_ext": doc.file_ext,
            "page_count": doc.page_count,
            "processing_status": doc.processing_status,
            "discipline": doc.confirmed_discipline or doc.detected_discipline,
        },
        "latest_job": (
            {
                "job_uid": latest_job.job_uid,
                "status": latest_job.status,
                "processed_pages": latest_job.processed_pages,
                "total_pages": latest_job.total_pages,
                "model_name": latest_job.model_name,
                "error_kind": _classify_job_error(latest_job.error_message),
                "error_message": latest_job.error_message,
                "failed_pages": json.loads(latest_job.failed_pages_json or "[]"),
            }
            if latest_job
            else None
        ),
        "pages": [
            {
                "page_number": p.page_number,
                "width_pt": p.width_pt,
                "height_pt": p.height_pt,
                "paper_size": p.paper_size,
                "orientation": p.orientation,
                "is_scanned": p.is_scanned,
                "digital_annot_count": p.digital_annot_count,
                "drawing_number": p.drawing_number,
                "drawing_title": p.drawing_title,
                "revision": p.revision,
                "page_status": p.page_status,
            }
            for p in pages
        ],
        "candidates": [_serialize_candidate(c) for c in cands],
    }


@router.get("/candidates")
def list_candidates(
    status: Optional[str] = Query(None),
    project_id: Optional[int] = Query(None),
    document_id: Optional[int] = Query(None),
    discipline: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_disc = resolve_scoped_department(user, discipline)
    if document_id is not None:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")
        assert_department_access(user, effective_doc_department(doc))

    q = db.query(ExtractedCandidate)
    if status and status != "All":
        if status == "Human Modified":
            q = q.filter(ExtractedCandidate.approval_status.like("Human Modified%"))
        elif status == "Reopened":
            q = q.filter(ExtractedCandidate.approval_status == "Reopened - Pending Review")
        else:
            q = q.filter(ExtractedCandidate.approval_status == status)
    if project_id is not None:
        q = q.filter(ExtractedCandidate.project_id == project_id)
    if document_id is not None:
        q = q.filter(ExtractedCandidate.document_id == document_id)
    if scoped_disc:
        q = q.filter(ExtractedCandidate.engineering_discipline == scoped_disc)

    items = q.order_by(ExtractedCandidate.id.desc()).all()
    if search:
        s_low = search.lower()
        items = [
            c for c in items
            if s_low in (c.original_comment or "").lower()
            or s_low in (c.drawing_number or "").lower()
            or s_low in (c.error_category_name or "").lower()
        ]
    return [_serialize_candidate(c) for c in items]


@router.patch("/candidates/{candidate_id}/review")
def review_candidate(
    candidate_id: int,
    payload: CandidateReviewUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = db.query(ExtractedCandidate).filter(ExtractedCandidate.id == candidate_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    assert_department_access(user, effective_candidate_department(c))
    if payload.engineering_discipline is not None and not is_admin(user):
        assert_department_access(user, payload.engineering_discipline)

    prev_status = c.approval_status
    prev_snapshot = {
        "original_comment": c.original_comment,
        "normalized_interpretation": c.normalized_interpretation,
        "error_category_name": c.error_category_name,
        "error_code": c.error_code,
        "drawing_number": c.drawing_number,
        "drawing_title": c.drawing_title,
    }

    modified = False
    for field in (
        "original_comment",
        "normalized_interpretation",
        "error_category_name",
        "error_code",
        "drawing_number",
        "drawing_title",
        "revision",
        "engineering_discipline",
        "markup_type",
        "referenced_element",
        "candidate_type",
        "is_genuine_comment",
        "semantic_classification",
        "is_actionable_error",
        "detected_colour",
        "colour_interpreted_meaning",
        "colour_convention_profile",
    ):
        val = getattr(payload, field)
        if val is not None and getattr(c, field) != val:
            setattr(c, field, val)
            modified = True

    if payload.error_category_name is not None:
        cat_obj = (
            db.query(ErrorCategory)
            .filter(
                ErrorCategory.profile_key == (c.profile_key or "GENERAL"),
                ErrorCategory.name == payload.error_category_name,
            )
            .first()
        ) or db.query(ErrorCategory).filter(ErrorCategory.name == payload.error_category_name).first()
        if cat_obj:
            c.category_id = cat_obj.id
            c.error_code = cat_obj.error_code

    if payload.action == "approve":
        c.approval_status = "Human Modified - Approved" if modified or "Modified" in prev_status else "Human Approved"
        c.review_required = False
        if payload.is_actionable_error is None and prev_status == "Rejected":
            c.is_genuine_comment = True
            c.is_actionable_error = True
            if c.semantic_classification in ("Checked / No action required", "Review status", "Original drawing content"):
                c.semantic_classification = "Actionable correction"
                c.candidate_type = "Genuine reviewer comment"
    elif payload.action == "edit_save_pending":
        c.approval_status = "Human Modified - Pending Approval"
        c.review_required = True
    elif payload.action == "edit_and_approve":
        c.approval_status = "Human Modified - Approved" if modified else "Human Approved"
        c.review_required = False
        if payload.is_actionable_error is None and prev_status == "Rejected":
            c.is_genuine_comment = True
            c.is_actionable_error = True
            if c.semantic_classification in ("Checked / No action required", "Review status", "Original drawing content"):
                c.semantic_classification = "Actionable correction"
                c.candidate_type = "Genuine reviewer comment"
    elif payload.action == "reject":
        c.approval_status = "Rejected"
        c.review_required = False
    elif payload.action == "mark_not_comment":
        c.is_genuine_comment = False
        c.is_actionable_error = False
        c.semantic_classification = "Original drawing content"
        c.candidate_type = "Original drawing content"
        c.approval_status = "Rejected"
        c.review_required = False
    elif payload.action == "convert_to_actionable":
        c.is_genuine_comment = True
        c.is_actionable_error = True
        c.semantic_classification = "Actionable correction"
        c.candidate_type = "Genuine reviewer comment"
        c.approval_status = "Pending Review"
        c.review_required = True
        c.uncertainty_reason = payload.notes or "Manually converted from excluded/non-actionable markup by engineer."
    elif payload.action == "reopen":
        c.approval_status = "Reopened - Pending Review"
        c.review_required = True

    db.add(
        ReviewEvent(
            candidate_id=c.id,
            action=payload.action,
            previous_status=prev_status,
            new_status=c.approval_status,
            previous_payload_json=json.dumps(prev_snapshot),
            new_payload_json=json.dumps(
                {
                    "original_comment": c.original_comment,
                    "normalized_interpretation": c.normalized_interpretation,
                    "error_category_name": c.error_category_name,
                    "error_code": c.error_code,
                    "drawing_number": c.drawing_number,
                    "semantic_classification": c.semantic_classification,
                    "is_actionable_error": c.is_actionable_error,
                }
            ),
            reviewer=payload.reviewer,
            notes=payload.notes,
        )
    )

    if c.approval_status in APPROVED_STATES and c.is_genuine_comment and c.is_actionable_error:
        record_approved_feedback(
            db,
            c,
            feedback_kind="human_corrected" if modified else "human_approved",
            ai_original_category=prev_snapshot.get("error_category_name"),
            ai_original_interpretation=prev_snapshot.get("normalized_interpretation"),
        )
    elif payload.action in ("reject", "mark_not_comment"):
        revoke_feedback_for_candidate(db, c.id)

    db.commit()
    db.refresh(c)
    return _serialize_candidate(c)


@router.post("/candidates/bulk-approve")
def bulk_approve_candidates(
    payload: BulkApproveRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items = db.query(ExtractedCandidate).filter(ExtractedCandidate.id.in_(payload.candidate_ids)).all()
    for c in items:
        assert_department_access(user, effective_candidate_department(c))
    count = 0
    for c in items:
        prev = c.approval_status
        c.approval_status = "Human Modified - Approved" if "Modified" in prev else "Human Approved"
        c.review_required = False
        db.add(
            ReviewEvent(
                candidate_id=c.id,
                action="bulk_approve",
                previous_status=prev,
                new_status=c.approval_status,
                reviewer=payload.reviewer,
                notes="Confirmed bulk approval.",
            )
        )
        record_approved_feedback(db, c)
        count += 1
    db.commit()
    return {"approved_count": count}


@router.post("/candidates/merge")
def merge_duplicate_candidates(
    payload: MergeCandidatesRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    primary = db.query(ExtractedCandidate).filter(ExtractedCandidate.id == payload.primary_id).first()
    if not primary:
        raise HTTPException(status_code=404, detail="Primary candidate not found.")
    assert_department_access(user, effective_candidate_department(primary))
    dup_ids = [did for did in payload.duplicate_ids if did != payload.primary_id]
    if not dup_ids:
        raise HTTPException(status_code=400, detail="Select at least one duplicate candidate to merge.")

    dups = db.query(ExtractedCandidate).filter(ExtractedCandidate.id.in_(dup_ids)).all()
    for d in dups:
        assert_department_access(user, effective_candidate_department(d))
    merged_count = 0
    for d in dups:
        prev = d.approval_status
        d.duplicate_of_id = primary.id
        d.approval_status = "Rejected"
        d.review_required = False
        d.uncertainty_reason = f"Merged as duplicate of #{primary.id} ({primary.candidate_uid})."
        db.add(
            ReviewEvent(
                candidate_id=d.id,
                action="merged_duplicate",
                previous_status=prev,
                new_status="Rejected",
                reviewer=payload.reviewer,
                notes=payload.notes or f"Merged into primary candidate #{primary.id}.",
            )
        )
        merged_count += 1

    db.add(
        ReviewEvent(
            candidate_id=primary.id,
            action="merge_target",
            previous_status=primary.approval_status,
            new_status=primary.approval_status,
            reviewer=payload.reviewer,
            notes=f"Merged duplicate candidate IDs {dup_ids} into #{primary.id}.",
        )
    )
    db.commit()
    return {"primary_id": primary.id, "merged_count": merged_count}


@router.get("/candidates/{candidate_id}/evidence")
def get_candidate_evidence_image(
    candidate_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cand = db.query(ExtractedCandidate).filter(ExtractedCandidate.id == candidate_id).first()
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    assert_department_access(user, effective_candidate_department(cand))
    doc = cand.document
    if not doc or not Path(doc.stored_path).exists():
        raise HTTPException(status_code=404, detail="Source drawing file not found on disk.")

    page_row = cand.page
    if page_row and page_row.render_image_path and Path(page_row.render_image_path).exists():
        img_path = Path(page_row.render_image_path)
    else:
        img_path = render_page_to_png(Path(doc.stored_path), doc.file_ext, cand.page_number, doc.id, dpi=160)
        if page_row:
            page_row.render_image_path = str(img_path)
            db.commit()

    png_bytes = render_candidate_evidence_bytes(
        img_path,
        (cand.bbox_x1, cand.bbox_y1, cand.bbox_x2, cand.bbox_y2),
    )
    return Response(content=png_bytes, media_type="image/png")


@router.post("/candidates/manual")
def create_manual_candidate(
    payload: ManualCandidateCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == payload.document_id).first()
    if doc:
        assert_department_access(user, effective_doc_department(doc))
    eff_disc = resolve_scoped_department(user, payload.engineering_discipline) or payload.engineering_discipline
    cat_obj = db.query(ErrorCategory).filter(ErrorCategory.name == payload.error_category_name).first()
    cand = ExtractedCandidate(
        candidate_uid=f"MAN-{uuid.uuid4().hex[:10].upper()}",
        project_id=payload.project_id,
        document_id=payload.document_id,
        page_number=payload.page_number,
        engineering_discipline=eff_disc,
        profile_key=department_to_profile(eff_disc),
        drawing_number=payload.drawing_number,
        drawing_title=payload.drawing_title,
        candidate_type="Genuine reviewer comment",
        is_genuine_comment=True,
        original_comment=payload.original_comment,
        normalized_interpretation=payload.normalized_interpretation or payload.original_comment,
        markup_type="Manual Entry",
        reviewer_name=payload.reviewer_name,
        category_id=cat_obj.id if cat_obj else None,
        error_category_name=payload.error_category_name,
        error_code=cat_obj.error_code if cat_obj else payload.error_code,
        overall_confidence=100.0,
        approval_status="Human Approved",
        review_required=False,
        source_type="Manual Engineer Entry",
    )
    db.add(cand)
    db.flush()
    record_approved_feedback(db, cand)
    db.commit()
    db.refresh(cand)
    return _serialize_candidate(cand)


@router.get("/candidates/{candidate_id}/history")
def get_candidate_audit_history(
    candidate_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cand = db.query(ExtractedCandidate).filter(ExtractedCandidate.id == candidate_id).first()
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    assert_department_access(user, effective_candidate_department(cand))
    events = (
        db.query(ReviewEvent)
        .filter(ReviewEvent.candidate_id == candidate_id)
        .order_by(ReviewEvent.id.desc())
        .all()
    )
    return [
        {
            "id": e.id,
            "action": e.action,
            "previous_status": e.previous_status,
            "new_status": e.new_status,
            "previous_payload": json.loads(e.previous_payload_json or "{}"),
            "new_payload": json.loads(e.new_payload_json or "{}"),
            "reviewer": e.reviewer,
            "notes": e.notes,
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in events
    ]


@router.get("/categories")
def list_categories(
    include_inactive: bool = True,
    profile_key: Optional[str] = Query(None),
    tier: Optional[str] = Query(None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ErrorCategory)
    if profile_key:
        q = q.filter(ErrorCategory.profile_key == profile_key)
    if tier:
        q = q.filter(ErrorCategory.category_tier == tier)
    if not include_inactive:
        q = q.filter(ErrorCategory.is_active == True)  # noqa: E712
    cats = q.order_by(
        ErrorCategory.profile_key.asc(),
        ErrorCategory.category_tier.asc(),
        ErrorCategory.error_code.asc().nullslast(),
        ErrorCategory.id.asc(),
    ).all()
    broads = {b.id: b.name for b in db.query(BroadClassification).all()}
    return [
        {
            "id": c.id,
            "profile_key": c.profile_key or "GENERAL",
            "category_uid": c.category_uid or f"{c.profile_key or 'GENERAL'}:{c.error_code or c.id}",
            "category_tier": c.category_tier or "specific",
            "error_code": c.error_code,
            "name": c.name,
            "description": c.description,
            "examples": c.examples,
            "keywords": json.loads(c.keywords_json or "[]"),
            "discipline_mappings": json.loads(c.discipline_mappings_json or "[]"),
            "broad_classification_id": c.broad_classification_id,
            "broad_classification_name": broads.get(c.broad_classification_id, ""),
            "confidence_threshold_override": c.confidence_threshold_override,
            "is_active": c.is_active,
            "version": c.version,
            "mapped_to_category_id": c.mapped_to_category_id,
        }
        for c in cats
    ]


@router.get("/broad-classifications")
def list_broad_classifications(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {"id": b.id, "name": b.name, "description": b.description, "examples": b.examples}
        for b in db.query(BroadClassification).order_by(BroadClassification.id.asc()).all()
    ]


@router.post("/categories")
def create_category(payload: CategoryCreate, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    uid_prefix = f"{payload.profile_key}_BROAD" if payload.category_tier == "broad" else payload.profile_key
    cat = ErrorCategory(
        profile_key=payload.profile_key,
        category_tier=payload.category_tier,
        category_uid=f"{uid_prefix}:{payload.error_code}" if payload.error_code is not None else None,
        error_code=payload.error_code,
        name=payload.name,
        description=payload.description,
        examples=payload.examples,
        keywords_json=json.dumps(payload.keywords),
        discipline_mappings_json=json.dumps(payload.discipline_mappings),
        broad_classification_id=payload.broad_classification_id,
        confidence_threshold_override=payload.confidence_threshold_override,
        is_active=True,
        version=1,
    )
    db.add(cat)
    db.flush()
    if not cat.category_uid:
        cat.category_uid = f"{uid_prefix}:{cat.id}"
    db.add(CategoryAuditLog(category_id=cat.id, action="create", new_value_json=json.dumps(payload.model_dump())))
    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "profile_key": cat.profile_key, "category_uid": cat.category_uid}


@router.patch("/categories/{category_id}")
def update_category(category_id: int, payload: CategoryUpdate, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    cat = db.query(ErrorCategory).filter(ErrorCategory.id == category_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")

    old_val = {"name": cat.name, "error_code": cat.error_code, "is_active": cat.is_active, "version": cat.version}
    if payload.name is not None:
        cat.name = payload.name
    if payload.error_code is not None:
        cat.error_code = payload.error_code
    if payload.description is not None:
        cat.description = payload.description
    if payload.examples is not None:
        cat.examples = payload.examples
    if payload.keywords is not None:
        cat.keywords_json = json.dumps(payload.keywords)
    if payload.discipline_mappings is not None:
        cat.discipline_mappings_json = json.dumps(payload.discipline_mappings)
    if payload.broad_classification_id is not None:
        cat.broad_classification_id = payload.broad_classification_id
    if payload.confidence_threshold_override is not None:
        cat.confidence_threshold_override = payload.confidence_threshold_override
    if payload.is_active is not None:
        cat.is_active = payload.is_active
    if payload.mapped_to_category_id is not None:
        cat.mapped_to_category_id = payload.mapped_to_category_id

    cat.version += 1
    db.add(
        CategoryAuditLog(
            category_id=cat.id,
            action="update",
            old_value_json=json.dumps(old_val),
            new_value_json=json.dumps(payload.model_dump(exclude_none=True)),
            changed_by=payload.changed_by,
        )
    )
    db.commit()
    return {"id": cat.id, "version": cat.version}


@router.get("/categories/audit-logs")
def get_category_audit_logs(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    logs = db.query(CategoryAuditLog).order_by(CategoryAuditLog.id.desc()).limit(50).all()
    return [
        {
            "id": l.id,
            "category_id": l.category_id,
            "action": l.action,
            "old_value": json.loads(l.old_value_json or "{}"),
            "new_value": json.loads(l.new_value_json or "{}"),
            "changed_by": l.changed_by,
            "created_at": l.created_at.isoformat() if l.created_at else None,
        }
        for l in logs
    ]


@router.get("/symbols")
def list_symbols(
    discipline: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_disc = resolve_scoped_department(user, discipline)
    q = db.query(SymbolReference)
    if scoped_disc:
        q = q.filter(SymbolReference.discipline == scoped_disc)
    return [
        {
            "id": s.id,
            "discipline": s.discipline,
            "symbol_name": s.symbol_name,
            "meaning": s.meaning,
            "aliases": json.loads(s.aliases_json or "[]"),
            "legend_source": s.legend_source,
            "image_path": s.image_path,
            "is_active": s.is_active,
        }
        for s in q.order_by(SymbolReference.discipline.asc(), SymbolReference.id.asc()).all()
    ]


@router.post("/symbols")
def create_symbol(payload: SymbolCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    disc = resolve_scoped_department(user, payload.discipline) or payload.discipline
    sym = SymbolReference(
        discipline=disc,
        symbol_name=payload.symbol_name,
        meaning=payload.meaning,
        aliases_json=json.dumps(payload.aliases),
        legend_source=payload.legend_source,
        is_active=True,
    )
    db.add(sym)
    db.commit()
    db.refresh(sym)
    return {"id": sym.id, "symbol_name": sym.symbol_name}


@router.patch("/symbols/{symbol_id}")
def update_symbol(
    symbol_id: int,
    payload: SymbolUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sym = db.query(SymbolReference).filter(SymbolReference.id == symbol_id).first()
    if not sym:
        raise HTTPException(status_code=404, detail="Symbol not found.")
    assert_department_access(user, sym.discipline)
    if payload.discipline is not None:
        if not is_admin(user):
            assert_department_access(user, payload.discipline)
        sym.discipline = payload.discipline
    if payload.symbol_name is not None:
        sym.symbol_name = payload.symbol_name
    if payload.meaning is not None:
        sym.meaning = payload.meaning
    if payload.aliases is not None:
        sym.aliases_json = json.dumps(payload.aliases)
    if payload.legend_source is not None:
        sym.legend_source = payload.legend_source
    if payload.is_active is not None:
        sym.is_active = payload.is_active
    db.commit()
    return {"id": sym.id, "symbol_name": sym.symbol_name, "is_active": sym.is_active}


@router.post("/symbols/{symbol_id}/image")
async def upload_symbol_image(
    symbol_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sym = db.query(SymbolReference).filter(SymbolReference.id == symbol_id).first()
    if not sym:
        raise HTTPException(status_code=404, detail="Symbol not found.")
    assert_department_access(user, sym.discipline)
    ext = Path(file.filename or "symbol.png").suffix.lower().lstrip(".")
    if ext not in {"png", "jpg", "jpeg"}:
        raise HTTPException(status_code=400, detail="Symbol image must be PNG or JPG.")
    sym_dir = DATA_DIR / "symbols"
    sym_dir.mkdir(parents=True, exist_ok=True)
    dest = sym_dir / f"symbol_{symbol_id}_{uuid.uuid4().hex[:6]}.{ext}"
    dest.write_bytes(await file.read())
    sym.image_path = str(dest)
    db.commit()
    return {"id": sym.id, "image_url": f"/api/symbols/{sym.id}/image"}


@router.get("/symbols/{symbol_id}/image")
def get_symbol_image(symbol_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sym = db.query(SymbolReference).filter(SymbolReference.id == symbol_id).first()
    if not sym or not sym.image_path or not Path(sym.image_path).exists():
        raise HTTPException(status_code=404, detail="Symbol image not found.")
    assert_department_access(user, sym.discipline)
    p = Path(sym.image_path)
    media = "image/jpeg" if p.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
    return FileResponse(p, media_type=media)


@router.patch("/symbols/{symbol_id}/toggle")
def toggle_symbol(symbol_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sym = db.query(SymbolReference).filter(SymbolReference.id == symbol_id).first()
    if not sym:
        raise HTTPException(status_code=404, detail="Symbol not found.")
    assert_department_access(user, sym.discipline)
    sym.is_active = not sym.is_active
    db.commit()
    return {"id": sym.id, "is_active": sym.is_active}


@router.get("/reference-docs")
def list_reference_docs(
    discipline: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_disc = resolve_scoped_department(user, discipline)
    q = db.query(ReferenceDocument)
    if scoped_disc:
        q = q.filter(ReferenceDocument.discipline == scoped_disc)
    return [
        {
            "id": r.id,
            "discipline": r.discipline,
            "title": r.title,
            "doc_type": r.doc_type,
            "file_name": r.file_name,
            "notes": r.notes,
            "is_active": r.is_active,
            "download_url": f"/api/reference-docs/{r.id}/file",
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in q.order_by(ReferenceDocument.id.desc()).all()
    ]


@router.post("/reference-docs")
async def upload_reference_doc(
    discipline: str = Form(...),
    title: str = Form(...),
    doc_type: str = Form("Symbol Legend"),
    notes: str = Form(""),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    eff_disc = resolve_scoped_department(user, discipline) or discipline
    safe_name = Path(file.filename or "reference.pdf").name
    ext = Path(safe_name).suffix.lower().lstrip(".")
    if ext not in {"pdf", "png", "jpg", "jpeg", "txt", "md"}:
        raise HTTPException(status_code=400, detail="Allowed reference formats: PDF, PNG, JPG, TXT, MD.")
    ref_dir = DATA_DIR / "reference_docs"
    ref_dir.mkdir(parents=True, exist_ok=True)
    dest = ref_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
    dest.write_bytes(await file.read())
    rec = ReferenceDocument(
        discipline=eff_disc,
        title=title,
        doc_type=doc_type,
        file_name=safe_name,
        stored_path=str(dest),
        notes=notes,
        is_active=True,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "title": rec.title, "file_name": rec.file_name}


@router.patch("/reference-docs/{doc_id}/toggle")
def toggle_reference_doc(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rec = db.query(ReferenceDocument).filter(ReferenceDocument.id == doc_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Reference document not found.")
    assert_department_access(user, rec.discipline)
    rec.is_active = not rec.is_active
    db.commit()
    return {"id": rec.id, "is_active": rec.is_active}


@router.get("/reference-docs/{doc_id}/file")
def download_reference_doc(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rec = db.query(ReferenceDocument).filter(ReferenceDocument.id == doc_id).first()
    if not rec or not Path(rec.stored_path).exists():
        raise HTTPException(status_code=404, detail="Reference document file not found.")
    assert_department_access(user, rec.discipline)
    return FileResponse(Path(rec.stored_path), filename=rec.file_name)


@router.get("/disciplines")
def list_disciplines(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {
            "id": d.id,
            "name": d.name,
            "folder_name": d.folder_name,
            "description": d.description,
            "symbol_guidance": d.symbol_guidance,
        }
        for d in db.query(EngineeringDiscipline).order_by(EngineeringDiscipline.id.asc()).all()
    ]


@router.get("/colour-profiles")
def list_colour_profiles(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profiles = db.query(MarkupColourProfile).order_by(MarkupColourProfile.id.asc()).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "description": p.description,
            "priority_tier": p.priority_tier,
            "scope_project_id": p.scope_project_id,
            "scope_discipline": p.scope_discipline,
            "scope_reviewer": p.scope_reviewer,
            "is_default_ucc": bool(p.is_default_ucc),
            "is_active": bool(p.is_active),
            "rules": [
                {
                    "id": r.id,
                    "profile_id": r.profile_id,
                    "colour_name": r.colour_name,
                    "meaning": r.meaning,
                    "semantic_classification": r.semantic_classification,
                    "requires_action": bool(r.requires_action),
                    "is_enabled": bool(r.is_enabled),
                    "notes": r.notes,
                }
                for r in sorted(p.rules, key=lambda x: x.id)
            ],
        }
        for p in profiles
    ]


@router.post("/colour-profiles")
def create_colour_profile(payload: ColourProfileCreate, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if db.query(MarkupColourProfile).filter(MarkupColourProfile.name == payload.name).first():
        raise HTTPException(status_code=400, detail=f"Colour profile '{payload.name}' already exists.")
    prof = MarkupColourProfile(
        name=payload.name,
        description=payload.description,
        priority_tier=payload.priority_tier,
        scope_project_id=payload.scope_project_id,
        scope_discipline=payload.scope_discipline,
        scope_reviewer=payload.scope_reviewer,
        is_default_ucc=False,
        is_active=True,
    )
    db.add(prof)
    db.flush()
    for r in payload.rules:
        db.add(MarkupColourRule(profile_id=prof.id, **r.model_dump()))
    db.commit()
    db.refresh(prof)
    return {"id": prof.id, "name": prof.name}


@router.patch("/colour-profiles/{profile_id}/toggle")
def toggle_colour_profile(profile_id: int, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    prof = db.query(MarkupColourProfile).filter(MarkupColourProfile.id == profile_id).first()
    if not prof:
        raise HTTPException(status_code=404, detail="Colour profile not found.")
    prof.is_active = not prof.is_active
    db.commit()
    return {"id": prof.id, "is_active": prof.is_active}


@router.post("/colour-profiles/{profile_id}/rules")
def create_colour_rule(profile_id: int, payload: ColourRuleCreate, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    prof = db.query(MarkupColourProfile).filter(MarkupColourProfile.id == profile_id).first()
    if not prof:
        raise HTTPException(status_code=404, detail="Colour profile not found.")
    rule = MarkupColourRule(profile_id=prof.id, **payload.model_dump())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return {"id": rule.id, "colour_name": rule.colour_name}


@router.patch("/colour-rules/{rule_id}")
def update_colour_rule(rule_id: int, payload: ColourRuleUpdate, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rule = db.query(MarkupColourRule).filter(MarkupColourRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Colour rule not found.")
    for field, val in payload.model_dump(exclude_none=True).items():
        setattr(rule, field, val)
    db.commit()
    return {"id": rule.id, "colour_name": rule.colour_name, "is_enabled": rule.is_enabled}


@router.delete("/colour-rules/{rule_id}")
def delete_colour_rule(rule_id: int, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rule = db.query(MarkupColourRule).filter(MarkupColourRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Colour rule not found.")
    db.delete(rule)
    db.commit()
    return {"deleted": rule_id}


@router.get("/corrective-actions")
def list_corrective_actions(
    profile_key: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(CorrectiveActionItem)
    eff_profile = profile_key if is_admin(user) else department_to_profile(user.department)
    if eff_profile:
        q = q.filter(CorrectiveActionItem.profile_key == eff_profile)
    rows = q.order_by(
        CorrectiveActionItem.is_historical_reference.asc(),
        CorrectiveActionItem.error_code.asc().nullslast(),
        CorrectiveActionItem.id.desc(),
    ).all()
    return [
        {
            "id": a.id,
            "profile_key": a.profile_key,
            "error_code": a.error_code,
            "category_name": a.category_name,
            "error_description": a.error_description,
            "frequency": a.frequency,
            "responsible_lead": a.responsible_lead,
            "nomination": a.nomination,
            "corrective_actions": a.corrective_actions,
            "urgency": a.urgency,
            "impact": a.impact,
            "implementation_ease": a.implementation_ease,
            "totals": a.totals,
            "completion_date": a.completion_date,
            "status": a.status,
            "source_sheet": a.source_sheet,
            "is_historical_reference": bool(a.is_historical_reference),
        }
        for a in rows
    ]


@router.post("/corrective-actions")
def create_corrective_action(
    payload: CorrectiveActionCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = payload.model_dump()
    if not is_admin(user):
        data["profile_key"] = department_to_profile(user.department)
    nums = [n for n in (payload.urgency, payload.impact, payload.implementation_ease) if n is not None]
    totals = sum(nums) if nums else None
    item = CorrectiveActionItem(
        **data,
        totals=totals,
        source_sheet="Application Action Tracker",
        is_historical_reference=False,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "status": item.status}


@router.patch("/corrective-actions/{item_id}")
def update_corrective_action(
    item_id: int,
    payload: CorrectiveActionUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.query(CorrectiveActionItem).filter(CorrectiveActionItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Corrective action item not found.")
    if not is_admin(user) and item.profile_key != department_to_profile(user.department):
        raise HTTPException(status_code=403, detail="Access denied for this department profile.")
    for field, val in payload.model_dump(exclude_none=True).items():
        setattr(item, field, val)
    nums = [n for n in (item.urgency, item.impact, item.implementation_ease) if n is not None]
    item.totals = sum(nums) if nums else item.totals
    db.commit()
    return {"id": item.id, "status": item.status, "totals": item.totals}


@router.get("/history/workbook-preview")
def preview_historical_import(profile_key: Optional[str] = Query(None), _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        if profile_key and profile_key != "GENERAL":
            return parse_profile_workbook_preview(db, profile_key=profile_key)
        return parse_historical_workbook_preview(db)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/history/workbook-import")
def confirm_historical_import(
    profile_key: Optional[str] = Query(None),
    confirmed_mappings: Optional[dict[str, int]] = Body(default=None),
    include_raw_pipesupport: bool = True,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if profile_key and profile_key != "GENERAL":
        return import_profile_workbook_data(db, profile_key=profile_key, confirmed_mappings=confirmed_mappings)
    return import_historical_workbook_data(db, confirmed_mappings=confirmed_mappings, include_raw_pipesupport=include_raw_pipesupport)


@router.get("/history/profile-preview")
def preview_profile_workbook(profile_key: str = Query("PIPE_SUPPORT"), _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        return parse_profile_workbook_preview(db, profile_key=profile_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/history/profile-import")
def confirm_profile_workbook_import(
    profile_key: str = Query("PIPE_SUPPORT"),
    confirmed_mappings: Optional[dict[str, int]] = Body(default=None),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return import_profile_workbook_data(db, profile_key=profile_key, confirmed_mappings=confirmed_mappings)


@router.get("/history/gpd-repetitive")
def list_gpd_repetitive_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not is_admin(user):
        assert_department_access(user, "GPD")
    return get_gpd_ecr_repetitive_summary(db)


@router.post("/history/sync-pdfs")
def sync_learning_from_earlier_pdfs(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return sync_learned_examples_from_earlier_pdfs(db)


@router.get("/history/learning-stats")
def get_learning_stats(
    discipline: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_disc = resolve_scoped_department(user, discipline)
    ctx = retrieve_historical_learning_context(db, query_text="", discipline=scoped_disc, top_k=10)
    q_live = db.query(HistoricalExample).filter(HistoricalExample.source_sheet == "Live Feedback")
    q_wb = db.query(HistoricalExample).filter(HistoricalExample.source_sheet != "Live Feedback")
    if scoped_disc:
        q_live = q_live.filter(HistoricalExample.discipline == scoped_disc)
        q_wb = q_wb.filter(HistoricalExample.discipline == scoped_disc)
    return {
        "live_pdf_examples": q_live.count(),
        "workbook_examples": q_wb.count(),
        "correction_lessons_count": len(ctx["correction_lessons"]),
        "correction_lessons": ctx["correction_lessons"],
    }


@router.get("/history/examples")
def list_historical_examples(
    query: Optional[str] = None,
    discipline: Optional[str] = None,
    profile_key: Optional[str] = None,
    source_sheet: Optional[str] = None,
    limit: int = 80,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_disc = resolve_scoped_department(user, discipline)
    eff_profile = profile_key if is_admin(user) else department_to_profile(user.department)
    if query and query.strip():
        return {
            "mode": "similarity",
            "items": retrieve_similar_historical_examples(
                db,
                query,
                discipline=scoped_disc,
                profile_key=eff_profile,
                top_k=20,
                min_score=30.0,
            ),
        }

    q = db.query(HistoricalExample)
    if scoped_disc:
        q = q.filter(HistoricalExample.discipline == scoped_disc)
    if eff_profile:
        q = q.filter(HistoricalExample.profile_key == eff_profile)
    if source_sheet:
        q = q.filter(HistoricalExample.source_sheet == source_sheet)
    rows = q.order_by(HistoricalExample.id.desc()).limit(limit).all()
    total_q = db.query(HistoricalExample)
    if scoped_disc:
        total_q = total_q.filter(HistoricalExample.discipline == scoped_disc)
    return {
        "mode": "list",
        "total_count": total_q.count(),
        "items": [
            {
                "id": h.id,
                "profile_key": h.profile_key or "GENERAL",
                "source_sheet": h.source_sheet,
                "contract_number": h.contract_number,
                "project_name": h.project_name,
                "epod_wo": h.epod_wo,
                "ecr_number": h.ecr_number or "",
                "ucw_rating": h.ucw_rating,
                "scope_of_work": h.scope_of_work,
                "discipline": h.discipline,
                "markup_colour": h.markup_colour or "",
                "annotation_type": h.annotation_type or "",
                "original_comment": h.original_comment,
                "normalized_comment": h.normalized_comment,
                "error_code": h.error_code,
                "category_name": h.category_name,
                "number_of_drawings": h.number_of_drawings,
                "number_of_repetitive_error": h.number_of_repetitive_error,
            }
            for h in rows
        ],
    }


@router.get("/history/repetitive-groups")
def list_repetitive_groups(
    rebuild: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    eff_profile = None if is_admin(user) else department_to_profile(user.department)
    groups = rebuild_similarity_groups(db, profile_key=eff_profile) if rebuild else get_similarity_summary(db, profile_key=eff_profile)
    if not is_admin(user):
        dept_low = (user.department or "").lower()
        groups = [
            g for g in groups
            if any((d or "").lower() == dept_low for d in g.get("disciplines", []))
        ]
    return groups


@router.post("/history/repetitive-groups/{group_id}/confirm")
def confirm_repetitive_group(
    group_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grp = db.query(SimilarityGroup).filter(SimilarityGroup.id == group_id).first()
    if not grp:
        raise HTTPException(status_code=404, detail="Similarity group not found.")
    assert_department_access(user, grp.discipline)
    grp.user_confirmed = True
    db.commit()
    return {"group_id": grp.id, "user_confirmed": True}


@router.get("/analytics/filters")
def get_analytics_filters(
    department: Optional[str] = Query(None),
    contract_number: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_dept = resolve_scoped_department(user, department)
    data = get_analytics_filter_options(db=db, department=scoped_dept, contract_number=contract_number)
    if not is_admin(user) and isinstance(data, dict) and "departments" in data:
        data["departments"] = [user.department]
    return data


@router.get("/analytics")
def get_analytics(
    scope: str = Query("approved"),
    project_id: Optional[int] = Query(None),
    contract_number: Optional[str] = Query(None),
    department: Optional[str] = Query(None),
    discipline: Optional[str] = Query(None),
    profile_key: Optional[str] = Query(None),
    category_name: Optional[str] = Query(None),
    designer: Optional[str] = Query(None),
    checker: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    datetime_from: Optional[str] = Query(None),
    datetime_to: Optional[str] = Query(None),
    recent_mode: Optional[str] = Query(None),
    document_id: Optional[int] = Query(None),
    document_ids: Optional[str] = Query(None),
    include_zero_categories: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_dept = resolve_scoped_department(user, department or discipline)
    eff_profile = profile_key if is_admin(user) else department_to_profile(user.department)
    parsed_doc_ids: Optional[list[int]] = None
    if document_ids:
        try:
            parsed_doc_ids = [int(x.strip()) for x in document_ids.split(",") if x.strip()]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid document_ids parameter.") from exc
    if not is_admin(user):
        if document_id is not None:
            d = db.query(Document).filter(Document.id == document_id).first()
            if d:
                assert_department_access(user, effective_doc_department(d))
        if parsed_doc_ids:
            for did in parsed_doc_ids:
                d = db.query(Document).filter(Document.id == did).first()
                if d:
                    assert_department_access(user, effective_doc_department(d))
    try:
        return compute_analytics(
            db=db,
            scope=scope,
            project_id=project_id,
            contract_number=contract_number,
            department=scoped_dept,
            discipline=scoped_dept,
            profile_key=eff_profile,
            category_name=category_name,
            designer=designer,
            checker=checker,
            date_from=date_from,
            date_to=date_to,
            datetime_from=datetime_from,
            datetime_to=datetime_to,
            recent_mode=recent_mode,
            document_id=document_id,
            document_ids=parsed_doc_ids,
            include_zero_categories=include_zero_categories,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/exports/preview")
def preview_export(
    payload: ExportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_dept = resolve_scoped_department(user, payload.department)
    eff_profile = payload.profile_key if is_admin(user) else department_to_profile(user.department)
    if not is_admin(user):
        check_ids = list(payload.document_ids or [])
        if payload.document_id is not None:
            check_ids.append(payload.document_id)
        for did in check_ids:
            d = db.query(Document).filter(Document.id == did).first()
            if d:
                assert_department_access(user, effective_doc_department(d))
    try:
        return preview_ucc_excel_export(
            db=db,
            export_format=payload.export_format,
            project_id=payload.project_id,
            document_id=payload.document_id,
            document_ids=payload.document_ids,
            department=scoped_dept,
            date_from=payload.date_from,
            date_to=payload.date_to,
            datetime_from=payload.datetime_from,
            datetime_to=payload.datetime_to,
            recent_mode=payload.recent_mode,
            category_name=payload.category_name,
            contract_number=payload.contract_number,
            include_ai_approved=payload.include_ai_approved,
            include_human_approved=payload.include_human_approved,
            tracker_overrides=payload.tracker_overrides.model_dump(exclude_none=True) if payload.tracker_overrides else None,
            profile_key=eff_profile,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/exports/generate")
def generate_export(
    payload: ExportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_dept = resolve_scoped_department(user, payload.department)
    eff_profile = payload.profile_key if is_admin(user) else department_to_profile(user.department)
    if not is_admin(user):
        check_ids = list(payload.document_ids or [])
        if payload.document_id is not None:
            check_ids.append(payload.document_id)
        for did in check_ids:
            d = db.query(Document).filter(Document.id == did).first()
            if d:
                assert_department_access(user, effective_doc_department(d))
    try:
        hist = generate_ucc_excel_export(
            db=db,
            export_format=payload.export_format,
            project_id=payload.project_id,
            document_id=payload.document_id,
            document_ids=payload.document_ids,
            department=scoped_dept,
            date_from=payload.date_from,
            date_to=payload.date_to,
            datetime_from=payload.datetime_from,
            datetime_to=payload.datetime_to,
            recent_mode=payload.recent_mode,
            category_name=payload.category_name,
            contract_number=payload.contract_number,
            include_ai_approved=payload.include_ai_approved,
            include_human_approved=payload.include_human_approved,
            tracker_overrides=payload.tracker_overrides.model_dump(exclude_none=True) if payload.tracker_overrides else None,
            profile_key=eff_profile,
        )
        hist.department = scoped_dept or "All Departments"
        db.commit()
        return {
            "id": hist.id,
            "file_name": hist.file_name,
            "export_format": hist.export_format,
            "record_count": hist.record_count,
            "department": hist.department,
            "download_url": f"/api/exports/{hist.id}/download",
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/exports/history")
def list_exports(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(ExportHistory)
    if not is_admin(user):
        q = q.filter(ExportHistory.department == user.department)
    rows = q.order_by(ExportHistory.id.desc()).limit(30).all()
    return [
        {
            "id": r.id,
            "project_id": r.project_id,
            "department": r.department or "",
            "export_format": r.export_format,
            "file_name": r.file_name,
            "record_count": r.record_count,
            "filters": json.loads(r.filters_json or "{}"),
            "download_url": f"/api/exports/{r.id}/download",
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.delete("/exports/{export_id}")
def delete_export(export_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rec = db.query(ExportHistory).filter(ExportHistory.id == export_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Export not found.")
    assert_department_access(user, rec.department)
    try:
        p = Path(rec.file_path)
        if p.exists():
            p.unlink()
    except Exception:
        pass
    db.delete(rec)
    db.commit()
    return {"deleted": export_id}


@router.get("/exports/{export_id}/download")
def download_export(export_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rec = db.query(ExportHistory).filter(ExportHistory.id == export_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Export not found.")
    assert_department_access(user, rec.department)
    p = Path(rec.file_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Exported Excel file missing on disk.")
    return FileResponse(
        p,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=rec.file_name,
    )


_DEFAULT_GEMINI_MODELS = [
    "gemini-3.6-flash",
    "gemini-2.5-flash",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-4-argon",
    "gemini-4-carbon",
    "gemini-4-hydrogen",
    "gemini-4-neon",
]
_DEPRECATED_MODELS = {"gemini-2.5-pro", "gemini-2.5-flash-lite"}


@router.get("/gemini-models")
def list_available_gemini_models(_admin: User = Depends(require_admin)):
    cfg = get_settings(override_env=True)
    current = (cfg.gemini_model or "").strip()
    ordered = list(_DEFAULT_GEMINI_MODELS)
    live_fetched = False
    if is_api_key_configured(cfg.gemini_api_key):
        try:
            from google import genai

            client = genai.Client(api_key=cfg.gemini_api_key)
            discovered: list[str] = []
            for m in client.models.list():
                raw_name = getattr(m, "name", "") or ""
                short_name = raw_name.replace("models/", "").strip()
                if "gemini" not in short_name.lower():
                    continue
                if any(skip in short_name.lower() for skip in ("embedding", "-image", "nano-banana", "pro-image")):
                    continue
                acts = getattr(m, "supported_actions", None) or getattr(m, "supported_generation_methods", None) or []
                if acts and "generateContent" not in acts:
                    continue
                if short_name in _DEPRECATED_MODELS and short_name != current:
                    continue
                discovered.append(short_name)
            if discovered:
                live_fetched = True
                # Keep recommended models first, then any newly available live models
                seen = set()
                merged = []
                for name in ordered + discovered:
                    if name in discovered and name not in seen:
                        merged.append(name)
                        seen.add(name)
                if merged:
                    ordered = merged
        except Exception:
            pass
    if current and current not in ordered:
        ordered.insert(0, current)
    return {"models": ordered, "live_fetched": live_fetched}


_SUPPORTED_AI_PROVIDERS = {"gemini", "openai", "anthropic", "openai_compatible"}

_API_KEY_FIELD_TO_ENV = {
    "gemini_api_key": "GEMINI_API_KEY",
    "openai_api_key": "OPENAI_API_KEY",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
    "custom_api_key": "CUSTOM_API_KEY",
}


@router.get("/settings")
def get_all_settings(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    cfg = get_settings(override_env=True)
    stored = {r.key: json.loads(r.value_json) for r in db.query(AppSetting).all()}
    active_provider = str(stored.get("ai_provider", cfg.ai_provider)).strip().lower()
    if active_provider not in _SUPPORTED_AI_PROVIDERS:
        active_provider = "gemini"
    return {
        "api_key_configured": is_api_key_configured(cfg.gemini_api_key),
        "api_key_masked": mask_api_key(cfg.gemini_api_key),
        "openai_api_key_configured": is_api_key_configured(cfg.openai_api_key),
        "openai_api_key_masked": mask_api_key(cfg.openai_api_key),
        "anthropic_api_key_configured": is_api_key_configured(cfg.anthropic_api_key),
        "anthropic_api_key_masked": mask_api_key(cfg.anthropic_api_key),
        "custom_api_key_configured": is_api_key_configured(cfg.custom_api_key),
        "custom_api_key_masked": mask_api_key(cfg.custom_api_key),
        "ai_provider": active_provider,
        "gemini_model": str(stored.get("gemini_model", cfg.gemini_model)).strip(),
        "openai_model": str(stored.get("openai_model", cfg.openai_model)).strip(),
        "anthropic_model": str(stored.get("anthropic_model", cfg.anthropic_model)).strip(),
        "custom_api_base_url": str(stored.get("custom_api_base_url", cfg.custom_api_base_url)).strip(),
        "custom_api_model": str(stored.get("custom_api_model", cfg.custom_api_model)).strip(),
        "auto_approval_threshold": stored.get("auto_approval_threshold", cfg.default_auto_approval_threshold),
        "discipline_thresholds": stored.get("discipline_thresholds", {}),
        "confidence_weights": stored.get("confidence_weights", {}),
        "scope_options": stored.get("scope_options", []),
        "cloud_consent_required": stored.get("cloud_consent_required", True),
        "retention_days": stored.get("retention_days", 90),
    }


@router.patch("/settings")
def update_settings(payload: SettingsUpdate, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    updates = payload.model_dump(exclude_none=True)
    if "ai_provider" in updates and isinstance(updates["ai_provider"], str):
        prov = updates["ai_provider"].strip().lower()
        if prov not in _SUPPORTED_AI_PROVIDERS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported AI provider '{prov}'. Expected one of: {', '.join(sorted(_SUPPORTED_AI_PROVIDERS))}.",
            )
        updates["ai_provider"] = prov
    for str_field in ("gemini_model", "openai_model", "anthropic_model", "custom_api_base_url", "custom_api_model"):
        if str_field in updates and isinstance(updates[str_field], str):
            updates[str_field] = updates[str_field].strip()
    for field_name, env_var in _API_KEY_FIELD_TO_ENV.items():
        new_key = updates.pop(field_name, None)
        if isinstance(new_key, str) and new_key.strip():
            update_env_api_key(new_key, env_var=env_var)
    for k, v in updates.items():
        row = db.query(AppSetting).filter(AppSetting.key == k).first()
        if row:
            row.value_json = json.dumps(v)
        else:
            db.add(AppSetting(key=k, value_json=json.dumps(v)))
    db.commit()
    return get_all_settings(_admin=_admin, db=db)


@router.post("/settings/cleanup-expired")
def cleanup_expired_documents(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    ret_row = db.query(AppSetting).filter(AppSetting.key == "retention_days").first()
    retention_days = int(json.loads(ret_row.value_json)) if ret_row else 90
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    docs = db.query(Document).all()
    deleted_files = 0
    for d in docs:
        created = d.created_at
        if created and created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created and created < cutoff:
            p = Path(d.stored_path)
            if p.exists():
                p.unlink(missing_ok=True)
                deleted_files += 1
            db.delete(d)
    db.commit()
    return {"retention_days": retention_days, "deleted_documents": deleted_files}
