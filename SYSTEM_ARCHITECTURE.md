# UCC Drawing Intelligence — System Architecture

Comprehensive architecture of the **UCC Intelligent Drawing Comments Extraction & Analysis Platform** (`e:\ucc-drawing-intelligence`), documenting the active full-stack **FastAPI + React** platform, its hybrid **PyMuPDF + OpenCV + Multimodal AI** pipeline, database schema, REST API surface, deployment topology, and operational constraints.

---

## 1. Architectural Overview

The platform automates engineering drawing markup extraction, classification, confidence-based auto-approval, human-in-the-loop verification, repetitive-error clustering, and department-specific UCC Excel Error Tracker generation across **PDF, PNG, and JPG** drawings.

> [!NOTE]
> **Key Design Principle:** No AI/ML models are trained or fine-tuned. All visual understanding runs behind a provider-independent `AIProvider` interface backed by **Google Gemini** (`google-genai` SDK, default), **OpenAI**, **Anthropic Claude**, or any **Custom OpenAI-compatible** `/chat/completions` vision API (via `httpx`). Continuous improvement happens through **department-isolated Live Feedback memory** (RapidFuzz retrieval + human-correction lessons injected into prompts).

### Technology Stack

| Layer | Technology | Role |
|---|---|---|
| **Frontend SPA** | React 19, TypeScript 5.8, Vite 6, Tailwind CSS 4 | 10-section QA/QC workspace |
| **Drawing Viewer** | `pdfjs-dist` 4.10 + PyMuPDF PNG fallback | Interactive PDF/image canvas with rotation-aware `[0..1]` overlays |
| **Charts & Icons** | Recharts 2.15, Lucide React | KPI dashboards, department-ordered frequency bar charts |
| **Backend API** | Python 3.12, FastAPI, Uvicorn, Pydantic v2 | Async-capable REST API (`/api/*`), `/health`, production SPA static mount |
| **ORM & Database** | SQLAlchemy 2.0, SQLite (WAL + FK, PostgreSQL-ready) | 21-table audit-tracked relational store with auto-migrations & idempotent seeding |
| **PDF & Computer Vision** | PyMuPDF (`fitz`), OpenCV, Pillow, optional Tesseract OCR | Vector annotation extraction, adaptive DPI rendering, HSV colour detection, multi-scale crops |
| **AI Providers** | `google-genai` (Gemini), `httpx` (OpenAI, Anthropic, Custom OpenAI-compatible) | Structured JSON multimodal extraction with fallback, retries, thinking control, and cost logging |
| **Similarity & Learning** | RapidFuzz (`token_set_ratio`, `token_sort_ratio`) | Historical example retrieval, deduplication, cross-drawing error clustering |
| **Reporting & Export** | OpenPyXL | Template-preserving UCC `.xlsx` trackers + `Repetitive Error Summary` native Excel `BarChart` |
| **Containerization** | Multi-stage Docker (`node:22-slim` → `python:3.12-slim`) | Single-container deploy with persistent `/storage` symlinks and single-worker Uvicorn |

---

## 2. High-Level System Architecture

```mermaid
flowchart TB
    User["UCC QA/QC Engineer / Reviewer"]

    subgraph Client["Frontend SPA (React 19 + Vite + Tailwind)"]
        App["App.tsx (10-Page Router & 5s KPI Poller)"]
        Viewer["PdfAnnotationViewer (PDF.js + PyMuPDF fallback)"]
        Charts["Analytics & Pareto (Recharts)"]
        ApiClient["Typed API Client (/api)"]
        App --> Viewer
        App --> Charts
        App --> ApiClient
    end

    subgraph Server["FastAPI Backend (backend/app/main.py)"]
        Router["REST Router (/api/*, ~67 endpoints)"]
        Static["Static SPA Mount (frontend/dist)"]
        Lifespan["Lifespan Hook (DDL + SQLite Migrations + Seeding)"]

        subgraph Services["Domain Services Layer"]
            JobRunner["job_runner.py (Threads, Locks, Signals, Cache)"]
            PdfEngine["pdf_engine.py (PyMuPDF, OpenCV, Tesseract)"]
            ColourEngine["colour_engine.py (6-Level Priority & Folder Hints)"]
            Confidence["confidence.py (Weighted Score & Safety Gates)"]
            Feedback["feedback.py (RapidFuzz Live Feedback & Importers)"]
            Repetition["repetition.py (Cross-Drawing Clustering)"]
            Analytics["analytics_service.py (Shared Query Engine)"]
            ExcelSvc["excel_service.py (OpenPyXL Tracker Export)"]
            SeedSvc["seed_service.py (7 Depts, Profiles, Symbols)"]
        end

        subgraph AILayer["AI Provider Layer (backend/app/ai/)"]
            Prompts["prompts.py (Context & FP-Guarded Prompt Builder)"]
            Base["base.py (AIProvider ABC)"]
            Gemini["gemini_provider.py (Default - google-genai SDK)"]
            OpenAI["openai_compatible_provider.py (Optional - OpenAI / Custom)"]
            Anthropic["anthropic_provider.py (Optional - Claude Messages)"]
            Utils["utils.py (Shared Base64 & JSON Schema Helpers)"]
            Base --> Gemini
            Base --> OpenAI
            Base --> Anthropic
            OpenAI --> Utils
            Anthropic --> Utils
        end
    end

    subgraph Storage["Persistence Layer"]
        DB[("SQLite WAL / PostgreSQL\n21 Tables (ucc_tracker.db)")]
        FS_Up[("uploads/\nSource Drawings & Ref Docs")]
        FS_Render[("data/renders/\nCached PNGs & Zoom Crops")]
        FS_Exp[("exports/\nGenerated .xlsx Trackers")]
        FS_Tpl[("Optional Local .xlsx Templates\n(reference/, ucc new dataset)")]
    end

    subgraph External["External APIs & Optional Runtimes"]
        GeminiAPI["Google Gemini API\n(Default Cloud Multimodal LLM)"]
        OtherAPI["OpenAI / Anthropic /\nCustom OpenAI-Compatible APIs\n(Optional via Settings)"]
        Tesseract["Tesseract OCR\n(Optional Scanned Fallback)"]
    end

    User --> Client
    ApiClient -->|"HTTP / JSON / Multipart"| Router
    User -->|"GET /"| Static
    Lifespan --> DB
    Lifespan --> SeedSvc
    Lifespan --> Feedback

    Router --> JobRunner
    Router --> Analytics
    Router --> ExcelSvc
    Router --> Feedback
    Router --> Repetition
    Router --> PdfEngine
    Router --> DB
    Router --> FS_Up
    Router --> FS_Exp

    JobRunner --> PdfEngine
    JobRunner --> ColourEngine
    JobRunner --> Feedback
    JobRunner --> Prompts
    JobRunner --> Base
    JobRunner --> Confidence
    JobRunner --> DB

    PdfEngine --> FS_Render
    PdfEngine -.->|"Scanned fallback"| Tesseract
    ExcelSvc --> Analytics
    ExcelSvc --> Repetition
    ExcelSvc --> FS_Exp
    ExcelSvc -.->|"If present locally"| FS_Tpl
    Feedback -.->|"Startup import"| FS_Tpl

    Gemini -->|"HTTPS (default)"| GeminiAPI
    OpenAI -.->|"HTTPS (optional)"| OtherAPI
    Anthropic -.->|"HTTPS (optional)"| OtherAPI
```

Key entrypoints:
- Backend: [main.py](backend/app/main.py), [api.py](backend/app/routers/api.py)
- Frontend: [App.tsx](frontend/src/App.tsx), [client.ts](frontend/src/api/client.ts)

---

## 3. End-to-End Drawing Extraction Pipeline

When an engineer uploads a drawing and triggers **Extract**, processing executes asynchronously page by page in a daemon thread with per-document locking, response caching, multi-scale vision crops, and deterministic safety gating.

```mermaid
sequenceDiagram
    autonumber
    actor Eng as Engineer (UI)
    participant API as FastAPI Router
    participant DB as SQLite / PG
    participant JR as JobRunner Thread
    participant CV as pdf_engine & colour_engine
    participant FB as feedback.py
    participant AI as AIProvider (Gemini default)
    participant CS as confidence.py

    Eng->>API: POST /api/upload (or /projects/{id}/upload)
    API->>CV: inspect_document_pages() & parse_folder_metadata_and_profile()
    CV-->>API: PageMetadata[] + rotated PyMuPDF annotations + folder hints
    API->>DB: Save Document, DrawingPage[], auto-detected discipline/profile
    API-->>Eng: Document registered

    Eng->>API: POST /api/jobs/start (doc_id, page range, provider, model)
    API->>DB: Create ProcessingJob (status=queued)
    API->>JR: launch_job_async(job_uid)
    API-->>Eng: 200 OK (job_uid)

    loop Each target page (acquires per-doc threading.Lock)
        JR->>JR: Check _JOB_SIGNALS (run / pause / cancel)
        JR->>CV: render_page_to_png() (220 DPI scanned / 160 DPI vector, hashed cache)
        JR->>CV: detect_colored_markup_regions_with_colours() (HSV histogram)
        JR->>CV: extract_quadrant_crops() + extract_markup_crops() + Title Block crop
        opt Page is scanned
            JR->>CV: run_supporting_ocr() (Tesseract, optional)
        end
        JR->>FB: retrieve_historical_learning_context() (dept/profile-isolated)
        JR->>CV: _format_colour_rules_for_prompt() (6-level priority)
        JR->>AI: build_drawing_analysis_prompt() → compute SHA-256 cache_key
        JR->>DB: Lookup ResponseCache(cache_key)
        alt Cache Hit
            DB-->>JR: Cached AIPageAnalysisResponse
        else Cache Miss
            JR->>AI: analyze_drawing_page(full_page + crops + prompt)
            AI-->>JR: ProviderCallResult (parsed schema, tokens, cost, latency)
            JR->>DB: Store ResponseCache
        end
        JR->>DB: Insert ApiUsageLog
        JR->>JR: Fallback to PyMuPDF multi-word annots ONLY if AI found 0 genuine comments
        loop Each candidate
            JR->>JR: _refine_candidate_bbox() + _match_candidate_colour()
            JR->>CV: resolve_markup_colour_convention() (6-level hierarchy)
            JR->>FB: retrieve_similar_historical_examples(top_k=1)
            JR->>CS: evaluate_candidate_confidence() + mandatory safety gates
            JR->>DB: Insert ExtractedCandidate + ReviewEvent(ai_extracted)
        end
        JR->>DB: Mark DrawingPage=Processed, increment job.processed_pages
    end

    JR->>DB: Finalize job status (completed / completed_with_errors / failed / paused / cancelled)
```

---

## 4. Core Subsystems Deep Dive

### 4.1 Frontend SPA (`frontend/src/`)

A single-page React 19 application with persistent left navigation ([Sidebar.tsx](frontend/src/components/Sidebar.tsx)) that polls `/api/dashboard` every 5 seconds to update approval progress bars and the pending-review badge. Vite proxies `/api` to `http://127.0.0.1:8000` in development ([vite.config.ts](frontend/vite.config.ts)).

| Nav Section ID | Label | Component | Primary Responsibility |
|---|---|---|---|
| `dashboard` | Dashboard | [DashboardPage.tsx](frontend/src/pages/DashboardPage.tsx) | KPI summary cards, active API limit alerts, recent activity |
| `projects` | Drawing Upload | [ProjectSetupPage.tsx](frontend/src/pages/ProjectSetupPage.tsx) | Project setup, drag/drop upload, local dataset import, one-click Extract |
| `extraction` | Extraction | [ExtractionPage.tsx](frontend/src/pages/ExtractionPage.tsx) | Job queue, live page progress, pause/resume/cancel/retry, token/cost telemetry |
| `viewer` | Drawing & Comment Viewer | [DrawingViewerPage.tsx](frontend/src/pages/DrawingViewerPage.tsx) | Interactive PDF.js/PyMuPDF viewer, clickable bbox overlays, inline edits |
| `review` | Human Review & Approval | [ReviewApprovalPage.tsx](frontend/src/pages/ReviewApprovalPage.tsx) | Pending queue, evidence crop preview, approve/edit/reject/reopen/bulk/merge |
| `categories` | Error Category & Symbol Manager | [CategorySymbolManagerPage.tsx](frontend/src/pages/CategorySymbolManagerPage.tsx) | Profile-scoped error codes, colour profiles/rules, symbols, reference docs, audit logs |
| `history` | Historical Error Intelligence | [HistoricalIntelligencePage.tsx](frontend/src/pages/HistoricalIntelligencePage.tsx) | Workbook imports, Live Feedback stats, repetitive groups, GPD ECR summary, corrective actions |
| `analytics` | Analytics & Pareto | [AnalyticsParetoPage.tsx](frontend/src/pages/AnalyticsParetoPage.tsx) | 6 database-backed filters + department-ordered Frequency of Repetitive Errors chart |
| `exports` | Export Error Tracker | [ExportTrackerPage.tsx](frontend/src/pages/ExportTrackerPage.tsx) | Multi-PDF + department export preview, `.xlsx` generation, export history |
| `settings` | Settings | [SettingsPage.tsx](frontend/src/pages/SettingsPage.tsx) | API key management, provider/model selection, thresholds, weights, retention cleanup |

**Shared UI Components** (`frontend/src/components/`):
- [PdfAnnotationViewer.tsx](frontend/src/components/PdfAnnotationViewer.tsx) — Renders PDFs client-side with `pdfjs-dist` worker, automatically falling back to server-rendered PyMuPDF PNG (`/api/documents/{id}/pages/{p}/image?dpi=180`) on parse failure or image files; supports zoom, rotation (transforms normalized `[0..1]` bbox coordinates for 0°/90°/180°/270°), auto-focus scrolling, and fullscreen mode.
- [Sidebar.tsx](frontend/src/components/Sidebar.tsx) — 10-section navigation with live pending badge and approval progress bar.
- [ApiLimitAlert.tsx](frontend/src/components/ApiLimitAlert.tsx) — Surfaces AI API HTTP 429 quota/rate-limit or 401/403 auth failures with actionable remediation guidance.
- [StatusBadge.tsx](frontend/src/components/StatusBadge.tsx) — Consistent status pills for job and candidate approval states.

---

### 4.2 AI Provider Abstraction Layer (`backend/app/ai/`)

| Module | Class / Function | Responsibility |
|---|---|---|
| [base.py](backend/app/ai/base.py) | `AIProvider`, `ProviderCallResult` | Abstract contract returning `AIPageAnalysisResponse`, token counts, cost, latency, and cache flag; typed exceptions `AIProviderError`, `AIAuthError`, `AIRateLimitError` |
| [gemini_provider.py](backend/app/ai/gemini_provider.py) | `GeminiProvider` *(default)* | Official `google-genai` SDK implementation with structured JSON schema output (`response_schema=AIPageAnalysisResponse`), `MEDIA_RESOLUTION_HIGH`, `temperature=0.0`, `max_output_tokens=16384`, 70s HTTP timeout |
| [openai_compatible_provider.py](backend/app/ai/openai_compatible_provider.py) | `OpenAICompatibleProvider` *(optional)* | Selectable in Settings. Vision adapter via `httpx` for **OpenAI** (`https://api.openai.com/v1`) and **Custom OpenAI-compatible** `/chat/completions` APIs (OpenRouter, Groq, Together, Azure, vLLM, etc.); optional key for keyless endpoints, `response_format` fallback, `timeout=120s`, cost estimation for OpenAI models |
| [anthropic_provider.py](backend/app/ai/anthropic_provider.py) | `AnthropicProvider` *(optional)* | Selectable in Settings. Anthropic Claude Messages API adapter via `httpx` (`https://api.anthropic.com/v1/messages`), base64 image + crop blocks, fence-stripped JSON validation, `timeout=120s`, tier-based cost estimation |
| [utils.py](backend/app/ai/utils.py) | `encode_image_base64()`, `extract_json_text()`, `build_json_schema_prompt()` | Shared image encoding/JPEG downscaling, markdown fence stripping, and JSON schema prompt builder |
| [prompts.py](backend/app/ai/prompts.py) | `build_drawing_analysis_prompt()` | Injects tracker profile, scope of work, 6-level colour rules, discipline symbols/reference docs, historical patterns, AI→Human correction lessons, pre-extracted PyMuPDF annotations, OpenCV HSV hint regions, and false-positive rules |

**Gemini Reliability & Payload Strategy ([gemini_provider.py](backend/app/ai/gemini_provider.py)):**
- **Adaptive Image Encoding**: Sends PNG directly under `1.5 MB` (full page) / `0.9 MB` (crops); downscales and re-encodes to JPEG (`quality=92`, `max_dim=3400` full / `2000` crop) above those thresholds.
- **Compact Timeout Fallback**: Maintains a secondary smaller payload (`max_dim=2600`, max 2 crops at `max_dim=1600`) used on fallback models or after a `504` timeout.
- **Thinking Configuration**: Uses `ThinkingLevel.HIGH` (primary) / `MEDIUM` (fallback) for Gemini 3/4 models and `thinking_budget=4096` / `1024` for Gemini 2.5; disables thinking automatically if rejected with HTTP `400`.
- **Fallback Chain & Error Classification**: Tries configured `GEMINI_MODEL` then up to 4 models from `_FALLBACK_GEMINI_MODELS` (`gemini-3.6-flash`, `gemini-2.5-flash`, `gemini-3.8-flash`, `gemini-3.5-flash`, `gemini-3.7-flash`).
  - `401 / 403` → immediate `AIAuthError` (halts job).
  - `429 / RESOURCE_EXHAUSTED` → 1 retry after 2s, then `AIRateLimitError` (halts job without silently burning other quotas).
  - `404` / `503` → switches immediately to next fallback model.
  - `504` / read timeout → 1 compact retry with light thinking before switching model.
- **Cost Estimation**: Tracks `prompt_token_count` and `candidates_token_count + thoughts_token_count` at `$0.15 / 1M` input and `$0.60 / 1M` output tokens.

---

### 4.3 Hybrid PDF & Computer Vision Engine (`backend/app/services/pdf_engine.py`)

Combines deterministic vector PDF parsing with multi-scale computer vision for scanned and dense engineering sheets:

1. **Paper Size & Discipline Detection**: Classifies sheets from A4/Letter through **A0 / ANSI E**; infers discipline from folder names, drawing number prefixes (`ASD-/SD-/CL-`, `C-`, `M-`, `E-/Z-/S-`, `U_EPK_`, `SC-/G-/D-`, `[1-5]-*`), and text keywords.
2. **Rotation-Safe Annotation Extraction**: Applies `page.rotation_matrix` to convert PyMuPDF rectangles into normalized `[0..1]` page coordinates. Extracts both text comments and graphical markups (`Line`, `StrikeOut`, `Circle`, `Square`, `Polygon`, `PolyLine`, `Ink`, `Caret`) with stroke/fill colours and surrounding text context (`page.get_textbox`).
3. **False-Positive Pre-Filtering**: Drops `AutoCAD SHX Text` CAD artifacts, boilerplate tokens (`ESTCODE`, `YES`, `NO`, `TYP`, etc.), punctuation fragments, and deduplicates overlapping annotations; caps green graphical marks at 10 (total graphical at 35) to keep dense checked sheets clean.
4. **Content-Hashed Adaptive Rendering**: Renders at **220 DPI** for scanned pages and **160 DPI** for vector pages (capped so large A0/ANSI E sheets stay ≤ 4500 px), keyed by a 10-char SHA-256 file signature under `data/renders/doc_{id}/`.
5. **OpenCV HSV Markup & Colour Detection**:
   - Dilates chromatic mask (`S >= 42, V >= 40`) to locate colored markup regions (prioritizing Red/Orange/Blue 2.5× over Green ticks so tiny redlines aren't crowded out).
   - Histogram-based dominant colour classification avoids Red `H=0/180` wraparound distortion.
   - `sample_bbox_dominant_colour()` inspects the **inner 80% core** of each candidate bbox first to prevent adjacent green checkmarks from skewing comment colour.
6. **Multi-Scale Zoom Crops**: For scanned or large sheets (`> 900 pt`), generates **4 overlapping quadrant crops** (54% × 54%) plus up to **4 top markup crops**, reserving 1 slot for a dedicated **bottom-right Title Block / Revision Block crop** (`x >= 0.56, y >= 0.72`) whenever coloured ink is present there.
7. **Optional OCR & Human Evidence Crops**: Calls `pytesseract` only on scanned pages as supporting context; generates red-highlighted evidence PNG crops on demand for `/api/candidates/{id}/evidence`.

---

### 4.4 6-Level Colour Convention & Folder Metadata Engine (`backend/app/services/colour_engine.py`)

Colour interpretation follows a strict 6-tier precedence hierarchy. Conflicting `requires_action` rules at the same active tier raise a `conflict_detected` flag that forces the candidate into **Human Review**.

```mermaid
flowchart LR
    P1["1. Project-Specific\nConvention"] --> P2["2. Approved UCC\nDiscipline Convention"]
    P2 --> P3["3. Drawing-Specific\nMarkup Legend"]
    P3 --> P4["4. Reviewer-Specific\nConvention"]
    P4 --> P5["5. General Engineering\nReference"]
    P5 --> P6["6. Gemini Contextual\nFallback"]
```

- **Nested Folder Metadata Parser** (`parse_folder_metadata_and_profile`): Extracts `folder_contract_hint` (`\d{5}-\d{2}`), `folder_wo_hint` (`WO#XX-XXX` → `E481-XX-XXX` or `EXXX-XX-XXX`), `folder_date_hint` (`YYYY-MM-DD`), and `folder_ecr_hint` (`\d{6,7}`) without conflating ECR numbers with Contract numbers, and suggests `tracker_profile` (`GENERAL` | `PIPE_SUPPORT` | `GPD`).

---

### 4.5 Confidence Scoring, Safety Gates & Approval State Machine (`backend/app/services/confidence.py`)

Computes a normalized weighted score (0–100) from 5 components, cleanly ignoring `None` (N/A) components:

$$\text{Score} = \frac{\sum_{i \in \text{active}} w_i \cdot c_i}{\sum_{i \in \text{active}} w_i}$$

| Component | Default Weight | Derivation |
|---|---|---|
| `genuine_detection` | `0.25` | `96` (digital exact), `92` (colored markup evidence), `84` (visual only), `35` (non-genuine) |
| `transcription` | `0.25` | `99` (digital exact), `min(40, clarity)` if `[UNREADABLE]`, else AI `handwriting_or_text_clarity` |
| `classification` | `0.20` | `55` (unmapped); else `86` + `7` (keyword hit) + `5` (historical sim ≥ 75), capped at `98` |
| `discipline_symbol` | `0.15` | AI `symbol_clarity` if a symbol is associated, else `None` (omitted) |
| `element_association` | `0.15` | AI `association_clarity` if an element is referenced, else `None` (omitted) |

**Mandatory Safety Gates** (any single hit blocks `AI Approved` and forces `Pending Review`):
- Non-genuine or non-`"Genuine reviewer comment"` candidate type
- `[UNREADABLE]` marker or `handwriting_or_text_clarity < 75`
- Missing/`Not Visible`/`Unknown` title-block `drawing_number`
- `symbol_clarity < 75` or `association_clarity < 75`
- Non-empty AI `uncertainty_reason`
- Unresolved duplicate (`fuzz.token_sort_ratio >= 92` on same page)
- Unmapped error category
- Ambiguous graphical-only markup (strikethrough/circle/cloud/sketch/cross/enclosure without decisive association or historical precedent)
- Conflicting colour convention (`colour_conflict=True`) or `semantic_classification == "Uncertain markup"`
- Non-actionable `Informational note` or `Drafter comment` (human confirms whether corrective action is required)

**Candidate Lifecycle (7 States):**

```mermaid
stateDiagram-v2
    [*] --> AI_Approved: Score >= Threshold & 0 Safety Gates & Actionable
    [*] --> Pending_Review: Any Safety Gate OR Score < Threshold
    [*] --> Rejected: Non-comment / Checked Green / Stamp / Original CAD

    Pending_Review --> Human_Approved: approve
    Pending_Review --> Human_Modified_Pending: edit_save_pending
    Pending_Review --> Human_Modified_Approved: edit_and_approve
    Pending_Review --> Rejected: reject / mark_not_comment

    Human_Modified_Pending --> Human_Modified_Approved: approve / edit_and_approve
    Human_Modified_Pending --> Rejected: reject

    AI_Approved --> Human_Modified_Approved: edit_and_approve
    AI_Approved --> Reopened_Pending: reopen
    AI_Approved --> Rejected: reject / mark_not_comment

    Human_Approved --> Reopened_Pending: reopen
    Human_Modified_Approved --> Reopened_Pending: reopen
    Rejected --> Reopened_Pending: reopen
    Rejected --> Pending_Review: convert_to_actionable

    Reopened_Pending --> Human_Approved: approve
    Reopened_Pending --> Human_Modified_Approved: edit_and_approve
    Reopened_Pending --> Rejected: reject
```

*Approved states included in Analytics & Excel exports:* `{"AI Approved", "Human Approved", "Human Modified - Approved"}`.

---

### 4.6 Live Feedback, Clustering, Analytics & Excel Export

- **Live Feedback Memory ([feedback.py](backend/app/services/feedback.py))**: Human approvals/edits/rejections record into `HistoricalExample` (`source_sheet="Live Feedback"`) and `ReviewEvent`. Retrieval strictly isolates `Live Feedback` by `discipline` and `profile_key` so corrections from one engineering department never contaminate another department's prompt. Unverified AI predictions are **never** written into learning memory.
- **Repetitive Error Clustering ([repetition.py](backend/app/services/repetition.py))**: Clusters approved, genuine, actionable candidates sharing `(profile_key, error_code)` using `fuzz.token_sort_ratio >= 82`. Assigns `repetition_scope` (`Single Observation`, `Repeated Within Same Drawing`, `Across Multiple Drawings`, `Across Projects`) and supports GPD ECR-grouped repetitive summaries.
- **Unified Analytics & Export Parity ([analytics_service.py](backend/app/services/analytics_service.py), [excel_service.py](backend/app/services/excel_service.py))**: Both Analytics Reporting and Excel Export call the **same** `query_filtered_candidates()` engine (filtering by department, contract, UTC date/time range, recent window, category, and PDF multi-select) guaranteeing 100% matching totals. Excel exports preserve official UCC `.xlsx` templates (shifting merged cells and instruction rows down when > 6 rows) when present locally, or generate a clean standalone workbook on fresh machines. Every export includes Sheet 1 (detailed tracker) plus Sheet 2 (`Repetitive Error Summary` with native OpenPyXL `BarChart`).

---

### 4.7 Background Job Execution & Concurrency (`backend/app/services/job_runner.py`)

- Launches each extraction job via a daemon `threading.Thread` (`launch_job_async`).
- **Control Plane**: In-memory `_JOB_SIGNALS: dict[str, str]` (`"run"`, `"pause"`, `"cancel"`) checked before and after each page; `_DOC_RUN_LOCKS: dict[int, threading.Lock]` prevents concurrent duplicate runs on the same document.
- **Resilience**: Per-page error isolation logs failures to `failed_pages_json` and `ApiUsageLog` so partial results persist and failed pages can be retried via `/api/jobs/{job_uid}/retry-failed`.
- **Cache Keying**: `"{provider}:{model_name}:{sha256(png_bytes)}:{sha256(prompt)[:16]}"` in `response_cache` avoids re-paying API costs when re-running unchanged drawings with identical prompts/settings.

---

## 5. Database Architecture (21 SQLAlchemy Tables)

Defined in [db_models.py](backend/app/models/db_models.py) and managed by [database.py](backend/app/core/database.py). SQLite runs with `PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON`. Schema evolution is handled automatically on startup by `ensure_schema_migrations()` (safe `ALTER TABLE ADD COLUMN` checks for SQLite), while [seed_service.py](backend/app/services/seed_service.py) idempotently seeds **7 disciplines**, **13 broad classifications**, **17 General UCC codes**, **Pipe Support broad (19) & specific (39) codes**, **GPD codes**, default symbols, and colour profiles.

```mermaid
erDiagram
    Project ||--o{ Document : "has"
    Project ||--o{ ExtractedCandidate : "contains"
    Project ||--o{ ProcessingJob : "runs"
    Project ||--o{ ExportHistory : "exports"

    Document ||--o{ DrawingPage : "contains"
    Document ||--o{ ExtractedCandidate : "yields"
    Document ||--o{ ProcessingJob : "processed_by"
    Document ||--o{ ApiUsageLog : "billed_to"

    DrawingPage ||--o{ ExtractedCandidate : "locates"

    BroadClassification ||--o{ ErrorCategory : "groups"
    ErrorCategory ||--o{ CategoryAuditLog : "audits"
    ErrorCategory ||--o{ ExtractedCandidate : "classifies"
    ErrorCategory ||--o{ HistoricalExample : "labels"

    SimilarityGroup ||--o{ ExtractedCandidate : "clusters"
    ExtractedCandidate ||--o{ ReviewEvent : "audit_trail"

    ProcessingJob ||--o{ ApiUsageLog : "logs"
    MarkupColourProfile ||--o{ MarkupColourRule : "defines"

    Project {
        int id PK
        string contract_number
        string plant_name
        string epod_wo_number
        string scope_of_work
        string tracker_profile "GENERAL|PIPE_SUPPORT|GPD"
        string ecr_number
        float ucw_rating
        int colour_profile_id
    }
    Document {
        int id PK
        int project_id FK
        string file_name
        string stored_path
        int page_count
        string detected_discipline
        string confirmed_discipline
        string tracker_profile
        string processing_status
        bool cloud_consent_confirmed
    }
    DrawingPage {
        int id PK
        int document_id FK
        int page_number
        string paper_size
        bool is_scanned
        string drawing_number
        string revision
        string render_image_path
        string page_status
    }
    ExtractedCandidate {
        int id PK
        string candidate_uid UK
        int project_id FK
        int document_id FK
        int page_id FK
        int category_id FK
        int similarity_group_id FK
        string profile_key
        string semantic_classification
        bool is_actionable_error
        string detected_colour
        float bbox_x1_y1_x2_y2
        float overall_confidence
        string approval_status "7 states"
    }
    ReviewEvent {
        int id PK
        int candidate_id FK
        string action
        string previous_status
        string new_status
        string reviewer
    }
    ErrorCategory {
        int id PK
        string profile_key
        string category_uid
        string category_tier "broad|specific"
        int error_code
        string name
        bool is_active
        int version
    }
    HistoricalExample {
        int id PK
        string profile_key
        int category_id FK
        string source_sheet "Live Feedback|Sheet"
        string discipline
        string original_comment
        string feedback_kind
        bool mapping_confirmed
    }
    ProcessingJob {
        int id PK
        string job_uid UK
        int project_id FK
        int document_id FK
        string provider
        string model_name
        int processed_pages
        string status
    }
    ApiUsageLog {
        int id PK
        int job_id FK
        int document_id FK
        int input_tokens
        int output_tokens
        float estimated_cost_usd
        bool cached_hit
        int latency_ms
    }
    MarkupColourProfile {
        int id PK
        string name UK
        string priority_tier
        bool is_default_ucc
        bool is_active
    }
    MarkupColourRule {
        int id PK
        int profile_id FK
        string colour_name
        string meaning
        string semantic_classification
        bool requires_action
    }
```

**Additional Standalone / Configuration Tables (also in `db_models.py`):**
- `engineering_disciplines` — 7 UCC departments & symbol guidance
- `symbol_references` — Configurable engineering symbol library with aliases & optional images
- `reference_documents` — Uploaded legend / terminology / reference files per discipline
- `response_cache` — SHA-256 `(provider, model, image, prompt)` structured AI JSON cache
- `app_settings` — Key-value JSON settings (thresholds, weights, scope options, retention days, consent flag)
- `corrective_actions` — Priority matrix (`urgency`, `impact`, `implementation_ease`, `totals`, `status`) by tracker profile

---

## 6. REST API Surface (`backend/app/routers/api.py`)

All application endpoints are mounted under `/api` (plus `GET /health` in [main.py](backend/app/main.py)).

| Domain | Endpoints |
|---|---|
| **Dashboard & Health** | `GET /health`, `GET /api/dashboard` |
| **Projects** | `GET /api/projects`, `POST /api/projects`, `PATCH /api/projects/{id}`, `DELETE /api/projects/{id}` |
| **Documents & Upload** | `GET /api/documents`, `POST /api/upload`, `POST /api/projects/{id}/upload`, `GET /api/dataset/local-files`, `POST /api/dataset/import-local-file`, `POST /api/projects/{id}/import-local-dataset-file`, `PATCH /api/documents/{id}`, `DELETE /api/documents/{id}` |
| **Pages & Viewer Media** | `GET /api/documents/{id}/file`, `GET /api/documents/{id}/pages`, `PATCH /api/documents/{id}/pages/{page_number}`, `GET /api/documents/{id}/pages/{page_number}/image` |
| **Extraction Jobs & Usage** | `POST /api/jobs/start`, `GET /api/jobs`, `POST /api/jobs/{job_uid}/pause`, `POST /api/jobs/{job_uid}/resume`, `POST /api/jobs/{job_uid}/cancel`, `POST /api/documents/{id}/cancel-jobs`, `POST /api/jobs/{job_uid}/retry-failed`, `GET /api/usage` |
| **Candidates & Review** | `GET /api/candidates`, `PATCH /api/candidates/{id}/review`, `POST /api/candidates/bulk-approve`, `POST /api/candidates/merge`, `POST /api/candidates/manual`, `GET /api/candidates/{id}/evidence`, `GET /api/candidates/{id}/history` |
| **Categories & Disciplines** | `GET /api/disciplines`, `GET /api/broad-classifications`, `GET /api/categories`, `POST /api/categories`, `PATCH /api/categories/{id}`, `GET /api/categories/audit-logs` |
| **Symbols & Reference Docs** | `GET/POST /api/symbols`, `PATCH /api/symbols/{id}`, `POST/GET /api/symbols/{id}/image`, `PATCH /api/symbols/{id}/toggle`, `GET/POST /api/reference-docs`, `PATCH /api/reference-docs/{id}/toggle`, `GET /api/reference-docs/{id}/file` |
| **Colour Conventions** | `GET/POST /api/colour-profiles`, `PATCH /api/colour-profiles/{id}/toggle`, `POST /api/colour-profiles/{id}/rules`, `PATCH/DELETE /api/colour-rules/{id}` |
| **Corrective Actions** | `GET/POST /api/corrective-actions`, `PATCH /api/corrective-actions/{id}` |
| **Historical Intelligence** | `GET /api/history/workbook-preview`, `POST /api/history/workbook-import`, `GET /api/history/profile-preview`, `POST /api/history/profile-import`, `GET /api/history/gpd-repetitive`, `POST /api/history/sync-pdfs`, `GET /api/history/learning-stats`, `GET /api/history/examples`, `GET /api/history/repetitive-groups`, `POST /api/history/repetitive-groups/{id}/confirm` |
| **Analytics & Exports** | `GET /api/analytics/filters`, `GET /api/analytics`, `POST /api/exports/preview`, `POST /api/exports/generate`, `GET /api/exports/history`, `DELETE /api/exports/{id}`, `GET /api/exports/{id}/download` |
| **Settings & Models** | `GET /api/gemini-models`, `GET /api/settings`, `PATCH /api/settings`, `POST /api/settings/cleanup-expired` |

---

## 7. Deployment & Runtime Architecture

```mermaid
flowchart LR
    subgraph Build["Multi-Stage Dockerfile"]
        S1["Stage 1: node:22-slim\nnpm ci && npm run build\n→ /frontend/dist"]
        S2["Stage 2: python:3.12-slim\napt: libgl1, libglib2.0-0, tesseract-ocr\npip install -r requirements.txt\nCOPY backend/ + /frontend/dist"]
        S1 --> S2
    end

    subgraph Runtime["Container Runtime (docker-entrypoint.sh)"]
        Vol["Persistent Volume ($STORAGE_DIR / /storage)"]
        Links["Symlinks:\n/app/data → /storage/data\n/app/uploads → /storage/uploads\n/app/exports → /storage/exports"]
        Uvi["uvicorn backend.app.main:app\n--host 0.0.0.0 --port ${PORT:-8000}\n--workers 1"]
        Vol --> Links --> Uvi
    end

    S2 --> Runtime
```

- **Local Scripts**: Windows (`setup.bat`, `run.bat`) and Unix (`setup.sh`, `run.sh`) bootstrap `.venv`, copy `.env.example` → `.env`, build `frontend/dist` if missing, and launch Uvicorn on `http://127.0.0.1:8000`.
- **Environment Configuration** ([config.py](backend/app/core/config.py), [.env.example](.env.example)):
  - `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `CUSTOM_API_KEY` — Stored in `.env` only via allow-listed `update_env_api_key()`, never persisted in SQL; masked in API responses via `mask_api_key()`.
  - `GEMINI_MODEL` — Default `gemini-3.5-flash` (overridable via Settings UI).
  - `AI_PROVIDER` — `"gemini"` (default), `"openai"`, `"anthropic"`, or `"openai_compatible"`.
  - `OPENAI_MODEL` — Default `gpt-4o`.
  - `ANTHROPIC_MODEL` — Default `claude-sonnet-4-20250514`.
  - `CUSTOM_API_BASE_URL` / `CUSTOM_API_MODEL` — Base URL and model ID for OpenAI-compatible endpoints (overridable via Settings UI).
  - `DATABASE_URL` — Default `sqlite:///./data/ucc_tracker.db` (PostgreSQL URL supported).
  - `DEFAULT_AUTO_APPROVAL_THRESHOLD` — Default `90`.

---

## 8. Security, Privacy & Operational Constraints

| Aspect | Current Implementation | Architectural Implication |
|---|---|---|
| **Secrets Handling** | Provider API keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `CUSTOM_API_KEY`) live strictly in `.env` and `os.environ`; masked in `/api/settings` | Safe from SQL dumps and frontend inspection |
| **Cloud Privacy** | Explicit `cloud_consent_confirmed` flag enforced on uploads & jobs across all configured AI API providers | Prevents accidental transmission to external APIs |
| **Confidential Assets** | `.xlsx` templates and drawing datasets excluded via `.gitignore` | Exports degrade gracefully to built-in workbook builders on clean clones |
| **Authentication & CORS** | No user auth/RBAC layer; `CORSMiddleware(allow_origins=["*"])` | Designed for trusted internal/local deployment; add auth + restricted origins before public exposure |
| **Single-Worker State** | `_JOB_SIGNALS` and `_DOC_RUN_LOCKS` are in-process Python dicts; Docker pins `--workers 1` | Horizontal scaling or multi-worker Uvicorn would require moving job coordination to a queue/DB (e.g., Celery/Redis or Postgres job locks) |
| **SQLite Migrations** | Startup `ALTER TABLE ADD COLUMN` helper only | Works cleanly for additive SQLite changes; PostgreSQL production upgrades should introduce Alembic |

---

## 9. Legacy Prototype (Root Directory)

The repository root still contains an earlier standalone **Streamlit** prototype (`app.py`, `gemini_extractor.py`, `pdf_processor.py`, `analytics.py`, `excel_exporter.py`, `models.py`, `config.py`, `sample_generator.py`) with tests in [test_app_modules.py](tests/test_app_modules.py). It is **not** imported or served by the active `backend/` + `frontend/` FastAPI platform (whose tests live in [test_platform.py](backend/tests/test_platform.py)).
