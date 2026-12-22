"""
Comprehensive automated test suite for the UCC Intelligent Drawing Comments
Extraction and Analysis Tool (FastAPI backend, PDF engine, AI providers,
confidence gates, historical feedback, Excel export, and real UCC_DATASET checks).
"""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import openpyxl
import pytest
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.ai.anthropic_provider import AnthropicProvider
from backend.app.ai.base import AIAuthError, AIRateLimitError, ProviderCallResult
from backend.app.ai.gemini_provider import GeminiProvider
from backend.app.core.auth import get_current_user, hash_secret

from backend.app.ai.openai_compatible_provider import OpenAICompatibleProvider
from backend.app.core.config import (
    BASE_DIR,
    GPD_TEMPLATE_PATH,
    PIPE_SUPPORT_TEMPLATE_PATH,
    TEMPLATE_PATH,
    UCC_DATASET_DIR,
    UCC_NEW_DATASET_DIR,
)
from backend.app.core.database import Base, get_db
from backend.app.main import app
from backend.app.models.db_models import (
    BroadClassification,
    CorrectiveActionItem,
    Document,
    EngineeringDiscipline,
    ErrorCategory,
    ExtractedCandidate,
    HistoricalExample,
    MarkupColourProfile,
    MarkupColourRule,
    Project,
    ReviewEvent,
    SymbolReference,
    User,
)
from backend.app.schemas.schemas import AICandidateExtraction, AIPageAnalysisResponse, BoundingBoxSchema
from backend.app.services.analytics_service import compute_analytics
from backend.app.services.colour_engine import parse_folder_metadata_and_profile, resolve_markup_colour_convention
from backend.app.services.confidence import evaluate_candidate_confidence
from backend.app.services.excel_service import generate_ucc_excel_export
from backend.app.services.feedback import (
    import_historical_workbook_data,
    import_profile_workbook_data,
    parse_historical_workbook_preview,
    parse_profile_workbook_preview,
    record_approved_feedback,
    retrieve_similar_historical_examples,
)
from backend.app.services.pdf_engine import (
    detect_colored_markup_regions,
    extract_markup_crops,
    guess_discipline_from_context,
    inspect_document_pages,
    render_candidate_evidence_bytes,
    render_page_to_png,
)
from backend.app.services.seed_service import seed_database
from sample_generator import ensure_synthetic_samples_exist


def _fake_admin_user() -> User:
    return User(
        id=999,
        full_name="Test Admin",
        email="admin@test.local",
        password_hash="not-used",
        role="admin",
        department=None,
        is_active=True,
    )


@pytest.fixture()
def temp_db(tmp_path):
    db_file = tmp_path / "test_ucc.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    seed_database(db)
    try:
        yield db, TestingSession
    finally:
        db.close()
        engine.dispose()


def test_seeding_17_codes_13_broad_7_disciplines(temp_db):
    db, _ = temp_db
    assert db.query(EngineeringDiscipline).count() == 7
    assert db.query(BroadClassification).count() == 13
    cats = (
        db.query(ErrorCategory)
        .filter(ErrorCategory.profile_key == "GENERAL")
        .order_by(ErrorCategory.error_code.asc())
        .all()
    )
    assert len(cats) == 17
    assert cats[0].error_code == 1 and cats[0].name == "Construction Clearances"
    assert cats[-1].error_code == 17 and cats[-1].name == "Load Table Notes/Tittles"
    assert db.query(SymbolReference).count() == 8

    # Verify namespaced Pipe Support & GPD category hierarchies remain strictly separated
    ps_broad = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "PIPE_SUPPORT", ErrorCategory.category_tier == "broad").all()
    ps_spec = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "PIPE_SUPPORT", ErrorCategory.category_tier == "specific").all()
    gpd_cats = db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GPD").all()
    if PIPE_SUPPORT_TEMPLATE_PATH.exists():
        assert len(ps_broad) == 19
        assert len(ps_spec) == 39
    if GPD_TEMPLATE_PATH.exists():
        assert len(gpd_cats) == 41
    # Verify numerical code :3 collision safety
    uids = {c.category_uid for c in db.query(ErrorCategory).filter(ErrorCategory.error_code == 3).all()}
    assert "GENERAL:3" in uids
    if PIPE_SUPPORT_TEMPLATE_PATH.exists():
        assert "PIPE_SUPPORT:3" in uids
    if GPD_TEMPLATE_PATH.exists():
        assert "GPD:3" in uids

    # Seeded colour convention profiles
    profiles = {p.name: p for p in db.query(MarkupColourProfile).all()}
    assert "UCC Confirmed Markup Convention" in profiles
    assert "General Engineering Reference" in profiles
    ucc_green = next(r for r in profiles["UCC Confirmed Markup Convention"].rules if r.colour_name.lower() == "green")
    assert ucc_green.requires_action is False
    assert ucc_green.semantic_classification == "Checked / No action required"


@pytest.mark.skipif(not UCC_DATASET_DIR.exists(), reason="Local UCC_DATASET directory not present")
def test_real_ucc_dataset_pdf_engine_and_false_positive_filtering(tmp_path, monkeypatch):
    import backend.app.services.pdf_engine as pdf_mod

    monkeypatch.setattr(pdf_mod, "RENDER_CACHE_DIR", tmp_path / "renders")
    # 1. Electrical digital annotations
    elec_pdf = UCC_DATASET_DIR / "Electrical Engineering" / "54719-24_COMBINE_Comments.pdf"
    assert elec_pdf.exists()
    elec_pages = inspect_document_pages(elec_pdf, "pdf")
    assert len(elec_pages) == 16
    assert any(p.digital_annot_count > 0 for p in elec_pages)
    assert guess_discipline_from_context(elec_pdf.name, "Electrical Engineering") == "Electrical Engineering"

    # 2. Plakon highlight-only false-positive defense
    plakon_pdf = UCC_DATASET_DIR / "Plakon" / "U_EPK_232_EXE_EQ_3_A00_018020160_V01.pdf"
    plakon_pages = inspect_document_pages(plakon_pdf, "pdf")
    assert len(plakon_pages) == 1
    highlight_labels = [a.pre_label for a in plakon_pages[0].digital_annotations]
    assert "Highlight Only" in highlight_labels

    # 3. Structural AutoCAD SHX Text filtering
    struct_pdf = UCC_DATASET_DIR / "Structural & Physical Design" / "G-55905-01-002_Pre_.pdf"
    struct_pages = inspect_document_pages(struct_pdf, "pdf")
    assert len(struct_pages) == 1
    assert all(a.author.lower() != "autocad shx text" for a in struct_pages[0].digital_annotations)

    # 4. System Engineering Review done by Yes/No status filtering
    sys_pdf = UCC_DATASET_DIR / "System Engineering" / "M-70086-01-036_B_.pdf"
    sys_pages = inspect_document_pages(sys_pdf, "pdf")
    assert len(sys_pages) == 2
    assert any(a.pre_label == "Review Status Table" for a in sys_pages[0].digital_annotations)

    # 5. Pipe Support resilient xref handling
    ps_pdf = UCC_DATASET_DIR / "Pipe Support Engineering" / "SD-55767-03-445_A_.pdf"
    ps_pages = inspect_document_pages(ps_pdf, "pdf")
    assert len(ps_pages) == 1
    png_path = render_page_to_png(ps_pdf, "pdf", 1, document_id=99901, dpi=130)
    assert png_path.exists()

    # 6. Scanned PDF + colored markup regions + multi-scale crops
    scan_pdf = UCC_DATASET_DIR / "Electrical Engineering" / "Xerox Scan_10092025083530.pdf"
    scan_pages = inspect_document_pages(scan_pdf, "pdf")
    assert len(scan_pages) == 30
    assert scan_pages[0].is_scanned is True
    scan_png = render_page_to_png(scan_pdf, "pdf", 1, document_id=99902, dpi=130)
    regions = detect_colored_markup_regions(scan_png)
    assert len(regions) > 0
    crops = extract_markup_crops(scan_png, regions, document_id=99902, page_number=1)
    assert len(crops) > 0

    # 7. Raster JPG drawing support
    jpg_file = UCC_DATASET_DIR / "Structural & Physical Design" / "D-55905-01-001_A_.jpg"
    jpg_pages = inspect_document_pages(jpg_file, "jpg")
    assert len(jpg_pages) == 1
    assert jpg_pages[0].orientation == "Landscape"


def test_confidence_scoring_and_mandatory_safety_gates():
    matched_cat = {"id": 3, "error_code": 3, "name": "Weld", "keywords": ["weld", "fillet"], "threshold_override": None}

    # Case A: High-confidence digital genuine comment -> AI Approved
    cand_ok = AICandidateExtraction(
        candidate_type="Genuine reviewer comment",
        is_genuine_comment=True,
        original_comment_transcription="Add 1/4 fillet weld both sides",
        normalized_interpretation="Specify 1/4 inch fillet weld on both sides.",
        markup_type="Digital text comment",
        associated_engineering_symbol="Fillet Weld Symbol",
        drawing_element_referenced="Weld symbol",
        error_category="Weld",
        error_code=3,
        bbox=BoundingBoxSchema(x1=0.2, y1=0.2, x2=0.4, y2=0.3),
        is_digital_annotation_match=True,
        handwriting_or_text_clarity=98.0,
        association_clarity=96.0,
        symbol_clarity=95.0,
    )
    res_ok = evaluate_candidate_confidence(
        cand_ok, drawing_number="ASD-55333-08-151", matched_category=matched_cat,
        is_digital_exact=True, has_colored_markup_evidence=True,
        historical_similarity_score=85.0, is_duplicate_unresolved=False, threshold=90.0,
    )
    assert res_ok.overall_score >= 90.0
    assert res_ok.eligible_for_auto_approval is True
    assert res_ok.approval_status == "AI Approved"

    # Case B: Missing title block drawing number blocks auto-approval
    res_no_dwg = evaluate_candidate_confidence(
        cand_ok, drawing_number="Not Visible", matched_category=matched_cat,
        is_digital_exact=True, has_colored_markup_evidence=True,
        historical_similarity_score=85.0, is_duplicate_unresolved=False, threshold=90.0,
    )
    assert res_no_dwg.eligible_for_auto_approval is False
    assert res_no_dwg.approval_status == "Pending Review"

    # Case C: Unreadable handwriting blocks auto-approval
    cand_unread = cand_ok.model_copy(update={
        "original_comment_transcription": "Check [UNREADABLE] weld size",
        "is_digital_annotation_match": False,
        "handwriting_or_text_clarity": 45.0,
    })
    res_unread = evaluate_candidate_confidence(
        cand_unread, drawing_number="ASD-55333-08-151", matched_category=matched_cat,
        is_digital_exact=False, has_colored_markup_evidence=True,
        historical_similarity_score=50.0, is_duplicate_unresolved=False, threshold=90.0,
    )
    assert res_unread.approval_status == "Pending Review"
    assert any("unreadable" in r.lower() or "ambiguous" in r.lower() for r in res_unread.safety_gate_reasons)

    # Case D: Highlighted title -> Rejected (false-positive prevention)
    cand_title = cand_ok.model_copy(update={
        "candidate_type": "Title or heading",
        "is_genuine_comment": False,
        "original_comment_transcription": "GENERAL ARRANGEMENT",
    })
    res_title = evaluate_candidate_confidence(
        cand_title, drawing_number="ASD-55333-08-151", matched_category=None,
        is_digital_exact=False, has_colored_markup_evidence=True,
        historical_similarity_score=0.0, is_duplicate_unresolved=False, threshold=90.0,
    )
    assert res_title.approval_status == "Rejected"


def test_ai_providers_multi_provider_abstraction(tmp_path):
    img = tmp_path / "dummy.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")

    # Missing key -> AIAuthError
    prov_no_key = GeminiProvider(api_key="", default_model="gemini-3.5-flash")
    with pytest.raises(AIAuthError):
        prov_no_key.analyze_drawing_page(img, "test prompt")

    # Mocked Gemini 401 & 429
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = genai_errors.APIError(
        code=401, response_json={"error": {"message": "API_KEY_INVALID"}}
    )
    with patch("backend.app.ai.gemini_provider.genai.Client", return_value=mock_client):
        with pytest.raises(AIAuthError):
            GeminiProvider(api_key="AIzaFakeKey123456").analyze_drawing_page(img, "test")

    mock_client.models.generate_content.side_effect = genai_errors.APIError(
        code=429, response_json={"error": {"message": "RESOURCE_EXHAUSTED"}}
    )
    with patch("backend.app.ai.gemini_provider.genai.Client", return_value=mock_client), patch(
        "backend.app.ai.gemini_provider.time.sleep", return_value=None
    ):
        with pytest.raises(AIRateLimitError):
            GeminiProvider(api_key="AIzaFakeKey123456").analyze_drawing_page(img, "test")

    # Mocked 503 overload on primary model automatically falls back to alternate Gemini model
    sample_resp_ok = AIPageAnalysisResponse(
        detected_discipline="GPD",
        discipline_confidence=95.0,
        drawing_number="SK-402159",
        drawing_title="TEST",
        candidates=[],
    )
    fallback_client = MagicMock()

    def _side_effect(model, **kwargs):
        if model == "gemini-3.5-flash":
            raise genai_errors.APIError(code=503, response_json={"error": {"message": "UNAVAILABLE high demand"}})
        if model == "gemini-3.6-flash":
            raise genai_errors.APIError(code=404, response_json={"error": {"message": "404 NOT_FOUND"}})
        ok_obj = MagicMock()
        ok_obj.parsed = sample_resp_ok
        ok_obj.usage_metadata = None
        return ok_obj

    fallback_client.models.generate_content.side_effect = _side_effect
    with patch("backend.app.ai.gemini_provider.genai.Client", return_value=fallback_client), patch(
        "backend.app.ai.gemini_provider.time.sleep", return_value=None
    ):
        res_fb = GeminiProvider(api_key="AIzaFakeKey123456", default_model="gemini-3.5-flash").analyze_drawing_page(img, "test")
        assert res_fb.model_name == "gemini-2.5-flash"
        assert res_fb.parsed.drawing_number == "SK-402159"

    # Verify Gemini 2.5 Flash config & Gemini 3.5 Flash config build cleanly
    from backend.app.ai.gemini_provider import _build_gemini_config

    cfg_3 = _build_gemini_config("gemini-3.5-flash", include_thinking=True)
    assert cfg_3.temperature == 0.0
    assert cfg_3.thinking_config is not None
    assert str(cfg_3.media_resolution).endswith("HIGH")
    cfg_25 = _build_gemini_config("gemini-2.5-flash", include_thinking=True)
    assert cfg_25.thinking_config is not None

    # OpenAI missing key -> AIAuthError
    with pytest.raises(AIAuthError):
        OpenAICompatibleProvider(provider_name="openai", api_key="", default_model="gpt-4o").analyze_drawing_page(
            img, "test"
        )

    # Mocked OpenAI structured JSON response
    sample_resp = AIPageAnalysisResponse(
        detected_discipline="Pipe Support Engineering",
        discipline_confidence=92.0,
        drawing_number="SD-1001",
        drawing_title="PIPE SUPPORT DETAIL",
        candidates=[],
    )
    mock_oai_resp = MagicMock()
    mock_oai_resp.status_code = 200
    mock_oai_resp.text = ""
    mock_oai_resp.json.return_value = {
        "model": "gpt-4o",
        "choices": [{"message": {"content": sample_resp.model_dump_json()}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 60},
    }
    mock_oai_client = MagicMock()
    mock_oai_client.__enter__.return_value.post.return_value = mock_oai_resp
    with patch("backend.app.ai.openai_compatible_provider.httpx.Client", return_value=mock_oai_client):
        res_oai = OpenAICompatibleProvider(
            provider_name="openai", api_key="sk-test-123456", default_model="gpt-4o"
        ).analyze_drawing_page(img, "test")
        assert res_oai.provider_name == "openai"
        assert res_oai.parsed.drawing_number == "SD-1001"
        assert res_oai.estimated_cost_usd > 0

    # Mocked Custom OpenAI-compatible provider (with fenced JSON & custom base URL)
    mock_custom_resp = MagicMock()
    mock_custom_resp.status_code = 200
    mock_custom_resp.text = ""
    mock_custom_resp.json.return_value = {
        "model": "qwen/qwen2.5-vl-72b-instruct",
        "choices": [{"message": {"content": f"```json\n{sample_resp.model_dump_json()}\n```"}}],
        "usage": {"prompt_tokens": 80, "completion_tokens": 40},
    }
    mock_custom_client = MagicMock()
    mock_custom_client.__enter__.return_value.post.return_value = mock_custom_resp
    with patch("backend.app.ai.openai_compatible_provider.httpx.Client", return_value=mock_custom_client):
        res_custom = OpenAICompatibleProvider(
            provider_name="openai_compatible",
            api_key="or-test-key",
            base_url="https://openrouter.ai/api/v1",
            default_model="qwen/qwen2.5-vl-72b-instruct",
        ).analyze_drawing_page(img, "test")
        assert res_custom.provider_name == "openai_compatible"
        assert res_custom.parsed.drawing_number == "SD-1001"
        posted_url = mock_custom_client.__enter__.return_value.post.call_args[0][0]
        assert posted_url == "https://openrouter.ai/api/v1/chat/completions"

    # Mocked OpenAI 429 -> AIRateLimitError
    mock_429_resp = MagicMock()
    mock_429_resp.status_code = 429
    mock_429_resp.text = "rate limit"
    mock_429_client = MagicMock()
    mock_429_client.__enter__.return_value.post.return_value = mock_429_resp
    with patch("backend.app.ai.openai_compatible_provider.httpx.Client", return_value=mock_429_client):
        with pytest.raises(AIRateLimitError):
            OpenAICompatibleProvider(
                provider_name="openai", api_key="sk-test-123456", default_model="gpt-4o"
            ).analyze_drawing_page(img, "test")

    # Anthropic missing key -> AIAuthError
    with pytest.raises(AIAuthError):
        AnthropicProvider(api_key="", default_model="claude-sonnet-4-20250514").analyze_drawing_page(img, "test")

    # Mocked Anthropic structured JSON response
    mock_ant_resp = MagicMock()
    mock_ant_resp.status_code = 200
    mock_ant_resp.text = ""
    mock_ant_resp.json.return_value = {
        "model": "claude-sonnet-4-20250514",
        "content": [{"type": "text", "text": sample_resp.model_dump_json()}],
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }
    mock_ant_client = MagicMock()
    mock_ant_client.__enter__.return_value.post.return_value = mock_ant_resp
    with patch("backend.app.ai.anthropic_provider.httpx.Client", return_value=mock_ant_client):
        res_ant = AnthropicProvider(
            api_key="sk-ant-test-123456", default_model="claude-sonnet-4-20250514"
        ).analyze_drawing_page(img, "test")
        assert res_ant.provider_name == "anthropic"
        assert res_ant.parsed.drawing_number == "SD-1001"
        assert res_ant.estimated_cost_usd > 0


def test_historical_workbook_import_and_feedback_memory(temp_db):
    db, _ = temp_db
    if TEMPLATE_PATH.exists():
        preview = parse_historical_workbook_preview(db)
        assert preview["dynamic_count"] >= 100
        assert preview["raw_pipesupport_count"] >= 70
        res = import_historical_workbook_data(db, confirmed_mappings=None, include_raw_pipesupport=True)
        assert res["imported_dynamic"] >= 100
        assert res["imported_raw"] >= 70

        hits = retrieve_similar_historical_examples(db, "Field weld missing", discipline="Pipe Support Engineering")
        assert len(hits) > 0

    # Rejected candidate must NOT be learned
    proj = Project(project_date="2026-12-15", contract_number="55000-01", plant_name="Test Plant", epod_wo_number="E481-26-001")
    db.add(proj)
    db.flush()
    rej = ExtractedCandidate(
        candidate_uid="CAND-REJ1", project_id=proj.id, document_id=1, page_number=1,
        original_comment="DO NOT LEARN THIS REJECTED TEXT", approval_status="Rejected", is_genuine_comment=True,
    )
    # Bypass FK check via disabling doc fk or creating doc isn't needed if we create doc:
    from backend.app.models.db_models import Document
    doc = Document(project_id=proj.id, file_name="x.pdf", stored_path="x.pdf", file_ext="pdf")
    db.add(doc)
    db.flush()
    rej.document_id = doc.id
    db.add(rej)
    db.flush()
    before_cnt = db.query(HistoricalExample).count()
    record_approved_feedback(db, rej)
    db.commit()
    assert db.query(HistoricalExample).count() == before_cnt

    # Approved candidate from earlier PDF must be learned, deduplicated, and returned even on scanned pages (empty query)
    from backend.app.services.feedback import sync_learned_examples_from_earlier_pdfs, retrieve_historical_learning_context
    app_cand = ExtractedCandidate(
        candidate_uid="CAND-APP1", project_id=proj.id, document_id=doc.id, page_number=1,
        engineering_discipline="Pipe Support Engineering",
        original_comment="Add 1/4 fillet weld around baseplate",
        normalized_interpretation="Add 1/4 inch fillet weld around baseplate.",
        error_category_name="Weld", error_code=3,
        approval_status="AI Approved", is_genuine_comment=True,
    )
    db.add(app_cand)
    db.flush()
    sync_res = sync_learned_examples_from_earlier_pdfs(db)
    assert sync_res["total_live_feedback"] >= 1
    ctx = retrieve_historical_learning_context(db, query_text="", discipline="Pipe Support Engineering")
    assert any("fillet weld" in ex["original_comment"].lower() for ex in ctx["examples"])


@pytest.mark.skipif(not TEMPLATE_PATH.exists(), reason="Reference Excel template missing")
def test_excel_export_detailed_and_simple_template_preservation(temp_db, tmp_path, monkeypatch):
    import backend.app.services.excel_service as excel_mod
    monkeypatch.setattr(excel_mod, "EXPORT_DIR", tmp_path)

    db, _ = temp_db
    from backend.app.models.db_models import Document, DrawingPage
    proj = Project(
        project_date="2026-12-15", contract_number="55129-10", plant_name="Cleco Madison",
        epod_wo_number="E481-25-017", scope_of_work="2D Drawing", ucc_i_designer="ASB", ucc_i_checker="AAJ",
    )
    db.add(proj)
    db.flush()
    doc = Document(project_id=proj.id, file_name="test.pdf", stored_path="test.pdf", file_ext="pdf")
    db.add(doc)
    db.flush()
    for i in range(1, 9):
        db.add(DrawingPage(document_id=doc.id, page_number=i, drawing_number=f"SD-10{i}", drawing_title="SUPPORT"))
        db.add(
            ExtractedCandidate(
                candidate_uid=f"CAND-E{i}",
                project_id=proj.id,
                document_id=doc.id,
                page_number=i,
                engineering_discipline="Pipe Support Engineering",
                drawing_number=f"SD-10{i}",
                drawing_title="SUPPORT",
                original_comment="Add 1/4 fillet weld" if i <= 4 else f"Unique note #{i}",
                normalized_interpretation="Add 1/4 fillet weld" if i <= 4 else f"Unique note #{i}",
                error_category_name="Weld" if i <= 4 else "Notes",
                error_code=3 if i <= 4 else 4,
                is_genuine_comment=True,
                approval_status="AI Approved" if i <= 7 else "Pending Review",
            )
        )
    db.commit()

    # Detailed export (>6 rows -> shifts Rows 12-40 downward cleanly)
    hist_det = generate_ucc_excel_export(
        db,
        export_format="detailed",
        project_id=proj.id,
        tracker_overrides={"plant_name": "Cleco Madison Override"},
    )
    assert hist_det.record_count == 7  # excludes Pending Review #8
    wb_det = openpyxl.load_workbook(hist_det.file_path)
    assert wb_det.active.title == "Sheet1 (2)"
    ws_det = wb_det["Sheet1 (2)"]
    assert ws_det.sheet_state == "visible"
    assert ws_det.views.sheetView[0].tabSelected is True
    assert wb_det["Sheet1"].views.sheetView[0].tabSelected is False
    assert ws_det.cell(4, 2).value == "Date"
    assert ws_det.cell(4, 15).value == "Number of repetitive error"
    assert ws_det.cell(5, 4).value == "Cleco Madison Override"
    assert ws_det.cell(5, 9).value == "SD-101"
    assert ws_det.cell(5, 14).value == 8  # 8 drawings in project
    assert ws_det.cell(5, 15).value == 4  # 4 repetitive weld errors
    assert (ws_det.row_dimensions[10].height or 0) >= 22.0
    # Shifted reference table ("Input Files" originally at row 12, shifted by 7-6=1 -> row 13)
    assert ws_det.cell(13, 2).value == "Input Files"

    # Simple export (9 cols)
    hist_sim = generate_ucc_excel_export(db, export_format="simple", project_id=proj.id)
    wb_sim = openpyxl.load_workbook(hist_sim.file_path)
    assert wb_sim.active.title == "Sheet1"
    ws_sim = wb_sim["Sheet1"]
    assert ws_sim.cell(5, 7).value == "SD-101"
    assert ws_sim.cell(5, 10).value == "Weld"

    # Pending draft export
    hist_pend = generate_ucc_excel_export(db, export_format="pending_draft", project_id=proj.id)
    assert hist_pend.record_count == 1
    wb_pend = openpyxl.load_workbook(hist_pend.file_path)
    assert "DRAFT" in str(wb_pend["Sheet1 (2)"].cell(1, 16).value)


def test_end_to_end_vertical_slice_api(temp_db, tmp_path, monkeypatch):
    db, TestingSession = temp_db
    import backend.app.services.job_runner as jr_mod
    import backend.app.services.excel_service as excel_mod
    import backend.app.routers.api as api_mod
    import backend.app.services.pdf_engine as pdf_mod

    monkeypatch.setattr(jr_mod, "SessionLocal", TestingSession)
    monkeypatch.setattr(excel_mod, "EXPORT_DIR", tmp_path)
    monkeypatch.setattr(api_mod, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(pdf_mod, "RENDER_CACHE_DIR", tmp_path / "renders")

    def override_get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db

    sample_paths = ensure_synthetic_samples_exist()
    pdf_path = sample_paths[0]

    # Mock provider returning 1 high-confidence genuine comment + 1 false-positive title + 1 uncertain comment
    mock_resp = AIPageAnalysisResponse(
        detected_discipline="System Engineering",
        discipline_confidence=95.0,
        drawing_number="SYNTH-UCC-PFD-101",
        drawing_title="ASH HANDLING PFD",
        revision="A",
        candidates=[
            AICandidateExtraction(
                candidate_type="Genuine reviewer comment",
                is_genuine_comment=True,
                original_comment_transcription="Add standby pump P-102B in parallel.",
                normalized_interpretation="Add standby pump P-102B.",
                markup_type="Digital text comment",
                error_category="References",
                error_code=2,
                bbox=BoundingBoxSchema(x1=0.1, y1=0.1, x2=0.4, y2=0.2),
                is_digital_annotation_match=True,
                handwriting_or_text_clarity=99.0,
                association_clarity=95.0,
                symbol_clarity=100.0,
            ),
            AICandidateExtraction(
                candidate_type="Title or heading",
                is_genuine_comment=False,
                original_comment_transcription="ASH HANDLING SYSTEM",
                normalized_interpretation="Ordinary drawing title.",
                markup_type="Highlighted text",
                error_category="Drawing Title Block",
                error_code=5,
                bbox=BoundingBoxSchema(x1=0.3, y1=0.05, x2=0.6, y2=0.1),
            ),
            AICandidateExtraction(
                candidate_type="Genuine reviewer comment",
                is_genuine_comment=True,
                original_comment_transcription="Check [UNREADABLE] valve tag",
                normalized_interpretation="Verify valve tag.",
                markup_type="Manual handwritten comment",
                error_category="Notes",
                error_code=4,
                bbox=BoundingBoxSchema(x1=0.5, y1=0.5, x2=0.7, y2=0.6),
                handwriting_or_text_clarity=55.0,
            ),
        ],
    )

    mock_provider = MagicMock()
    mock_provider.provider_name = "gemini"
    mock_provider.analyze_drawing_page.return_value = ProviderCallResult(
        parsed=mock_resp, provider_name="gemini", model_name="gemini-3.5-flash", input_tokens=500, output_tokens=150, estimated_cost_usd=0.0002
    )

    try:
        app.dependency_overrides[get_current_user] = _fake_admin_user
        with patch("backend.app.services.job_runner._build_provider", return_value=mock_provider):
            client = TestClient(app)

            # 1. Create project
            p_res = client.post("/api/projects", json={
                "project_date": "2026-12-15",
                "contract_number": "55999-01",
                "plant_name": "Synthetic Test Station",
                "epod_wo_number": "E481-26-099",
                "scope_of_work": "2D Drawing",
                "ucc_i_designer": "ASB",
                "ucc_i_checker": "AAJ",
            })
            assert p_res.status_code == 200
            proj_id = p_res.json()["id"]

            # 2. Upload synthetic PDF
            with open(pdf_path, "rb") as fh:
                up_res = client.post(
                    f"/api/projects/{proj_id}/upload",
                    files={"files": (pdf_path.name, fh, "application/pdf")},
                    data={"cloud_consent": "false"},
                )
            assert up_res.status_code == 200
            doc_id = up_res.json()["uploaded"][0]["id"]

            # 3. Cloud consent enforcement check
            no_consent = client.post("/api/jobs/start", json={"document_id": doc_id, "page_start": 1, "page_end": 1, "cloud_consent_confirmed": False})
            assert no_consent.status_code == 400

            # 4. Run synchronous extraction via job_runner directly after queuing (or let background thread run; run synchronously for determinism)
            monkeypatch.setattr(api_mod, "launch_job_async", lambda job_uid, dpi=160: jr_mod.run_extraction_job(job_uid, dpi=dpi))
            job_res = client.post("/api/jobs/start", json={"document_id": doc_id, "page_start": 1, "page_end": 1, "cloud_consent_confirmed": True})
            assert job_res.status_code == 200

            # 5. Inspect candidates (2 AI + 1 safety-net digital annotation = 3 or 4 total)
            cands = client.get(f"/api/candidates?project_id={proj_id}").json()
            assert any(c["approval_status"] == "AI Approved" for c in cands)
            assert any(c["approval_status"] == "Rejected" for c in cands)
            pending = [c for c in cands if c["approval_status"] == "Pending Review"]
            assert len(pending) >= 1

            # 6. Drawing evidence PNG crop endpoint
            ev_res = client.get(f"/api/candidates/{pending[0]['id']}/evidence")
            assert ev_res.status_code == 200
            assert ev_res.headers["content-type"] == "image/png"

            # 7. Human edit_save_pending -> Human Modified - Pending Approval -> edit_and_approve -> Human Modified - Approved
            target_id = pending[0]["id"]
            r1 = client.patch(f"/api/candidates/{target_id}/review", json={
                "original_comment": "Check PSV-204 valve tag",
                "action": "edit_save_pending",
            })
            assert r1.status_code == 200
            assert r1.json()["approval_status"] == "Human Modified - Pending Approval"

            r2 = client.patch(f"/api/candidates/{target_id}/review", json={
                "error_category_name": "References",
                "action": "edit_and_approve",
            })
            assert r2.status_code == 200
            assert r2.json()["approval_status"] == "Human Modified - Approved"

            hist_events = client.get(f"/api/candidates/{target_id}/history").json()
            assert len(hist_events) >= 3

            # 8. Analytics & Excel Export
            ana = client.get(f"/api/analytics?scope=approved&project_id={proj_id}").json()
            assert ana["total_records"] >= 2

            usage_proj = client.get(f"/api/usage?project_id={proj_id}").json()
            assert usage_proj["total_input_tokens"] == 500
            assert usage_proj["total_output_tokens"] == 150
            assert usage_proj["total_tokens"] == 650
            assert len(usage_proj["by_document"]) == 1

            jobs_resp = client.get(f"/api/jobs?project_id={proj_id}").json()
            assert jobs_resp["jobs"][0]["token_usage"]["total_tokens"] == 650

            prev = client.post("/api/exports/preview", json={"export_format": "detailed", "project_id": proj_id, "document_id": doc_id})
            assert prev.status_code == 200
            assert prev.json()["record_count"] >= 2

            exp_res = client.post("/api/exports/generate", json={"export_format": "detailed", "project_id": proj_id, "document_id": doc_id})
            assert exp_res.status_code == 200
            exp = exp_res.json()
            assert exp["record_count"] >= 2
            dl = client.get(exp["download_url"])
            assert dl.status_code == 200
            wb = openpyxl.load_workbook(BytesIO(dl.content))
            assert "Sheet1 (2)" in wb.sheetnames
            assert wb.active.title == "Sheet1 (2)"

            del_exp = client.delete(f"/api/exports/{exp['id']}")
            assert del_exp.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_direct_single_and_zip_upload_without_project_creation(temp_db, tmp_path, monkeypatch):
    import zipfile
    _db, TestingSession = temp_db
    import backend.app.routers.api as api_mod
    import backend.app.services.pdf_engine as pdf_mod

    monkeypatch.setattr(api_mod, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(pdf_mod, "RENDER_CACHE_DIR", tmp_path / "renders")

    def override_get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    sample_paths = ensure_synthetic_samples_exist()
    pdf_path, png_path, _jpg_path = sample_paths

    # Build a ZIP containing drawings in a discipline subfolder plus a Thumbs.db to skip
    zip_buf = BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.write(pdf_path, arcname="Piping Engineering/C-101_Markup.pdf")
        zf.write(png_path, arcname="Electrical Engineering/E-202_Panel.png")
        zf.writestr("Piping Engineering/Thumbs.db", b"ignore")
    zip_buf.seek(0)

    try:
        app.dependency_overrides[get_current_user] = _fake_admin_user
        client = TestClient(app)
        # 1. Single PDF direct upload (no project creation step needed)
        with open(pdf_path, "rb") as fh:
            r_single = client.post(
                "/api/upload",
                files={"files": (pdf_path.name, fh, "application/pdf")},
                data={"cloud_consent": "false"},
            )
        assert r_single.status_code == 200
        assert len(r_single.json()["uploaded"]) == 1

        # 2. ZIP package upload
        r_zip = client.post(
            "/api/upload",
            files={"files": ("drawings_package.zip", zip_buf, "application/zip")},
            data={"cloud_consent": "true"},
        )
        assert r_zip.status_code == 200
        uploaded_zip = r_zip.json()["uploaded"]
        assert len(uploaded_zip) == 2
        disciplines_by_name = {u["file_name"]: u["detected_discipline"] for u in uploaded_zip}
        assert disciplines_by_name["C-101_Markup.pdf"] == "Piping Engineering"
        assert disciplines_by_name["E-202_Panel.png"] == "Electrical Engineering"

        docs = client.get("/api/documents").json()
        assert len(docs) == 3
    finally:
        app.dependency_overrides.clear()


def test_rotated_pdf_annotation_coordinates_and_bbox_alignment(tmp_path):
    import fitz
    from backend.app.services.job_runner import _refine_candidate_bbox

    # Create a 90-degree rotated page (unrotated 600x1000 -> displayed 1000x600)
    rot_pdf = tmp_path / "rotated.pdf"
    doc = fitz.open()
    page = doc.new_page(width=600, height=1000)
    page.set_rotation(90)
    # Place FreeText at unrotated top-left (x=40..120, y=50..150); under 90deg clockwise rotation:
    # Matrix(0, 1, -1, 0, 1000, 0) maps to displayed x=850..950 (x1=0.85..0.95), y=40..120 (y1=0.067..0.20)
    page.add_freetext_annot(fitz.Rect(40, 50, 120, 150), "Add weld detail at support bracket")
    page.add_freetext_annot(fitz.Rect(200, 200, 220, 220), '"')
    page.add_freetext_annot(fitz.Rect(240, 240, 260, 260), "-A")
    doc.save(str(rot_pdf))
    doc.close()

    pages = inspect_document_pages(rot_pdf, "pdf")
    assert len(pages) == 1
    annots = pages[0].digital_annotations
    # Pure punctuation '"' must be filtered out, while short revision tag '-A' stays tagged as Short Markup Tag
    assert all(a.content != '"' for a in annots)
    main_annot = next(a for a in annots if "weld" in a.content.lower())
    short_tag = next(a for a in annots if a.content == "-A")
    assert short_tag.pre_label == "Short Markup Tag"
    assert main_annot.bbox[0] > 0.80
    assert main_annot.bbox[1] < 0.25

    # Even if AI proposes a shifted bbox, _refine_candidate_bbox snaps onto exact rotated PDF coordinates
    shifted_ai = AICandidateExtraction(
        candidate_type="Genuine reviewer comment",
        is_genuine_comment=True,
        original_comment_transcription="Add weld detail at support bracket",
        normalized_interpretation="Add weld detail.",
        markup_type="Digital FreeText",
        error_category="Weld",
        error_code=3,
        bbox=BoundingBoxSchema(x1=0.10, y1=0.10, x2=0.20, y2=0.20),
    )
    rx1, ry1, rx2, ry2, matched = _refine_candidate_bbox(shifted_ai, annots)
    assert matched is True
    assert rx1 > 0.80 and ry1 < 0.25
    assert abs(rx1 - main_annot.bbox[0]) < 0.01


@pytest.mark.skipif(not UCC_NEW_DATASET_DIR.exists(), reason="Local UCC_NEW_DATASET directory not present")
def test_new_dataset_real_pdfs_folder_metadata_and_colours():
    # 1. Multi-page Pipe Support PDF with FreeText, Line, and Stamp annotations + folder hierarchy
    ps_rel = "2026 Error Tracker Data for Pipe Supports/54880-13/WO#24-052/2024-07-10_SD Comments/SD-54880-13-826_0_.pdf"
    ps_pdf = UCC_NEW_DATASET_DIR / ps_rel
    assert ps_pdf.exists()
    ps_meta = parse_folder_metadata_and_profile(ps_rel, ps_pdf.name, "Pipe Support Engineering")
    assert ps_meta["suggested_profile"] == "PIPE_SUPPORT"
    assert ps_meta["folder_contract_hint"] == "54880-13"
    assert ps_meta["folder_wo_hint"] == "E481-24-052"
    ps_pages = inspect_document_pages(ps_pdf, "pdf")
    assert len(ps_pages) == 2
    all_ps_annots = [a for p in ps_pages for a in p.digital_annotations]
    assert any(a.annot_type == "FreeText" for a in all_ps_annots)
    # Empty graphical Stamp status markings are filtered cleanly from comment extraction
    assert len(all_ps_annots) >= 1

    # 2. High-annotation GPD PDF with colour attributes + ECR folder metadata
    gpd_annot_rel = "2026 Error Tracker Data for GPD/814806/3-194901_D_.pdf"
    gpd_annot_pdf = UCC_NEW_DATASET_DIR / gpd_annot_rel
    assert gpd_annot_pdf.exists()
    gpd_meta = parse_folder_metadata_and_profile(gpd_annot_rel, gpd_annot_pdf.name, "GPD")
    assert gpd_meta["suggested_profile"] == "GPD"
    assert gpd_meta["folder_ecr_hint"] == "814806"
    gpd_pages = inspect_document_pages(gpd_annot_pdf, "pdf")
    assert len(gpd_pages) == 1
    assert any(a.colour for a in gpd_pages[0].digital_annotations)

    # 3. Multi-page zero-text, zero-annotation GPD PDF -> must trigger visual scan processing
    gpd_scan_rel = "2026 Error Tracker Data for GPD/814835/5-5100-40_W_.pdf"
    gpd_scan_pdf = UCC_NEW_DATASET_DIR / gpd_scan_rel
    assert gpd_scan_pdf.exists()
    scan_pages = inspect_document_pages(gpd_scan_pdf, "pdf")
    assert len(scan_pages) == 2
    assert all(p.is_scanned is True and p.text_length == 0 and p.digital_annot_count == 0 for p in scan_pages)


@pytest.mark.skipif(not PIPE_SUPPORT_TEMPLATE_PATH.exists() or not GPD_TEMPLATE_PATH.exists(), reason="New dataset Excel templates not present")
def test_profile_historical_imports_and_corrective_actions(temp_db):
    db, _ = temp_db
    ps_prev = parse_profile_workbook_preview(db, "PIPE_SUPPORT")
    assert ps_prev["dynamic_count"] >= 400
    assert ps_prev["action_items_count"] >= 30

    ps_res = import_profile_workbook_data(db, "PIPE_SUPPORT")
    assert ps_res["imported_records"] >= 390
    assert ps_res["skipped"] > 0  # Deduplication skipped repeated identical historical rows
    assert ps_res["imported_actions"] >= 30

    gpd_prev = parse_profile_workbook_preview(db, "GPD")
    assert gpd_prev["dynamic_count"] >= 500
    assert gpd_prev["action_items_count"] >= 15

    gpd_res = import_profile_workbook_data(db, "GPD")
    assert gpd_res["imported_records"] >= 450
    assert gpd_res["imported_actions"] >= 15

    # Scoped retrieval returns Pipe Support records only when queried under PIPE_SUPPORT profile
    ps_hits = retrieve_similar_historical_examples(
        db,
        query_text="Support clash",
        discipline="Pipe Support Engineering",
        profile_key="PIPE_SUPPORT",
        scope_of_work="3D Model",
        top_k=5,
        min_score=30.0,
    )
    assert len(ps_hits) > 0
    assert all(h["profile_key"] == "PIPE_SUPPORT" for h in ps_hits)
    assert db.query(CorrectiveActionItem).filter(CorrectiveActionItem.profile_key == "PIPE_SUPPORT").count() >= 30
    assert db.query(CorrectiveActionItem).filter(CorrectiveActionItem.profile_key == "GPD").count() >= 30


@pytest.mark.skipif(not PIPE_SUPPORT_TEMPLATE_PATH.exists() or not GPD_TEMPLATE_PATH.exists(), reason="New dataset Excel templates not present")
def test_pipe_support_and_gpd_excel_exports(temp_db):
    db, _ = temp_db
    # Pipe Support project + approved actionable candidate
    ps_proj = Project(
        project_date="2026-03-10",
        contract_number="54880-13",
        plant_name="Dominion - Test",
        epod_wo_number="WO#24-052",
        scope_of_work="3D Model",
        ucc_i_designer="ASB",
        ucc_i_checker="AAJ",
        default_discipline="Pipe Support Engineering",
        tracker_profile="PIPE_SUPPORT",
        ucw_rating=2.5,
    )
    db.add(ps_proj)
    db.flush()
    ps_doc = Document(project_id=ps_proj.id, file_name="SD-54880-13-826_0_.pdf", stored_path="dummy_ps.pdf", file_ext="pdf", tracker_profile="PIPE_SUPPORT")
    db.add(ps_doc)
    db.flush()
    db.add(
        ExtractedCandidate(
            candidate_uid="PS-EXP-1",
            project_id=ps_proj.id,
            document_id=ps_doc.id,
            page_number=1,
            profile_key="PIPE_SUPPORT",
            ucw_rating=2.5,
            scope_of_work="3D Model",
            engineering_discipline="Pipe Support Engineering",
            drawing_number="SD-54880-13-826",
            original_comment="Support clashing with existing beam",
            error_category_name="Support clashing",
            error_code=1,
            approval_status="Human Approved",
            is_genuine_comment=True,
            is_actionable_error=True,
            semantic_classification="Actionable correction",
        )
    )

    # GPD project + 2 grouped approved observations under ECR 814806
    gpd_proj = Project(
        project_date="2026-03-10",
        contract_number="",
        plant_name="GPD Package",
        epod_wo_number="",
        scope_of_work="2D Drawing",
        ucc_i_designer="Swapnil",
        ucc_i_checker="Shyam",
        default_discipline="GPD",
        tracker_profile="GPD",
        ecr_number="814806",
    )
    db.add(gpd_proj)
    db.flush()
    gpd_doc = Document(project_id=gpd_proj.id, file_name="3-194901_D_.pdf", stored_path="dummy_gpd.pdf", file_ext="pdf", tracker_profile="GPD", folder_ecr_hint="814806")
    db.add(gpd_doc)
    db.flush()
    for idx, dwg in enumerate(["3-194901-1", "3-194901-2"], start=1):
        db.add(
            ExtractedCandidate(
                candidate_uid=f"GPD-EXP-{idx}",
                project_id=gpd_proj.id,
                document_id=gpd_doc.id,
                page_number=1,
                profile_key="GPD",
                ecr_number="814806",
                engineering_discipline="GPD",
                drawing_number=dwg,
                original_comment="Dimensions inside of view overlap",
                normalized_interpretation="Move dimensions outside view",
                error_category_name="Dimensions inside of view",
                error_code=2,
                approval_status="AI Approved",
                is_genuine_comment=True,
                is_actionable_error=True,
                semantic_classification="Actionable correction",
            )
        )
    db.commit()

    ps_hist = generate_ucc_excel_export(db, export_format="pipe_support", project_id=ps_proj.id)
    wb_ps = openpyxl.load_workbook(ps_hist.file_path, data_only=False)
    ws_ps = wb_ps["Dynamic Data sheet"]
    # Historical rows up to 420 preserved, new row written at 421 keeping Col 3 formula
    assert ws_ps.cell(420, 5).value is not None
    assert str(ws_ps.cell(421, 3).value).startswith("=IF(")
    assert ws_ps.cell(421, 5).value == "54880-13"
    assert ws_ps.cell(421, 8).value == 2.5
    assert ws_ps.cell(421, 10).value == "Support clashing with existing beam"

    gpd_hist = generate_ucc_excel_export(db, export_format="gpd", project_id=gpd_proj.id)
    wb_gpd = openpyxl.load_workbook(gpd_hist.file_path, data_only=False)
    ws_gpd = wb_gpd["Dynamic Data sheet"]
    assert ws_gpd.cell(558, 2).value is not None
    assert ws_gpd.cell(559, 2).value == 814806
    assert ws_gpd.cell(559, 4).value == 2
    assert ws_gpd.cell(559, 5).value == 2
    assert "2. Dimensions inside of view" in str(ws_gpd.cell(559, 9).value)


def test_colour_conventions_exclusion_conflicts_and_override(tmp_path):
    db_file = tmp_path / "colour_test.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    seed_database(db)

    def override_get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        # 1. Green under confirmed UCC convention -> Checked / No action required (non-actionable)
        res_green_ucc = resolve_markup_colour_convention(db, colour_name="green", discipline="GPD")
        assert res_green_ucc.requires_action is False
        assert res_green_ucc.semantic_classification == "Checked / No action required"

        # 2. Red -> Actionable correction; Blue -> Informational note; Yellow -> Checked; Orange -> Drafter comment
        assert resolve_markup_colour_convention(db, colour_name="red").requires_action is True
        res_blue = resolve_markup_colour_convention(db, colour_name="blue")
        assert res_blue.semantic_classification == "Informational note"
        assert res_blue.requires_action is False
        assert resolve_markup_colour_convention(db, colour_name="yellow").semantic_classification == "Checked / No action required"
        assert resolve_markup_colour_convention(db, colour_name="orange").semantic_classification == "Drafter comment"

        # 3. Project-level convention overrides discipline convention (Green = Remove in General Reference / custom project rule)
        proj = Project(
            project_date="2026-04-01",
            contract_number="C-COL-1",
            plant_name="Colour Test Plant",
            epod_wo_number="WO-1",
            scope_of_work="2D Drawing",
            default_discipline="GPD",
            tracker_profile="GENERAL",
        )
        db.add(proj)
        db.flush()
        proj_prof = MarkupColourProfile(
            name="Project Custom Green=Remove",
            priority_tier="project",
            scope_project_id=proj.id,
            is_active=True,
        )
        db.add(proj_prof)
        db.flush()
        db.add(
            MarkupColourRule(
                profile_id=proj_prof.id,
                colour_name="green",
                meaning="Remove element",
                semantic_classification="Removal instruction",
                requires_action=True,
                is_enabled=True,
            )
        )
        db.commit()
        res_proj_green = resolve_markup_colour_convention(db, colour_name="green", project_id=proj.id, discipline="GPD")
        assert res_proj_green.requires_action is True
        assert res_proj_green.semantic_classification == "Removal instruction"
        assert "project-specific" in res_proj_green.priority_source.lower()

        # 4. Contradictory rules within same tier -> conflict_detected=True -> mandatory Pending Review
        conflict_prof = MarkupColourProfile(
            name="Conflicting Project Profile",
            priority_tier="project",
            scope_project_id=proj.id,
            is_active=True,
        )
        db.add(conflict_prof)
        db.flush()
        db.add(
            MarkupColourRule(
                profile_id=conflict_prof.id,
                colour_name="green",
                meaning="Checked ok",
                semantic_classification="Checked / No action required",
                requires_action=False,
                is_enabled=True,
            )
        )
        db.commit()
        res_conflict = resolve_markup_colour_convention(db, colour_name="green", project_id=proj.id, discipline="GPD")
        assert res_conflict.conflict_detected is True
        score_res = evaluate_candidate_confidence(
            candidate=AICandidateExtraction(
                candidate_type="Genuine reviewer comment",
                is_genuine_comment=True,
                semantic_classification="Uncertain markup",
                is_actionable_error=False,
                detected_colour="green",
                markup_type="Digital Tick",
                original_comment_transcription="18-3/8",
                normalized_interpretation="Green tick mark",
                error_category="Notes",
                handwriting_or_text_clarity=98.0,
            ),
            drawing_number="DWG-COL-1",
            matched_category={"id": 1, "name": "Notes", "error_code": 4, "keywords": []},
            is_digital_exact=True,
            has_colored_markup_evidence=True,
            historical_similarity_score=80.0,
            is_duplicate_unresolved=False,
            colour_conflict=True,
            colour_conflict_reason=res_conflict.conflict_reason,
        )
        assert score_res.approval_status == "Pending Review"
        assert score_res.review_required is True
        assert any("conflict" in r.lower() for r in score_res.safety_gate_reasons)

        # 5. Green checked items must NOT enter Analytics/Pareto or official Excel exports, until Convert-to-Actionable override
        doc = Document(project_id=proj.id, file_name="colour_dwg.pdf", stored_path="dummy.pdf", file_ext="pdf")
        db.add(doc)
        db.flush()
        green_cand = ExtractedCandidate(
            candidate_uid="COL-GREEN-1",
            project_id=proj.id,
            document_id=doc.id,
            page_number=1,
            profile_key="GENERAL",
            engineering_discipline="GPD",
            drawing_number="DWG-COL-1",
            original_comment="Green check mark on 7-1/8 dim",
            error_category_name="Dim error",
            error_code=9,
            detected_colour="green",
            semantic_classification="Checked / No action required",
            is_actionable_error=False,
            is_genuine_comment=True,
            overall_confidence=95.0,
            approval_status="AI Approved",
            review_required=False,
        )
        red_cand = ExtractedCandidate(
            candidate_uid="COL-RED-1",
            project_id=proj.id,
            document_id=doc.id,
            page_number=1,
            profile_key="GENERAL",
            engineering_discipline="GPD",
            drawing_number="DWG-COL-1",
            original_comment="Change weld to 3/8",
            error_category_name="Weld",
            error_code=3,
            detected_colour="red",
            semantic_classification="Actionable correction",
            is_actionable_error=True,
            is_genuine_comment=True,
            overall_confidence=96.0,
            approval_status="AI Approved",
            review_required=False,
        )
        db.add_all([green_cand, red_cand])
        db.commit()
        db.refresh(green_cand)

        analytics = compute_analytics(db, scope="approved", project_id=proj.id)
        assert analytics["total_records"] == 1  # Only Red actionable error counted, Green checked excluded!

        exp_hist = generate_ucc_excel_export(db, export_format="detailed", project_id=proj.id)
        assert exp_hist.record_count == 1

        # Engineer manually overrides green item via Convert to Actionable -> routes to Pending Review, then Approves
        app.dependency_overrides[get_current_user] = _fake_admin_user
        client = TestClient(app)
        r_conv = client.patch(f"/api/candidates/{green_cand.id}/review", json={"action": "convert_to_actionable"})
        assert r_conv.status_code == 200
        assert r_conv.json()["is_actionable_error"] is True
        assert r_conv.json()["approval_status"] == "Pending Review"
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_duplicate_job_prevention_and_immediate_cancel(tmp_path, monkeypatch):
    import backend.app.routers.api as api_mod
    import backend.app.services.pdf_engine as pdf_mod

    monkeypatch.setattr(api_mod, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(pdf_mod, "RENDER_CACHE_DIR", tmp_path / "renders")
    db_file = tmp_path / "cancel_test.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    seed_database(db)

    def override_get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = _fake_admin_user
    sample_pdf, _, _ = ensure_synthetic_samples_exist()
    try:
        client = TestClient(app)
        with open(sample_pdf, "rb") as fh:
            up = client.post(
                "/api/upload",
                files={"files": (sample_pdf.name, fh, "application/pdf")},
                data={"cloud_consent": "true"},
            )
        doc_id = up.json()["uploaded"][0]["id"]

        # Patch launch_job_async so job stays queued while we test double-click protection and cancel
        with patch("backend.app.routers.api.launch_job_async") as mock_launch:
            r1 = client.post("/api/jobs/start", json={"document_id": doc_id, "cloud_consent_confirmed": True, "dpi": 0})
            assert r1.status_code == 200
            assert r1.json()["already_running"] is False
            job_uid = r1.json()["job_uid"]

            # Clicking Extract a second time returns the existing active job instead of creating a duplicate
            r2 = client.post("/api/jobs/start", json={"document_id": doc_id, "cloud_consent_confirmed": True, "dpi": 0})
            assert r2.status_code == 200
            assert r2.json()["already_running"] is True
            assert r2.json()["job_uid"] == job_uid
            assert mock_launch.call_count == 1

            # Cancelling a queued job immediately updates status to 'cancelled'
            rc = client.post(f"/api/jobs/{job_uid}/cancel")
            assert rc.status_code == 200
            assert rc.json()["status"] == "cancelled"

            # After cancel, starting again launches a fresh job cleanly
            r3 = client.post("/api/jobs/start", json={"document_id": doc_id, "cloud_consent_confirmed": True, "dpi": 0})
            assert r3.status_code == 200
            assert r3.json()["already_running"] is False
            assert r3.json()["job_uid"] != job_uid

            # Document-level cancel-jobs endpoint cancels any queued/running job by document_id
            rdc = client.post(f"/api/documents/{doc_id}/cancel-jobs")
            assert rdc.status_code == 200
            assert r3.json()["job_uid"] in rdc.json()["cancelled_jobs"]
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_api_limit_quota_exhaustion_alert_and_fast_stop(tmp_path, monkeypatch):
    from backend.app.models.db_models import ProcessingJob
    from backend.app.services.job_runner import run_extraction_job
    import backend.app.routers.api as api_mod
    import backend.app.services.pdf_engine as pdf_mod

    monkeypatch.setattr(api_mod, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(pdf_mod, "RENDER_CACHE_DIR", tmp_path / "renders")
    db_file = tmp_path / "quota_test.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    seed_database(db)

    def override_get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = _fake_admin_user
    sample_pdf, _, _ = ensure_synthetic_samples_exist()
    try:
        client = TestClient(app)
        with open(sample_pdf, "rb") as fh:
            up = client.post(
                "/api/upload",
                files={"files": (sample_pdf.name, fh, "application/pdf")},
                data={"cloud_consent": "true"},
            )
        doc_id = up.json()["uploaded"][0]["id"]
        doc_row = db.query(Document).filter(Document.id == doc_id).first()
        job = ProcessingJob(
            job_uid="JOB-QUOTA-TEST",
            project_id=doc_row.project_id,
            document_id=doc_id,
            provider="gemini",
            model_name="gemini-3.5-flash",
            page_start=1,
            page_end=1,
            total_pages=1,
            status="queued",
        )
        db.add(job)
        db.commit()

        class QuotaProvider:
            provider_name = "gemini"

            def analyze_drawing_page(self, *args, **kwargs):
                raise AIRateLimitError("Gemini API limit/quota exhausted (HTTP 429 RESOURCE_EXHAUSTED).")

        with patch("backend.app.services.job_runner.SessionLocal", TestingSession), patch(
            "backend.app.services.job_runner._build_provider", return_value=QuotaProvider()
        ):
            run_extraction_job("JOB-QUOTA-TEST", dpi=0)

        jobs_res = client.get("/api/jobs").json()
        assert jobs_res["api_limit_alert"] is not None
        assert jobs_res["api_limit_alert"]["kind"] == "quota_limit"
        assert "QUOTA" in jobs_res["api_limit_alert"]["message"].upper()

        dash_res = client.get("/api/dashboard").json()
        assert dash_res["api_limit_alert"]["kind"] == "quota_limit"

        pages_res = client.get(f"/api/documents/{doc_id}/pages").json()
        assert pages_res["document"]["processing_status"] == "API Limit Reached"
        assert pages_res["latest_job"]["error_kind"] == "quota_limit"
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_render_cache_isolated_per_source_file(tmp_path, monkeypatch):
    import fitz
    import backend.app.services.pdf_engine as pdf_mod

    monkeypatch.setattr(pdf_mod, "RENDER_CACHE_DIR", tmp_path / "renders")
    pdf_a = tmp_path / "a.pdf"
    pdf_b = tmp_path / "b.pdf"

    d1 = fitz.open()
    p1 = d1.new_page(width=400, height=300)
    p1.insert_text((40, 60), "DRAWING ALPHA")
    d1.save(str(pdf_a))
    d1.close()

    d2 = fitz.open()
    p2 = d2.new_page(width=400, height=300)
    p2.insert_text((40, 60), "DRAWING BETA DIFFERENT CONTENT")
    d2.save(str(pdf_b))
    d2.close()

    out_a = render_page_to_png(pdf_a, "pdf", 1, document_id=1, dpi=120)
    out_b = render_page_to_png(pdf_b, "pdf", 1, document_id=1, dpi=120)
    assert out_a.exists() and out_b.exists()
    assert out_a != out_b
    assert out_a.read_bytes() != out_b.read_bytes()


def test_analytics_6_filters_frequency_order_and_excel_parity(temp_db, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import backend.app.services.excel_service as excel_mod
    from fastapi.testclient import TestClient
    from backend.app.core.database import get_db
    from backend.app.main import app
    from backend.app.models.db_models import Document, ExtractedCandidate, Project

    monkeypatch.setattr(excel_mod, "EXPORT_DIR", tmp_path)
    db, TestingSession = temp_db

    now = datetime.now(timezone.utc)
    proj_ps = Project(
        project_date=now.strftime("%Y-%m-%d"),
        contract_number="C-PS-100",
        plant_name="PS Plant",
        epod_wo_number="WO-1",
        tracker_profile="PIPE_SUPPORT",
    )
    proj_gpd = Project(
        project_date=now.strftime("%Y-%m-%d"),
        contract_number="C-GPD-200",
        plant_name="GPD Plant",
        epod_wo_number="WO-2",
        tracker_profile="GPD",
    )
    db.add_all([proj_ps, proj_gpd])
    db.flush()

    doc_ps_1 = Document(
        project_id=proj_ps.id,
        file_name="PS-001.pdf",
        stored_path="ps1.pdf",
        file_ext="pdf",
        confirmed_discipline="Pipe Support Engineering",
        tracker_profile="PIPE_SUPPORT",
        folder_contract_hint="C-PS-100",
        created_at=now - timedelta(days=2),
    )
    doc_ps_2 = Document(
        project_id=proj_ps.id,
        file_name="PS-002.pdf",
        stored_path="ps2.pdf",
        file_ext="pdf",
        confirmed_discipline="Pipe Support Engineering",
        tracker_profile="PIPE_SUPPORT",
        folder_contract_hint="C-PS-100",
        created_at=now - timedelta(days=12),
    )
    doc_gpd = Document(
        project_id=proj_gpd.id,
        file_name="GPD-001.pdf",
        stored_path="gpd1.pdf",
        file_ext="pdf",
        confirmed_discipline="GPD",
        tracker_profile="GPD",
        folder_contract_hint="C-GPD-200",
        created_at=now - timedelta(days=1),
    )
    db.add_all([doc_ps_1, doc_ps_2, doc_gpd])
    db.flush()

    # PS candidates: Code 11 (1 approved), Code 3 (2 approved + 1 rejected + 1 pending + 1 green non-actionable + 1 merged duplicate)
    c_ps_11 = ExtractedCandidate(
        candidate_uid="PS-11",
        project_id=proj_ps.id,
        document_id=doc_ps_1.id,
        page_number=1,
        engineering_discipline="Pipe Support Engineering",
        profile_key="PIPE_SUPPORT",
        drawing_number="SD-101",
        original_comment="Support clashing",
        normalized_interpretation="Support clashes with steel.",
        markup_type="Callout",
        referenced_element="Structural member",
        detected_colour="Red",
        error_category_name="Interferences/misalignment",
        error_code=11,
        is_genuine_comment=True,
        is_actionable_error=True,
        approval_status="AI Approved",
        overall_confidence=95.0,
        created_at=now - timedelta(days=2),
    )
    c_ps_3a = ExtractedCandidate(
        candidate_uid="PS-3A",
        project_id=proj_ps.id,
        document_id=doc_ps_1.id,
        page_number=1,
        engineering_discipline="Pipe Support Engineering",
        profile_key="PIPE_SUPPORT",
        drawing_number="SD-101",
        original_comment="Add 1/4 weld",
        normalized_interpretation="Add 1/4 inch fillet weld.",
        markup_type="Dimension correction",
        referenced_element="Weld symbols",
        detected_colour="Red",
        error_category_name="Weld",
        error_code=3,
        is_genuine_comment=True,
        is_actionable_error=True,
        approval_status="Human Approved",
        overall_confidence=88.0,
        created_at=now - timedelta(days=2),
    )
    c_ps_3b = ExtractedCandidate(
        candidate_uid="PS-3B",
        project_id=proj_ps.id,
        document_id=doc_ps_2.id,
        page_number=1,
        engineering_discipline="Pipe Support Engineering",
        profile_key="PIPE_SUPPORT",
        drawing_number="SD-102",
        original_comment="Missing weld symbol",
        normalized_interpretation="Add missing fillet weld symbol.",
        markup_type="Deleted symbol",
        referenced_element="Weld symbols",
        detected_colour="Red",
        error_category_name="Weld",
        error_code=3,
        is_genuine_comment=True,
        is_actionable_error=True,
        approval_status="AI Approved",
        overall_confidence=93.0,
        created_at=now - timedelta(days=12),
    )
    c_ps_rej = ExtractedCandidate(
        candidate_uid="PS-REJ",
        project_id=proj_ps.id,
        document_id=doc_ps_1.id,
        page_number=1,
        engineering_discipline="Pipe Support Engineering",
        profile_key="PIPE_SUPPORT",
        drawing_number="SD-101",
        original_comment="TYP text crossed out (strikethrough)",
        normalized_interpretation="Remove TYP designation from dimension.",
        markup_type="Strikethrough text",
        referenced_element="Dimensions",
        detected_colour="Red",
        error_category_name="Dim error",
        error_code=9,
        is_genuine_comment=True,
        is_actionable_error=True,
        approval_status="Rejected",
        overall_confidence=72.0,
        created_at=now - timedelta(days=2),
    )
    c_ps_pend = ExtractedCandidate(
        candidate_uid="PS-PEND",
        project_id=proj_ps.id,
        document_id=doc_ps_1.id,
        page_number=1,
        engineering_discipline="Pipe Support Engineering",
        profile_key="PIPE_SUPPORT",
        drawing_number="SD-101",
        original_comment="Added inches symbol (\")",
        normalized_interpretation="Add missing inches symbol.",
        markup_type="Added text",
        referenced_element="Dimensions",
        detected_colour="Red",
        error_category_name="Dim error",
        error_code=9,
        is_genuine_comment=True,
        is_actionable_error=True,
        approval_status="Pending Review",
        overall_confidence=78.0,
        created_at=now - timedelta(days=2),
    )
    c_ps_green = ExtractedCandidate(
        candidate_uid="PS-GREEN",
        project_id=proj_ps.id,
        document_id=doc_ps_1.id,
        page_number=1,
        engineering_discipline="Pipe Support Engineering",
        profile_key="PIPE_SUPPORT",
        original_comment="Green check",
        semantic_classification="Checked / No action required",
        is_genuine_comment=False,
        is_actionable_error=False,
        approval_status="Rejected",
        created_at=now - timedelta(days=2),
    )
    c_ps_dup = ExtractedCandidate(
        candidate_uid="PS-DUP",
        project_id=proj_ps.id,
        document_id=doc_ps_1.id,
        page_number=1,
        engineering_discipline="Pipe Support Engineering",
        profile_key="PIPE_SUPPORT",
        original_comment="Add 1/4 weld",
        error_category_name="Weld",
        error_code=3,
        is_genuine_comment=True,
        is_actionable_error=True,
        approval_status="Rejected",
        created_at=now - timedelta(days=2),
    )
    c_gpd = ExtractedCandidate(
        candidate_uid="GPD-1",
        project_id=proj_gpd.id,
        document_id=doc_gpd.id,
        page_number=1,
        engineering_discipline="GPD",
        profile_key="GPD",
        drawing_number="3-194901-1",
        original_comment="this will not fit. do calculations",
        normalized_interpretation="Verify fitment of 10 3/4 dimension.",
        markup_type="Revision cloud",
        referenced_element="Dimensions",
        detected_colour="Red",
        error_category_name="Overdimensioning or Underdimensioning",
        error_code=1,
        is_genuine_comment=True,
        is_actionable_error=True,
        approval_status="AI Approved",
        overall_confidence=94.0,
        created_at=now - timedelta(days=1),
    )
    db.add_all([c_ps_11, c_ps_3a, c_ps_3b, c_ps_rej, c_ps_pend, c_ps_green, c_ps_dup, c_gpd])
    db.flush()
    c_ps_dup.duplicate_of_id = c_ps_3a.id
    db.commit()

    def override_get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = _fake_admin_user
    try:
        client = TestClient(app)

        # 1. Invalid date range rejected cleanly
        bad_dt = client.get("/api/analytics", params={"datetime_from": "2026-12-10T10:00:00Z", "datetime_to": "2026-12-09T10:00:00Z"})
        assert bad_dt.status_code == 400

        # 2. Department filter isolates Pipe Support only & preserves category code order (Code 3 before Code 11!)
        ps_ana = client.get("/api/analytics", params={"department": "Pipe Support Engineering"}).json()
        assert ps_ana["total_records"] == 3  # c_ps_11 + c_ps_3a + c_ps_3b (rej/pend/green/dup/gpd excluded!)
        assert [b["error_code"] for b in ps_ana["frequency_bars"]] == [3, 11]

        # 3. Last 7 days excludes doc_ps_2 (12 days old)
        ps_7d = client.get("/api/analytics", params={"department": "Pipe Support Engineering", "recent_mode": "last_7_days"}).json()
        assert ps_7d["total_records"] == 2

        # 4. Multi-PDF selection selects only doc_ps_1
        ps_doc1 = client.get("/api/analytics", params={"department": "Pipe Support Engineering", "document_ids": str(doc_ps_1.id)}).json()
        assert ps_doc1["total_records"] == 2

        # 5. Approve rejected comment & edit interpretation -> automatically included in analytics AND Excel!
        rev_res = client.patch(
            f"/api/candidates/{c_ps_rej.id}/review",
            json={
                "action": "edit_and_approve",
                "normalized_interpretation": "Human updated: Remove TYP designation.",
                "reviewer": "Lead Eng",
            },
        )
        assert rev_res.status_code == 200
        assert rev_res.json()["approval_status"] == "Human Modified - Approved"

        ps_after = client.get("/api/analytics", params={"department": "Pipe Support Engineering", "document_ids": str(doc_ps_1.id)}).json()
        assert ps_after["total_records"] == 3  # now includes approved c_ps_rej

        # 6. Export Pipe Support doc_ps_1 -> verify Detailed Error Tracker + Repetitive Error Summary parity & Chart!
        exp_res = client.post(
            "/api/exports/generate",
            json={
                "export_format": "detailed",
                "department": "Pipe Support Engineering",
                "document_ids": [doc_ps_1.id],
                "include_ai_approved": True,
                "include_human_approved": True,
            },
        )
        assert exp_res.status_code == 200
        hist_row = db.query(excel_mod.ExportHistory).filter(excel_mod.ExportHistory.id == exp_res.json()["id"]).first()
        wb = openpyxl.load_workbook(hist_row.file_path)
        assert "Repetitive Error Summary" in wb.sheetnames
        ws_sum = wb["Repetitive Error Summary"]
        assert len(ws_sum._charts) == 1
        assert ws_sum._charts[0].title is not None
        # Total cell in summary matches analytics total_records identically!
        summary_total = ws_sum.cell(8 + len(ps_after["frequency_bars"]) + 1, 4).value
        assert summary_total == ps_after["total_records"] == 3

        # Edited interpretation appears in Sheet1 (2) extra column!
        ws_det = wb["Sheet1 (2)"]
        found_edited = any(
            "Human updated: Remove TYP designation." in str(ws_det.cell(r, c).value or "")
            for r in range(5, 9)
            for c in range(11, 28)
        )
        assert found_edited

        # 7. Reject a previously approved comment -> immediately excluded from analytics & next export
        client.patch(f"/api/candidates/{c_ps_3a.id}/review", json={"action": "reject", "reviewer": "Lead Eng"})
        ps_rej_after = client.get("/api/analytics", params={"department": "Pipe Support Engineering", "document_ids": str(doc_ps_1.id)}).json()
        assert ps_rej_after["total_records"] == 2
    finally:
        app.dependency_overrides.clear()


def test_small_markup_opencv_and_feedback_department_isolation(temp_db, tmp_path):
    import cv2
    import numpy as np
    from backend.app.models.db_models import Document, ExtractedCandidate, HistoricalExample, Project, ReviewEvent
    from backend.app.services.feedback import record_approved_feedback, retrieve_historical_learning_context, revoke_feedback_for_candidate
    from backend.app.services.pdf_engine import detect_colored_markup_regions_with_colours, sample_bbox_dominant_colour

    # 1. Tiny red inches quote (12x16 px) + green corner tick on large 1400x1000 white canvas
    img = np.full((1000, 1400, 3), 255, dtype=np.uint8)
    # Red small inches quote mark at (400, 300)
    cv2.line(img, (402, 298), (402, 312), (0, 0, 230), 3)
    cv2.line(img, (409, 298), (409, 312), (0, 0, 230), 3)
    # Red central comment text + green corner tick touching upper-left outer edge of bbox
    cv2.putText(img, "add \"", (760, 520), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 235), 2)
    cv2.line(img, (720, 480), (735, 495), (0, 200, 0), 4)
    img_path = tmp_path / "small_markups.png"
    cv2.imwrite(str(img_path), img)

    regions = detect_colored_markup_regions_with_colours(img_path)
    assert len(regions) >= 1
    assert any(r["colour"] == "Red" for r in regions)
    # Sampling core 80% inside red text bbox returns Red, NOT Green from corner tick!
    sampled = sample_bbox_dominant_colour(img_path, (715 / 1400, 475 / 1000, 880 / 1400, 535 / 1000))
    assert sampled == "Red"

    # 2. Department-isolated feedback memory
    db, _ = temp_db
    proj = Project(project_date="2026-12-16", contract_number="C1", plant_name="P1", epod_wo_number="W1")
    db.add(proj)
    db.flush()
    doc = Document(project_id=proj.id, file_name="d.pdf", stored_path="d.pdf", file_ext="pdf")
    db.add(doc)
    db.flush()
    c_gpd = ExtractedCandidate(
        candidate_uid="FB-GPD",
        project_id=proj.id,
        document_id=doc.id,
        page_number=1,
        engineering_discipline="GPD",
        profile_key="GPD",
        original_comment="TYP text crossed out (strikethrough)",
        normalized_interpretation="Remove TYP designation from dimension.",
        markup_type="Strikethrough text",
        referenced_element="Dimensions",
        error_category_name="Standard Dimensional requirement",
        error_code=5,
        is_genuine_comment=True,
        is_actionable_error=True,
        approval_status="Human Modified - Approved",
    )
    db.add(c_gpd)
    db.flush()
    record_approved_feedback(db, c_gpd, feedback_kind="human_corrected")
    db.add(
        ReviewEvent(
            candidate_id=c_gpd.id,
            action="edit_and_approve",
            previous_status="Pending Review",
            new_status="Human Modified - Approved",
            reviewer="GPD Lead",
            notes="GPD strikethrough rule",
        )
    )
    db.commit()

    # Pipe Support retrieval must NOT pull GPD live feedback or GPD correction lessons!
    ps_ctx = retrieve_historical_learning_context(db, "TYP text crossed out", discipline="Pipe Support Engineering", profile_key="PIPE_SUPPORT")
    assert all(ex.get("source_sheet") != "Live Feedback" or ex.get("discipline") == "Pipe Support Engineering" for ex in ps_ctx["examples"])
    assert all(l.get("discipline") == "Pipe Support Engineering" for l in ps_ctx["correction_lessons"])

    # GPD retrieval DOES pull the confirmed strikethrough feedback!
    gpd_ctx = retrieve_historical_learning_context(db, "TYP text crossed out", discipline="GPD", profile_key="GPD")
    assert any("TYP text crossed out" in ex["original_comment"] for ex in gpd_ctx["examples"])
    assert any(l["discipline"] == "GPD" for l in gpd_ctx["correction_lessons"])

    # Revoking on human reject removes Live Feedback immediately
    revoke_feedback_for_candidate(db, c_gpd.id)
    db.commit()
    assert db.query(HistoricalExample).filter(HistoricalExample.source_candidate_id == c_gpd.id).count() == 0

    # 3. Flanking cross-mark ('X REF X') must route to Pending Review instead of auto-approval when unconfirmed
    from backend.app.schemas.schemas import AICandidateExtraction, BoundingBoxSchema
    from backend.app.services.confidence import evaluate_candidate_confidence

    flank = AICandidateExtraction(
        candidate_type="Genuine reviewer comment",
        is_genuine_comment=True,
        original_comment_transcription="X REF X",
        normalized_interpretation="Cross out REF",
        markup_type="Strikethrough text",
        error_category="Notes",
        error_code=4,
        bbox=BoundingBoxSchema(x1=0.2, y1=0.2, x2=0.3, y2=0.3),
        handwriting_or_text_clarity=96.0,
        association_clarity=95.0,
    )
    ev = evaluate_candidate_confidence(
        flank,
        drawing_number="SK-402159",
        matched_category={"id": 4, "error_code": 4, "name": "Notes", "keywords": ["ref"]},
        is_digital_exact=False,
        has_colored_markup_evidence=True,
        historical_similarity_score=0.0,
        is_duplicate_unresolved=False,
    )
    assert ev.approval_status == "Pending Review"
    assert ev.review_required is True


def test_fresh_pc_seed_and_excel_fallback_without_templates(tmp_path, monkeypatch):
    import openpyxl
    import backend.app.services.excel_service as excel_mod
    import backend.app.services.seed_service as seed_mod
    from backend.app.models.db_models import Document, ErrorCategory, ExtractedCandidate, Project
    from backend.app.services.excel_service import generate_ucc_excel_export

    missing = tmp_path / "does_not_exist.xlsx"
    monkeypatch.setattr(seed_mod, "PIPE_SUPPORT_TEMPLATE_PATH", missing)
    monkeypatch.setattr(seed_mod, "GPD_TEMPLATE_PATH", missing)
    monkeypatch.setattr(excel_mod, "TEMPLATE_PATH", missing)
    monkeypatch.setattr(excel_mod, "PIPE_SUPPORT_TEMPLATE_PATH", missing)
    monkeypatch.setattr(excel_mod, "GPD_TEMPLATE_PATH", missing)
    monkeypatch.setattr(excel_mod, "EXPORT_DIR", tmp_path / "exports")

    db_file = tmp_path / "fresh_pc.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    try:
        seed_database(db)
        assert db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GENERAL").count() == 17
        assert db.query(ErrorCategory).filter(ErrorCategory.profile_key == "PIPE_SUPPORT").count() == 58
        assert db.query(ErrorCategory).filter(ErrorCategory.profile_key == "GPD").count() == 41

        proj = Project(project_date="2026-12-16", contract_number="NEW-PC-1", plant_name="Fresh Plant", epod_wo_number="WO-1")
        db.add(proj)
        db.flush()
        doc = Document(project_id=proj.id, file_name="gpd_test.pdf", stored_path="gpd_test.pdf", file_ext="pdf", confirmed_discipline="GPD", tracker_profile="GPD")
        db.add(doc)
        db.flush()
        db.add(
            ExtractedCandidate(
                candidate_uid="FRESH-1",
                project_id=proj.id,
                document_id=doc.id,
                page_number=1,
                engineering_discipline="GPD",
                profile_key="GPD",
                drawing_number="3-100",
                original_comment="Added inches symbol (\")",
                normalized_interpretation="Add missing inches unit.",
                error_category_name="Standard Dimensional requirement (REF/TYP/Straddling centerlines/dimension precision)",
                error_code=5,
                is_genuine_comment=True,
                is_actionable_error=True,
                approval_status="AI Approved",
                overall_confidence=95.0,
            )
        )
        db.commit()

        hist = generate_ucc_excel_export(db, export_format="gpd", department="GPD", document_ids=[doc.id])
        wb = openpyxl.load_workbook(hist.file_path)
        assert "Detailed Error Tracker" in wb.sheetnames
        assert "Repetitive Error Summary" in wb.sheetnames
        assert wb["Repetitive Error Summary"].cell(10, 4).value == 1
    finally:
        db.close()
        engine.dispose()


def test_department_auth_join_codes_and_isolation(tmp_path, monkeypatch):
    import backend.app.routers.api as api_mod
    import backend.app.services.excel_service as excel_mod
    import backend.app.services.pdf_engine as pdf_mod

    monkeypatch.setattr(api_mod, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(excel_mod, "EXPORT_DIR", tmp_path / "exports")
    monkeypatch.setattr(pdf_mod, "RENDER_CACHE_DIR", tmp_path / "renders")

    db_file = tmp_path / "auth_test.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    seed_database(db)

    def override_get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides.clear()
    app.dependency_overrides[get_db] = override_get_db
    sample_pdf, _, _ = ensure_synthetic_samples_exist()

    try:
        anon = TestClient(app)
        # 1. Unauthenticated access to protected routes returns 401
        assert anon.get("/api/dashboard").status_code == 401
        assert anon.get("/api/documents").status_code == 401
        assert anon.get("/api/settings").status_code == 401
        assert anon.get("/api/auth/setup-status").json()["needs_admin_setup"] is True

        # 2. Bootstrap initial Admin account (succeeds once, then locks)
        admin_client = TestClient(app)
        r_boot = admin_client.post(
            "/api/auth/bootstrap-admin",
            json={"full_name": "Chief Admin", "email": "admin@ucc.test", "password": "AdminPassword123!"},
        )
        assert r_boot.status_code == 200
        assert r_boot.json()["user"]["role"] == "admin"
        assert anon.get("/api/auth/setup-status").json()["needs_admin_setup"] is False
        assert anon.post(
            "/api/auth/bootstrap-admin",
            json={"full_name": "Hacker", "email": "bad@ucc.test", "password": "BadPassword123!"},
        ).status_code == 403

        # 3. Signup with invalid department fails with 400
        bad_signup = anon.post(
            "/api/auth/signup",
            json={
                "full_name": "Invalid Dept",
                "email": "wrong@ucc.test",
                "password": "Password123!",
                "department": "Nonexistent Dept",
            },
        )
        assert bad_signup.status_code == 400

        # 4. Signup by selecting department directly creates isolated department members
        elec_client = TestClient(app)
        r_elec = elec_client.post(
            "/api/auth/signup",
            json={
                "full_name": "Elec Eng",
                "email": "elec@ucc.test",
                "password": "Password123!",
                "department": "Electrical Engineering",
            },
        )
        assert r_elec.status_code == 200
        assert r_elec.json()["user"]["department"] == "Electrical Engineering"

        gpd_client = TestClient(app)
        r_gpd = gpd_client.post(
            "/api/auth/signup",
            json={
                "full_name": "GPD Eng",
                "email": "gpd@ucc.test",
                "password": "Password123!",
                "department": "GPD",
            },
        )
        assert r_gpd.status_code == 200
        assert r_gpd.json()["user"]["department"] == "GPD"

        # 6. Cross-department upload, view, download, analytics, export, and admin restrictions
        with open(sample_pdf, "rb") as fh:
            up_elec = elec_client.post(
                "/api/upload",
                files={"files": ("E-101_panel.pdf", fh, "application/pdf")},
                data={"cloud_consent": "false"},
            )
        assert up_elec.status_code == 200
        elec_doc_id = up_elec.json()["uploaded"][0]["id"]

        with open(sample_pdf, "rb") as fh:
            up_gpd = gpd_client.post(
                "/api/upload",
                files={"files": ("1-200_part.pdf", fh, "application/pdf")},
                data={"cloud_consent": "false"},
            )
        assert up_gpd.status_code == 200
        gpd_doc_id = up_gpd.json()["uploaded"][0]["id"]

        # Members only list their own documents
        assert [d["id"] for d in elec_client.get("/api/documents").json()] == [elec_doc_id]
        assert [d["id"] for d in gpd_client.get("/api/documents").json()] == [gpd_doc_id]
        # Admin sees BOTH departments
        assert {d["id"] for d in admin_client.get("/api/documents").json()} == {elec_doc_id, gpd_doc_id}

        # Direct access across departments returns 403
        assert elec_client.get(f"/api/documents/{gpd_doc_id}/file").status_code == 403
        assert elec_client.get(f"/api/documents/{gpd_doc_id}/pages").status_code == 403
        assert elec_client.delete(f"/api/documents/{gpd_doc_id}").status_code == 403
        assert elec_client.get("/api/analytics", params={"department": "GPD"}).status_code == 403
        assert elec_client.post("/api/exports/preview", json={"department": "GPD", "export_format": "gpd"}).status_code == 403
        assert elec_client.get("/api/history/gpd-repetitive").status_code == 403

        # Members cannot access Admin or Settings APIs
        assert elec_client.get("/api/settings").status_code == 403
        assert elec_client.get("/api/admin/users").status_code == 403
        assert elec_client.get("/api/admin/join-codes").status_code == 403

        # Admin can revoke member's session and it immediately fails with 401
        elec_user_id = r_elec.json()["user"]["id"]
        assert admin_client.post(f"/api/admin/users/{elec_user_id}/revoke-sessions").status_code == 200
        assert elec_client.get("/api/auth/me").status_code == 401

        # Member can log back in with password
        assert elec_client.post("/api/auth/login", json={"email": "elec@ucc.test", "password": "Password123!"}).status_code == 200
        assert elec_client.get("/api/auth/me").status_code == 200

        # Admin can view all users and settings
        assert len(admin_client.get("/api/admin/users").json()) == 3
        assert admin_client.get("/api/settings").status_code == 200
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_colour_independent_detection_and_context_reconciliation(tmp_path):
    import fitz
    from backend.app.ai.prompts import build_drawing_analysis_prompt
    from backend.app.services.colour_engine import classify_pdf_rgb
    from backend.app.services.job_runner import (
        _has_actionable_review_intent,
        _reconcile_missed_digital_annotations,
    )
    from backend.app.services.pdf_engine import (
        ContextTextBlock,
        DigitalAnnotationCandidate,
        _classify_digital_annotation,
        extract_contextual_text_blocks,
        extract_markup_crops,
        inspect_document_pages,
    )

    # 1. Dark green / red / blue / black RGB classification
    assert classify_pdf_rgb((0.0, 0.502, 0.0)) == "Green"
    assert classify_pdf_rgb((0.0, 0.8, 0.0)) == "Green"
    assert classify_pdf_rgb((1.0, 0.0, 0.0)) == "Red"
    assert classify_pdf_rgb((0.0, 0.0, 0.6)) == "Blue"
    assert classify_pdf_rgb((0.0, 0.0, 0.0)) == "Black"

    # 2. Short markup symbols retained across ALL detected colours (no Red/Blue/Orange/Yellow whitelist)
    for col in ("Red", "Green", "Blue", "Black", "Cyan", "Yellow", "Orange", "Other"):
        assert _classify_digital_annotation("FreeText", "Reviewer", '"', colour=col) == "Short Markup Tag"
        assert _classify_digital_annotation("FreeText", "Reviewer", "?", colour=col) == "Short Markup Tag"
    # Bare uncoloured punctuation remains filtered
    assert _classify_digital_annotation("FreeText", "Reviewer", '"', colour="") == "Punctuation / Symbol Fragment"

    # 3. Green structural enclosures (Square/Polygon) are NOT capped at 10,
    #    while bare textless green Ink/Line/PolyLine ticks cap gently at 15
    many_green_pdf = tmp_path / "many_green.pdf"
    d = fitz.open()
    pg = d.new_page(width=1000, height=700)
    for i in range(15):
        an = pg.add_rect_annot(fitz.Rect(20 + i * 50, 50, 55 + i * 50, 100))
        an.set_colors(stroke=(0.0, 0.502, 0.0))
        an.update()
    for i in range(25):
        tk = pg.add_line_annot((20 + i * 30, 160), (35 + i * 30, 175))
        tk.set_colors(stroke=(0.0, 0.502, 0.0))
        tk.update()
    # Add a black digital note far down the page with review intent
    pg.insert_text((60, 620), "Please verify with piping, it should be sch 80", fontsize=10, color=(0, 0, 0))
    d.save(str(many_green_pdf))
    d.close()

    meta = inspect_document_pages(many_green_pdf, "pdf")[0]
    green_rects = [a for a in meta.digital_annotations if a.annot_type == "Square" and a.colour == "Green"]
    green_ticks = [a for a in meta.digital_annotations if a.annot_type == "Line" and a.colour == "Green"]
    assert len(green_rects) == 15
    assert len(green_ticks) == 15

    # Contextual text extraction finds black review text anywhere on the page
    ctx_blocks = extract_contextual_text_blocks(many_green_pdf, "pdf", 1)
    assert any("verify with piping" in b.text.lower() for b in ctx_blocks)

    # Crops include extra uncoloured/digital annotation regions even when OpenCV finds no coloured regions
    blank_png = tmp_path / "blank.png"
    import cv2, numpy as np
    cv2.imwrite(str(blank_png), np.full((600, 800, 3), 255, dtype=np.uint8))
    crops = extract_markup_crops(blank_png, [], document_id=999, page_number=1, extra_regions=[(0.1, 0.1, 0.3, 0.2)])
    assert len(crops) >= 1

    # 4. Prompt frames colour as supporting signal only and includes full-page context text blocks
    prompt = build_drawing_analysis_prompt(
        file_name="test.pdf",
        page_number=1,
        discipline_hint="System Engineering",
        discipline_guidance="P&ID",
        categories=[],
        symbols=[],
        historical_examples=[],
        digital_annotations=[],
        colored_regions=[],
        native_text_snippet="",
        ocr_snippet="",
        context_text_blocks=[ContextTextBlock(text="See M-005.", bbox=(0.1, 0.2, 0.2, 0.25), font_colour="Black", score=6.0)],
    )
    assert "SUPPORTING SIGNAL ONLY" in prompt
    assert "See M-005." in prompt
    assert "Differentiate Original Drawing Text from Review Comments" in prompt

    # 5. Actionable intent helper & missed digital annotation reconciliation (without duplicates/status noise)
    assert _has_actionable_review_intent("Please verify with piping, it should be sch 80") is True
    assert _has_actionable_review_intent("See M-005.") is True
    assert _has_actionable_review_intent("Just show like this no need to take all the way long") is True
    assert _has_actionable_review_intent("YES") is False

    existing_ai = [
        AICandidateExtraction(
            candidate_type="Genuine reviewer comment",
            is_genuine_comment=True,
            original_comment_transcription="1.This newly added details are interfering with exiting details.",
            normalized_interpretation="Rearrange interfering details.",
            markup_type="Digital FreeText",
            error_category="Interferences/misalignment",
            error_code=11,
            bbox=BoundingBoxSchema(x1=0.77, y1=0.85, x2=0.85, y2=0.95),
            detected_colour="Red",
        )
    ]
    digital_annots = [
        # Already captured red comment (must NOT duplicate)
        DigitalAnnotationCandidate(1, "FreeText", "Samit", "1.This newly added details are interfering with exiting details.", (0.77, 0.85, 0.85, 0.95), "Genuine candidate", "Red"),
        # Missed green comment (MUST recover!)
        DigitalAnnotationCandidate(1, "FreeText", "kamali", "Check how we show mounting of FS, this mounting shown is for rotameter", (0.12, 0.34, 0.17, 0.44), "Genuine candidate", "Green"),
        # Missed black/uncoloured short tag paired with nearby graphical box (MUST recover!)
        DigitalAnnotationCandidate(1, "Polygon", "kamali", "[Graphical Polygon]", (0.63, 0.30, 0.65, 0.32), "Graphical Markup", "Green"),
        DigitalAnnotationCandidate(1, "FreeText", "kamali", '8"', (0.637, 0.296, 0.647, 0.305), "Short Markup Tag", ""),
        # Distinct identical '8"' at a completely different valve position (MUST also recover!)
        DigitalAnnotationCandidate(1, "Polygon", "kamali", "[Graphical Polygon]", (0.66, 0.09, 0.69, 0.11), "Graphical Markup", "Green"),
        DigitalAnnotationCandidate(1, "FreeText", "kamali", '8"', (0.666, 0.084, 0.676, 0.093), "Short Markup Tag", ""),
        # Bare status reply (MUST NOT recover!)
        DigitalAnnotationCandidate(1, "FreeText", "SAMKUL", "no chng", (0.30, 0.89, 0.34, 0.90), "Genuine candidate", ""),
        DigitalAnnotationCandidate(1, "FreeText", "POOMAR", "YES", (0.10, 0.10, 0.12, 0.12), "Genuine candidate", ""),
    ]
    reconciled = _reconcile_missed_digital_annotations(existing_ai, digital_annots)
    texts = [c.original_comment_transcription for c in reconciled]
    assert len([t for t in texts if "interfering" in t.lower()]) == 1
    assert any("mounting of fs" in t.lower() for t in texts)
    assert len([t for t in texts if t == '8"']) == 2
    assert all(t.lower() not in ("no chng", "yes") for t in texts)

    # 6. Confidence scoring does NOT unfairly penalize uncoloured genuine comments with strong visual/context evidence
    uncoloured_eval = evaluate_candidate_confidence(
        candidate=AICandidateExtraction(
            candidate_type="Genuine reviewer comment",
            is_genuine_comment=True,
            original_comment_transcription="Please verify pipe schedule with piping.",
            normalized_interpretation="Verify pipe schedule.",
            markup_type="Rectangular/square annotation box",
            drawing_element_referenced="Pipe label",
            error_category="Notes",
            error_code=4,
            handwriting_or_text_clarity=96.0,
            association_clarity=94.0,
            symbol_clarity=100.0,
        ),
        drawing_number="M-70086-01-004",
        matched_category={"id": 1, "name": "Notes", "error_code": 4, "keywords": ["verify", "note"]},
        is_digital_exact=False,
        has_colored_markup_evidence=False,
        historical_similarity_score=80.0,
        is_duplicate_unresolved=False,
        threshold=90.0,
    )
    assert uncoloured_eval.components["genuine_detection"] == 92.0
    assert uncoloured_eval.approval_status == "AI Approved"


def test_m70086_real_pdf_red_and_green_regression(temp_db):
    from backend.app.models.db_models import Document, DrawingPage, ExtractedCandidate, ProcessingJob, Project
    from backend.app.services.job_runner import _process_single_page, _reconcile_missed_digital_annotations
    from backend.app.services.pdf_engine import extract_contextual_text_blocks, inspect_document_pages

    p004 = UCC_DATASET_DIR / "System Engineering" / "M-70086-01-004_B_.pdf"
    p015 = UCC_DATASET_DIR / "System Engineering" / "M-70086-01-015_B_.pdf"
    if not (p004.exists() and p015.exists()):
        pytest.skip("M-70086 regression PDFs not present locally")

    meta_004 = inspect_document_pages(p004, "pdf")
    p1_004 = meta_004[0]
    # Dark green graphical markups must be classified as Green (not 'Other') and NOT capped at 10
    p1_004_green = [a for a in p1_004.digital_annotations if a.colour == "Green"]
    assert len(p1_004_green) >= 15

    # All key comments from the screenshots survive preprocessing & reconciliation
    rec_004 = _reconcile_missed_digital_annotations([], p1_004.digital_annotations)
    joined_004 = "\n".join(c.original_comment_transcription.lower() for c in rec_004)
    for snippet in (
        "please verify with piping",
        "check how we show mounting",
        'this line is 8", see depac program',
        "see m-005",
        "3\", ansi",
    ):
        assert snippet in joined_004, f"Missing expected M-70086-01-004 comment: {snippet}"
    # All three separate '8"' valve corrections preserved as distinct entries
    assert sum(1 for c in rec_004 if c.original_comment_transcription.strip() == '8"') == 3

    ctx_004 = extract_contextual_text_blocks(p004, "pdf", 1)
    assert any("verify with piping" in b.text.lower() or "mounting" in b.text.lower() for b in ctx_004)

    # M-70086-01-015: BOTH red (Samit Mehta) and green (kamali) comments recovered cleanly without status table noise
    p1_015 = inspect_document_pages(p015, "pdf")[0]
    assert any(a.colour == "Red" for a in p1_015.digital_annotations)
    assert any(a.colour == "Green" for a in p1_015.digital_annotations)

    # End-to-end _process_single_page simulation: AI returns ONLY one red comment;
    # pipeline must STILL recover green actionable comments instead of dropping or auto-rejecting them!
    db, _ = temp_db
    proj = Project(
        project_date="2026-12-22",
        contract_number="CPGCBL",
        plant_name="Regression Plant",
        epod_wo_number="WO-REG",
        tracker_profile="GENERAL",
    )
    db.add(proj)
    db.flush()
    doc = Document(
        project_id=proj.id,
        file_name=p015.name,
        stored_path=str(p015),
        file_ext="pdf",
        page_count=1,
        detected_discipline="System Engineering",
        confirmed_discipline="System Engineering",
        tracker_profile="GENERAL",
    )
    db.add(doc)
    db.flush()
    page_row = DrawingPage(document_id=doc.id, page_number=1, paper_size=p1_015.paper_size, orientation=p1_015.orientation)
    db.add(page_row)
    job = ProcessingJob(
        job_uid="JOB-REG-M70086",
        project_id=proj.id,
        document_id=doc.id,
        provider="gemini",
        model_name="gemini-3.5-flash",
        page_start=1,
        page_end=1,
        total_pages=1,
    )
    db.add(job)
    db.commit()

    mock_provider = MagicMock()
    mock_provider.provider_name = "gemini"
    mock_provider.analyze_drawing_page.return_value = ProviderCallResult(
        parsed=AIPageAnalysisResponse(
            detected_discipline="System Engineering",
            discipline_confidence=95.0,
            drawing_number="M-70086-01-015",
            drawing_title="P & I DIAGRAM",
            revision="B",
            candidates=[
                AICandidateExtraction(
                    candidate_type="Genuine reviewer comment",
                    is_genuine_comment=True,
                    original_comment_transcription="1.This newly added details are interfering with exiting details. Please rearrange otherwise add sheet 2 for that.",
                    normalized_interpretation="Rearrange interfering newly added details or add sheet 2.",
                    markup_type="Digital FreeText",
                    reviewer_name="Samit Mehta",
                    detected_colour="Red",
                    semantic_classification="Actionable correction",
                    is_actionable_error=True,
                    error_category="Interferences/misalignment",
                    error_code=11,
                    bbox=BoundingBoxSchema(x1=0.769, y1=0.847, x2=0.849, y2=0.955),
                    handwriting_or_text_clarity=98.0,
                    association_clarity=95.0,
                ),
                # Bare green tick quoting 'Check Note 3' must stay auto-rejected (never flipped actionable!)
                AICandidateExtraction(
                    candidate_type="Non-comment graphical markup",
                    is_genuine_comment=False,
                    original_comment_transcription="Green tick mark beside 'Check Note 3'",
                    normalized_interpretation="Checked OK; no action required.",
                    markup_type="Tick mark",
                    detected_colour="Green",
                    semantic_classification="Checked / No action required",
                    is_actionable_error=False,
                    error_category="Notes",
                    error_code=4,
                    bbox=BoundingBoxSchema(x1=0.10, y1=0.10, x2=0.12, y2=0.12),
                    handwriting_or_text_clarity=95.0,
                    association_clarity=95.0,
                ),
            ],
        ),
        provider_name="gemini",
        model_name="gemini-3.5-flash",
    )

    _process_single_page(db, job, doc, page_row, p1_015, mock_provider, "gemini-3.5-flash", dpi=140)
    saved = db.query(ExtractedCandidate).filter(ExtractedCandidate.document_id == doc.id).all()
    saved_texts = [c.original_comment.lower() for c in saved]
    assert any("interfering" in t for t in saved_texts)
    assert any("just show like this" in t for t in saved_texts)
    # Green actionable comments recovered into Pending Review (NOT auto-rejected!)
    silo_cand = next(c for c in saved if "just show like this" in c.original_comment.lower())
    assert silo_cand.approval_status == "Pending Review"
    assert silo_cand.is_actionable_error is True
    # Status table & bare YES / no chng must NOT be extracted as actionable errors
    assert all(c.original_comment.strip().lower() not in ("yes", "no", "no chng") for c in saved)
    assert all("review done by yes/no" not in c.original_comment.lower() for c in saved)
    # Bare green tick quoting 'Check Note 3' stays Rejected (not flipped to Pending Review / AI Approved)
    tick_cand = next(c for c in saved if "green tick mark" in c.original_comment.lower())
    assert tick_cand.approval_status == "Rejected"
    assert tick_cand.is_actionable_error is False
