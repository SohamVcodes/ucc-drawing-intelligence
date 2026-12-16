# UCC Intelligent Drawing Comments Extraction & Analysis Tool

An enterprise engineering document intelligence platform built for **United Conveyor Corporation (UCC)** to automate the extraction, interpretation, classification, confidence-based auto-approval, human verification, recurring-error analysis, and exact UCC Excel Error Tracker export from engineering drawings (**PDF, PNG, JPG**).

> **Architecture Note:** No AI/ML models are trained or fine-tuned. Multimodal visual understanding uses the official `google-genai` Python SDK (`GEMINI_MODEL` configurable in `.env`) behind a provider-independent `AIProvider` interface ready for offline **Gemma 4 via Ollama**.

---

## Key Capabilities

1. **Engineering Drawing Intelligence**:
   - Automatic discipline detection across **7 UCC engineering groups** (`Electrical Engineering`, `Piping Engineering`, `Pipe Support Engineering`, `Structural & Physical Design`, `System Engineering`, `GPD`, `Plakon`) with manual confirmation/override.
   - Configurable **Symbol Reference Library** (with symbol images, aliases/terminology) and **Legend / Reference Document** uploads.
   - **False-Positive Defense**: Separates genuine reviewer comments from `AutoCAD SHX Text` CAD artifacts, `ESTCODE` / single-letter grid labels, `Review done by Yes/No` status tables, stamps (`APPROVED`, `REVISE`, `IFC`), legends, and plain highlighted drawing titles.
2. **Hybrid PDF & Image Processing Engine (`PyMuPDF` + `OpenCV` + optional `Tesseract`)**:
   - Supports vector PDFs, scanned/image-only PDFs, hybrid PDFs, A4–A0/ANSI E mixed page sizes, portrait/landscape, multi-page packages (tested on 902-page structural reports), and JPG/PNG drawings.
   - Deterministic PyMuPDF digital annotation extraction + safety net, adaptive DPI rendering, OpenCV colored markup detection, and multi-scale zoomed region crops.
3. **Confidence-Based AI Auto-Approval & Mandatory Safety Gates**:
   - Multi-component confidence scoring (`0–100`) across genuine comment detection, transcription clarity, category classification, discipline/symbol reliability, and comment-to-element association (ignoring N/A components cleanly).
   - Default **90%** threshold (configurable globally, per category, and per discipline) plus mandatory safety gates blocking auto-approval on `[UNREADABLE]` handwriting, missing title-block drawing numbers, ambiguous associations, or unresolved duplicates.
   - 7 workflow states: `AI Approved`, `Pending Review`, `Human Approved`, `Human Modified - Pending Approval`, `Human Modified - Approved`, `Rejected`, `Reopened - Pending Review`.
4. **Application-Level Historical Learning (No Model Training)**:
   - Interactive preview & mapping confirmation import for `Report Dynamic Sheet` (102 historical records) and `RAW - Pipesupport` from `reference/Error Tracking Sheet_Sample.xlsx`.
   - RapidFuzz similarity retrieval + persistent feedback memory from approved observations only.
5. **Exact UCC Excel Error Tracker Export (`OpenPyXL`)**:
   - Default **Detailed Tracker** (`Sheet1 (2)` — 14 columns, unhidden in export), **Simple Tracker** (`Sheet1` — 9 columns), and **Pending Comments Draft** (clearly marked unapproved).
   - Preserves original reference tables (Rows 12–40), formatting, styles, and keeps `reference/Error Tracking Sheet_Sample.xlsx` untouched.
6. **10-Section Left-Sidebar Enterprise UI (`React + TypeScript + Vite + Tailwind + PDF.js + Recharts`)**:
   - Dashboard, Project Setup & Upload, Extraction (pause/resume/cancel/retry + token/cost tracking), Interactive Split-Screen PDF.js Viewer (clickable bounding box overlays aligned across zoom & 90° rotations), Human Review & Approval (with cropped drawing evidence, bulk approve, merge duplicates, manual entry, full audit trail), Error Category & Symbol Manager, Historical Error Intelligence, Analytics & Pareto, Export Error Tracker, and Settings.

---

## Project Structure

```text
UCC API VERSION/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI entrypoint, DB init, CORS, SPA static mount
│   │   ├── core/
│   │   │   ├── config.py            # .env settings (GEMINI_API_KEY, GEMINI_MODEL, AI_PROVIDER, DB)
│   │   │   └── database.py          # SQLAlchemy engine (SQLite WAL / PostgreSQL-ready)
│   │   ├── models/db_models.py      # 15+ persistent ORM entities with audit history
│   │   ├── schemas/schemas.py       # Pydantic structured AI & API schemas
│   │   ├── ai/                      # Provider-independent AIProvider (Gemini + Ollama Gemma 4 stub)
│   │   ├── services/                # PDF engine, confidence gates, feedback, repetition, Excel, analytics, job runner
│   │   └── routers/api.py           # REST API endpoints for all 10 UI sections
│   └── tests/test_platform.py       # Comprehensive backend + real UCC_DATASET + Excel + E2E tests
├── frontend/                        # React + TypeScript + Vite + Tailwind + PDF.js + Recharts
│   ├── src/
│   │   ├── components/              # Persistent Sidebar, PdfAnnotationViewer, StatusBadge
│   │   ├── pages/                   # 10 enterprise workflow pages
│   │   └── api/client.ts            # Typed API client
│   └── package.json
├── reference/                       # Read-only UCC reference Excel template & problem PDF
├── samples/                         # Clearly labelled SYNTHETIC test drawings (PDF, PNG, JPG)
├── DATASET_AUDIT.md                 # Phase 1 recursive audit of ./UCC_DATASET/ (82 entries, 1,315 pages)
├── EXCEL_TEMPLATE_AUDIT.md          # Phase 1 audit of all 5 worksheets & #REF! formula audit
├── IMPLEMENTATION_PLAN.md           # Architecture & phase decisions
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## Local Installation & Setup

### 1. Backend Python Dependencies (Python 3.11+)
```bash
pip install -r requirements.txt
```
*(Optional for fallback OCR on pure-scanned pages: install Tesseract OCR binary and ensure `tesseract` is on PATH.)*

### 2. Frontend Dependencies (Node.js 18+)
```bash
cd frontend
npm install
cd ..
```

### 3. Configure `.env`
Copy `.env.example` to `.env` and add your Google AI Studio API key:
```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash
AI_PROVIDER=gemini
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=gemma4:latest
DATABASE_URL=sqlite:///./data/ucc_tracker.db
DEFAULT_AUTO_APPROVAL_THRESHOLD=90
```

---

## Running the Application

### Option A: Production Single-Server Mode (FastAPI serving built React SPA)
```bash
cd frontend
npm run build
cd ..
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000** in your browser.

### Option B: Development Mode (Hot-Reload Frontend + FastAPI Backend)
Terminal 1 (Backend):
```bash
uvicorn backend.app.main:app --reload --port 8000
```
Terminal 2 (Frontend Vite dev server proxying `/api` to port 8000):
```bash
cd frontend
npm run dev
```
Open **http://localhost:5173** in your browser.

---

## Running Automated Tests

```bash
pytest -v backend/tests/test_platform.py
```
To run all tests (including legacy module smoke tests):
```bash
pytest -v
```
