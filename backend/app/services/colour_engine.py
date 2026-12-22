"""
Markup Colour Convention Resolver, RGB/HSV Classifier, and Folder Metadata / Profile Detector.
Implements the 6-level Colour Interpretation Priority & Department Folder Metadata rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.models.db_models import AppSetting, MarkupColourProfile, MarkupColourRule, Project


def classify_pdf_rgb(rgb: Optional[tuple[float, ...]]) -> str:
    """Classify PyMuPDF [0..1] RGB tuple into canonical engineering markup colour families."""
    if not rgb or len(rgb) < 3:
        return ""
    r, g, b = float(rgb[0]), float(rgb[1]), float(rgb[2])
    # Skip pure white background strokes unless paired with explicit fill
    if r >= 0.94 and g >= 0.94 and b >= 0.94:
        return ""
    if r <= 0.12 and g <= 0.12 and b <= 0.12:
        return "Black"
    if r >= 0.65 and g >= 0.30 and g <= 0.72 and b <= 0.28:
        return "Orange"
    if r >= 0.50 and g <= 0.35 and b <= 0.35 and r > g * 1.4 and r > b * 1.4:
        return "Red"
    if r >= 0.65 and g >= 0.65 and b <= 0.35:
        return "Yellow"
    # Support both bright green and dark green (e.g., [0.0, 0.502, 0.0] used in PDF markup tools)
    if g >= 0.38 and r <= 0.62 and b <= 0.45 and g > r * 1.35 and g > b * 1.35:
        return "Green"
    if b >= 0.50 and g >= 0.50 and r <= 0.55:
        return "Cyan"
    if b >= 0.42 and r <= 0.38 and g <= 0.55 and b > r * 1.35 and b > g * 1.15:
        return "Blue"
    return "Other"


def detect_annotation_colour(stroke: Optional[tuple[float, ...]], fill: Optional[tuple[float, ...]]) -> tuple[str, dict]:
    """Return canonical colour name + raw RGB metadata from PyMuPDF stroke/fill."""
    s_col = classify_pdf_rgb(stroke)
    f_col = classify_pdf_rgb(fill)
    chosen = s_col or f_col
    if s_col == "Black" and f_col and f_col != "Black":
        chosen = f_col
    meta = {
        "stroke": [round(float(x), 3) for x in stroke] if stroke else None,
        "fill": [round(float(x), 3) for x in fill] if fill else None,
    }
    return chosen, meta


def classify_hsv_colour_name(h_val: float, s_val: float, v_val: float) -> str:
    """Classify OpenCV HSV (H in 0..180, S/V in 0..255) into canonical colour name."""
    if s_val < 40 or v_val < 40:
        return ""
    if h_val <= 9 or h_val >= 168:
        return "Red"
    if 10 <= h_val <= 22:
        return "Orange"
    if 23 <= h_val <= 36:
        return "Yellow"
    if 37 <= h_val <= 85:
        return "Green"
    if 86 <= h_val <= 102:
        return "Cyan"
    if 103 <= h_val <= 135:
        return "Blue"
    return "Other"


@dataclass
class ColourResolution:
    colour_name: str
    meaning: str
    semantic_classification: str
    requires_action: bool
    profile_name: str
    priority_source: str
    conflict_detected: bool = False
    conflict_reason: str = ""


def resolve_markup_colour_convention(
    db: Session,
    colour_name: str,
    project_id: Optional[int] = None,
    discipline: Optional[str] = None,
    reviewer_name: Optional[str] = None,
    drawing_legend_hint: Optional[dict] = None,
) -> ColourResolution:
    """
    Resolve colour interpretation using strict 6-level priority:
    1. Explicit project-specific conventions
    2. Approved UCC discipline-specific conventions (incl. UCC confirmed default)
    3. Drawing-specific markup legends
    4. Approved reviewer-specific conventions
    5. General engineering markup reference
    6. Gemini contextual interpretation (unmapped / fallback)
    """
    col = (colour_name or "").strip()
    if not col:
        return ColourResolution(
            colour_name="",
            meaning="No colour detected",
            semantic_classification="Actionable correction",
            requires_action=True,
            profile_name="",
            priority_source="Gemini contextual interpretation",
        )

    enabled_row = db.query(AppSetting).filter(AppSetting.key == "colour_classification_enabled").first()
    if enabled_row and enabled_row.value_json.strip().lower() == "false":
        return ColourResolution(
            colour_name=col,
            meaning="Colour classification disabled (contextual AI only)",
            semantic_classification="Actionable correction",
            requires_action=True,
            profile_name="Disabled",
            priority_source="Gemini contextual interpretation",
        )

    col_low = col.lower()
    # Treat Cyan/Lime-Green variants thoughtfully only if no direct rule matches
    profiles = db.query(MarkupColourProfile).filter(MarkupColourProfile.is_active == True).all()  # noqa: E712

    proj_explicit_id: Optional[int] = None
    if project_id is not None:
        proj = db.query(Project).filter(Project.id == project_id).first()
        if proj:
            proj_explicit_id = proj.colour_profile_id

    def _matching_rules(prof: MarkupColourProfile) -> list[MarkupColourRule]:
        return [
            r
            for r in prof.rules
            if r.is_enabled and r.colour_name.strip().lower() == col_low
        ]

    # Build ordered priority buckets
    buckets: list[tuple[str, list[tuple[MarkupColourProfile, MarkupColourRule]]]] = [
        ("1. Project-specific convention", []),
        ("2. Approved UCC discipline convention", []),
        ("3. Drawing-specific markup legend", []),
        ("4. Reviewer-specific convention", []),
        ("5. General engineering reference", []),
    ]

    for prof in profiles:
        rules = _matching_rules(prof)
        if not rules:
            continue
        if prof.priority_tier == "project" and (
            (project_id is not None and prof.scope_project_id == project_id) or proj_explicit_id == prof.id
        ):
            for r in rules:
                buckets[0][1].append((prof, r))
        elif proj_explicit_id == prof.id:
            for r in rules:
                buckets[0][1].append((prof, r))
        elif prof.priority_tier == "discipline" and (
            (discipline and prof.scope_discipline and prof.scope_discipline.lower() == discipline.lower())
            or (prof.scope_discipline is None and prof.is_default_ucc)
        ):
            for r in rules:
                buckets[1][1].append((prof, r))
        elif (
            prof.priority_tier == "reviewer"
            and reviewer_name
            and prof.scope_reviewer
            and prof.scope_reviewer.strip().lower() in reviewer_name.strip().lower()
        ):
            for r in rules:
                buckets[3][1].append((prof, r))
        elif prof.priority_tier == "reference":
            for r in rules:
                buckets[4][1].append((prof, r))

    if drawing_legend_hint and drawing_legend_hint.get("colour", "").lower() == col_low:
        return ColourResolution(
            colour_name=col,
            meaning=drawing_legend_hint.get("meaning", "Drawing legend rule"),
            semantic_classification=drawing_legend_hint.get("semantic_classification", "Uncertain markup"),
            requires_action=bool(drawing_legend_hint.get("requires_action", True)),
            profile_name="Drawing Legend",
            priority_source="3. Drawing-specific markup legend",
        )

    for source_label, matches in buckets:
        if not matches:
            continue
        # Detect conflicting conventions at same priority level
        action_flags = {r.requires_action for _, r in matches}
        if len(action_flags) > 1:
            names = ", ".join(sorted({p.name for p, _ in matches}))
            return ColourResolution(
                colour_name=col,
                meaning=f"Conflicting colour conventions ({names})",
                semantic_classification="Uncertain markup",
                requires_action=True,
                profile_name=names,
                priority_source=source_label,
                conflict_detected=True,
                conflict_reason=f"Conflicting active colour rules for '{col}' across profiles: {names}.",
            )
        prof, rule = matches[0]
        return ColourResolution(
            colour_name=col,
            meaning=rule.meaning,
            semantic_classification=rule.semantic_classification,
            requires_action=bool(rule.requires_action),
            profile_name=prof.name,
            priority_source=source_label,
        )

    return ColourResolution(
        colour_name=col,
        meaning="Unconfigured colour (context-dependent)",
        semantic_classification="Uncertain markup",
        requires_action=True,
        profile_name="Unconfigured",
        priority_source="6. Gemini contextual interpretation",
    )


def parse_folder_metadata_and_profile(
    relative_path: str,
    file_name: str,
    detected_discipline: str = "Unknown",
) -> dict:
    """
    Extract Contract #, Work Order #, Date, ECR # and suggest Tracker Profile
    from preserved nested folder hierarchies without conflating ECR with Contract #.
    """
    parts = [p for p in Path(relative_path.replace("\\", "/")).parts if p and p != "."]
    folder_parts = parts[:-1] if len(parts) > 1 else []
    full_lower = relative_path.lower()

    contract_hint = ""
    wo_hint = ""
    ecr_hint = ""
    date_hint = ""

    for seg in folder_parts:
        s = seg.strip()
        if re.fullmatch(r"\d{5}-\d{2}", s) and not contract_hint:
            contract_hint = s
        elif re.match(r"^WO#?(\d{2}-\d{3})$", s, re.IGNORECASE):
            m = re.match(r"^WO#?(\d{2}-\d{3})$", s, re.IGNORECASE)
            if m:
                wo_hint = f"E481-{m.group(1)}"
        elif re.match(r"^E\d{3}-\d{2}-\d{3}$", s, re.IGNORECASE):
            wo_hint = s.upper()
        elif re.match(r"^\d{4}-\d{2}-\d{2}", s):
            date_hint = s[:10]
        elif re.fullmatch(r"\d{6,7}", s) and not ecr_hint:
            ecr_hint = s

    suggested_profile = "GENERAL"
    if "pipe support" in full_lower or detected_discipline == "Pipe Support Engineering":
        suggested_profile = "PIPE_SUPPORT"
    elif "gpd" in full_lower or detected_discipline == "GPD" or (ecr_hint and not contract_hint):
        suggested_profile = "GPD"

    return {
        "source_folder_path": "/".join(folder_parts),
        "folder_contract_hint": contract_hint,
        "folder_wo_hint": wo_hint,
        "folder_ecr_hint": ecr_hint,
        "folder_date_hint": date_hint,
        "suggested_profile": suggested_profile,
    }
