# Technical Implementation Plan (`IMPLEMENTATION_PLAN.md`)

## 1. Architecture Overview (Provider-Independent, Production-Oriented)

```text
UCC API VERSION/
├── backend/                     # Python 3.12 + FastAPI + SQLAlchemy (SQLite / PG-ready)
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint, CORS, static/media serving, lifespan init
│   │   ├── core/
│   │   │   ├── config.py        # .env config (AI_PROVIDER, provider API keys/models, DB_URL)
│   │   │   └── database.py      # SQLAlchemy engine & SessionLocal (SQLite WAL mode, PG-compatible)
│   │   ├── models/
│   │   │   └── db_models.py     # Projects, Documents, DrawingPages, Candidates, Categories,
│   │   │                        # BroadClassifications, Symbols, HistoricalExamples,
│   │   │                        # SimilarityGroups, ReviewEvents, ProcessingJobs, ApiUsage, Exports, Settings
│   │   ├── schemas/             # Pydantic request/response & structured AI output schemas
│   │   ├── ai/
│   │   │   ├── base.py          # Abstract AIProvider interface (analyze_drawing_page)
│   │   │   ├── gemini_provider.py # Official google-genai SDK implementation + cost/token tracking + backoff
│   │   │   ├── openai_compatible_provider.py # OpenAI & custom OpenAI-compatible /chat/completions adapter (httpx)
│   │   │   ├── anthropic_provider.py # Anthropic Claude Messages API adapter (httpx)
│   │   │   ├── utils.py         # Shared base64 image encoding & JSON extraction helpers
│   │   │   └── prompts.py       # Discipline-aware, symbol-aware, false-positive-guarded prompts
│   │   ├── services/
│   │   │   ├── pdf_engine.py    # PyMuPDF text/annot/region extraction, SHX/status filtering, adaptive DPI render, OpenCV markup hint crops
│   │   │   ├── confidence.py    # Composite multi-component confidence scorer (0–100) + mandatory safety gates
│   │   │   ├── feedback.py      # RapidFuzz historical learning & Excel historical importer (102 + RAW records)
│   │   │   ├── repetition.py    # Cross-drawing / cross-project similarity grouping & count calculation
│   │   │   ├── excel_service.py # Template-preserving Sheet1 (2) Detailed & Sheet1 Simple export + audit-safe formula preservation
│   │   │   ├── analytics_service.py # Pareto, category frequency, monthly/quarterly, project/discipline/designer aggregations
│   │   │   └── job_runner.py    # Page-wise async/background extraction job manager (pause/resume/cancel/retry + response cache)
│   │   └── routers/             # REST endpoints for projects, documents, jobs, review, categories, symbols, history, analytics, exports, settings
│   └── tests/                   # Pytest unit + API integration + real UCC dataset smoke tests
├── frontend/                    # React + TypeScript + Vite + Tailwind CSS + PDF.js + Recharts
│   ├── src/
│   │   ├── components/
│   │   │   ├── Sidebar.tsx      # Persistent left sidebar with the exact 10 navigation sections + pending badge
│   │   │   └── PdfAnnotationViewer.tsx # Interactive PDF.js viewer (zoom, rotate, page nav, clickable bounding box overlays)
│   │   ├── pages/               # 10 views matching Part 12.1
│   │   └── api/client.ts        # Typed API client
│   └── package.json
├── reference/                   # Read-only reference Excel template & PDF spec
├── UCC_DATASET/                 # Local confidential engineering drawings (gitignored)
├── DATASET_AUDIT.md
├── EXCEL_TEMPLATE_AUDIT.md
└── README.md
```

## 2. Key Design Decisions Based on Phase 1 Audits
1. **False-Positive Defense on Digital Annotations:** Filter `AutoCAD SHX Text` CAD artifacts, deduplicate `ESTCODE` / single-letter grid labels, and separate `Highlight` titles & `Review done by Yes/No` status tables from error observations.
2. **Adaptive Multi-Scale PDF Pipeline:** Page-wise processing with page-range selection, resilient MuPDF opening (`SD-55767-03-445_A_.pdf`), adaptive DPI rendering for A0/ANSI E sheets, and OpenCV markup region hints.
3. **Composite Confidence & Safety Gates (Default 90% Threshold):** Multi-component scoring ignoring N/A components cleanly, plus mandatory gates blocking auto-approval on ambiguous handwriting, missing title block metadata, or uncertain element associations.
4. **Template-Exact Excel Export:** Populate `Sheet1 (2)` (14 columns, unhidden) or `Sheet1` (9 columns) starting Row 5 Col B while shifting Rows 12–40 downward when exporting >6 rows.
5. **Cloud Privacy & Multi-Provider Flexibility:** Explicit cloud-processing consent before API calls across all providers + clean `AIProvider` abstraction (Gemini, OpenAI, Anthropic Claude, and Custom OpenAI-compatible APIs).
