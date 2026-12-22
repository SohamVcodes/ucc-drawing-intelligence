"""
Pydantic schemas for AI structured outputs, API requests, and API responses.
"""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


# ============================================================================
# AI Structured Extraction Schemas (Provider-Independent)
# ============================================================================

CANDIDATE_TYPES = Literal[
    "Genuine reviewer comment",
    "Review status/stamp",
    "Original drawing content",
    "Title or heading",
    "Legend or original engineering symbol",
    "Non-comment graphical markup",
    "Uncertain — human verification required",
]


class BoundingBoxSchema(BaseModel):
    """Normalized page coordinates [0.0..1.0] from top-left (x1, y1) to bottom-right (x2, y2)."""

    x1: float = Field(ge=0.0, le=1.0, default=0.0)
    y1: float = Field(ge=0.0, le=1.0, default=0.0)
    x2: float = Field(ge=0.0, le=1.0, default=0.0)
    y2: float = Field(ge=0.0, le=1.0, default=0.0)


class AICandidateExtraction(BaseModel):
    """Single candidate detected on an engineering drawing page."""

    candidate_type: CANDIDATE_TYPES = Field(
        description="Distinguish genuine reviewer comments from stamps, titles, legends, CAD content, or graphical-only markups."
    )
    is_genuine_comment: bool = Field(
        description="True ONLY if this is an actionable reviewer comment/instruction/observation. False for stamps, titles, legends, or original CAD content."
    )
    original_comment_transcription: str = Field(
        description="Exact verbatim reviewer text if written text exists. If graphical-only (e.g., strikethrough over TYP, added \" symbol, X mark) without written prose, describe the observed graphical markup concisely (e.g., 'TYP text crossed out (strikethrough)') without fabricating fake reviewer text."
    )
    normalized_interpretation: str = Field(
        description="Clear engineering interpretation of the comment and affected element. If graphical-only or unreadable, state so without inventing intent."
    )
    markup_type: str = Field(
        description="e.g., Manual handwritten comment, Digital text comment, Callout, Revision cloud, Highlighted text, Circled item, Cross mark (X), Tick mark, Arrow, Dimension correction, Leader note, Stamp, Strikethrough text, Replacement text, Added text, Deleted symbol, Hand sketch, Rectangular/square annotation box, Reviewer-drawn enclosure."
    )
    associated_engineering_symbol: str = Field(
        default="",
        description="Relevant symbol from drawing/legend if applicable (e.g., Fillet Weld, North Arrow, PSV, Guide Support). Leave empty if not applicable.",
    )
    drawing_element_referenced: str = Field(
        default="",
        description="Specific element referenced (e.g., Dimension, Weld symbol, Structural member, Section, Detail bubble, Grid line, Level, Note, Leader, Match line, BOM, Revision block, Layer).",
    )
    reviewer_name: str = Field(
        default="",
        description="Reviewer name or initials if visible (e.g., -MWR, JJD, BreKol). Empty if not visible.",
    )
    detected_colour: str = Field(
        default="",
        description="Dominant colour of the reviewer markup/highlight (e.g., Red, Blue, Green, Yellow, Orange, Cyan, Black, None).",
    )
    semantic_classification: Literal[
        "Actionable correction",
        "Removal instruction",
        "Informational note",
        "Checked / No action required",
        "Drafter comment",
        "Review status",
        "Original drawing content",
        "Uncertain markup",
    ] = Field(
        default="Actionable correction",
        description="Actionable vs non-actionable semantic classification combining colour, symbol, and text context.",
    )
    is_actionable_error: bool = Field(
        default=True,
        description="True ONLY for actionable error/correction/removal markups; False for Checked/Green no-action items, informational notes, stamps, or ordinary CAD content.",
    )
    error_category: str = Field(
        description="Best matching UCC Error Category name from the provided active category list."
    )
    error_code: Optional[int] = Field(
        default=None,
        description="Corresponding numeric UCC Error Code (1..17 or custom). Null if non-comment or unmapped.",
    )
    bbox: BoundingBoxSchema = Field(
        default_factory=BoundingBoxSchema,
        description="Normalized [0..1] bounding box enclosing the comment and/or its markup target.",
    )
    is_digital_annotation_match: bool = Field(
        default=False,
        description="True if this corresponds to one of the pre-extracted PyMuPDF digital annotations.",
    )
    handwriting_or_text_clarity: float = Field(
        ge=0.0, le=100.0, default=80.0,
        description="0-100 indicator of legibility of the original comment.",
    )
    association_clarity: float = Field(
        ge=0.0, le=100.0, default=80.0,
        description="0-100 indicator of how clearly text connects to an arrow/cloud/target (100 if standalone clear note).",
    )
    symbol_clarity: float = Field(
        ge=0.0, le=100.0, default=100.0,
        description="0-100 indicator of symbol interpretation reliability (100 if no special symbol involved).",
    )
    uncertainty_reason: str = Field(
        default="",
        description="Explicit reason if anything is ambiguous, unreadable, or uncertain.",
    )


class AIPageAnalysisResponse(BaseModel):
    """Structured JSON returned by the AI provider for a single drawing page."""

    detected_discipline: str = Field(
        description="Detected engineering discipline (e.g., Electrical Engineering, Piping Engineering, Pipe Support Engineering, Structural & Physical Design, System Engineering, GPD, Plakon, or Uncertain)."
    )
    discipline_confidence: float = Field(ge=0.0, le=100.0, default=80.0)
    drawing_number: str = Field(
        description="Verbatim drawing number from the title block. Use 'Not Visible' if absent/unreadable. Never fabricate."
    )
    drawing_title: str = Field(
        description="Verbatim drawing title from the title block. Use 'Not Visible' if absent/unreadable. Never fabricate."
    )
    revision: str = Field(
        default="",
        description="Revision identifier from the title block if clearly legible, else empty.",
    )
    candidates: list[AICandidateExtraction] = Field(default_factory=list)


# ============================================================================
# REST API Schemas
# ============================================================================

class ProjectCreate(BaseModel):
    project_date: str
    contract_number: str
    plant_name: str
    epod_wo_number: str
    scope_of_work: str = "2D Drawing"
    ucc_i_designer: str = ""
    ucc_i_checker: str = ""
    default_discipline: Optional[str] = None
    tracker_profile: Literal["GENERAL", "PIPE_SUPPORT", "GPD"] = "GENERAL"
    profile_confirmed: bool = True
    ecr_number: str = ""
    ucw_rating: Optional[float] = None
    colour_profile_id: Optional[int] = None
    notes: str = ""


class DocumentMetadataUpdate(BaseModel):
    confirmed_discipline: Optional[str] = None
    tracker_profile: Optional[Literal["GENERAL", "PIPE_SUPPORT", "GPD"]] = None
    profile_confirmed: Optional[bool] = None
    designer_override: Optional[str] = None
    checker_override: Optional[str] = None
    cloud_consent_confirmed: Optional[bool] = None
    folder_ecr_hint: Optional[str] = None
    ucw_rating: Optional[float] = None


class StartExtractionRequest(BaseModel):
    document_id: int
    page_start: int = 1
    page_end: Optional[int] = None
    cloud_consent_confirmed: bool = False
    provider: Optional[str] = None
    model_name: Optional[str] = None
    dpi: int = 0


class CandidateReviewUpdate(BaseModel):
    original_comment: Optional[str] = None
    normalized_interpretation: Optional[str] = None
    error_category_name: Optional[str] = None
    error_code: Optional[int] = None
    drawing_number: Optional[str] = None
    drawing_title: Optional[str] = None
    revision: Optional[str] = None
    engineering_discipline: Optional[str] = None
    markup_type: Optional[str] = None
    referenced_element: Optional[str] = None
    candidate_type: Optional[str] = None
    is_genuine_comment: Optional[bool] = None
    semantic_classification: Optional[str] = None
    is_actionable_error: Optional[bool] = None
    detected_colour: Optional[str] = None
    colour_interpreted_meaning: Optional[str] = None
    colour_convention_profile: Optional[str] = None
    action: Literal[
        "approve",
        "edit_save_pending",
        "edit_and_approve",
        "reject",
        "reopen",
        "mark_not_comment",
        "convert_to_actionable",
    ] = "edit_and_approve"
    reviewer: str = "Engineer"
    notes: str = ""


class BulkApproveRequest(BaseModel):
    candidate_ids: list[int]
    reviewer: str = "Engineer"


class MergeCandidatesRequest(BaseModel):
    primary_id: int
    duplicate_ids: list[int]
    reviewer: str = "Engineer"
    notes: str = ""


class PageMetadataUpdate(BaseModel):
    drawing_number: Optional[str] = None
    drawing_title: Optional[str] = None
    revision: Optional[str] = None
    cascade_to_candidates: bool = True
    reviewer: str = "Engineer"


class ManualCandidateCreate(BaseModel):
    project_id: int
    document_id: int
    page_number: int = 1
    drawing_number: str = "Not Visible"
    drawing_title: str = "Not Visible"
    engineering_discipline: str = "Unknown"
    original_comment: str
    normalized_interpretation: str = ""
    error_category_name: str
    error_code: Optional[int] = None
    reviewer_name: str = "Engineer"


class CategoryCreate(BaseModel):
    profile_key: Literal["GENERAL", "PIPE_SUPPORT", "GPD"] = "GENERAL"
    category_tier: Literal["broad", "specific"] = "specific"
    error_code: Optional[int] = None
    name: str
    description: str = ""
    examples: str = ""
    keywords: list[str] = Field(default_factory=list)
    discipline_mappings: list[str] = Field(default_factory=list)
    broad_classification_id: Optional[int] = None
    confidence_threshold_override: Optional[float] = None


class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    error_code: Optional[int] = None
    description: Optional[str] = None
    examples: Optional[str] = None
    keywords: Optional[list[str]] = None
    discipline_mappings: Optional[list[str]] = None
    broad_classification_id: Optional[int] = None
    confidence_threshold_override: Optional[float] = None
    is_active: Optional[bool] = None
    mapped_to_category_id: Optional[int] = None
    changed_by: str = "Administrator"


class SymbolCreate(BaseModel):
    discipline: str
    symbol_name: str
    meaning: str
    aliases: list[str] = Field(default_factory=list)
    legend_source: str = "User Reference"


class SymbolUpdate(BaseModel):
    discipline: Optional[str] = None
    symbol_name: Optional[str] = None
    meaning: Optional[str] = None
    aliases: Optional[list[str]] = None
    legend_source: Optional[str] = None
    is_active: Optional[bool] = None


class TrackerOverrides(BaseModel):
    project_date: Optional[str] = None
    contract_number: Optional[str] = None
    plant_name: Optional[str] = None
    epod_wo_number: Optional[str] = None
    scope_of_work: Optional[str] = None
    ucc_i_designer: Optional[str] = None
    ucc_i_checker: Optional[str] = None
    ecr_number: Optional[str] = None
    ucw_rating: Optional[float] = None


class ExportRequest(BaseModel):
    project_id: Optional[int] = None
    document_id: Optional[int] = None
    document_ids: Optional[list[int]] = None
    department: Optional[str] = None
    profile_key: Optional[Literal["GENERAL", "PIPE_SUPPORT", "GPD"]] = None
    export_format: Literal["detailed", "simple", "pending_draft", "pipe_support", "gpd"] = "detailed"
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    datetime_from: Optional[str] = None
    datetime_to: Optional[str] = None
    recent_mode: Optional[str] = None
    category_name: Optional[str] = None
    contract_number: Optional[str] = None
    include_ai_approved: bool = True
    include_human_approved: bool = True
    tracker_overrides: Optional[TrackerOverrides] = None


class ColourRuleCreate(BaseModel):
    colour_name: str
    meaning: str
    semantic_classification: str = "Actionable correction"
    requires_action: bool = True
    is_enabled: bool = True
    notes: str = ""


class ColourRuleUpdate(BaseModel):
    colour_name: Optional[str] = None
    meaning: Optional[str] = None
    semantic_classification: Optional[str] = None
    requires_action: Optional[bool] = None
    is_enabled: Optional[bool] = None
    notes: Optional[str] = None


class ColourProfileCreate(BaseModel):
    name: str
    description: str = ""
    priority_tier: Literal["project", "discipline", "reviewer", "reference"] = "project"
    scope_project_id: Optional[int] = None
    scope_discipline: Optional[str] = None
    scope_reviewer: Optional[str] = None
    rules: list[ColourRuleCreate] = Field(default_factory=list)


class CorrectiveActionCreate(BaseModel):
    profile_key: Literal["GENERAL", "PIPE_SUPPORT", "GPD"] = "PIPE_SUPPORT"
    error_code: Optional[int] = None
    category_name: str = ""
    error_description: str = ""
    frequency: Optional[int] = None
    responsible_lead: str = ""
    nomination: str = ""
    corrective_actions: str = ""
    urgency: Optional[int] = None
    impact: Optional[int] = None
    implementation_ease: Optional[int] = None
    completion_date: str = ""
    status: str = "Open"


class CorrectiveActionUpdate(BaseModel):
    responsible_lead: Optional[str] = None
    nomination: Optional[str] = None
    corrective_actions: Optional[str] = None
    urgency: Optional[int] = None
    impact: Optional[int] = None
    implementation_ease: Optional[int] = None
    completion_date: Optional[str] = None
    status: Optional[str] = None


class SettingsUpdate(BaseModel):
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    custom_api_key: Optional[str] = None
    auto_approval_threshold: Optional[float] = None
    discipline_thresholds: Optional[dict[str, float]] = None
    ai_provider: Optional[str] = None
    gemini_model: Optional[str] = None
    openai_model: Optional[str] = None
    anthropic_model: Optional[str] = None
    custom_api_base_url: Optional[str] = None
    custom_api_model: Optional[str] = None
    scope_options: Optional[list[str]] = None
    confidence_weights: Optional[dict[str, float]] = None
    cloud_consent_required: Optional[bool] = None
    retention_days: Optional[int] = None
