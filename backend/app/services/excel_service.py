"""
Department-Specific UCC Excel Error Tracker Exporter.
Preserves official UCC workbook templates & formulas while guaranteeing:
1. Department + multi-PDF isolation (no accidental cross-department leakage).
2. Full Sheet 1 detailed error fields (observed graphical markup / verbatim comment,
   AI interpretation, department, contract, PDF filename, page, comment ID,
   markup type, related element, colour, AI confidence, approval status, AI/Human source, timestamp).
3. Mandatory 'Repetitive Error Summary' sheet with frequency table & native Excel BarChart
   matching Analytics & Pareto Reporting totals 100%.
"""

from __future__ import annotations

from copy import copy
from datetime import date, datetime, timezone
import json
import math
from typing import Any, Optional

import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from backend.app.core.config import EXPORT_DIR, GPD_TEMPLATE_PATH, PIPE_SUPPORT_TEMPLATE_PATH, TEMPLATE_PATH
from backend.app.models.db_models import ExportHistory, ExtractedCandidate, SimilarityGroup
from backend.app.services.analytics_service import (
    aggregate_category_frequencies,
    department_to_profile,
    query_filtered_candidates,
)
from backend.app.services.repetition import (
    build_tracker_count_lookup,
    rebuild_similarity_groups,
)


def _copy_cell_style(src, dst) -> None:
    if src.has_style:
        dst.font = copy(src.font)
        dst.fill = copy(src.fill)
        dst.border = copy(src.border)
        dst.alignment = copy(src.alignment)
        dst.number_format = src.number_format


def _prepare_data_rows_preserving_instructions(ws, num_rows: int, max_col: int) -> None:
    available_slots = 6
    if num_rows <= available_slots:
        return

    extra = num_rows - available_slots
    lower_merges = [rng for rng in list(ws.merged_cells.ranges) if rng.min_row >= 11]
    for rng in lower_merges:
        ws.unmerge_cells(str(rng))

    ws.insert_rows(11, amount=extra)

    for rng in lower_merges:
        ws.merge_cells(
            start_row=rng.min_row + extra,
            start_column=rng.min_col,
            end_row=rng.max_row + extra,
            end_column=rng.max_col,
        )

    for r in range(11, 11 + extra):
        if ws.row_dimensions[5].height is not None:
            ws.row_dimensions[r].height = ws.row_dimensions[5].height
        for c in range(2, max_col + 1):
            _copy_cell_style(ws.cell(5, c), ws.cell(r, c))


def _parse_excel_date(value: Optional[str]) -> date | str:
    text = (value or "").strip()
    if not text:
        return ""
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return text


def _estimate_wrapped_row_height(ws, row_idx: int, col_start: int, col_end: int) -> float:
    max_lines = 1
    for c in range(col_start, col_end + 1):
        val = ws.cell(row_idx, c).value
        if val is None or val == "":
            continue
        text = str(val)
        col_letter = get_column_letter(c)
        col_width = ws.column_dimensions[col_letter].width or 13.0
        chars_per_line = max(int(col_width * 0.9), 10)
        lines = 0
        for part in text.splitlines() or [text]:
            lines += max(1, math.ceil(len(part) / chars_per_line))
        if lines > max_lines:
            max_lines = lines
    return float(max(22, min(180, max_lines * 14.5 + 8)))


def _resolve_field(override_val: Any, default_val: Any) -> str:
    if override_val is not None and str(override_val).strip() != "":
        return str(override_val).strip()
    return (str(default_val) if default_val is not None else "").strip()


def _find_last_data_row(ws, min_row: int, cols: range) -> int:
    last_row = min_row - 1
    for r in range(min_row, ws.max_row + 1):
        has_val = False
        for c in cols:
            val = ws.cell(r, c).value
            if val is not None and val != "" and not (isinstance(val, str) and val.startswith("=")):
                has_val = True
                break
        if has_val:
            last_row = r
    return last_row


def _parse_rating(value: Optional[str]) -> float | str | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return text


def _approval_source(status: str) -> str:
    if status == "AI Approved":
        return "AI"
    if status in {"Human Approved", "Human Modified - Approved", "Human Modified - Pending Approval"}:
        return "Human"
    if status == "Rejected":
        return "Rejected"
    return "Pending"


def _candidate_to_detailed_row(
    cand: ExtractedCandidate,
    count_lookup: dict[int, tuple[int, int]],
    overrides: dict[str, Any],
) -> dict[str, Any]:
    proj = cand.project
    doc = cand.document
    date_val = _resolve_field(
        overrides.get("project_date"),
        (cand.created_at.strftime("%Y-%m-%d") if cand.created_at else "") or (proj.project_date if proj else ""),
    )
    contract_default = (doc.folder_contract_hint if doc and doc.folder_contract_hint else "") or (proj.contract_number if proj else "")
    contract_val = _resolve_field(overrides.get("contract_number"), contract_default)
    plant_val = _resolve_field(overrides.get("plant_name"), proj.plant_name if proj else "")
    epod_default = (doc.folder_wo_hint if doc and doc.folder_wo_hint else "") or (proj.epod_wo_number if proj else "")
    epod_val = _resolve_field(overrides.get("epod_wo_number"), epod_default)
    scope_default = cand.scope_of_work or (proj.scope_of_work if proj else "")
    scope_val = _resolve_field(overrides.get("scope_of_work"), scope_default)
    rating_val = _resolve_field(overrides.get("ucw_rating"), cand.ucw_rating or (proj.ucw_rating if proj else ""))
    ecr_val = _resolve_field(overrides.get("ecr_number"), cand.ecr_number or (doc.folder_ecr_hint if doc else "") or (proj.ecr_number if proj else ""))
    default_designer = doc.designer_override if doc and doc.designer_override else (proj.ucc_i_designer if proj else "")
    default_checker = doc.checker_override if doc and doc.checker_override else (proj.ucc_i_checker if proj else "")
    designer_val = _resolve_field(overrides.get("ucc_i_designer"), default_designer)
    checker_val = _resolve_field(overrides.get("ucc_i_checker"), default_checker)
    num_dwgs, num_rep = count_lookup.get(cand.id, (None, None))
    dept_val = cand.engineering_discipline or (doc.confirmed_discipline or doc.detected_discipline if doc else "") or "Unknown"
    ts_str = cand.created_at.strftime("%Y-%m-%d %H:%M:%S UTC") if cand.created_at else date_val

    return {
        "candidate_id": cand.id,
        "comment_uid": cand.candidate_uid or f"CAND-{cand.id}",
        "department": dept_val,
        "profile_key": cand.profile_key or department_to_profile(dept_val),
        "approval_status": cand.approval_status,
        "approval_source": _approval_source(cand.approval_status),
        "ecr_number": ecr_val,
        "ucw_rating": rating_val,
        "date": date_val,
        "timestamp": ts_str,
        "contract_number": contract_val,
        "plant_name": plant_val,
        "epod_wo_number": epod_val,
        "scope_of_work": scope_val,
        "ucc_i_designer": designer_val,
        "ucc_i_checker": checker_val,
        "pdf_filename": doc.file_name if doc else "",
        "page_number": cand.page_number,
        "drawing_number": cand.drawing_number or "",
        "drawing_title": cand.drawing_title or "",
        "errors_description": cand.original_comment or "",
        "ai_interpretation": cand.normalized_interpretation or "",
        "category_of_error": cand.error_category_name or "",
        "error_code": cand.error_code,
        "markup_type": cand.markup_type or "",
        "related_element": cand.referenced_element or "",
        "markup_colour": cand.detected_colour or "",
        "confidence_score": round(float(cand.overall_confidence or 0.0), 1),
        "number_of_drawings": num_dwgs,
        "number_of_repetitive_error": num_rep,
    }


def _query_export_rows(
    db: Session,
    export_format: str = "detailed",
    project_id: Optional[int] = None,
    document_id: Optional[int] = None,
    document_ids: Optional[list[int]] = None,
    department: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    datetime_from: Optional[str] = None,
    datetime_to: Optional[str] = None,
    recent_mode: Optional[str] = None,
    category_name: Optional[str] = None,
    contract_number: Optional[str] = None,
    include_ai_approved: bool = True,
    include_human_approved: bool = True,
    tracker_overrides: Optional[dict[str, Optional[str]]] = None,
    profile_key: Optional[str] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """
    Returns (display_rows_for_template_sheet, detailed_flat_rows, summary_freq_bars, meta_dict).
    """
    rebuild_similarity_groups(db)

    effective_profile = profile_key
    if not effective_profile:
        if export_format == "pipe_support":
            effective_profile = "PIPE_SUPPORT"
        elif export_format == "gpd":
            effective_profile = "GPD"
        elif department:
            effective_profile = department_to_profile(department) if export_format != "detailed" else None

    candidates, q_meta = query_filtered_candidates(
        db=db,
        scope="pending" if export_format == "pending_draft" else "approved",
        department=department,
        profile_key=effective_profile,
        project_id=project_id,
        contract_number=contract_number,
        category_name=category_name,
        date_from=date_from,
        date_to=date_to,
        datetime_from=datetime_from,
        datetime_to=datetime_to,
        recent_mode=recent_mode,
        document_id=document_id,
        document_ids=document_ids,
        include_ai_approved=include_ai_approved,
        include_human_approved=include_human_approved,
        pending_draft_only=(export_format == "pending_draft"),
    )

    count_doc_scope = document_id if (document_id is not None and not document_ids) else None
    count_lookup = build_tracker_count_lookup(db, candidates, document_id=count_doc_scope)
    overrides = tracker_overrides or {}

    flat_rows = [_candidate_to_detailed_row(cand, count_lookup, overrides) for cand in candidates]
    summary_bars = aggregate_category_frequencies(
        db=db,
        candidates=candidates,
        department=department,
        profile_key=effective_profile or (department_to_profile(department) if department else None),
        include_zero_categories=False,
        category_name=category_name,
    )

    if export_format == "gpd":
        buckets: dict[tuple[str, int | str], list[ExtractedCandidate]] = {}
        for c in candidates:
            ecr_default = c.ecr_number or (c.document.folder_ecr_hint if c.document else "") or (c.project.ecr_number if c.project else "") or "UNASSIGNED"
            ecr_val = _resolve_field(overrides.get("ecr_number"), ecr_default)
            bucket_key: int | str = c.similarity_group_id if c.similarity_group_id else f"cat:{c.error_code or c.error_category_name}:{c.id}"
            buckets.setdefault((ecr_val, bucket_key), []).append(c)

        template_rows: list[dict[str, Any]] = []
        for (ecr_val, _), members in buckets.items():
            first = members[0]
            proj = first.project
            doc = first.document
            default_designer = doc.designer_override if doc and doc.designer_override else (proj.ucc_i_designer if proj else "")
            default_checker = doc.checker_override if doc and doc.checker_override else (proj.ucc_i_checker if proj else "")
            dwgs = {m.drawing_number for m in members if m.drawing_number and m.drawing_number != "Not Visible"}
            cat_label = f"{first.error_code}. {first.error_category_name}" if first.error_code else (first.error_category_name or "")
            group_confirmed = bool(
                first.similarity_group_id
                and db.query(SimilarityGroup.user_confirmed).filter(SimilarityGroup.id == first.similarity_group_id).scalar()
            )
            template_rows.append(
                {
                    "candidate_id": first.id,
                    "comment_uid": first.candidate_uid,
                    "department": first.engineering_discipline or department or "GPD",
                    "profile_key": "GPD",
                    "approval_status": first.approval_status,
                    "approval_source": _approval_source(first.approval_status),
                    "ecr_number": ecr_val,
                    "date": _resolve_field(overrides.get("project_date"), proj.project_date if proj else ""),
                    "contract_number": _resolve_field(overrides.get("contract_number"), (doc.folder_contract_hint if doc else "") or (proj.contract_number if proj else "")),
                    "plant_name": _resolve_field(overrides.get("plant_name"), proj.plant_name if proj else ""),
                    "epod_wo_number": "",
                    "ucw_rating": "",
                    "scope_of_work": _resolve_field(overrides.get("scope_of_work"), first.scope_of_work or (proj.scope_of_work if proj else "")),
                    "ucc_i_designer": _resolve_field(overrides.get("ucc_i_designer"), default_designer),
                    "ucc_i_checker": _resolve_field(overrides.get("ucc_i_checker"), default_checker),
                    "pdf_filename": doc.file_name if doc else "",
                    "page_number": first.page_number,
                    "drawing_number": ", ".join(sorted(dwgs)) if dwgs else (first.drawing_number or ""),
                    "drawing_title": first.drawing_title or "",
                    "errors_description": first.original_comment or first.error_category_name or "",
                    "ai_interpretation": first.normalized_interpretation or "",
                    "repetitive_error": first.error_category_name or first.normalized_interpretation or first.original_comment or "",
                    "category_of_error": cat_label,
                    "error_code": first.error_code,
                    "markup_type": first.markup_type or "",
                    "related_element": first.referenced_element or "",
                    "markup_colour": first.detected_colour or "",
                    "confidence_score": round(float(first.overall_confidence or 0.0), 1),
                    "number_of_drawings": len(dwgs) if dwgs else len({m.document_id for m in members}),
                    "number_of_repetitive_error": len(members),
                    "group_confirmed": group_confirmed,
                }
            )
    else:
        template_rows = list(flat_rows)

    q_meta["flat_total_records"] = len(flat_rows)
    return template_rows, flat_rows, summary_bars, q_meta


def preview_ucc_excel_export(
    db: Session,
    export_format: str = "detailed",
    project_id: Optional[int] = None,
    document_id: Optional[int] = None,
    document_ids: Optional[list[int]] = None,
    department: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    datetime_from: Optional[str] = None,
    datetime_to: Optional[str] = None,
    recent_mode: Optional[str] = None,
    category_name: Optional[str] = None,
    contract_number: Optional[str] = None,
    include_ai_approved: bool = True,
    include_human_approved: bool = True,
    tracker_overrides: Optional[dict[str, Optional[str]]] = None,
    profile_key: Optional[str] = None,
) -> dict[str, Any]:
    template_rows, flat_rows, summary_bars, meta = _query_export_rows(
        db=db,
        export_format=export_format,
        project_id=project_id,
        document_id=document_id,
        document_ids=document_ids,
        department=department,
        date_from=date_from,
        date_to=date_to,
        datetime_from=datetime_from,
        datetime_to=datetime_to,
        recent_mode=recent_mode,
        category_name=category_name,
        contract_number=contract_number,
        include_ai_approved=include_ai_approved,
        include_human_approved=include_human_approved,
        tracker_overrides=tracker_overrides,
        profile_key=profile_key,
    )
    if export_format in ("pipe_support", "gpd"):
        target_sheet = "Dynamic Data sheet"
    elif export_format == "simple":
        target_sheet = "Sheet1"
    else:
        target_sheet = "Sheet1 (2)"
    return {
        "export_format": export_format,
        "profile_key": meta.get("effective_profile") or ("PIPE_SUPPORT" if export_format == "pipe_support" else ("GPD" if export_format == "gpd" else "GENERAL")),
        "department": department or "All Departments",
        "target_sheet": target_sheet,
        "record_count": len(template_rows),
        "total_error_count": len(flat_rows),
        "selected_pdf_count": meta.get("selected_pdf_count", 0),
        "status_counts": meta["status_counts"],
        "summary_bars": summary_bars,
        "rows": template_rows[:100],
        "detailed_rows": flat_rows[:100],
    }


def _activate_sheet(wb, ws) -> None:
    ws.sheet_state = "visible"
    wb.active = wb.sheetnames.index(ws.title)
    for sheet in wb.worksheets:
        if sheet.views and sheet.views.sheetView:
            sheet.views.sheetView[0].tabSelected = (sheet.title == ws.title)


_HEADER_FILL = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="FFFFFF", size=10)
_SUBHDR_FILL = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
_THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _write_detailed_tracker_sheet(wb, flat_rows: list[dict[str, Any]], sheet_name: str = "Detailed Error Tracker") -> None:
    """Create or replace a flat per-comment traceability sheet with all required Section 5 fields."""
    if sheet_name in wb.sheetnames:
        del wb[sheet_name]
    ws = wb.create_sheet(title=sheet_name)

    headers = [
        "Sr. No.",
        "Engineering Department",
        "Contract",
        "PDF Filename",
        "Drawing Number",
        "Drawing Title",
        "Page Number",
        "Comment ID",
        "Original Comment / Observed Markup",
        "AI Interpretation",
        "Error Category",
        "Error Code",
        "Markup Type",
        "Related Drawing Element",
        "Markup Colour",
        "AI Confidence (%)",
        "Approval Status",
        "Approval Source",
        "Date & Time",
    ]
    widths = [8, 24, 15, 28, 18, 28, 12, 18, 36, 40, 26, 12, 22, 24, 14, 16, 22, 16, 22]

    for col_idx, (h, w) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(1, col_idx, h)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _THIN_BORDER
        ws.column_dimensions[get_column_letter(col_idx)].width = w
    ws.row_dimensions[1].height = 28

    for idx, item in enumerate(flat_rows, start=1):
        r = idx + 1
        vals = [
            idx,
            item["department"],
            item["contract_number"],
            item["pdf_filename"],
            item["drawing_number"],
            item["drawing_title"],
            item["page_number"],
            item["comment_uid"],
            item["errors_description"],
            item["ai_interpretation"],
            item["category_of_error"],
            item["error_code"],
            item["markup_type"],
            item["related_element"],
            item["markup_colour"],
            item["confidence_score"],
            item["approval_status"],
            item["approval_source"],
            item["timestamp"],
        ]
        for col_idx, v in enumerate(vals, start=1):
            c = ws.cell(r, col_idx, v)
            c.border = _THIN_BORDER
            c.alignment = Alignment(
                horizontal="center" if col_idx in (1, 7, 12, 15, 16, 18) else "left",
                vertical="top",
                wrap_text=True,
            )
        ws.row_dimensions[r].height = _estimate_wrapped_row_height(ws, r, 1, len(headers))


def _write_repetitive_summary_sheet(
    wb,
    flat_rows: list[dict[str, Any]],
    summary_bars: list[dict[str, Any]],
    department: Optional[str],
    contract_number: Optional[str],
    date_from: Optional[str],
    date_to: Optional[str],
    selected_pdf_count: int,
) -> None:
    """Create 'Repetitive Error Summary' sheet with frequency table + native BarChart."""
    sheet_name = "Repetitive Error Summary"
    if sheet_name in wb.sheetnames:
        del wb[sheet_name]
    ws = wb.create_sheet(title=sheet_name)

    ws.cell(1, 1, "UCC Drawing Intelligence — Repetitive Error Summary").font = Font(bold=True, size=13, color="1E3A8A")
    contracts_in_rows = sorted({r["contract_number"] for r in flat_rows if r.get("contract_number")})
    period_label = (
        f"{date_from or 'Start'} to {date_to or 'Present'}"
        if (date_from or date_to)
        else "All Available Dates"
    )
    meta_rows = [
        ("Engineering Department", department or "All Departments"),
        ("Selected Contract", contract_number or (", ".join(contracts_in_rows) if contracts_in_rows else "All Contracts")),
        ("Reporting Period", period_label),
        ("Number of Selected PDFs", selected_pdf_count),
        ("Total Approved Actionable Errors", len(flat_rows)),
    ]
    for idx, (k, v) in enumerate(meta_rows, start=2):
        kc = ws.cell(idx, 1, k)
        kc.font = Font(bold=True, size=10)
        kc.fill = _SUBHDR_FILL
        kc.border = _THIN_BORDER
        vc = ws.cell(idx, 2, v)
        vc.font = Font(size=10)
        vc.border = _THIN_BORDER

    table_start = 8
    headers = ["Sr. No.", "Error Code", "Error Category", "Frequency of Error"]
    widths = [10, 14, 38, 20]
    for col_idx, (h, w) in enumerate(zip(headers, widths), start=1):
        c = ws.cell(table_start, col_idx, h)
        c.font = _HEADER_FONT
        c.fill = _HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = _THIN_BORDER
        ws.column_dimensions[get_column_letter(col_idx)].width = max(ws.column_dimensions[get_column_letter(col_idx)].width or 0, w)
    ws.column_dimensions["A"].width = 30
    ws.row_dimensions[table_start].height = 24

    for idx, bar in enumerate(summary_bars, start=1):
        r = table_start + idx
        vals = [idx, bar.get("error_code") if bar.get("error_code") is not None else "-", bar["category"], bar["count"]]
        for col_idx, v in enumerate(vals, start=1):
            c = ws.cell(r, col_idx, v)
            c.border = _THIN_BORDER
            c.alignment = Alignment(horizontal="center" if col_idx != 3 else "left", vertical="center")

    total_row = table_start + len(summary_bars) + 1
    ws.cell(total_row, 1, "Total").font = Font(bold=True)
    ws.cell(total_row, 3, "Total Approved Actionable Errors").font = Font(bold=True)
    tot_cell = ws.cell(total_row, 4, len(flat_rows))
    tot_cell.font = Font(bold=True)
    tot_cell.alignment = Alignment(horizontal="center", vertical="center")
    for col_idx in range(1, 5):
        ws.cell(total_row, col_idx).fill = _SUBHDR_FILL
        ws.cell(total_row, col_idx).border = _THIN_BORDER

    if summary_bars:
        chart = BarChart()
        chart.type = "col"
        chart.style = 10
        chart.title = "Frequency of Repetitive Errors"
        chart.y_axis.title = "Frequency of Error"
        chart.x_axis.title = "Repetitive Error Categories"
        chart.legend = None
        chart.width = 22
        chart.height = 12

        data_ref = Reference(ws, min_col=4, min_row=table_start, max_row=table_start + len(summary_bars))
        cats_ref = Reference(ws, min_col=3, min_row=table_start + 1, max_row=table_start + len(summary_bars))
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        if chart.series:
            chart.series[0].graphicalProperties.solidFill = "2563EB"
            chart.series[0].dLbls = DataLabelList()
            chart.series[0].dLbls.showVal = True
        ws.add_chart(chart, "F2")


def _export_pipe_support_workbook(rows: list[dict[str, Any]]):
    if not PIPE_SUPPORT_TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Pipe Support Excel template not found at {PIPE_SUPPORT_TEMPLATE_PATH}")
    wb = openpyxl.load_workbook(PIPE_SUPPORT_TEMPLATE_PATH)
    ws = wb["Dynamic Data sheet"]
    _activate_sheet(wb, ws)

    last_hist_row = _find_last_data_row(ws, min_row=6, cols=range(4, 17))
    style_src_row = max(6, last_hist_row)
    start_row = last_hist_row + 1

    for idx, item in enumerate(rows):
        r = start_row + idx
        for c in range(3, 17):
            _copy_cell_style(ws.cell(style_src_row, c), ws.cell(r, c))

        check_cell = ws.cell(r, 3)
        if not (isinstance(check_cell.value, str) and check_cell.value.startswith("=")):
            check_cell.value = f'=IF(D{r}="","",IF(AND(D{r}>=$E$2,D{r}<=$E$3),1,""))'

        excel_date = _parse_excel_date(item["date"])
        values = [
            excel_date,
            item["contract_number"],
            item["plant_name"],
            item["epod_wo_number"],
            _parse_rating(item.get("ucw_rating")),
            item["scope_of_work"],
            item["errors_description"],
            item["number_of_drawings"],
            item["number_of_repetitive_error"],
            item["ucc_i_designer"],
            item["ucc_i_checker"],
            item["error_code"],
            item["category_of_error"],
        ]
        for offset, val in enumerate(values):
            cell = ws.cell(r, 4 + offset)
            if isinstance(cell.value, str) and cell.value.startswith("="):
                continue
            cell.value = val
            if offset == 0 and isinstance(val, date):
                cell.number_format = "yyyy-mm-dd"
        ws.row_dimensions[r].height = _estimate_wrapped_row_height(ws, r, 4, 16)
    return wb


def _export_gpd_workbook(rows: list[dict[str, Any]]):
    if not GPD_TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"GPD Excel template not found at {GPD_TEMPLATE_PATH}")
    wb = openpyxl.load_workbook(GPD_TEMPLATE_PATH)
    ws = wb["Dynamic Data sheet"]
    _activate_sheet(wb, ws)

    last_hist_row = _find_last_data_row(ws, min_row=5, cols=range(2, 10))
    style_src_row = max(5, last_hist_row)
    start_row = last_hist_row + 1

    for idx, item in enumerate(rows):
        r = start_row + idx
        for c in range(2, 10):
            _copy_cell_style(ws.cell(style_src_row, c), ws.cell(r, c))

        ecr_raw = str(item.get("ecr_number") or "").strip()
        ecr_val: int | str = int(ecr_raw) if ecr_raw.isdigit() else ecr_raw
        values = [
            ecr_val,
            item.get("repetitive_error") or item["errors_description"],
            item["number_of_drawings"],
            item["number_of_repetitive_error"],
            item["ucc_i_designer"],
            item["ucc_i_checker"],
            item["error_code"],
            item["category_of_error"],
        ]
        for offset, val in enumerate(values):
            cell = ws.cell(r, 2 + offset)
            if isinstance(cell.value, str) and cell.value.startswith("="):
                continue
            cell.value = val
        ws.row_dimensions[r].height = _estimate_wrapped_row_height(ws, r, 2, 9)
    return wb


def generate_ucc_excel_export(
    db: Session,
    export_format: str = "detailed",
    project_id: Optional[int] = None,
    document_id: Optional[int] = None,
    document_ids: Optional[list[int]] = None,
    department: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    datetime_from: Optional[str] = None,
    datetime_to: Optional[str] = None,
    recent_mode: Optional[str] = None,
    category_name: Optional[str] = None,
    contract_number: Optional[str] = None,
    include_ai_approved: bool = True,
    include_human_approved: bool = True,
    tracker_overrides: Optional[dict[str, Optional[str]]] = None,
    profile_key: Optional[str] = None,
) -> ExportHistory:
    rows, flat_rows, summary_bars, meta = _query_export_rows(
        db=db,
        export_format=export_format,
        project_id=project_id,
        document_id=document_id,
        document_ids=document_ids,
        department=department,
        date_from=date_from,
        date_to=date_to,
        datetime_from=datetime_from,
        datetime_to=datetime_to,
        recent_mode=recent_mode,
        category_name=category_name,
        contract_number=contract_number,
        include_ai_approved=include_ai_approved,
        include_human_approved=include_human_approved,
        tracker_overrides=tracker_overrides,
        profile_key=profile_key,
    )

    if export_format == "pipe_support" and PIPE_SUPPORT_TEMPLATE_PATH.exists():
        wb = _export_pipe_support_workbook(rows)
        _write_detailed_tracker_sheet(wb, flat_rows, sheet_name="Detailed Error Tracker")
    elif export_format == "gpd" and GPD_TEMPLATE_PATH.exists():
        wb = _export_gpd_workbook(rows)
        _write_detailed_tracker_sheet(wb, flat_rows, sheet_name="Detailed Error Tracker")
    elif export_format in ("detailed", "simple", "pending_draft") and TEMPLATE_PATH.exists():
        wb = openpyxl.load_workbook(TEMPLATE_PATH)

        use_detailed = export_format in ("detailed", "pending_draft")
        if use_detailed:
            ws = wb["Sheet1 (2)"]
            max_col = 15
            extra_headers = [
                "Engineering Department",
                "PDF Filename",
                "Page Number",
                "Comment ID",
                "AI Interpretation",
                "Markup Type",
                "Related Drawing Element",
                "Markup Colour",
                "AI Confidence (%)",
                "Approval Status",
                "Approval Source",
                "Date & Time",
            ]
        else:
            ws = wb["Sheet1"]
            max_col = 10
            extra_headers = []

        _activate_sheet(wb, ws)

        # Clear template slot contents (rows 5..10) while preserving cell styles & borders
        for r in range(5, 11):
            for c in range(2, max_col + len(extra_headers) + 1):
                ws.cell(r, c).value = None

        if export_format == "pending_draft":
            ws.cell(1, 16).value = "DRAFT - UNAPPROVED PENDING REVIEW RECORDS"
            ws.cell(1, 16).font = Font(bold=True, color="9C0006")
            ws.cell(1, 16).fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
            ws.sheet_properties.tabColor = "FFC7CE"

        _prepare_data_rows_preserving_instructions(ws, len(rows), max_col=max_col)

        if use_detailed:
            for offset, hdr in enumerate(extra_headers):
                c = ws.cell(4, 16 + offset, hdr)
                c.font = _HEADER_FONT
                c.fill = _HEADER_FILL
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                ws.column_dimensions[get_column_letter(16 + offset)].width = 24

        for idx, item in enumerate(rows):
            r = 5 + idx
            excel_date = _parse_excel_date(item["date"])

            if use_detailed:
                values = [
                    excel_date,
                    item["contract_number"],
                    item["plant_name"],
                    item["epod_wo_number"],
                    item["scope_of_work"],
                    item["ucc_i_designer"],
                    item["ucc_i_checker"],
                    item["drawing_number"],
                    item["drawing_title"],
                    item["errors_description"],
                    item["category_of_error"],
                    item["error_code"],
                    item["number_of_drawings"],
                    item["number_of_repetitive_error"],
                ]
                extra_vals = [
                    item["department"],
                    item["pdf_filename"],
                    item["page_number"],
                    item["comment_uid"],
                    item["ai_interpretation"],
                    item["markup_type"],
                    item["related_element"],
                    item["markup_colour"],
                    item["confidence_score"],
                    item["approval_status"],
                    item["approval_source"],
                    item["timestamp"],
                ]
            else:
                values = [
                    excel_date,
                    item["contract_number"],
                    item["plant_name"],
                    item["epod_wo_number"],
                    item["ucc_i_designer"],
                    item["drawing_number"],
                    item["drawing_title"],
                    item["errors_description"],
                    item["category_of_error"],
                ]
                extra_vals = []

            for offset, val in enumerate(values):
                cell = ws.cell(r, 2 + offset)
                cell.value = val
                if offset == 0 and isinstance(val, date):
                    cell.number_format = "yyyy-mm-dd"

            for offset, val in enumerate(extra_vals):
                cell = ws.cell(r, 16 + offset)
                cell.value = val
                cell.alignment = Alignment(vertical="top", wrap_text=True)

            ws.row_dimensions[r].height = _estimate_wrapped_row_height(
                ws, r, 2, max_col + len(extra_vals)
            )

        if not use_detailed:
            _write_detailed_tracker_sheet(wb, flat_rows, sheet_name="Detailed Error Tracker")
    else:
        # Standalone clean workbook fallback when company .xlsx templates are not present on a fresh machine
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        _write_detailed_tracker_sheet(wb, flat_rows, sheet_name="Detailed Error Tracker")

    # Sheet 2: Repetitive Error Summary (required in EVERY exported workbook)
    _write_repetitive_summary_sheet(
        wb=wb,
        flat_rows=flat_rows,
        summary_bars=summary_bars,
        department=department,
        contract_number=contract_number,
        date_from=datetime_from or date_from,
        date_to=datetime_to or date_to,
        selected_pdf_count=meta.get("selected_pdf_count", 0),
    )

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    fname = f"UCC_Error_Tracker_{export_format}_{ts}.xlsx"
    out_path = EXPORT_DIR / fname
    wb.save(out_path)

    hist = ExportHistory(
        project_id=project_id,
        export_format=export_format,
        file_name=fname,
        file_path=str(out_path),
        record_count=len(rows),
        filters_json=json.dumps(
            {
                "department": department,
                "document_id": document_id,
                "document_ids": document_ids,
                "contract_number": contract_number,
                "category_name": category_name,
                "recent_mode": recent_mode,
                "date_from": datetime_from or date_from,
                "date_to": datetime_to or date_to,
                "include_ai_approved": include_ai_approved,
                "include_human_approved": include_human_approved,
                "tracker_overrides": tracker_overrides or {},
            }
        ),
    )
    db.add(hist)
    db.commit()
    db.refresh(hist)
    return hist
