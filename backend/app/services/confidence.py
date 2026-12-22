"""
Multi-component confidence scoring and mandatory safety gates (Part 9).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from backend.app.schemas.schemas import AICandidateExtraction


@dataclass
class ConfidenceEvaluation:
    overall_score: float
    components: dict[str, Optional[float]]
    eligible_for_auto_approval: bool
    approval_status: str
    review_required: bool
    safety_gate_reasons: list[str]


def evaluate_candidate_confidence(
    candidate: AICandidateExtraction,
    drawing_number: str,
    matched_category: Optional[dict],
    is_digital_exact: bool,
    has_colored_markup_evidence: bool,
    historical_similarity_score: float,
    is_duplicate_unresolved: bool,
    threshold: float = 90.0,
    weights: Optional[dict[str, float]] = None,
    colour_conflict: bool = False,
    colour_conflict_reason: str = "",
) -> ConfidenceEvaluation:
    w = weights or {
        "genuine_detection": 0.25,
        "transcription": 0.25,
        "classification": 0.20,
        "discipline_symbol": 0.15,
        "element_association": 0.15,
    }

    markup_low_for_score = (candidate.markup_type or "").lower()
    has_structural_markup = any(
        k in markup_low_for_score
        for k in ("callout", "arrow", "leader", "box", "enclosure", "cloud", "circle", "strikethrough", "replacement", "cross")
    )
    has_strong_visual_or_context = (
        has_colored_markup_evidence
        or has_structural_markup
        or (candidate.association_clarity >= 85.0 and candidate.handwriting_or_text_clarity >= 80.0)
    )
    if not candidate.is_genuine_comment or candidate.candidate_type != "Genuine reviewer comment":
        genuine_score = 35.0
    elif is_digital_exact:
        genuine_score = 96.0
    elif has_strong_visual_or_context:
        genuine_score = 92.0
    else:
        genuine_score = 86.0

    raw_text = candidate.original_comment_transcription.strip()
    if "[UNREADABLE" in raw_text.upper():
        transcription_score = min(40.0, candidate.handwriting_or_text_clarity)
    elif is_digital_exact:
        transcription_score = 99.0
    else:
        transcription_score = float(candidate.handwriting_or_text_clarity)

    if matched_category is None:
        classification_score = 55.0
    else:
        kw_list = [k.lower() for k in matched_category.get("keywords", [])]
        lower_txt = f"{raw_text} {candidate.normalized_interpretation}".lower()
        kw_hit = any(kw in lower_txt for kw in kw_list if kw)
        classification_score = 86.0
        if kw_hit:
            classification_score += 7.0
        if historical_similarity_score >= 75.0:
            classification_score += 5.0
        classification_score = min(98.0, classification_score)

    has_symbol = bool(candidate.associated_engineering_symbol.strip())
    discipline_symbol_score: Optional[float] = float(candidate.symbol_clarity) if has_symbol else None

    has_element_assoc = bool(candidate.drawing_element_referenced.strip())
    element_assoc_score: Optional[float] = float(candidate.association_clarity) if has_element_assoc else None

    component_map: dict[str, Optional[float]] = {
        "genuine_detection": round(genuine_score, 1),
        "transcription": round(transcription_score, 1),
        "classification": round(classification_score, 1),
        "discipline_symbol": round(discipline_symbol_score, 1) if discipline_symbol_score is not None else None,
        "element_association": round(element_assoc_score, 1) if element_assoc_score is not None else None,
    }

    weighted_sum = 0.0
    active_weight_total = 0.0
    for key, val in component_map.items():
        if val is not None:
            wt = float(w.get(key, 0.2))
            weighted_sum += val * wt
            active_weight_total += wt

    overall = round(weighted_sum / active_weight_total, 1) if active_weight_total > 0 else 0.0

    gates: list[str] = []
    if candidate.candidate_type != "Genuine reviewer comment" or not candidate.is_genuine_comment:
        gates.append(f"Candidate type is '{candidate.candidate_type}' (non-comment / uncertain).")
    if "[UNREADABLE" in raw_text.upper() or candidate.handwriting_or_text_clarity < 75.0:
        gates.append("Handwriting or text transcription is ambiguous / partially unreadable.")
    if not drawing_number or drawing_number.strip().lower() in {"not visible", "unknown", "n/a"}:
        gates.append("Drawing number from title block is missing or not visible.")
    if has_symbol and (discipline_symbol_score is not None and discipline_symbol_score < 75.0):
        gates.append("Associated engineering symbol interpretation requires confirmation.")
    if has_element_assoc and (element_assoc_score is not None and element_assoc_score < 75.0):
        gates.append("Comment-to-drawing-element arrow/cloud association is uncertain.")
    if candidate.uncertainty_reason.strip():
        gates.append(f"AI uncertainty flagged: {candidate.uncertainty_reason.strip()}")
    if is_duplicate_unresolved:
        gates.append("Potential duplicate candidate needs verification.")
    if matched_category is None:
        gates.append("Error category could not be mapped to an active UCC code.")
    # Prevent ambiguous graphical-only markups (strikethroughs, circles, sketches, enclosures without explicit written prose)
    # from bypassing human review when visual association or historical precedent isn't decisive
    markup_low = (candidate.markup_type or "").lower()
    has_flanking_x = raw_text.upper().startswith("X ") and raw_text.upper().endswith(" X")
    is_graphical_only = (
        any(k in markup_low for k in ("strikethrough", "circled", "circle", "cloud", "sketch", "cross", "enclosure", "box"))
        or has_flanking_x
    ) and not is_digital_exact
    if is_graphical_only and (
        has_flanking_x
        or (element_assoc_score is not None and element_assoc_score < 88.0)
        or (historical_similarity_score < 60.0 and candidate.handwriting_or_text_clarity < 90.0)
    ):
        gates.append("Graphical markup interpretation/association requires human verification.")
    if colour_conflict:
        gates.append(colour_conflict_reason or "Conflicting colour conventions apply; human verification required.")
    if getattr(candidate, "semantic_classification", "") == "Uncertain markup":
        gates.append("Markup semantic/colour intent is uncertain; human verification required.")
    if not getattr(candidate, "is_actionable_error", True) and getattr(candidate, "semantic_classification", "") in (
        "Informational note",
        "Drafter comment",
    ):
        gates.append(f"Classified as non-actionable '{candidate.semantic_classification}'; confirm if corrective error action is needed.")

    eligible = (overall >= threshold) and (len(gates) == 0) and getattr(candidate, "is_actionable_error", True)

    sem_cls = getattr(candidate, "semantic_classification", "Actionable correction")
    if (
        candidate.candidate_type
        in (
            "Original drawing content",
            "Title or heading",
            "Legend or original engineering symbol",
            "Review status/stamp",
        )
        and not candidate.is_genuine_comment
    ) or sem_cls in ("Checked / No action required", "Review status", "Original drawing content"):
        status = "Rejected"
        review_req = False
    elif eligible:
        status = "AI Approved"
        review_req = False
    else:
        status = "Pending Review"
        review_req = True

    return ConfidenceEvaluation(
        overall_score=overall,
        components=component_map,
        eligible_for_auto_approval=eligible,
        approval_status=status,
        review_required=review_req,
        safety_gate_reasons=gates,
    )
