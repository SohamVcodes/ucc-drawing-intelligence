"""
Excel Error Tracker generator using Pandas and OpenPyXL.

Creates a clean, formatted `.xlsx` workbook in memory containing:
1. `Error Tracker`: All approved (or selected) comments with styling, filters, and highlights.
2. `Category Summary`: Frequency and cumulative Pareto percentages per error category.
"""

from __future__ import annotations

from io import BytesIO
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from models import DrawingCommentRecord


def generate_excel_tracker(records: list[DrawingCommentRecord]) -> bytes:
    """
    Build a formatted Excel Error Tracker workbook from DrawingCommentRecord items.

    Returns:
        Raw bytes of the `.xlsx` file ready for Streamlit download.
    """
    if not records:
        raise ValueError("Cannot generate an Excel Error Tracker with zero records.")

    tracker_df = pd.DataFrame([record.to_tracker_row() for record in records])

    # Build summary sheet data for QA/QC reporting
    summary_counts = (
        tracker_df["Error Category"]
        .fillna("Other")
        .value_counts()
        .reset_index()
    )
    summary_counts.columns = ["Error Category", "Count"]
    total = summary_counts["Count"].sum()
    summary_counts["Share (%)"] = (summary_counts["Count"] / total * 100.0).round(2)
    summary_counts["Cumulative (%)"] = (
        summary_counts["Count"].cumsum() / total * 100.0
    ).round(2)

    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        tracker_df.to_excel(writer, sheet_name="Error Tracker", index=False)
        summary_counts.to_excel(writer, sheet_name="Category Summary", index=False)

        _style_tracker_sheet(writer.sheets["Error Tracker"], tracker_df)
        _style_summary_sheet(writer.sheets["Category Summary"], summary_counts)

    output.seek(0)
    return output.getvalue()


def _style_tracker_sheet(worksheet, df: pd.DataFrame) -> None:
    """Apply header styling, column widths, text wrap, and review highlights."""
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    review_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    approved_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(df.columns))}{len(df) + 1}"

    # Style headers
    for col_idx in range(1, len(df.columns) + 1):
        cell = worksheet.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    worksheet.row_dimensions[1].height = 26

    # Explicit sensible column widths for engineering readability
    width_map = {
        "Error ID": 12,
        "Drawing Number": 22,
        "Page Number": 13,
        "Original Comment": 42,
        "Error Category": 28,
        "Interpretation": 46,
        "Review Required": 16,
        "Source": 30,
        "Approval Status": 17,
        "File Name": 28,
    }

    review_col_idx = list(df.columns).index("Review Required") + 1
    status_col_idx = list(df.columns).index("Approval Status") + 1

    for col_idx, col_name in enumerate(df.columns, start=1):
        col_letter = get_column_letter(col_idx)
        worksheet.column_dimensions[col_letter].width = width_map.get(col_name, 20)

    for row_idx in range(2, len(df) + 2):
        review_val = worksheet.cell(row=row_idx, column=review_col_idx).value
        status_val = worksheet.cell(row=row_idx, column=status_col_idx).value

        for col_idx in range(1, len(df.columns) + 1):
            cell = worksheet.cell(row=row_idx, column=col_idx)
            cell.alignment = Alignment(vertical="top", wrap_text=True)

        if review_val is True:
            worksheet.cell(row=row_idx, column=review_col_idx).fill = review_fill
        if status_val == "Approved":
            worksheet.cell(row=row_idx, column=status_col_idx).fill = approved_fill


def _style_summary_sheet(worksheet, df: pd.DataFrame) -> None:
    """Format the Category Summary worksheet."""
    header_fill = PatternFill(start_color="2E75B6", end_color="2E75B6", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)

    worksheet.freeze_panes = "A2"
    for col_idx, col_name in enumerate(df.columns, start=1):
        cell = worksheet.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        worksheet.column_dimensions[get_column_letter(col_idx)].width = max(len(col_name) + 6, 18)

    for row_idx in range(2, len(df) + 2):
        for col_idx in range(1, len(df.columns) + 1):
            worksheet.cell(row=row_idx, column=col_idx).alignment = Alignment(vertical="center")
