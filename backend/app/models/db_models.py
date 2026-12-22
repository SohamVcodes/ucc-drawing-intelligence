"""
SQLAlchemy ORM entities for the UCC Intelligent Drawing Comments Extraction & Analysis platform.
Supports full auditability, category versioning, similarity grouping, confidence scoring,
historical feedback memory, job control, and API usage/cost tracking.
"""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from backend.app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EngineeringDiscipline(Base):
    __tablename__ = "engineering_disciplines"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)
    folder_name = Column(String(120), nullable=True)
    description = Column(Text, default="")
    symbol_guidance = Column(Text, default="")


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    project_date = Column(String(32), nullable=False)
    contract_number = Column(String(120), nullable=False, index=True)
    plant_name = Column(String(200), nullable=False)
    epod_wo_number = Column(String(120), nullable=False)
    scope_of_work = Column(String(80), nullable=False, default="2D Drawing")
    ucc_i_designer = Column(String(120), nullable=False, default="")
    ucc_i_checker = Column(String(120), nullable=False, default="")
    default_discipline = Column(String(120), nullable=True)
    tracker_profile = Column(String(32), default="GENERAL", index=True)  # GENERAL | PIPE_SUPPORT | GPD
    profile_confirmed = Column(Boolean, default=True)
    ecr_number = Column(String(80), default="")
    ucw_rating = Column(Float, nullable=True)
    colour_profile_id = Column(Integer, nullable=True)
    notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    documents = relationship("Document", back_populates="project", cascade="all, delete-orphan")
    candidates = relationship("ExtractedCandidate", back_populates="project", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name = Column(String(255), nullable=False)
    original_path = Column(String(500), default="")
    stored_path = Column(String(500), nullable=False)
    file_ext = Column(String(16), nullable=False)
    file_size_bytes = Column(Integer, default=0)
    page_count = Column(Integer, default=1)
    detected_discipline = Column(String(120), default="Unknown")
    confirmed_discipline = Column(String(120), nullable=True)
    tracker_profile = Column(String(32), nullable=True, index=True)  # GENERAL | PIPE_SUPPORT | GPD
    suggested_profile = Column(String(32), nullable=True)
    profile_confirmed = Column(Boolean, default=False)
    source_folder_path = Column(String(500), default="")
    folder_contract_hint = Column(String(80), default="")
    folder_wo_hint = Column(String(80), default="")
    folder_ecr_hint = Column(String(80), default="")
    folder_date_hint = Column(String(40), default="")
    ucw_rating = Column(Float, nullable=True)
    designer_override = Column(String(120), nullable=True)
    checker_override = Column(String(120), nullable=True)
    processing_status = Column(String(40), default="Uploaded")
    cloud_consent_confirmed = Column(Boolean, default=False)
    uploaded_by_user_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    project = relationship("Project", back_populates="documents")
    pages = relationship("DrawingPage", back_populates="document", cascade="all, delete-orphan")
    candidates = relationship("ExtractedCandidate", back_populates="document", cascade="all, delete-orphan")


class DrawingPage(Base):
    __tablename__ = "drawing_pages"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number = Column(Integer, nullable=False)
    width_pt = Column(Float, default=0.0)
    height_pt = Column(Float, default=0.0)
    paper_size = Column(String(64), default="Unknown")
    orientation = Column(String(32), default="Landscape")
    is_scanned = Column(Boolean, default=False)
    text_length = Column(Integer, default=0)
    digital_annot_count = Column(Integer, default=0)
    drawing_number = Column(String(120), default="Not Visible")
    drawing_title = Column(String(300), default="Not Visible")
    revision = Column(String(40), default="")
    detected_discipline = Column(String(120), default="Unknown")
    render_image_path = Column(String(500), default="")
    page_status = Column(String(40), default="Pending")

    document = relationship("Document", back_populates="pages")
    candidates = relationship("ExtractedCandidate", back_populates="page", cascade="all, delete-orphan")


class BroadClassification(Base):
    __tablename__ = "broad_classifications"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)
    description = Column(Text, default="")
    examples = Column(Text, default="")


class ErrorCategory(Base):
    __tablename__ = "error_categories"

    id = Column(Integer, primary_key=True, index=True)  # Stable internal ID
    profile_key = Column(String(32), default="GENERAL", index=True)  # GENERAL | PIPE_SUPPORT | GPD
    category_uid = Column(String(64), nullable=True, index=True)  # e.g. GENERAL:3, PIPE_SUPPORT:3, GPD:3
    category_tier = Column(String(24), default="specific")  # broad | specific
    error_code = Column(Integer, nullable=True, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="")
    examples = Column(Text, default="")
    keywords_json = Column(Text, default="[]")
    discipline_mappings_json = Column(Text, default="[]")
    broad_classification_id = Column(Integer, ForeignKey("broad_classifications.id"), nullable=True)
    confidence_threshold_override = Column(Float, nullable=True)
    is_active = Column(Boolean, default=True)
    version = Column(Integer, default=1)
    mapped_to_category_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class CategoryAuditLog(Base):
    __tablename__ = "category_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    category_id = Column(Integer, ForeignKey("error_categories.id", ondelete="CASCADE"), nullable=False)
    action = Column(String(50), nullable=False)
    old_value_json = Column(Text, default="{}")
    new_value_json = Column(Text, default="{}")
    changed_by = Column(String(120), default="Administrator")
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class SymbolReference(Base):
    __tablename__ = "symbol_references"

    id = Column(Integer, primary_key=True, index=True)
    discipline = Column(String(120), nullable=False, index=True)
    symbol_name = Column(String(160), nullable=False)
    meaning = Column(Text, nullable=False)
    aliases_json = Column(Text, default="[]")
    legend_source = Column(String(255), default="UCC Standard")
    image_path = Column(String(500), default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class ReferenceDocument(Base):
    __tablename__ = "reference_documents"

    id = Column(Integer, primary_key=True, index=True)
    discipline = Column(String(120), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    doc_type = Column(String(64), default="Symbol Legend")  # Symbol Legend | Engineering Reference | Terminology
    file_name = Column(String(255), nullable=False)
    stored_path = Column(String(500), nullable=False)
    notes = Column(Text, default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class SimilarityGroup(Base):
    __tablename__ = "similarity_groups"

    id = Column(Integer, primary_key=True, index=True)
    group_name = Column(String(255), nullable=False)
    canonical_description = Column(Text, nullable=False)
    profile_key = Column(String(32), default="GENERAL", index=True)
    ecr_number = Column(String(80), default="")
    discipline = Column(String(120), default="General")
    error_code = Column(Integer, nullable=True)
    category_name = Column(String(200), default="")
    repetition_scope = Column(String(80), default="Across Drawings")
    user_confirmed = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class ExtractedCandidate(Base):
    __tablename__ = "extracted_candidates"

    id = Column(Integer, primary_key=True, index=True)
    candidate_uid = Column(String(64), unique=True, nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_id = Column(Integer, ForeignKey("drawing_pages.id", ondelete="SET NULL"), nullable=True)
    page_number = Column(Integer, nullable=False, default=1)

    engineering_discipline = Column(String(120), default="Unknown")
    profile_key = Column(String(32), default="GENERAL", index=True)
    ecr_number = Column(String(80), default="")
    ucw_rating = Column(Float, nullable=True)
    scope_of_work = Column(String(80), default="")
    drawing_number = Column(String(120), default="Not Visible")
    drawing_title = Column(String(300), default="Not Visible")
    revision = Column(String(40), default="")

    candidate_type = Column(String(80), default="Genuine reviewer comment")
    is_genuine_comment = Column(Boolean, default=True)
    semantic_classification = Column(String(64), default="Actionable correction", index=True)
    is_actionable_error = Column(Boolean, default=True)
    detected_colour = Column(String(40), default="", index=True)
    colour_rgb_json = Column(Text, default="{}")
    colour_interpreted_meaning = Column(String(120), default="")
    colour_convention_profile = Column(String(120), default="")
    colour_priority_source = Column(String(80), default="")
    original_comment = Column(Text, nullable=False)
    normalized_interpretation = Column(Text, default="")
    markup_type = Column(String(80), default="Unknown")
    associated_symbol = Column(String(160), default="")
    referenced_element = Column(String(160), default="")
    reviewer_name = Column(String(120), default="")

    category_id = Column(Integer, ForeignKey("error_categories.id", ondelete="SET NULL"), nullable=True)
    error_category_name = Column(String(200), default="4. Notes")
    error_code = Column(Integer, nullable=True)

    # Normalized [0..1] bounding box coordinates relative to page
    bbox_x1 = Column(Float, default=0.0)
    bbox_y1 = Column(Float, default=0.0)
    bbox_x2 = Column(Float, default=0.0)
    bbox_y2 = Column(Float, default=0.0)

    confidence_components_json = Column(Text, default="{}")
    overall_confidence = Column(Float, default=0.0)

    # 7 states: AI Approved, Pending Review, Human Approved,
    # Human Modified - Pending Approval, Human Modified - Approved, Rejected, Reopened - Pending Review
    approval_status = Column(String(64), default="Pending Review", index=True)
    review_required = Column(Boolean, default=True)
    uncertainty_reason = Column(Text, default="")
    source_type = Column(String(80), default="Gemini Multimodal")

    ai_prediction_json = Column(Text, default="{}")
    similarity_group_id = Column(Integer, ForeignKey("similarity_groups.id", ondelete="SET NULL"), nullable=True)
    duplicate_of_id = Column(Integer, nullable=True)

    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    project = relationship("Project", back_populates="candidates")
    document = relationship("Document", back_populates="candidates")
    page = relationship("DrawingPage", back_populates="candidates")
    review_events = relationship("ReviewEvent", back_populates="candidate", cascade="all, delete-orphan")


class ReviewEvent(Base):
    __tablename__ = "review_events"

    id = Column(Integer, primary_key=True, index=True)
    candidate_id = Column(Integer, ForeignKey("extracted_candidates.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(64), nullable=False)
    previous_status = Column(String(64), default="")
    new_status = Column(String(64), default="")
    previous_payload_json = Column(Text, default="{}")
    new_payload_json = Column(Text, default="{}")
    reviewer = Column(String(120), default="Engineer")
    notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    candidate = relationship("ExtractedCandidate", back_populates="review_events")


class HistoricalExample(Base):
    __tablename__ = "historical_examples"

    id = Column(Integer, primary_key=True, index=True)
    profile_key = Column(String(32), default="GENERAL", index=True)
    source_sheet = Column(String(80), default="Human Approved")
    contract_number = Column(String(120), default="")
    project_name = Column(String(200), default="")
    epod_wo = Column(String(120), default="")
    ecr_number = Column(String(80), default="")
    ucw_rating = Column(Float, nullable=True)
    scope_of_work = Column(String(80), default="")
    designer = Column(String(120), default="")
    checker = Column(String(120), default="")
    discipline = Column(String(120), default="Pipe Support Engineering")
    markup_colour = Column(String(40), default="")
    annotation_type = Column(String(80), default="")
    referenced_element = Column(String(160), default="")
    colour_context = Column(Text, default="")
    original_comment = Column(Text, nullable=False)
    normalized_comment = Column(Text, default="")
    error_code = Column(Integer, nullable=True)
    category_name = Column(String(200), default="")
    category_id = Column(Integer, ForeignKey("error_categories.id", ondelete="SET NULL"), nullable=True)
    raw_category_label = Column(String(200), default="")
    mapping_confirmed = Column(Boolean, default=True)
    feedback_kind = Column(String(40), default="historical")
    ai_original_category = Column(String(200), default="")
    ai_original_interpretation = Column(Text, default="")
    confidence_score = Column(Float, nullable=True)
    evidence_crop_path = Column(String(500), default="")
    number_of_drawings = Column(Integer, nullable=True)
    number_of_repetitive_error = Column(Integer, nullable=True)
    source_candidate_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_uid = Column(String(64), unique=True, nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(40), default="gemini")
    model_name = Column(String(120), default="gemini-3.5-flash")
    page_start = Column(Integer, default=1)
    page_end = Column(Integer, default=1)
    total_pages = Column(Integer, default=1)
    processed_pages = Column(Integer, default=0)
    status = Column(String(40), default="queued")
    failed_pages_json = Column(Text, default="[]")
    stats_json = Column(Text, default="{}")
    error_message = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ApiUsageLog(Base):
    __tablename__ = "api_usage_logs"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    page_number = Column(Integer, default=1)
    provider = Column(String(40), default="gemini")
    model_name = Column(String(120), default="gemini-3.5-flash")
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    estimated_cost_usd = Column(Float, default=0.0)
    cached_hit = Column(Boolean, default=False)
    latency_ms = Column(Integer, default=0)
    status = Column(String(40), default="success")
    error_detail = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class ResponseCache(Base):
    __tablename__ = "response_cache"

    id = Column(Integer, primary_key=True, index=True)
    cache_key = Column(String(128), unique=True, nullable=False, index=True)
    provider = Column(String(40), nullable=False)
    model_name = Column(String(120), nullable=False)
    response_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class ExportHistory(Base):
    __tablename__ = "export_history"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    department = Column(String(120), default="", index=True)
    export_format = Column(String(40), nullable=False)  # detailed | simple | pending_draft
    file_name = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    record_count = Column(Integer, default=0)
    filters_json = Column(Text, default="{}")
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String(120), primary_key=True)
    value_json = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class CorrectiveActionItem(Base):
    __tablename__ = "corrective_actions"

    id = Column(Integer, primary_key=True, index=True)
    profile_key = Column(String(32), default="PIPE_SUPPORT", index=True)  # PIPE_SUPPORT | GPD | GENERAL
    error_code = Column(Integer, nullable=True, index=True)
    category_name = Column(String(200), default="")
    error_description = Column(Text, default="")
    frequency = Column(Integer, nullable=True)
    responsible_lead = Column(String(120), default="")
    nomination = Column(String(120), default="")
    corrective_actions = Column(Text, default="")
    urgency = Column(Integer, nullable=True)
    impact = Column(Integer, nullable=True)
    implementation_ease = Column(Integer, nullable=True)
    totals = Column(Integer, nullable=True)
    completion_date = Column(String(40), default="")
    status = Column(String(40), default="Open")
    source_sheet = Column(String(80), default="Manual")
    is_historical_reference = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class MarkupColourProfile(Base):
    __tablename__ = "markup_colour_profiles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)
    description = Column(Text, default="")
    priority_tier = Column(String(32), default="discipline")  # project | discipline | reviewer | reference
    scope_project_id = Column(Integer, nullable=True)
    scope_discipline = Column(String(120), nullable=True)
    scope_reviewer = Column(String(120), nullable=True)
    is_default_ucc = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    rules = relationship("MarkupColourRule", back_populates="profile", cascade="all, delete-orphan")


class MarkupColourRule(Base):
    __tablename__ = "markup_colour_rules"

    id = Column(Integer, primary_key=True, index=True)
    profile_id = Column(Integer, ForeignKey("markup_colour_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    colour_name = Column(String(40), nullable=False)
    meaning = Column(String(160), nullable=False)
    semantic_classification = Column(String(64), default="Actionable correction")
    requires_action = Column(Boolean, default=True)
    is_enabled = Column(Boolean, default=True)
    notes = Column(Text, default="")
    hsv_ranges_json = Column(Text, default="{}")
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    profile = relationship("MarkupColourProfile", back_populates="rules")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(24), nullable=False, default="member", index=True)  # member | admin
    department = Column(String(120), nullable=True, index=True)  # exact 7 dept names for member; None for admin
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    sessions = relationship("UserSession", back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    user = relationship("User", back_populates="sessions")


class DepartmentJoinCode(Base):
    __tablename__ = "department_join_codes"

    id = Column(Integer, primary_key=True, index=True)
    department = Column(String(120), unique=True, nullable=False, index=True)
    code_hash = Column(String(255), nullable=False)
    code_preview = Column(String(32), default="")  # e.g. "AB...9F" masked preview only
    updated_by = Column(String(120), default="System")
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
