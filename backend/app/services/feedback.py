"""
Application-level historical learning & Excel historical dataset importer (Part 10).
"""

from __future__ import annotations

import json
from typing import Optional
import openpyxl
from rapidfuzz import fuzz
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.core.config import GPD_TEMPLATE_PATH, PIPE_SUPPORT_TEMPLATE_PATH, TEMPLATE_PATH
from backend.app.models.db_models import (
    CorrectiveActionItem,
    ErrorCategory,
    ExtractedCandidate,
    HistoricalExample,
    ReviewEvent,
)

APPROVED_STATES = {"AI Approved", "Human Approved", "Human Modified - Approved"}
PENDING_STATES = {"Pending Review", "Human Modified - Pending Approval", "Reopened - Pending Review"}


def retrieve_similar_historical_examples(
    db: Session,
    query_text: str,
    discipline: Optional[str] = None,
    profile_key: Optional[str] = None,
    scope_of_work: Optional[str] = None,
    markup_type: Optional[str] = None,
    referenced_element: Optional[str] = None,
    top_k: int = 5,
    min_score: float = 40.0,
) -> list[dict]:
    q = db.query(HistoricalExample).filter(HistoricalExample.mapping_confirmed == True)  # noqa: E712
    if profile_key:
        q = q.filter(HistoricalExample.profile_key == profile_key)
    candidates = q.all()
    if discipline and discipline.strip() not in ("", "Unknown"):
        disc_low = discipline.strip().lower()
        # Prevent Live Feedback from another department leaking into this department's prompt/scoring
        candidates = [
            item
            for item in candidates
            if item.source_sheet != "Live Feedback"
            or (item.discipline or "").strip().lower() in ("", "unknown", disc_low)
        ]

    if not candidates or not (query_text.strip() or (markup_type or "").strip()):
        return []

    scored: list[tuple[float, HistoricalExample]] = []
    q_norm = query_text.strip().lower()
    mt_norm = (markup_type or "").strip().lower()
    el_norm = (referenced_element or "").strip().lower()
    for item in candidates:
        base_score = fuzz.token_set_ratio(q_norm, (item.original_comment or "").lower()) if q_norm else 0.0
        if mt_norm and item.annotation_type and mt_norm in item.annotation_type.lower():
            base_score = min(100.0, base_score + 10.0)
        if el_norm and getattr(item, "referenced_element", None) and el_norm in item.referenced_element.lower():
            base_score = min(100.0, base_score + 8.0)
        if discipline and item.discipline and discipline.lower() == item.discipline.lower():
            base_score = min(100.0, base_score + 8.0)
        if profile_key and item.profile_key == profile_key:
            base_score = min(100.0, base_score + 5.0)
        if scope_of_work and item.scope_of_work and scope_of_work.lower() == item.scope_of_work.lower():
            base_score = min(100.0, base_score + 4.0)
        if item.source_sheet == "Live Feedback":
            base_score = min(100.0, base_score + 6.0)
        if base_score >= min_score:
            scored.append((base_score, item))

    scored.sort(key=lambda x: x[0], reverse=True)
    seen: set[tuple[str, Optional[int]]] = set()
    results: list[dict] = []
    for score, ex in scored:
        dedupe_k = ((ex.original_comment or "").strip().lower(), ex.error_code)
        if dedupe_k in seen:
            continue
        seen.add(dedupe_k)
        results.append(
            {
                "id": ex.id,
                "similarity": round(score, 1),
                "profile_key": ex.profile_key or "GENERAL",
                "discipline": ex.discipline,
                "scope_of_work": ex.scope_of_work,
                "markup_colour": ex.markup_colour or "",
                "annotation_type": ex.annotation_type or "",
                "referenced_element": getattr(ex, "referenced_element", "") or "",
                "original_comment": ex.original_comment,
                "normalized_comment": ex.normalized_comment,
                "error_code": ex.error_code,
                "category_name": ex.category_name,
                "source_sheet": ex.source_sheet,
                "feedback_kind": getattr(ex, "feedback_kind", "historical") or "historical",
                "project_name": ex.project_name,
                "ecr_number": ex.ecr_number or "",
            }
        )
        if len(results) >= top_k:
            break
    return results


def retrieve_historical_learning_context(
    db: Session,
    query_text: str,
    discipline: Optional[str] = None,
    profile_key: Optional[str] = None,
    scope_of_work: Optional[str] = None,
    top_k: int = 8,
) -> dict:
    """Return both similarity hits AND discipline/profile/scope feedback + human-correction lessons."""
    similar = retrieve_similar_historical_examples(
        db,
        query_text=query_text,
        discipline=discipline,
        profile_key=profile_key,
        scope_of_work=scope_of_work,
        top_k=top_k,
        min_score=38.0,
    )
    seen_texts = {(s["original_comment"] or "").strip().lower() for s in similar}

    q_live = db.query(HistoricalExample).filter(HistoricalExample.mapping_confirmed == True)  # noqa: E712
    if profile_key:
        q_live = q_live.filter(HistoricalExample.profile_key == profile_key)
    live_rows = q_live.order_by(HistoricalExample.id.desc()).all()
    if discipline and discipline.strip() not in ("", "Unknown"):
        disc_low = discipline.strip().lower()
        live_rows = [
            ex
            for ex in live_rows
            if ex.source_sheet != "Live Feedback"
            or (ex.discipline or "").strip().lower() in ("", "unknown", disc_low)
        ]

    def _priority(ex: HistoricalExample) -> tuple[int, int, int, int, int]:
        same_prof = 1 if (profile_key and ex.profile_key == profile_key) else 0
        same_disc = 1 if (discipline and ex.discipline and ex.discipline.lower() == discipline.lower()) else 0
        same_scope = 1 if (scope_of_work and ex.scope_of_work and scope_of_work.lower() == ex.scope_of_work.lower()) else 0
        is_pdf = 1 if ex.source_sheet == "Live Feedback" else 0
        return (is_pdf, same_disc, same_prof, same_scope, ex.id)

    for ex in sorted(live_rows, key=_priority, reverse=True):
        if len(similar) >= top_k + 4:
            break
        key = (ex.original_comment or "").strip().lower()
        if not key or key in seen_texts or not ex.category_name:
            continue
        seen_texts.add(key)
        similar.append(
            {
                "id": ex.id,
                "similarity": 0.0,
                "profile_key": ex.profile_key or "GENERAL",
                "discipline": ex.discipline,
                "scope_of_work": ex.scope_of_work,
                "markup_colour": ex.markup_colour or "",
                "annotation_type": ex.annotation_type or "",
                "referenced_element": getattr(ex, "referenced_element", "") or "",
                "original_comment": ex.original_comment,
                "normalized_comment": ex.normalized_comment,
                "error_code": ex.error_code,
                "category_name": ex.category_name,
                "source_sheet": ex.source_sheet,
                "feedback_kind": getattr(ex, "feedback_kind", "historical") or "historical",
                "project_name": ex.project_name,
                "ecr_number": ex.ecr_number or "",
            }
        )

    # Pull recent AI -> Human correction lessons strictly scoped to department/profile
    correction_lessons: list[dict] = []
    events = (
        db.query(ReviewEvent)
        .filter(
            ReviewEvent.action.in_(
                ["edit_and_approve", "edit_save_pending", "reject", "mark_not_comment", "convert_to_actionable"]
            )
        )
        .order_by(ReviewEvent.id.desc())
        .limit(40)
        .all()
    )
    seen_lessons: set[str] = set()
    for ev in events:
        cand = ev.candidate
        if not cand:
            continue
        if discipline and discipline != "Unknown" and (cand.engineering_discipline or "").lower() != discipline.lower():
            continue
        if profile_key and (cand.profile_key or "GENERAL") != profile_key:
            continue
        prev = json.loads(ev.previous_payload_json or "{}")
        curr = json.loads(ev.new_payload_json or "{}")
        txt = (cand.original_comment or "").strip()
        if not txt or txt.lower() in seen_lessons:
            continue
        seen_lessons.add(txt.lower())
        correction_lessons.append(
            {
                "action": ev.action,
                "discipline": cand.engineering_discipline,
                "markup_type": cand.markup_type or "",
                "comment": txt,
                "previous_category": prev.get("error_category_name") or prev.get("category") or "",
                "corrected_category": curr.get("error_category_name") or curr.get("category") or cand.error_category_name,
                "corrected_interpretation": cand.normalized_interpretation or "",
                "corrected_status": ev.new_status,
                "notes": ev.notes,
            }
        )
        if len(correction_lessons) >= 8:
            break

    return {"examples": similar, "correction_lessons": correction_lessons}


def revoke_feedback_for_candidate(db: Session, candidate_id: int) -> None:
    """Ensure rejected or non-actionable candidates are never retained as confirmed positive examples."""
    db.query(HistoricalExample).filter(
        HistoricalExample.source_candidate_id == candidate_id,
        HistoricalExample.source_sheet == "Live Feedback",
    ).delete(synchronize_session=False)


def record_approved_feedback(
    db: Session,
    candidate: ExtractedCandidate,
    feedback_kind: Optional[str] = None,
    ai_original_category: Optional[str] = None,
    ai_original_interpretation: Optional[str] = None,
) -> None:
    if candidate.approval_status not in APPROVED_STATES or not candidate.is_genuine_comment or not candidate.is_actionable_error:
        return

    norm_comment = (candidate.original_comment or "").strip()
    if not norm_comment:
        return

    try:
        ai_pred = json.loads(candidate.ai_prediction_json or "{}")
    except Exception:
        ai_pred = {}
    orig_cat = ai_original_category or ai_pred.get("error_category") or ""
    orig_interp = ai_original_interpretation or ai_pred.get("normalized_interpretation") or ""
    kind = feedback_kind or (
        "human_corrected"
        if "Modified" in (candidate.approval_status or "")
        else ("human_approved" if "Human" in (candidate.approval_status or "") else "confirmed")
    )

    existing = (
        db.query(HistoricalExample)
        .filter(HistoricalExample.source_candidate_id == candidate.id)
        .first()
    )
    if not existing:
        existing = (
            db.query(HistoricalExample)
            .filter(
                HistoricalExample.source_sheet == "Live Feedback",
                HistoricalExample.profile_key == (candidate.profile_key or "GENERAL"),
                func.lower(HistoricalExample.original_comment) == norm_comment.lower(),
                func.lower(HistoricalExample.discipline) == (candidate.engineering_discipline or "").lower(),
            )
            .first()
        )
    if existing:
        existing.profile_key = candidate.profile_key or "GENERAL"
        existing.original_comment = norm_comment
        existing.normalized_comment = candidate.normalized_interpretation
        existing.discipline = candidate.engineering_discipline
        existing.scope_of_work = candidate.scope_of_work or (candidate.project.scope_of_work if candidate.project else "")
        existing.ecr_number = candidate.ecr_number or ""
        existing.markup_colour = candidate.detected_colour or ""
        existing.annotation_type = candidate.markup_type or ""
        existing.referenced_element = candidate.referenced_element or ""
        existing.colour_context = candidate.colour_interpreted_meaning or ""
        existing.error_code = candidate.error_code
        existing.category_name = candidate.error_category_name
        existing.category_id = candidate.category_id
        existing.source_candidate_id = candidate.id
        existing.feedback_kind = kind
        existing.ai_original_category = orig_cat
        existing.ai_original_interpretation = orig_interp
        existing.confidence_score = candidate.overall_confidence
        existing.mapping_confirmed = True
    else:
        db.add(
            HistoricalExample(
                profile_key=candidate.profile_key or "GENERAL",
                source_sheet="Live Feedback",
                project_name=candidate.project.plant_name if candidate.project else "",
                contract_number=candidate.project.contract_number if candidate.project else "",
                epod_wo=candidate.project.epod_wo_number if candidate.project else "",
                ecr_number=candidate.ecr_number or (candidate.project.ecr_number if candidate.project else ""),
                ucw_rating=candidate.ucw_rating,
                scope_of_work=candidate.scope_of_work or (candidate.project.scope_of_work if candidate.project else ""),
                discipline=candidate.engineering_discipline,
                markup_colour=candidate.detected_colour or "",
                annotation_type=candidate.markup_type or "",
                referenced_element=candidate.referenced_element or "",
                colour_context=candidate.colour_interpreted_meaning or "",
                original_comment=norm_comment,
                normalized_comment=candidate.normalized_interpretation,
                error_code=candidate.error_code,
                category_name=candidate.error_category_name,
                category_id=candidate.category_id,
                raw_category_label=candidate.error_category_name,
                mapping_confirmed=True,
                feedback_kind=kind,
                ai_original_category=orig_cat,
                ai_original_interpretation=orig_interp,
                confidence_score=candidate.overall_confidence,
                source_candidate_id=candidate.id,
            )
        )


def sync_learned_examples_from_earlier_pdfs(db: Session) -> dict:
    """Backfill & deduplicate HistoricalExample records from all previously approved PDF observations."""
    approved = (
        db.query(ExtractedCandidate)
        .filter(
            ExtractedCandidate.approval_status.in_(APPROVED_STATES),
            ExtractedCandidate.is_genuine_comment == True,  # noqa: E712
        )
        .order_by(ExtractedCandidate.id.desc())
        .all()
    )
    for cand in approved:
        record_approved_feedback(db, cand)
    db.flush()

    # Deduplicate existing Live Feedback entries by (discipline, comment_lower)
    live_rows = (
        db.query(HistoricalExample)
        .filter(HistoricalExample.source_sheet == "Live Feedback")
        .order_by(HistoricalExample.id.desc())
        .all()
    )
    seen: set[tuple[str, str]] = set()
    removed = 0
    for row in live_rows:
        key = ((row.discipline or "").lower(), (row.original_comment or "").strip().lower())
        if key in seen:
            db.delete(row)
            removed += 1
        else:
            seen.add(key)
    db.commit()
    return {
        "synced_approved_candidates": len(approved),
        "deduplicated_removed": removed,
        "total_live_feedback": len(seen),
    }


def parse_historical_workbook_preview(db: Session) -> dict:
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Reference Excel workbook not found at {TEMPLATE_PATH}")

    categories = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GENERAL").all()
    code_to_cat = {c.error_code: c for c in categories if c.error_code is not None}

    wb = openpyxl.load_workbook(TEMPLATE_PATH, data_only=True)
    dynamic_rows: list[dict] = []
    raw_pipesupport_rows: list[dict] = []
    mapping_candidates: dict[str, dict] = {}

    if "Report Dynamic Sheet" in wb.sheetnames:
        ws = wb["Report Dynamic Sheet"]
        for r_idx in range(8, ws.max_row + 1):
            obs = ws.cell(r_idx, 10).value
            if obs is None or not str(obs).strip():
                continue
            dt_val = ws.cell(r_idx, 4).value
            contract = str(ws.cell(r_idx, 5).value or "").strip()
            project = str(ws.cell(r_idx, 6).value or "").strip()
            epod = str(ws.cell(r_idx, 7).value or "").strip()
            scope = str(ws.cell(r_idx, 9).value or "").strip()
            num_dwgs = ws.cell(r_idx, 11).value
            num_rep = ws.cell(r_idx, 12).value
            designer = str(ws.cell(r_idx, 13).value or "").strip()
            checker = str(ws.cell(r_idx, 14).value or "").strip()
            err_code_raw = ws.cell(r_idx, 15).value
            raw_cat = str(ws.cell(r_idx, 16).value or "").strip()

            err_code = int(err_code_raw) if isinstance(err_code_raw, (int, float)) else None
            matched_cat = code_to_cat.get(err_code)
            is_exact_name = bool(matched_cat and raw_cat.lower() == matched_cat.name.lower())
            if raw_cat:
                mapping_candidates[raw_cat] = {
                    "raw_label": raw_cat,
                    "suggested_error_code": matched_cat.error_code if matched_cat else err_code,
                    "suggested_category_name": matched_cat.name if matched_cat else raw_cat,
                    "is_ambiguous": not is_exact_name,
                }

            dynamic_rows.append(
                {
                    "source_sheet": "Report Dynamic Sheet",
                    "date": dt_val.strftime("%Y-%m-%d") if hasattr(dt_val, "strftime") else str(dt_val or ""),
                    "contract_number": contract,
                    "project_name": project,
                    "epod_wo": epod,
                    "scope_of_work": scope,
                    "original_comment": str(obs).strip(),
                    "number_of_drawings": int(num_dwgs) if isinstance(num_dwgs, (int, float)) else None,
                    "number_of_repetitive_error": int(num_rep) if isinstance(num_rep, (int, float)) else None,
                    "designer": designer,
                    "checker": checker,
                    "error_code": err_code,
                    "raw_category_label": raw_cat,
                    "suggested_category_name": matched_cat.name if matched_cat else raw_cat,
                    "discipline": "Pipe Support Engineering",
                }
            )

    if "RAW - Pipesupport" in wb.sheetnames:
        ws_raw = wb["RAW - Pipesupport"]
        cur_contract = cur_project = cur_epod = cur_scope = ""
        for r_idx in range(2, ws_raw.max_row + 1):
            col_a = str(ws_raw.cell(r_idx, 1).value or "").strip()
            col_b = str(ws_raw.cell(r_idx, 2).value or "").strip()
            if col_b.lower() == "root cause":
                break
            if col_a:
                cur_contract = col_a
            if col_b:
                cur_project = col_b
            col_c = str(ws_raw.cell(r_idx, 3).value or "").strip()
            if col_c:
                cur_epod = col_c
            col_e = str(ws_raw.cell(r_idx, 5).value or "").strip()
            if col_e:
                cur_scope = col_e

            obs = str(ws_raw.cell(r_idx, 6).value or "").strip()
            if not obs:
                continue

            num_dwgs = ws_raw.cell(r_idx, 7).value
            num_rep = ws_raw.cell(r_idx, 8).value
            raw_pipesupport_rows.append(
                {
                    "source_sheet": "RAW - Pipesupport",
                    "contract_number": cur_contract,
                    "project_name": cur_project,
                    "epod_wo": cur_epod,
                    "scope_of_work": cur_scope,
                    "original_comment": obs,
                    "number_of_drawings": int(num_dwgs) if isinstance(num_dwgs, (int, float)) else None,
                    "number_of_repetitive_error": int(num_rep) if isinstance(num_rep, (int, float)) else None,
                    "designer": str(ws_raw.cell(r_idx, 9).value or "").strip(),
                    "checker": str(ws_raw.cell(r_idx, 10).value or "").strip(),
                    "error_code": None,
                    "raw_category_label": "Unmapped (RAW - Pipesupport)",
                    "suggested_category_name": "",
                    "discipline": "Pipe Support Engineering",
                }
            )

    return {
        "dynamic_count": len(dynamic_rows),
        "raw_pipesupport_count": len(raw_pipesupport_rows),
        "mapping_candidates": list(mapping_candidates.values()),
        "preview_dynamic": dynamic_rows[:25],
        "preview_raw": raw_pipesupport_rows[:25],
    }


def import_historical_workbook_data(
    db: Session,
    confirmed_mappings: Optional[dict[str, int]] = None,
    include_raw_pipesupport: bool = True,
) -> dict:
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Reference Excel workbook not found at {TEMPLATE_PATH}")

    db.query(HistoricalExample).filter(
        HistoricalExample.profile_key == "GENERAL",
        HistoricalExample.source_sheet.in_(["Report Dynamic Sheet", "RAW - Pipesupport"]),
    ).delete(synchronize_session=False)

    categories = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GENERAL").all()
    code_to_cat = {c.error_code: c for c in categories if c.error_code is not None}
    id_to_cat = {c.id: c for c in categories}

    wb = openpyxl.load_workbook(TEMPLATE_PATH, data_only=True)
    imported_dynamic = 0
    imported_raw = 0

    ws = wb["Report Dynamic Sheet"]
    for r_idx in range(8, ws.max_row + 1):
        obs = ws.cell(r_idx, 10).value
        if obs is None or not str(obs).strip():
            continue
        err_code_raw = ws.cell(r_idx, 15).value
        err_code = int(err_code_raw) if isinstance(err_code_raw, (int, float)) else None
        raw_cat = str(ws.cell(r_idx, 16).value or "").strip()

        cat_obj = None
        if confirmed_mappings and raw_cat in confirmed_mappings:
            cat_obj = id_to_cat.get(confirmed_mappings[raw_cat]) or code_to_cat.get(confirmed_mappings[raw_cat])
        if not cat_obj and err_code is not None:
            cat_obj = code_to_cat.get(err_code)

        num_dwgs = ws.cell(r_idx, 11).value
        num_rep = ws.cell(r_idx, 12).value
        db.add(
            HistoricalExample(
                source_sheet="Report Dynamic Sheet",
                contract_number=str(ws.cell(r_idx, 5).value or "").strip(),
                project_name=str(ws.cell(r_idx, 6).value or "").strip(),
                epod_wo=str(ws.cell(r_idx, 7).value or "").strip(),
                scope_of_work=str(ws.cell(r_idx, 9).value or "").strip(),
                designer=str(ws.cell(r_idx, 13).value or "").strip(),
                checker=str(ws.cell(r_idx, 14).value or "").strip(),
                discipline="Pipe Support Engineering",
                original_comment=str(obs).strip(),
                normalized_comment=str(obs).strip(),
                error_code=cat_obj.error_code if cat_obj else err_code,
                category_name=cat_obj.name if cat_obj else raw_cat,
                category_id=cat_obj.id if cat_obj else None,
                raw_category_label=raw_cat,
                mapping_confirmed=True,
                number_of_drawings=int(num_dwgs) if isinstance(num_dwgs, (int, float)) else None,
                number_of_repetitive_error=int(num_rep) if isinstance(num_rep, (int, float)) else None,
            )
        )
        imported_dynamic += 1

    if include_raw_pipesupport and "RAW - Pipesupport" in wb.sheetnames:
        ws_raw = wb["RAW - Pipesupport"]
        cur_contract = cur_project = cur_epod = cur_scope = ""
        for r_idx in range(2, ws_raw.max_row + 1):
            col_a = str(ws_raw.cell(r_idx, 1).value or "").strip()
            col_b = str(ws_raw.cell(r_idx, 2).value or "").strip()
            if col_b.lower() == "root cause":
                break
            if col_a:
                cur_contract = col_a
            if col_b:
                cur_project = col_b
            col_c = str(ws_raw.cell(r_idx, 3).value or "").strip()
            if col_c:
                cur_epod = col_c
            col_e = str(ws_raw.cell(r_idx, 5).value or "").strip()
            if col_e:
                cur_scope = col_e
            obs = str(ws_raw.cell(r_idx, 6).value or "").strip()
            if not obs:
                continue

            num_dwgs = ws_raw.cell(r_idx, 7).value
            num_rep = ws_raw.cell(r_idx, 8).value
            db.add(
                HistoricalExample(
                    source_sheet="RAW - Pipesupport",
                    contract_number=cur_contract,
                    project_name=cur_project,
                    epod_wo=cur_epod,
                    scope_of_work=cur_scope,
                    designer=str(ws_raw.cell(r_idx, 9).value or "").strip(),
                    checker=str(ws_raw.cell(r_idx, 10).value or "").strip(),
                    discipline="Pipe Support Engineering",
                    original_comment=obs,
                    normalized_comment=obs,
                    error_code=None,
                    category_name="",
                    category_id=None,
                    raw_category_label="RAW - Pipesupport",
                    mapping_confirmed=True,
                    number_of_drawings=int(num_dwgs) if isinstance(num_dwgs, (int, float)) else None,
                    number_of_repetitive_error=int(num_rep) if isinstance(num_rep, (int, float)) else None,
                )
            )
            imported_raw += 1

    db.commit()
    return {"imported_dynamic": imported_dynamic, "imported_raw": imported_raw}


def _to_int(val) -> Optional[int]:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return int(val)
    try:
        return int(str(val).strip())
    except Exception:
        return None


def parse_profile_workbook_preview(db: Session, profile_key: str) -> dict:
    """Inspect Pipe Support or GPD historical Excel tracker cleanly before importing."""
    if profile_key == "GENERAL":
        res = parse_historical_workbook_preview(db)
        res["profile_key"] = "GENERAL"
        return res

    if profile_key == "PIPE_SUPPORT":
        if not PIPE_SUPPORT_TEMPLATE_PATH.exists():
            raise FileNotFoundError(f"Pipe Support workbook not found at {PIPE_SUPPORT_TEMPLATE_PATH}")
        ps_cats = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "PIPE_SUPPORT").all()
        spec_by_code = {c.error_code: c for c in ps_cats if c.category_tier == "specific" and c.error_code is not None}
        broad_by_code = {c.error_code: c for c in ps_cats if c.category_tier == "broad" and c.error_code is not None}
        name_lookup = {c.name.lower(): c for c in ps_cats}

        wb_v = openpyxl.load_workbook(PIPE_SUPPORT_TEMPLATE_PATH, data_only=True)
        ws = wb_v["Dynamic Data sheet"]
        rows: list[dict] = []
        mapping_candidates: dict[str, dict] = {}
        seen_keys: set[tuple[str, str, str]] = set()
        skipped_empty = 0
        duplicate_count = 0

        for r in range(6, ws.max_row + 1):
            obs = str(ws.cell(r, 10).value or "").strip()
            if not obs:
                if any(ws.cell(r, c).value is not None for c in range(4, 15)):
                    skipped_empty += 1
                continue
            contract = str(ws.cell(r, 5).value or "").strip()
            epod = str(ws.cell(r, 7).value or "").strip()
            d_key = (contract, epod, obs.lower())
            if d_key in seen_keys:
                duplicate_count += 1
            seen_keys.add(d_key)

            err_code = _to_int(ws.cell(r, 15).value)
            raw_cat = str(ws.cell(r, 16).value or "").strip()
            matched = spec_by_code.get(err_code) or broad_by_code.get(err_code) or name_lookup.get(raw_cat.lower())
            if raw_cat:
                mapping_candidates[raw_cat] = {
                    "raw_label": raw_cat,
                    "suggested_error_code": matched.error_code if matched else err_code,
                    "suggested_category_name": matched.name if matched else raw_cat,
                    "suggested_category_id": matched.id if matched else None,
                    "is_ambiguous": matched is None or (matched.name.lower() != raw_cat.lower()),
                }

            rows.append(
                {
                    "date": ws.cell(r, 4).value.strftime("%Y-%m-%d") if hasattr(ws.cell(r, 4).value, "strftime") else str(ws.cell(r, 4).value or ""),
                    "contract_number": contract,
                    "project_name": str(ws.cell(r, 6).value or "").strip(),
                    "epod_wo": epod,
                    "ucw_rating": ws.cell(r, 8).value,
                    "scope_of_work": str(ws.cell(r, 9).value or "").strip(),
                    "original_comment": obs,
                    "error_code": matched.error_code if matched else err_code,
                    "raw_category_label": raw_cat,
                    "suggested_category_name": matched.name if matched else raw_cat,
                }
            )

        action_count = 0
        if "Action item" in wb_v.sheetnames:
            ws_a = wb_v["Action item"]
            action_count = sum(1 for r in range(6, ws_a.max_row + 1) if ws_a.cell(r, 4).value)

        return {
            "profile_key": "PIPE_SUPPORT",
            "dynamic_count": len(rows),
            "action_items_count": action_count,
            "skipped_no_description": skipped_empty,
            "duplicate_count": duplicate_count,
            "mapping_candidates": list(mapping_candidates.values()),
            "preview_rows": rows[:30],
        }

    if profile_key == "GPD":
        if not GPD_TEMPLATE_PATH.exists():
            raise FileNotFoundError(f"GPD workbook not found at {GPD_TEMPLATE_PATH}")
        gpd_cats = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GPD").all()
        by_code = {c.error_code: c for c in gpd_cats if c.error_code is not None}

        wb_v = openpyxl.load_workbook(GPD_TEMPLATE_PATH, data_only=True)
        ws = wb_v["Dynamic Data sheet"]
        rows = []
        mapping_candidates = {}
        seen_keys_gpd: set[tuple[str, str]] = set()
        duplicate_count = 0
        for r in range(5, ws.max_row + 1):
            obs = str(ws.cell(r, 3).value or "").strip()
            if not obs:
                continue
            ecr = str(ws.cell(r, 2).value or "").strip()
            gk = (ecr, obs.lower())
            if gk in seen_keys_gpd:
                duplicate_count += 1
            seen_keys_gpd.add(gk)
            err_code = _to_int(ws.cell(r, 8).value)
            raw_cat = str(ws.cell(r, 9).value or "").strip()
            matched = by_code.get(err_code)
            if raw_cat:
                mapping_candidates[raw_cat] = {
                    "raw_label": raw_cat,
                    "suggested_error_code": matched.error_code if matched else err_code,
                    "suggested_category_name": matched.name if matched else raw_cat,
                    "suggested_category_id": matched.id if matched else None,
                    "is_ambiguous": matched is None,
                }
            rows.append(
                {
                    "ecr_number": ecr,
                    "original_comment": obs,
                    "number_of_drawings": _to_int(ws.cell(r, 4).value),
                    "number_of_repetitive_error": _to_int(ws.cell(r, 5).value),
                    "designer": str(ws.cell(r, 6).value or "").strip(),
                    "checker": str(ws.cell(r, 7).value or "").strip(),
                    "error_code": matched.error_code if matched else err_code,
                    "raw_category_label": raw_cat,
                    "suggested_category_name": matched.name if matched else raw_cat,
                }
            )

        action_count = 0
        if "Error Codes & Action Items" in wb_v.sheetnames:
            ws_ea = wb_v["Error Codes & Action Items"]
            action_count = sum(1 for r in range(7, ws_ea.max_row + 1) if ws_ea.cell(r, 3).value and ws_ea.cell(r, 7).value)

        return {
            "profile_key": "GPD",
            "dynamic_count": len(rows),
            "action_items_count": action_count,
            "duplicate_count": duplicate_count,
            "mapping_candidates": list(mapping_candidates.values()),
            "preview_rows": rows[:30],
        }

    raise ValueError(f"Unsupported profile_key: {profile_key}")


def import_profile_workbook_data(
    db: Session,
    profile_key: str,
    confirmed_mappings: Optional[dict[str, int]] = None,
) -> dict:
    """Import historical examples and corrective action references into isolated profile collections."""
    if profile_key == "GENERAL":
        res = import_historical_workbook_data(db, confirmed_mappings=confirmed_mappings, include_raw_pipesupport=True)
        res["profile_key"] = "GENERAL"
        return res

    if profile_key == "PIPE_SUPPORT":
        if not PIPE_SUPPORT_TEMPLATE_PATH.exists():
            raise FileNotFoundError(f"Pipe Support workbook not found at {PIPE_SUPPORT_TEMPLATE_PATH}")

        db.query(HistoricalExample).filter(
            HistoricalExample.profile_key == "PIPE_SUPPORT",
            HistoricalExample.source_sheet == "Pipe Support Dynamic Data",
        ).delete(synchronize_session=False)
        db.query(CorrectiveActionItem).filter(
            CorrectiveActionItem.profile_key == "PIPE_SUPPORT",
            CorrectiveActionItem.is_historical_reference == True,  # noqa: E712
        ).delete(synchronize_session=False)

        ps_cats = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "PIPE_SUPPORT").all()
        spec_by_code = {c.error_code: c for c in ps_cats if c.category_tier == "specific" and c.error_code is not None}
        broad_by_code = {c.error_code: c for c in ps_cats if c.category_tier == "broad" and c.error_code is not None}
        id_to_cat = {c.id: c for c in ps_cats}
        name_to_cat = {c.name.lower(): c for c in ps_cats}

        wb_v = openpyxl.load_workbook(PIPE_SUPPORT_TEMPLATE_PATH, data_only=True)
        ws = wb_v["Dynamic Data sheet"]
        imported = 0
        skipped = 0
        seen_dedupe: set[tuple[str, str, str, Optional[int]]] = set()

        for r in range(6, ws.max_row + 1):
            obs = str(ws.cell(r, 10).value or "").strip()
            if not obs:
                skipped += 1
                continue
            contract = str(ws.cell(r, 5).value or "").strip()
            epod = str(ws.cell(r, 7).value or "").strip()
            err_code = _to_int(ws.cell(r, 15).value)
            raw_cat = str(ws.cell(r, 16).value or "").strip()

            cat_obj = None
            if confirmed_mappings and raw_cat in confirmed_mappings:
                cat_obj = id_to_cat.get(confirmed_mappings[raw_cat]) or spec_by_code.get(confirmed_mappings[raw_cat])
            if not cat_obj and err_code is not None:
                cat_obj = spec_by_code.get(err_code) or broad_by_code.get(err_code)
            if not cat_obj and raw_cat:
                cat_obj = name_to_cat.get(raw_cat.lower())

            d_key = (contract, epod, obs.lower(), cat_obj.error_code if cat_obj else err_code)
            if d_key in seen_dedupe:
                skipped += 1
                continue
            seen_dedupe.add(d_key)

            ucw_val = ws.cell(r, 8).value
            db.add(
                HistoricalExample(
                    profile_key="PIPE_SUPPORT",
                    source_sheet="Pipe Support Dynamic Data",
                    contract_number=contract,
                    project_name=str(ws.cell(r, 6).value or "").strip(),
                    epod_wo=epod,
                    ucw_rating=float(ucw_val) if isinstance(ucw_val, (int, float)) else None,
                    scope_of_work=str(ws.cell(r, 9).value or "").strip(),
                    designer=str(ws.cell(r, 13).value or "").strip(),
                    checker=str(ws.cell(r, 14).value or "").strip(),
                    discipline="Pipe Support Engineering",
                    original_comment=obs,
                    normalized_comment=obs,
                    error_code=cat_obj.error_code if cat_obj else err_code,
                    category_name=cat_obj.name if cat_obj else raw_cat,
                    category_id=cat_obj.id if cat_obj else None,
                    raw_category_label=raw_cat,
                    mapping_confirmed=True,
                    number_of_drawings=_to_int(ws.cell(r, 11).value),
                    number_of_repetitive_error=_to_int(ws.cell(r, 12).value),
                )
            )
            imported += 1

        imported_actions = 0
        if "Action item" in wb_v.sheetnames:
            ws_a = wb_v["Action item"]
            for r in range(6, ws_a.max_row + 1):
                action_txt = str(ws_a.cell(r, 4).value or "").strip()
                err_desc = str(ws_a.cell(r, 11).value or "").strip()
                if not action_txt and not err_desc:
                    continue
                ec = _to_int(ws_a.cell(r, 10).value)
                cat_obj = spec_by_code.get(ec) or broad_by_code.get(ec)
                u, imp, ease = _to_int(ws_a.cell(r, 5).value), _to_int(ws_a.cell(r, 6).value), _to_int(ws_a.cell(r, 7).value)
                tot = _to_int(ws_a.cell(r, 8).value) or (sum(x for x in (u, imp, ease) if x is not None) or None)
                comp_dt = ws_a.cell(r, 9).value
                db.add(
                    CorrectiveActionItem(
                        profile_key="PIPE_SUPPORT",
                        error_code=ec,
                        category_name=cat_obj.name if cat_obj else err_desc,
                        error_description=err_desc,
                        responsible_lead=str(ws_a.cell(r, 2).value or "").strip(),
                        nomination=str(ws_a.cell(r, 3).value or "").strip(),
                        corrective_actions=action_txt,
                        urgency=u,
                        impact=imp,
                        implementation_ease=ease,
                        totals=tot,
                        completion_date=comp_dt.strftime("%Y-%m-%d") if hasattr(comp_dt, "strftime") else str(comp_dt or "").strip(),
                        status="Closed" if str(comp_dt or "").strip().lower() == "closed" else "Open",
                        source_sheet="Pipe Support Action item",
                        is_historical_reference=True,
                    )
                )
                imported_actions += 1

        db.commit()
        return {"profile_key": "PIPE_SUPPORT", "imported_records": imported, "skipped": skipped, "imported_actions": imported_actions}

    if profile_key == "GPD":
        if not GPD_TEMPLATE_PATH.exists():
            raise FileNotFoundError(f"GPD workbook not found at {GPD_TEMPLATE_PATH}")

        db.query(HistoricalExample).filter(
            HistoricalExample.profile_key == "GPD",
            HistoricalExample.source_sheet == "GPD Dynamic Data",
        ).delete(synchronize_session=False)
        db.query(CorrectiveActionItem).filter(
            CorrectiveActionItem.profile_key == "GPD",
            CorrectiveActionItem.is_historical_reference == True,  # noqa: E712
        ).delete(synchronize_session=False)

        gpd_cats = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GPD").all()
        by_code = {c.error_code: c for c in gpd_cats if c.error_code is not None}
        id_to_cat = {c.id: c for c in gpd_cats}

        wb_v = openpyxl.load_workbook(GPD_TEMPLATE_PATH, data_only=True)
        ws = wb_v["Dynamic Data sheet"]
        imported = 0
        skipped = 0
        seen_gpd: set[tuple[str, str, Optional[int]]] = set()

        for r in range(5, ws.max_row + 1):
            obs = str(ws.cell(r, 3).value or "").strip()
            if not obs:
                skipped += 1
                continue
            ecr = str(ws.cell(r, 2).value or "").strip()
            err_code = _to_int(ws.cell(r, 8).value)
            raw_cat = str(ws.cell(r, 9).value or "").strip()

            cat_obj = None
            if confirmed_mappings and raw_cat in confirmed_mappings:
                cat_obj = id_to_cat.get(confirmed_mappings[raw_cat]) or by_code.get(confirmed_mappings[raw_cat])
            if not cat_obj and err_code is not None:
                cat_obj = by_code.get(err_code)

            g_key = (ecr, obs.lower(), cat_obj.error_code if cat_obj else err_code)
            if g_key in seen_gpd:
                skipped += 1
                continue
            seen_gpd.add(g_key)

            db.add(
                HistoricalExample(
                    profile_key="GPD",
                    source_sheet="GPD Dynamic Data",
                    ecr_number=ecr,
                    project_name=f"ECR {ecr}" if ecr else "",
                    designer=str(ws.cell(r, 6).value or "").strip(),
                    checker=str(ws.cell(r, 7).value or "").strip(),
                    discipline="GPD",
                    original_comment=obs,
                    normalized_comment=obs,
                    error_code=cat_obj.error_code if cat_obj else err_code,
                    category_name=cat_obj.name if cat_obj else raw_cat,
                    category_id=cat_obj.id if cat_obj else None,
                    raw_category_label=raw_cat,
                    mapping_confirmed=True,
                    number_of_drawings=_to_int(ws.cell(r, 4).value),
                    number_of_repetitive_error=_to_int(ws.cell(r, 5).value),
                )
            )
            imported += 1

        imported_actions = 0
        if "Error Codes & Action Items" in wb_v.sheetnames:
            ws_ea = wb_v["Error Codes & Action Items"]
            for r in range(7, ws_ea.max_row + 1):
                ec = _to_int(ws_ea.cell(r, 2).value)
                cat_lbl = str(ws_ea.cell(r, 3).value or "").strip()
                action_txt = str(ws_ea.cell(r, 7).value or "").strip()
                lead = str(ws_ea.cell(r, 5).value or "").strip()
                if not cat_lbl or (not action_txt and not lead):
                    continue
                cat_obj = by_code.get(ec)
                u, imp, ease = _to_int(ws_ea.cell(r, 8).value), _to_int(ws_ea.cell(r, 9).value), _to_int(ws_ea.cell(r, 10).value)
                tot = _to_int(ws_ea.cell(r, 11).value) or (sum(x for x in (u, imp, ease) if x is not None) or None)
                comp_dt = ws_ea.cell(r, 12).value
                db.add(
                    CorrectiveActionItem(
                        profile_key="GPD",
                        error_code=ec,
                        category_name=cat_obj.name if cat_obj else cat_lbl,
                        error_description=cat_lbl,
                        frequency=_to_int(ws_ea.cell(r, 4).value),
                        responsible_lead=lead,
                        nomination=str(ws_ea.cell(r, 6).value or "").strip(),
                        corrective_actions=action_txt,
                        urgency=u,
                        impact=imp,
                        implementation_ease=ease,
                        totals=tot,
                        completion_date=comp_dt.strftime("%Y-%m-%d") if hasattr(comp_dt, "strftime") else str(comp_dt or "").strip(),
                        status=str(ws_ea.cell(r, 13).value or "Yet to start").strip(),
                        source_sheet="GPD Error Codes & Action Items",
                        is_historical_reference=True,
                    )
                )
                imported_actions += 1

        db.commit()
        return {"profile_key": "GPD", "imported_records": imported, "skipped": skipped, "imported_actions": imported_actions}

    raise ValueError(f"Unsupported profile_key: {profile_key}")
