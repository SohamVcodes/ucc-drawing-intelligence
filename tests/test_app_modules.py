"""
Automated pytest suite for the UCC Intelligent Drawing Comments Extraction and Analysis Tool.

Covers:
1. Configuration & API key masking/validation (`config.py`).
2. Pydantic structured output & required JSON fields (`models.py`).
3. File validation & PyMuPDF digital annotation extraction (`pdf_processor.py`).
4. Synthetic sample generation & non-empty outputs (`sample_generator.py`).
5. Gemini extractor error handling (missing key, auth error, rate limit, mocked structured output) (`gemini_extractor.py`).
6. Plotly frequency & Pareto charts (`analytics.py`).
7. Excel Error Tracker generation & sheet verification (`excel_exporter.py`).
"""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import openpyxl
import pytest
from google.genai import errors as genai_errors

from analytics import (
    build_error_frequency_figure,
    build_pareto_figure,
    compute_kpis,
    records_to_dataframe,
)
from config import DEFAULT_ERROR_CATEGORIES, is_api_key_configured, mask_api_key
from excel_exporter import generate_excel_tracker
from gemini_extractor import (
    GeminiAuthError,
    GeminiConfigError,
    GeminiRateLimitError,
    extract_comments_with_gemini,
)
from models import DrawingCommentRecord, ExtractedCommentItem, GeminiExtractionResponse
from pdf_processor import (
    FileProcessingError,
    UnsupportedFileError,
    extract_digital_pdf_annotations,
    render_drawing_previews,
    validate_uploaded_file,
)
from sample_generator import ensure_synthetic_samples_exist, get_synthetic_demo_records


def test_api_key_helpers():
    assert not is_api_key_configured("")
    assert not is_api_key_configured("your_gemini_api_key_here")
    assert is_api_key_configured("AIzaSyTestKey123456789")
    assert mask_api_key("your_gemini_api_key_here") == "Not configured"
    assert mask_api_key("AIzaSyTestKey123456789") == "AIza...6789"


def test_required_json_structure():
    record = DrawingCommentRecord(
        error_id="ERR-001",
        drawing_number="SYNTH-UCC-PFD-101",
        page_number=1,
        original_comment="Check valve tag PCV-204",
        error_category="Tag / Equipment ID Mismatch",
        interpretation="Confirm valve tag against instrument index.",
        review_required=True,
    )
    payload = record.to_required_json()
    assert list(payload.keys()) == [
        "Error ID",
        "Drawing number",
        "Page number",
        "Original comment",
        "Error category",
        "Interpretation",
        "Review required",
    ]


def test_file_validation_errors():
    with pytest.raises(UnsupportedFileError):
        validate_uploaded_file("notes.txt", b"hello")

    with pytest.raises(FileProcessingError):
        validate_uploaded_file("empty.pdf", b"")

    with pytest.raises(FileProcessingError):
        validate_uploaded_file("corrupt.png", b"not-an-image")


def test_synthetic_samples_and_pymupdf_extraction():
    sample_paths = ensure_synthetic_samples_exist()
    assert len(sample_paths) == 3
    pdf_path, png_path, jpg_path = sample_paths
    assert pdf_path.exists() and png_path.exists() and jpg_path.exists()

    pdf_bytes = pdf_path.read_bytes()
    ext, mime = validate_uploaded_file(pdf_path.name, pdf_bytes)
    assert ext == "pdf"
    assert mime == "application/pdf"

    digital_annots = extract_digital_pdf_annotations(pdf_bytes)
    assert len(digital_annots) == 2
    assert any("P-102B" in a.content for a in digital_annots)
    assert any("isolation ball valve" in a.content for a in digital_annots)

    previews = render_drawing_previews(pdf_bytes, "pdf")
    assert len(previews) == 2


def test_gemini_missing_key_error():
    with pytest.raises(GeminiConfigError):
        extract_comments_with_gemini(
            api_key="",
            model_name="gemini-3.5-flash",
            file_name="test.png",
            file_bytes=b"fake",
            file_ext="png",
            mime_type="image/png",
            categories=DEFAULT_ERROR_CATEGORIES,
            digital_annotations=[],
        )


def test_gemini_auth_and_rate_limit_error_handling():
    mock_client = MagicMock()

    # Simulate HTTP 401/403 API key error
    auth_err = genai_errors.APIError(code=401, response_json={"error": {"message": "API key not valid"}})
    mock_client.models.generate_content.side_effect = auth_err

    with patch("gemini_extractor.genai.Client", return_value=mock_client):
        with pytest.raises(GeminiAuthError):
            extract_comments_with_gemini(
                api_key="AIzaFakeInvalidKey12345",
                model_name="gemini-3.5-flash",
                file_name="test.png",
                file_bytes=b"fake-bytes",
                file_ext="png",
                mime_type="image/png",
                categories=DEFAULT_ERROR_CATEGORIES,
                digital_annotations=[],
            )

    # Simulate HTTP 429 rate limit error
    rate_err = genai_errors.APIError(code=429, response_json={"error": {"message": "RESOURCE_EXHAUSTED"}})
    mock_client.models.generate_content.side_effect = rate_err

    with patch("gemini_extractor.genai.Client", return_value=mock_client):
        with pytest.raises(GeminiRateLimitError):
            extract_comments_with_gemini(
                api_key="AIzaFakeValidFormat12345",
                model_name="gemini-3.5-flash",
                file_name="test.png",
                file_bytes=b"fake-bytes",
                file_ext="png",
                mime_type="image/png",
                categories=DEFAULT_ERROR_CATEGORIES,
                digital_annotations=[],
            )


def test_gemini_mocked_structured_extraction_and_digital_merge():
    sample_paths = ensure_synthetic_samples_exist()
    pdf_bytes = sample_paths[0].read_bytes()
    digital_annots = extract_digital_pdf_annotations(pdf_bytes)

    mock_parsed = GeminiExtractionResponse(
        drawing_number_detected="SYNTH-UCC-PFD-101",
        comments=[
            ExtractedCommentItem(
                drawing_number="SYNTH-UCC-PFD-101",
                page_number=1,
                original_comment=digital_annots[0].content,
                error_category="Missing Detail / Callout",
                interpretation="Add standby pump P-102B in parallel.",
                review_required=False,
                is_digital_annotation=True,
            ),
            ExtractedCommentItem(
                drawing_number="SYNTH-UCC-PFD-101",
                page_number=1,
                original_comment="Check [UNREADABLE] bypass size",
                error_category="Unreadable / Needs Clarification",
                interpretation="Partially obscured note; manual check required.",
                review_required=False,  # Should be forced True due to [UNREADABLE]
                is_digital_annotation=False,
            ),
        ],
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(parsed=mock_parsed, text=None)

    with patch("gemini_extractor.genai.Client", return_value=mock_client):
        records, detected_dwg = extract_comments_with_gemini(
            api_key="AIzaFakeValidFormat12345",
            model_name="gemini-3.5-flash",
            file_name=sample_paths[0].name,
            file_bytes=pdf_bytes,
            file_ext="pdf",
            mime_type="application/pdf",
            categories=DEFAULT_ERROR_CATEGORIES,
            digital_annotations=digital_annots,
            starting_id_number=1,
        )

    assert detected_dwg == "SYNTH-UCC-PFD-101"
    # 2 from Gemini + 1 remaining PyMuPDF digital annotation preserved by safety net
    assert len(records) == 3
    assert records[0].error_id == "ERR-001"
    assert records[1].review_required is True
    assert records[2].source == "Digital PDF Annotation (PyMuPDF)"


def test_analytics_and_excel_export():
    demo_records = get_synthetic_demo_records()
    kpis = compute_kpis(demo_records)
    assert kpis["total"] == 8
    assert kpis["approved"] == 4

    df = records_to_dataframe(demo_records)
    freq_fig = build_error_frequency_figure(df)
    pareto_fig = build_pareto_figure(df)
    assert len(freq_fig.data) == 1
    assert len(pareto_fig.data) == 2

    approved = [r for r in demo_records if r.approval_status == "Approved"]
    xlsx_bytes = generate_excel_tracker(approved)
    wb = openpyxl.load_workbook(BytesIO(xlsx_bytes))
    assert "Error Tracker" in wb.sheetnames
    assert "Category Summary" in wb.sheetnames
    ws = wb["Error Tracker"]
    assert ws.max_row == len(approved) + 1


def test_streamlit_ui_smoke():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=15).run()
    assert not at.exception

    # Click "Load Synthetic Sample Drawings" (index 2) and "Load Synthetic Demo Extraction (Offline)" (index 3)
    at.sidebar.button[2].click().run()
    assert not at.exception
    at.sidebar.button[3].click().run()
    assert not at.exception

    metric_values = [m.value for m in at.metric]
    assert metric_values[:2] == ["8", "4"]
