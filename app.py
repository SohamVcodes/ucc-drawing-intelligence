"""
UCC Intelligent Drawing Comments Extraction and Analysis Tool
--------------------------------------------------------------
Main Streamlit dashboard for:
1. Uploading PDF, PNG, and JPG engineering drawings (or loading synthetic samples).
2. Extracting existing digital PDF annotations deterministically with PyMuPDF.
3. Identifying handwritten & flattened reviewer markups using Google Gemini multimodal AI.
4. Reviewing, editing, deleting, and approving structured comments.
5. Viewing Error Frequency & Cumulative Pareto charts via Plotly.
6. Exporting approved comments to a formatted Excel Error Tracker.
"""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd
import streamlit as st

from analytics import (
    build_error_frequency_figure,
    build_pareto_figure,
    compute_kpis,
    records_to_dataframe,
)
from config import (
    DEFAULT_ERROR_CATEGORIES,
    is_api_key_configured,
    load_app_config,
    mask_api_key,
)
from excel_exporter import generate_excel_tracker
from gemini_extractor import (
    GeminiAPIError,
    GeminiAuthError,
    GeminiConfigError,
    GeminiRateLimitError,
    extract_comments_with_gemini,
)
from models import DrawingCommentRecord
from pdf_processor import (
    FileProcessingError,
    UnsupportedFileError,
    extract_digital_pdf_annotations,
    get_pdf_page_count,
    render_drawing_previews,
    validate_uploaded_file,
)
from sample_generator import ensure_synthetic_samples_exist, get_synthetic_demo_records

st.set_page_config(
    page_title="UCC Drawing Comments Extraction & Analysis",
    page_icon="📐",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _init_session_state() -> None:
    """Initialize Streamlit session state keys cleanly."""
    if "records" not in st.session_state:
        st.session_state.records = []
    if "active_categories" not in st.session_state:
        st.session_state.active_categories = list(DEFAULT_ERROR_CATEGORIES)
    if "loaded_drawings" not in st.session_state:
        # Dict[file_name, {"bytes": bytes, "ext": str, "mime": str, "is_synthetic": bool}]
        st.session_state.loaded_drawings = {}
    if "last_raw_json" not in st.session_state:
        st.session_state.last_raw_json = []
    if "session_api_key" not in st.session_state:
        st.session_state.session_api_key = ""


def _next_error_number() -> int:
    """Return the next sequential integer for ERR-XXX IDs."""
    max_num = 0
    for rec in st.session_state.records:
        if rec.error_id.startswith("ERR-"):
            try:
                num = int(rec.error_id.split("-")[1])
                max_num = max(max_num, num)
            except (IndexError, ValueError):
                continue
    return max_num + 1


def _render_sidebar(config) -> tuple[str, str, list[str]]:
    """Render configuration, error categories, and synthetic sample controls."""
    st.sidebar.title("Configuration")

    # 1. API & Model Configuration
    st.sidebar.subheader("Gemini API Settings")
    if st.sidebar.button("Reload .env File", width="stretch"):
        config = load_app_config(override_env=True)
        st.sidebar.success("Reloaded `.env` configuration.")

    env_key_ok = is_api_key_configured(config.gemini_api_key)
    st.sidebar.caption(f"`.env` API Key: **{mask_api_key(config.gemini_api_key)}**")

    session_key_input = st.sidebar.text_input(
        "Session API Key Override (optional)",
        value=st.session_state.session_api_key,
        type="password",
        help="Optional override if GEMINI_API_KEY is not yet set in `.env`. Never stored to disk.",
    )
    st.session_state.session_api_key = session_key_input.strip()

    effective_api_key = (
        st.session_state.session_api_key
        if is_api_key_configured(st.session_state.session_api_key)
        else config.gemini_api_key
    )

    if not is_api_key_configured(effective_api_key):
        st.sidebar.warning(
            "No valid `GEMINI_API_KEY` detected. Add it to `.env` or enter a session key above."
        )
    elif not env_key_ok:
        st.sidebar.info("Using temporary session API key.")

    model_name = st.sidebar.text_input(
        "Gemini Flash Model",
        value=config.gemini_model,
        help="Configured via GEMINI_MODEL in `.env` (e.g., gemini-3.5-flash).",
    ).strip() or config.gemini_model

    st.sidebar.divider()

    # 2. Configurable Error Categories
    st.sidebar.subheader("Configurable Error Categories")
    categories_text = st.sidebar.text_area(
        "One category per line",
        value="\n".join(st.session_state.active_categories),
        height=210,
        help="Add, rename, or remove categories used by Gemini classification and manual review.",
    )
    parsed_categories = [line.strip() for line in categories_text.splitlines() if line.strip()]
    if parsed_categories:
        st.session_state.active_categories = parsed_categories

    if st.sidebar.button("Reset Default Categories", width="stretch"):
        st.session_state.active_categories = list(DEFAULT_ERROR_CATEGORIES)
        st.rerun()

    st.sidebar.divider()

    # 3. Synthetic Sample Data Controls
    st.sidebar.subheader("Synthetic Sample Data")
    st.sidebar.caption(
        "Use clearly labelled **SYNTHETIC** drawings for safe testing without confidential UCC files."
    )

    if st.sidebar.button("Load Synthetic Sample Drawings", width="stretch"):
        sample_paths = ensure_synthetic_samples_exist()
        for sample_path in sample_paths:
            raw_bytes = sample_path.read_bytes()
            ext, mime = validate_uploaded_file(sample_path.name, raw_bytes)
            st.session_state.loaded_drawings[sample_path.name] = {
                "bytes": raw_bytes,
                "ext": ext,
                "mime": mime,
                "is_synthetic": True,
            }
        st.sidebar.success(f"Loaded {len(sample_paths)} synthetic sample drawings.")

    if st.sidebar.button("Load Synthetic Demo Extraction (Offline)", width="stretch"):
        st.session_state.records = get_synthetic_demo_records()
        st.session_state.last_raw_json = [
            r.to_required_json() for r in st.session_state.records
        ]
        st.sidebar.success("Loaded 8 synthetic demo records for offline review & analytics.")

    return effective_api_key, model_name, st.session_state.active_categories


def _render_kpis(records: list[DrawingCommentRecord]) -> None:
    """Display top-level metric cards."""
    kpis = compute_kpis(records)
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Total Comments", kpis["total"])
    col2.metric("Approved", kpis["approved"])
    col3.metric("Pending Review", kpis["pending"])
    col4.metric("Review Required Flag", kpis["review_required"])
    col5.metric("Top Error Category", kpis["top_category"])


def _render_upload_and_extract_tab(
    api_key: str,
    model_name: str,
    categories: list[str],
) -> None:
    """Tab 1: Drawing upload, preview, PyMuPDF annotation inspection, and Gemini extraction."""
    st.subheader("1. Upload Engineering Drawings (PDF, PNG, JPG)")

    uploaded_files = st.file_uploader(
        "Upload one or more marked-up engineering drawings",
        type=["pdf", "png", "jpg", "jpeg"],
        accept_multiple_files=True,
        help="Supported formats: PDF (digital + flattened/handwritten markups), PNG, JPG/JPEG.",
    )

    if uploaded_files:
        for uploaded in uploaded_files:
            try:
                file_bytes = uploaded.getvalue()
                ext, mime = validate_uploaded_file(uploaded.name, file_bytes)
                st.session_state.loaded_drawings[uploaded.name] = {
                    "bytes": file_bytes,
                    "ext": ext,
                    "mime": mime,
                    "is_synthetic": uploaded.name.upper().startswith("SYNTHETIC"),
                }
            except (UnsupportedFileError, FileProcessingError) as exc:
                st.error(f"File error for **{uploaded.name}**: {exc}")

    drawings = st.session_state.loaded_drawings
    if not drawings:
        st.info(
            "Upload a PDF/PNG/JPG drawing above, or click **Load Synthetic Sample Drawings** "
            "in the sidebar to test safely without confidential UCC drawings."
        )
        return

    col_select, col_clear = st.columns([4, 1])
    drawing_names = list(drawings.keys())
    selected_name = col_select.selectbox("Select Drawing to Preview / Analyze", drawing_names)
    if col_clear.button("Clear Loaded Files", width="stretch"):
        st.session_state.loaded_drawings = {}
        st.rerun()

    selected = drawings[selected_name]
    if selected["is_synthetic"]:
        st.warning(f"**SYNTHETIC SAMPLE FILE:** `{selected_name}` (Safe non-confidential test data)")

    # Preview & PyMuPDF Digital Annotation check
    col_preview, col_details = st.columns([3, 2])
    digital_annots = []
    if selected["ext"] == "pdf":
        try:
            page_count = get_pdf_page_count(selected["bytes"])
            digital_annots = extract_digital_pdf_annotations(selected["bytes"])
        except Exception as exc:
            st.error(f"PyMuPDF failed to inspect `{selected_name}`: {exc}")
            page_count = 0
    else:
        page_count = 1

    with col_preview:
        st.markdown("**Drawing Preview**")
        try:
            previews = render_drawing_previews(selected["bytes"], selected["ext"], dpi=140, max_pages=5)
            for page_num, img_bytes in previews:
                st.image(
                    img_bytes,
                    caption=f"{selected_name} — Page {page_num}" + (f" of {page_count}" if page_count > 1 else ""),
                    width="stretch",
                )
            if selected["ext"] == "pdf" and page_count > 5:
                st.caption(f"Showing first 5 of {page_count} pages in preview (all pages are still processed).")
        except Exception as exc:
            st.error(f"Could not render drawing preview: {exc}")

    with col_details:
        st.markdown("**Pre-Scan: PyMuPDF Digital PDF Annotations**")
        if selected["ext"] != "pdf":
            st.caption("Image file uploaded (PNG/JPG). Digital PDF annotations are only applicable to PDFs.")
        elif not digital_annots:
            st.info("No digital PDF annotations found. Comments may be flattened or handwritten.")
        else:
            st.success(f"Found **{len(digital_annots)}** digital PDF annotation(s) via PyMuPDF:")
            for idx, annot in enumerate(digital_annots, start=1):
                st.markdown(
                    f"- **#{idx} (Page {annot.page_number}, {annot.annot_type}):** `{annot.content}`"
                )

        st.divider()
        st.markdown("**Run Extraction**")

        extract_clicked = st.button(
            f"Analyze '{selected_name}' with Gemini + PyMuPDF",
            type="primary",
            width="stretch",
        )
        extract_all_clicked = st.button(
            f"Analyze ALL ({len(drawing_names)}) Loaded Drawings",
            width="stretch",
        )

        if selected["ext"] == "pdf" and digital_annots:
            if st.button(
                "Import PyMuPDF Digital Annotations Only (No API Call)",
                width="stretch",
            ):
                start_num = _next_error_number()
                imported = []
                for offset, annot in enumerate(digital_annots):
                    imported.append(
                        DrawingCommentRecord(
                            error_id=f"ERR-{start_num + offset:03d}",
                            drawing_number="Not Visible",
                            page_number=annot.page_number,
                            original_comment=annot.content,
                            error_category="Other" if "Other" in categories else categories[0],
                            interpretation=f"Imported from PDF {annot.annot_type} annotation ({annot.author}).",
                            review_required=True,
                            source="Digital PDF Annotation (PyMuPDF)",
                            approval_status="Pending Review",
                            file_name=selected_name,
                        )
                    )
                st.session_state.records.extend(imported)
                st.session_state.last_raw_json = [r.to_required_json() for r in st.session_state.records]
                st.success(f"Imported {len(imported)} digital annotation(s) into the Review tab.")
                st.rerun()

    targets = drawing_names if extract_all_clicked else ([selected_name] if extract_clicked else [])
    if targets:
        _run_extraction_batch(targets, drawings, api_key, model_name, categories)


def _run_extraction_batch(
    target_names: list[str],
    drawings: dict,
    api_key: str,
    model_name: str,
    categories: list[str],
) -> None:
    """Execute PyMuPDF + Gemini extraction for one or more drawings with full error handling."""
    total_added = 0
    for name in target_names:
        item = drawings[name]
        with st.spinner(f"Analyzing `{name}` using `{model_name}`..."):
            try:
                digital_annots = (
                    extract_digital_pdf_annotations(item["bytes"])
                    if item["ext"] == "pdf"
                    else []
                )
                new_records, detected_dwg = extract_comments_with_gemini(
                    api_key=api_key,
                    model_name=model_name,
                    file_name=name,
                    file_bytes=item["bytes"],
                    file_ext=item["ext"],
                    mime_type=item["mime"],
                    categories=categories,
                    digital_annotations=digital_annots,
                    starting_id_number=_next_error_number(),
                )
                st.session_state.records.extend(new_records)
                st.session_state.last_raw_json = [
                    r.to_required_json() for r in st.session_state.records
                ]
                total_added += len(new_records)
                st.success(
                    f"`{name}`: Extracted **{len(new_records)}** comment(s) "
                    f"(Detected Drawing No: `{detected_dwg}`)."
                )
            except GeminiConfigError as exc:
                st.error(f"Configuration Error: {exc}")
                break
            except GeminiAuthError as exc:
                st.error(f"Invalid API Key / Auth Error: {exc}")
                break
            except GeminiRateLimitError as exc:
                st.warning(f"Rate Limit Reached: {exc}")
                break
            except GeminiAPIError as exc:
                st.error(f"Gemini API Failure for `{name}`: {exc}")
            except (UnsupportedFileError, FileProcessingError) as exc:
                st.error(f"File Validation Error for `{name}`: {exc}")
            except Exception as exc:
                st.error(f"Unexpected Error processing `{name}`: {exc}")

    if total_added > 0:
        st.info("Switch to the **2. Verify, Edit & Approve** tab to inspect and approve comments.")


def _render_review_and_approve_tab(categories: list[str]) -> None:
    """Tab 2: Human-in-the-loop review, edit, delete, approve, and JSON inspection."""
    st.subheader("2. Verify, Edit, Delete & Approve Extracted Comments")

    records: list[DrawingCommentRecord] = st.session_state.records
    if not records:
        st.info("No extracted comments yet. Upload & analyze a drawing or load Synthetic Demo data.")
        return

    # Bulk approval / cleanup controls
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("Approve All Clear Items", width="stretch"):
        for rec in st.session_state.records:
            if not rec.review_required:
                rec.approval_status = "Approved"
        st.rerun()

    if c2.button("Approve All Comments", width="stretch"):
        for rec in st.session_state.records:
            rec.approval_status = "Approved"
        st.rerun()

    if c3.button("Reset All to Pending", width="stretch"):
        for rec in st.session_state.records:
            rec.approval_status = "Pending Review"
        st.rerun()

    if c4.button("Clear All Comments", width="stretch"):
        st.session_state.records = []
        st.session_state.last_raw_json = []
        st.rerun()

    df = records_to_dataframe(records)

    # Ensure every category currently present in rows is represented in dropdown options
    dropdown_categories = list(dict.fromkeys(list(categories) + df["Error Category"].dropna().tolist()))

    st.caption(
        "Edit any cell directly, add new rows at the bottom, or select rows on the left and press "
        "`Delete` to remove false positives. Click **Save Table Changes** to commit edits."
    )

    edited_df = st.data_editor(
        df,
        num_rows="dynamic",
        width="stretch",
        hide_index=True,
        column_config={
            "Error ID": st.column_config.TextColumn("Error ID", required=True),
            "Drawing Number": st.column_config.TextColumn("Drawing Number", required=True),
            "Page Number": st.column_config.NumberColumn("Page Number", min_value=1, step=1, required=True),
            "Original Comment": st.column_config.TextColumn("Original Comment", width="large", required=True),
            "Error Category": st.column_config.SelectboxColumn(
                "Error Category",
                options=dropdown_categories,
                required=True,
            ),
            "Interpretation": st.column_config.TextColumn("Interpretation", width="large"),
            "Review Required": st.column_config.CheckboxColumn("Review Required"),
            "Source": st.column_config.TextColumn("Source", disabled=True),
            "Approval Status": st.column_config.SelectboxColumn(
                "Approval Status",
                options=["Pending Review", "Approved"],
                required=True,
            ),
            "File Name": st.column_config.TextColumn("File Name"),
        },
        key="comments_editor",
    )

    col_save, col_del_sel = st.columns([2, 3])
    if col_save.button("Save Table Changes", type="primary", width="stretch"):
        updated_records: list[DrawingCommentRecord] = []
        for idx, row in edited_df.iterrows():
            err_id = str(row.get("Error ID") or f"ERR-{idx + 1:03d}").strip()
            dwg_no = str(row.get("Drawing Number") or "Not Visible").strip()
            page_val = row.get("Page Number")
            page_num = int(page_val) if pd.notna(page_val) and int(page_val) >= 1 else 1
            orig = str(row.get("Original Comment") or "[UNREADABLE]").strip()
            cat = str(row.get("Error Category") or categories[0]).strip()
            interp = str(row.get("Interpretation") or "Manual review required.").strip()
            rev_req = bool(row.get("Review Required")) if pd.notna(row.get("Review Required")) else False
            src = str(row.get("Source") or "Manual Entry").strip()
            status = str(row.get("Approval Status") or "Pending Review").strip()
            if status not in ("Pending Review", "Approved"):
                status = "Pending Review"
            fname = str(row.get("File Name") or "").strip()

            updated_records.append(
                DrawingCommentRecord(
                    error_id=err_id,
                    drawing_number=dwg_no,
                    page_number=page_num,
                    original_comment=orig,
                    error_category=cat,
                    interpretation=interp,
                    review_required=rev_req,
                    source=src,
                    approval_status=status,
                    file_name=fname,
                )
            )
        st.session_state.records = updated_records
        st.session_state.last_raw_json = [r.to_required_json() for r in updated_records]
        st.success("Saved table edits, additions, and deletions.")
        st.rerun()

    with col_del_sel:
        existing_ids = [r.error_id for r in st.session_state.records]
        to_delete = st.multiselect("Quick Delete by Error ID", options=existing_ids)
        if to_delete and st.button("Delete Selected Error IDs", width="stretch"):
            st.session_state.records = [
                r for r in st.session_state.records if r.error_id not in set(to_delete)
            ]
            st.session_state.last_raw_json = [r.to_required_json() for r in st.session_state.records]
            st.success(f"Deleted {len(to_delete)} comment(s).")
            st.rerun()

    # Structured JSON Inspection & Download
    with st.expander("View / Download Structured JSON Output"):
        required_json_payload = [r.to_required_json() for r in st.session_state.records]
        json_str = json.dumps(required_json_payload, indent=2, ensure_ascii=False)
        st.code(json_str, language="json")
        st.download_button(
            label="Download Structured JSON",
            data=json_str.encode("utf-8"),
            file_name="ucc_drawing_comments.json",
            mime="application/json",
        )


def _render_analytics_tab() -> None:
    """Tab 3: Plotly Error Frequency & Cumulative Pareto Charts."""
    st.subheader("3. Error Analytics & Pareto Analysis")

    records: list[DrawingCommentRecord] = st.session_state.records
    if not records:
        st.info("No data available for charts yet. Extract comments or load Synthetic Demo data first.")
        return

    scope = st.radio(
        "Analytics Scope",
        options=["All Extracted Comments", "Approved Comments Only"],
        horizontal=True,
    )

    filtered = (
        [r for r in records if r.approval_status == "Approved"]
        if scope == "Approved Comments Only"
        else records
    )

    if not filtered:
        st.warning("No approved comments yet. Approve comments in Tab 2 or switch to 'All Extracted Comments'.")
        return

    df = records_to_dataframe(filtered)
    col_left, col_right = st.columns(2)
    with col_left:
        st.plotly_chart(
            build_error_frequency_figure(df, title_suffix=scope),
            width="stretch",
        )
    with col_right:
        st.plotly_chart(
            build_pareto_figure(df, title_suffix=scope),
            width="stretch",
        )

    # Category Breakdown Table
    summary = df["Error Category"].value_counts().reset_index()
    summary.columns = ["Error Category", "Count"]
    total = summary["Count"].sum()
    summary["Share (%)"] = (summary["Count"] / total * 100.0).round(1)
    summary["Cumulative (%)"] = (summary["Count"].cumsum() / total * 100.0).round(1)
    st.markdown("**Category Frequency & Cumulative Pareto Table**")
    st.dataframe(summary, width="stretch", hide_index=True)


def _render_export_tab() -> None:
    """Tab 4: Export Approved Comments into an Excel Error Tracker."""
    st.subheader("4. Export Approved Comments to Excel Error Tracker")

    records: list[DrawingCommentRecord] = st.session_state.records
    if not records:
        st.info("No comments available to export yet.")
        return

    approved_records = [r for r in records if r.approval_status == "Approved"]
    pending_records = [r for r in records if r.approval_status != "Approved"]

    col1, col2 = st.columns(2)
    col1.metric("Approved Comments Ready for Export", len(approved_records))
    col2.metric("Pending Review Comments Excluded by Default", len(pending_records))

    include_pending = st.checkbox(
        "Also include Pending Review comments in the Excel export",
        value=False,
    )

    export_records = records if include_pending else approved_records
    if not export_records:
        st.warning(
            "There are 0 approved comments to export. Approve comments in "
            "**2. Verify, Edit & Approve**, or enable the checkbox above."
        )
        return

    st.markdown("**Export Preview**")
    st.dataframe(records_to_dataframe(export_records), width="stretch", hide_index=True)

    try:
        xlsx_bytes = generate_excel_tracker(export_records)
        st.download_button(
            label=f"Download Excel Error Tracker ({len(export_records)} rows)",
            data=xlsx_bytes,
            file_name="UCC_Drawing_Error_Tracker.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )
    except Exception as exc:
        st.error(f"Failed to generate Excel Error Tracker: {exc}")


def main() -> None:
    """Application entrypoint."""
    _init_session_state()
    config = load_app_config(override_env=False)

    st.title("UCC Intelligent Drawing Comments Extraction & Analysis Tool")
    st.caption(
        "Extract digital PDF annotations (PyMuPDF) & handwritten/flattened markups (Google Gemini), "
        "verify with human-in-the-loop review, analyze Pareto trends, and export to Excel."
    )

    api_key, model_name, categories = _render_sidebar(config)
    _render_kpis(st.session_state.records)

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "1. Upload & Extract",
            "2. Verify, Edit & Approve",
            "3. Analytics & Pareto",
            "4. Export Error Tracker",
        ]
    )

    with tab1:
        _render_upload_and_extract_tab(api_key, model_name, categories)
    with tab2:
        _render_review_and_approve_tab(categories)
    with tab3:
        _render_analytics_tab()
    with tab4:
        _render_export_tab()


if __name__ == "__main__":
    main()
