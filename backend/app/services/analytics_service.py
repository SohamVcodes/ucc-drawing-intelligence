"""
Department-aware analytics aggregation service & shared filtered query engine.
Shared by Analytics Reporting and Excel Error Tracker Export to guarantee 100% parity.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import re
from typing import Optional
from sqlalchemy.orm import Session

from backend.app.models.db_models import (
    Document,
    DrawingPage,
    EngineeringDiscipline,
    ErrorCategory,
    ExtractedCandidate,
    Project,
)
from backend.app.services.feedback import APPROVED_STATES, PENDING_STATES
from backend.app.services.repetition import get_similarity_summary


def department_to_profile(department: Optional[str]) -> str:
    dep = (department or "").strip().lower()
    if not dep:
        return "GENERAL"
    if "pipe support" in dep:
        return "PIPE_SUPPORT"
    if dep == "gpd" or "general product" in dep:
        return "GPD"
    return "GENERAL"


def _strip_code_prefix(name: str) -> str:
    return re.sub(r"^\d+\.\s*", "", (name or "").strip()).strip()


def _parse_filter_datetime(raw: Optional[str], end_of_day_if_date_only: bool = False) -> Optional[datetime]:
    text = (raw or "").strip()
    if not text:
        return None
    is_date_only = len(text) == 10 and text[4] == "-" and text[7] == "-"
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Invalid date/time format: '{raw}'. Expected ISO date or datetime.") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    if is_date_only and end_of_day_if_date_only:
        dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
    elif is_date_only:
        dt = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return dt


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def get_department_categories(
    db: Session,
    department: Optional[str] = None,
    profile_key: Optional[str] = None,
) -> list[dict]:
    """Return active configured categories in official department order."""
    eff_profile = profile_key or (department_to_profile(department) if department else None)
    q = db.query(ErrorCategory).filter(ErrorCategory.is_active == True)  # noqa: E712
    if eff_profile:
        q = q.filter(ErrorCategory.profile_key == eff_profile)

    rows = q.order_by(
        ErrorCategory.profile_key.asc(),
        ErrorCategory.category_tier.asc(),
        ErrorCategory.error_code.asc().nullslast(),
        ErrorCategory.id.asc(),
    ).all()

    if eff_profile == "PIPE_SUPPORT":
        spec_rows = [r for r in rows if r.category_tier == "specific"]
        if spec_rows:
            rows = spec_rows

    if department and (not eff_profile or eff_profile == "GENERAL"):
        dep_low = department.strip().lower()
        mapped: list[ErrorCategory] = []
        other: list[ErrorCategory] = []
        for r in rows:
            try:
                discs = [str(x).strip().lower() for x in json.loads(r.discipline_mappings_json or "[]")]
            except Exception:
                discs = []
            if not discs or dep_low in discs:
                mapped.append(r)
            else:
                other.append(r)
        # Keep configured order of GENERAL 1..17 if any are mapped, otherwise include all active GENERAL codes
        rows = mapped if mapped else other

    seen_names: set[str] = set()
    out: list[dict] = []
    for idx, r in enumerate(rows):
        clean = _strip_code_prefix(r.name)
        key = clean.lower()
        if key in seen_names:
            continue
        seen_names.add(key)
        label = f"{r.error_code}. {clean}" if r.error_code is not None else clean
        out.append(
            {
                "id": r.id,
                "order_index": idx,
                "profile_key": r.profile_key or "GENERAL",
                "category_tier": r.category_tier or "specific",
                "error_code": r.error_code,
                "name": r.name,
                "clean_name": clean,
                "label": label,
            }
        )
    return out


def _effective_candidate_department(c: ExtractedCandidate) -> str:
    if c.engineering_discipline and c.engineering_discipline != "Unknown":
        return c.engineering_discipline
    if c.document:
        if c.document.confirmed_discipline and c.document.confirmed_discipline != "Unknown":
            return c.document.confirmed_discipline
        if c.document.detected_discipline and c.document.detected_discipline != "Unknown":
            return c.document.detected_discipline
    return c.engineering_discipline or "Unknown"


def _effective_candidate_contract(c: ExtractedCandidate) -> str:
    if c.document and c.document.folder_contract_hint:
        return c.document.folder_contract_hint.strip()
    if c.project and c.project.contract_number:
        return c.project.contract_number.strip()
    return ""


def query_filtered_candidates(
    db: Session,
    scope: str = "approved",
    department: Optional[str] = None,
    discipline: Optional[str] = None,
    profile_key: Optional[str] = None,
    project_id: Optional[int] = None,
    contract_number: Optional[str] = None,
    category_name: Optional[str] = None,
    designer: Optional[str] = None,
    checker: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    datetime_from: Optional[str] = None,
    datetime_to: Optional[str] = None,
    recent_mode: Optional[str] = None,
    document_id: Optional[int] = None,
    document_ids: Optional[list[int]] = None,
    include_ai_approved: bool = True,
    include_human_approved: bool = True,
    pending_draft_only: bool = False,
) -> tuple[list[ExtractedCandidate], dict]:
    """
    Canonical query helper shared across Analytics Reporting and Excel Export.
    Timestamps filter on ExtractedCandidate.created_at (fallback Document.created_at) in UTC.
    """
    eff_department = (department or discipline or "").strip() or None
    eff_contract = (contract_number or "").strip() or None
    eff_cat_clean = _strip_code_prefix(category_name or "").lower() or None

    raw_start = datetime_from or date_from
    raw_end = datetime_to or date_to
    start_dt = _parse_filter_datetime(raw_start, end_of_day_if_date_only=False)
    end_dt = _parse_filter_datetime(raw_end, end_of_day_if_date_only=True)
    if start_dt and end_dt and start_dt > end_dt:
        raise ValueError("Start date/time must be earlier than or equal to End date/time.")

    now_utc = datetime.now(timezone.utc)
    eff_recent = (recent_mode or "all").strip().lower()
    range_conflict_note = ""
    if eff_recent == "last_7_days":
        win_start = now_utc - timedelta(days=7)
        if end_dt and end_dt < win_start:
            range_conflict_note = "Selected End Date/Time precedes the Last 7 Days window."
        start_dt = max(start_dt, win_start) if start_dt else win_start
        end_dt = min(end_dt, now_utc) if end_dt else now_utc
    elif eff_recent == "last_30_days":
        win_start = now_utc - timedelta(days=30)
        if end_dt and end_dt < win_start:
            range_conflict_note = "Selected End Date/Time precedes the Last 30 Days window."
        start_dt = max(start_dt, win_start) if start_dt else win_start
        end_dt = min(end_dt, now_utc) if end_dt else now_utc

    explicit_doc_ids: Optional[set[int]] = None
    if document_ids is not None and len(document_ids) > 0:
        explicit_doc_ids = {int(x) for x in document_ids}
    elif document_id is not None:
        explicit_doc_ids = {int(document_id)}

    base_q = db.query(ExtractedCandidate).filter(
        ExtractedCandidate.duplicate_of_id.is_(None),
        ExtractedCandidate.is_genuine_comment == True,  # noqa: E712
    )
    if pending_draft_only:
        base_q = base_q.filter(ExtractedCandidate.semantic_classification != "Checked / No action required")
    else:
        base_q = base_q.filter(
            ExtractedCandidate.is_actionable_error == True,  # noqa: E712
            ExtractedCandidate.semantic_classification != "Checked / No action required",
        )

    if profile_key:
        base_q = base_q.filter(ExtractedCandidate.profile_key == profile_key)
    if project_id is not None:
        base_q = base_q.filter(ExtractedCandidate.project_id == project_id)
    if explicit_doc_ids is not None:
        base_q = base_q.filter(ExtractedCandidate.document_id.in_(explicit_doc_ids))

    rows = base_q.order_by(
        ExtractedCandidate.project_id.asc(),
        ExtractedCandidate.document_id.asc(),
        ExtractedCandidate.page_number.asc(),
        ExtractedCandidate.id.asc(),
    ).all()

    # Apply metadata + timestamp filters consistently across both status breakdown and official filtered list
    pre_status_rows: list[ExtractedCandidate] = []
    for c in rows:
        if eff_department and _effective_candidate_department(c).lower() != eff_department.lower():
            continue
        if eff_contract and _effective_candidate_contract(c).lower() != eff_contract.lower():
            continue
        if eff_cat_clean:
            cand_cat = _strip_code_prefix(c.error_category_name or "").lower()
            if cand_cat != eff_cat_clean:
                continue

        proj = c.project
        doc = c.document
        pdesigner = doc.designer_override if doc and doc.designer_override else (proj.ucc_i_designer if proj else "")
        pchecker = doc.checker_override if doc and doc.checker_override else (proj.ucc_i_checker if proj else "")
        if designer and pdesigner != designer:
            continue
        if checker and pchecker != checker:
            continue

        cand_ts = _as_utc(c.created_at) or _as_utc(doc.created_at if doc else None)
        if start_dt and (cand_ts is None or cand_ts < start_dt):
            continue
        if end_dt and (cand_ts is None or cand_ts > end_dt):
            continue
        pre_status_rows.append(c)

    if eff_recent == "recent_drawings":
        doc_latest_ts: dict[int, datetime] = {}
        for c in pre_status_rows:
            ts = _as_utc(c.created_at) or _as_utc(c.document.created_at if c.document else None) or datetime.min.replace(tzinfo=timezone.utc)
            if c.document_id not in doc_latest_ts or ts > doc_latest_ts[c.document_id]:
                doc_latest_ts[c.document_id] = ts
        top_doc_ids = {
            did for did, _ in sorted(doc_latest_ts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)[:5]
        }
        pre_status_rows = [c for c in pre_status_rows if c.document_id in top_doc_ids]

    status_counts = {
        "ai_approved_available": sum(1 for c in pre_status_rows if c.approval_status == "AI Approved"),
        "human_approved_available": sum(
            1 for c in pre_status_rows if c.approval_status in {"Human Approved", "Human Modified - Approved"}
        ),
        "pending_available": sum(1 for c in pre_status_rows if c.approval_status in PENDING_STATES),
        "rejected_excluded": sum(1 for c in pre_status_rows if c.approval_status == "Rejected"),
    }

    if pending_draft_only or scope == "pending":
        allowed_statuses = set(PENDING_STATES)
    elif scope == "all":
        allowed_statuses = None
    else:
        allowed_statuses = set()
        if include_ai_approved:
            allowed_statuses.add("AI Approved")
        if include_human_approved:
            allowed_statuses.update({"Human Approved", "Human Modified - Approved"})

    filtered = (
        [c for c in pre_status_rows if c.approval_status in allowed_statuses]
        if allowed_statuses is not None
        else list(pre_status_rows)
    )

    meta = {
        "status_counts": status_counts,
        "effective_department": eff_department,
        "effective_contract": eff_contract,
        "effective_profile": profile_key or (department_to_profile(eff_department) if eff_department else None),
        "start_dt_iso": start_dt.isoformat() if start_dt else None,
        "end_dt_iso": end_dt.isoformat() if end_dt else None,
        "recent_mode": eff_recent,
        "range_conflict_note": range_conflict_note,
        "selected_pdf_count": len(explicit_doc_ids) if explicit_doc_ids is not None else len({c.document_id for c in filtered}),
    }
    return filtered, meta


def aggregate_category_frequencies(
    db: Session,
    candidates: list[ExtractedCandidate],
    department: Optional[str] = None,
    profile_key: Optional[str] = None,
    include_zero_categories: bool = False,
    category_name: Optional[str] = None,
) -> list[dict]:
    """
    Aggregate counts in configured department category order.
    Guarantees consistent chart & Excel Summary table ordering and totals.
    """
    configured = get_department_categories(db, department=department, profile_key=profile_key)
    by_clean_name: dict[str, dict] = {c["clean_name"].lower(): c for c in configured}
    by_code: dict[int, dict] = {
        c["error_code"]: c for c in configured if c["error_code"] is not None
    }

    counts: dict[str, dict] = {}
    for c in candidates:
        raw_name = _strip_code_prefix(c.error_category_name or "Uncategorized") or "Uncategorized"
        clean_low = raw_name.lower()
        cfg = by_clean_name.get(clean_low)
        if not cfg and c.error_code is not None:
            cand_cfg = by_code.get(c.error_code)
            if cand_cfg and _strip_code_prefix(cand_cfg["name"]).lower() == clean_low:
                cfg = cand_cfg

        code = c.error_code if c.error_code is not None else (cfg["error_code"] if cfg else None)
        label = cfg["label"] if cfg else (f"{code}. {raw_name}" if code is not None else raw_name)
        order_idx = cfg["order_index"] if cfg else (code if code is not None else 9000)

        bucket = counts.setdefault(
            label,
            {
                "category": label,
                "raw_category": raw_name,
                "error_code": code,
                "order_index": order_idx,
                "count": 0,
            },
        )
        bucket["count"] += 1

    if include_zero_categories and configured and not category_name:
        for cfg in configured:
            if cfg["label"] not in counts:
                counts[cfg["label"]] = {
                    "category": cfg["label"],
                    "raw_category": cfg["clean_name"],
                    "error_code": cfg["error_code"],
                    "order_index": cfg["order_index"],
                    "count": 0,
                }

    ordered = sorted(
        counts.values(),
        key=lambda x: (
            x["order_index"],
            x["error_code"] if x["error_code"] is not None else 9999,
            x["raw_category"].lower(),
        ),
    )
    total = sum(x["count"] for x in ordered)
    for row in ordered:
        row["share_pct"] = round((row["count"] / total) * 100, 1) if total else 0.0
    return ordered


def compute_analytics(
    db: Session,
    scope: str = "approved",
    project_id: Optional[int] = None,
    profile_key: Optional[str] = None,
    contract_number: Optional[str] = None,
    discipline: Optional[str] = None,
    department: Optional[str] = None,
    category_name: Optional[str] = None,
    designer: Optional[str] = None,
    checker: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    datetime_from: Optional[str] = None,
    datetime_to: Optional[str] = None,
    recent_mode: Optional[str] = None,
    document_id: Optional[int] = None,
    document_ids: Optional[list[int]] = None,
    include_zero_categories: bool = False,
) -> dict:
    eff_department = department or discipline
    filtered, meta = query_filtered_candidates(
        db=db,
        scope=scope,
        department=eff_department,
        profile_key=profile_key,
        project_id=project_id,
        contract_number=contract_number,
        category_name=category_name,
        designer=designer,
        checker=checker,
        date_from=date_from,
        date_to=date_to,
        datetime_from=datetime_from,
        datetime_to=datetime_to,
        recent_mode=recent_mode,
        document_id=document_id,
        document_ids=document_ids,
    )

    freq_bars = aggregate_category_frequencies(
        db,
        filtered,
        department=eff_department,
        profile_key=meta.get("effective_profile"),
        include_zero_categories=include_zero_categories,
        category_name=category_name,
    )

    total = len(filtered)
    monthly_counts: dict[str, int] = defaultdict(int)
    contract_counts: dict[str, int] = defaultdict(int)
    doc_counts: dict[int, dict] = {}

    for c in filtered:
        ts = _as_utc(c.created_at) or _as_utc(c.document.created_at if c.document else None)
        if ts:
            monthly_counts[ts.strftime("%Y-%m")] += 1
        contract = _effective_candidate_contract(c)
        if contract:
            contract_counts[contract] += 1
        if c.document:
            d_entry = doc_counts.setdefault(
                c.document_id,
                {
                    "document_id": c.document_id,
                    "file_name": c.document.file_name,
                    "drawing_number": c.drawing_number or "Not Visible",
                    "count": 0,
                },
            )
            d_entry["count"] += 1

    return {
        "scope": scope,
        "chart_title": "Frequency of Repetitive Errors",
        "x_axis_label": "Repetitive Error Categories",
        "y_axis_label": "Frequency of Error",
        "filter_timestamp_field": "Candidate extraction timestamp (created_at, UTC)",
        "total_records": total,
        "selected_pdf_count": meta["selected_pdf_count"],
        "department": eff_department,
        "profile_key": meta["effective_profile"],
        "range_conflict_note": meta["range_conflict_note"],
        "status_counts": meta["status_counts"],
        "frequency_bars": freq_bars,
        # Keep alias `pareto` without cumulative % requirement so legacy consumers never break
        "pareto": freq_bars,
        "by_document": sorted(doc_counts.values(), key=lambda x: (-x["count"], x["file_name"])),
        "by_contract": [{"name": k, "count": v} for k, v in sorted(contract_counts.items(), key=lambda x: -x[1])],
        "monthly_trends": [{"period": k, "count": v} for k, v in sorted(monthly_counts.items())],
        "repetitive_groups": get_similarity_summary(db)[:15],
    }


def get_analytics_filter_options(
    db: Session,
    department: Optional[str] = None,
    contract_number: Optional[str] = None,
) -> dict:
    """Dynamically populate only the 6 retained analytics/export filter options from DB."""
    disc_names = [d.name for d in db.query(EngineeringDiscipline).order_by(EngineeringDiscipline.id.asc()).all()]
    docs = db.query(Document).order_by(Document.id.desc()).all()
    cands = db.query(ExtractedCandidate).all()

    seen_depts: set[str] = set()
    departments: list[str] = []
    for name in (
        disc_names
        + [d.confirmed_discipline or d.detected_discipline for d in docs]
        + [c.engineering_discipline for c in cands]
    ):
        clean = (name or "").strip()
        if clean and clean != "Unknown" and clean.lower() not in seen_depts:
            seen_depts.add(clean.lower())
            departments.append(clean)

    # Contracts strictly from stored records
    contract_set: set[str] = set()
    for p in db.query(Project).all():
        cn = (p.contract_number or "").strip()
        if cn:
            contract_set.add(cn)
    for d in docs:
        cn = (d.folder_contract_hint or "").strip()
        if cn:
            contract_set.add(cn)

    # Categories strictly scoped to the chosen department's configured error system
    categories = get_department_categories(db, department=department)

    # Eligible PDFs matching selected department & contract
    pages_by_doc: dict[int, set[str]] = defaultdict(set)
    for pg in db.query(DrawingPage).all():
        if pg.drawing_number and pg.drawing_number != "Not Visible":
            pages_by_doc[pg.document_id].add(pg.drawing_number)

    approved_by_doc: dict[int, int] = defaultdict(int)
    for c in cands:
        if (
            c.duplicate_of_id is None
            and c.is_genuine_comment
            and c.is_actionable_error
            and c.semantic_classification != "Checked / No action required"
            and c.approval_status in APPROVED_STATES
        ):
            approved_by_doc[c.document_id] += 1
        if c.drawing_number and c.drawing_number != "Not Visible":
            pages_by_doc[c.document_id].add(c.drawing_number)

    doc_items: list[dict] = []
    for d in docs:
        doc_dept = d.confirmed_discipline or d.detected_discipline or "Unknown"
        doc_contract = (d.folder_contract_hint or (d.project.contract_number if d.project else "") or "").strip()
        if department and doc_dept.lower() != department.strip().lower():
            continue
        if contract_number and doc_contract.lower() != contract_number.strip().lower():
            continue
        doc_items.append(
            {
                "id": d.id,
                "file_name": d.file_name,
                "discipline": doc_dept,
                "tracker_profile": d.tracker_profile or department_to_profile(doc_dept),
                "contract_number": doc_contract,
                "drawing_numbers": sorted(pages_by_doc.get(d.id, set())),
                "page_count": d.page_count,
                "processing_status": d.processing_status,
                "approved_error_count": approved_by_doc.get(d.id, 0),
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
        )

    return {
        "departments": departments,
        "contracts": sorted(contract_set),
        "categories": categories,
        "documents": doc_items,
        "recent_options": [
            {"value": "all", "label": "All Available Records"},
            {"value": "recent_drawings", "label": "Recently Processed Drawings"},
            {"value": "last_7_days", "label": "Last 7 Days"},
            {"value": "last_30_days", "label": "Last 30 Days"},
        ],
    }
