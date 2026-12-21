# UCC Intelligent Drawing Comments Extraction & Analysis Tool

An enterprise engineering document intelligence platform built for **United Conveyor Corporation (UCC)** to automate the extraction, interpretation, classification, confidence-based auto-approval, human verification, recurring-error reporting, and exact UCC Excel Error Tracker export from engineering drawings (**PDF, PNG, JPG**).

> **Architecture Note:** No AI/ML models are trained or fine-tuned. Multimodal visual understanding runs behind a provider-independent `AIProvider` interface supporting **Google Gemini** (`google-genai` SDK, default), **OpenAI**, **Anthropic Claude**, and **Custom OpenAI-compatible** `/chat/completions` APIs (OpenRouter, Groq, Together, Azure, vLLM, etc.), all configurable in `.env` or UI **Settings**.

---

## Key Capabilities

1. **Department-Aware Engineering Drawing Intelligence**:
   - Automatic classification across **7 UCC engineering departments** (`Electrical Engineering`, `Piping Engineering`, `Pipe Support Engineering`, `Structural & Physical Design`, `System Engineering`, `GPD`, `Plakon`) with automatic mapping to the matching department error-code system (`General UCC`, `Pipe Supports`, `GPD`).
   - Configurable **Symbol Reference Library** (with symbol images & aliases) and **Legend / Reference Document** uploads.
   - **False-Positive Defense**: Separates actionable reviewer markups (handwritten notes, digital comments, crossed-out `TYP` deletions, added `"`, bracket cross-marks `X`, revision clouds, circled items, title-block redline replacements) from `AutoCAD SHX Text` artifacts, stamps, and green verified checkmarks (`Checked / No action required`).
2. **Hybrid PDF & Image Processing Engine (`PyMuPDF` + `OpenCV` + optional `Tesseract`)**:
   - Supports vector PDFs, scanned/image-only PDFs, hybrid PDFs, A4–A0/ANSI E mixed sizes, rotated drawings, multi-page packages, and JPG/PNG images.
   - Extracts digital annotations + native PDF graphical markups (`Line`, `Ink`, `Circle`, `Polygon`, `Square`) with color and underlying text context, alongside adaptive DPI rendering and multi-scale quadrant/region crops.
3. **One-Click Extraction & Confidence-Based Review**:
   - Clicking **Extract** on the Drawing Upload page automatically navigates to **Extraction** and begins processing with live page progress, duplicate-job protection, pause/resume/cancel/retry, and token/cost logging.
   - Multi-component confidence scoring with mandatory safety gates routing low-confidence or ambiguous graphical markups to **Human Review**.
   - Inline **Edit / Correct** in both **Drawing & Comment Viewer** and **Human Review & Approval**; human approvals/rejections immediately synchronize with Analytics, Excel exports, and department-isolated feedback memory (`Live Feedback`).
4. **Simplified Analytics & Frequency Reporting**:
   - Retains 6 functional filters (**Engineering Department**, **Contract**, **Start/End Date & Time**, **Error Category**, **Recent Records**, and **PDF Multi-Selection**) backed by real database records.
   - Clean **Frequency of Repetitive Errors** vertical bar chart ordered by configured department error codes.
5. **Department-Specific Excel Error Tracker Export (`OpenPyXL`)**:
   - Select an **Engineering Department** and one or multiple uploaded PDFs (`Select All` supported).
   - Populates **Sheet 1 (`Detailed Error Tracker` / Company Template)** plus **Sheet 2 (`Repetitive Error Summary`)** with department totals and a native Excel BarChart matching Analytics totals. Works both with official UCC `.xlsx` templates (when present locally) and as a clean standalone workbook on fresh machines.

---

## Quick Start on a New PC (Recommended)

### Prerequisites
- **Python 3.11+** (`python` / `python3`) — [python.org](https://www.python.org/)
- **Node.js 18+** (`node` & `npm`) — [nodejs.org](https://nodejs.org/)
- **Git** (to clone the repository)
- *(Optional for scanned OCR fallback)* Tesseract OCR installed and added to `PATH`.

### Windows (1-Click Setup & Run)
```powershell
git clone https://github.com/SohamVcodes/ucc-drawing-intelligence.git
cd ucc-drawing-intelligence
setup.bat
```
After setup completes:
1. Open `.env` (created automatically from `.env.example`) and paste your `GEMINI_API_KEY=...` — **or** leave it blank for now and enter your key inside the **Settings** tab once the app opens.
2. Double-click or run:
```powershell
run.bat
```
This opens **http://127.0.0.1:8000** and starts the FastAPI + React production server.

### macOS / Linux (1-Step Setup & Run)
```bash
git clone https://github.com/SohamVcodes/ucc-drawing-intelligence.git
cd ucc-drawing-intelligence
chmod +x setup.sh run.sh
./setup.sh
./run.sh
```
Open **http://127.0.0.1:8000** in your browser and add your Gemini API key in `.env` or **Settings**.

---

## Manual Setup & Development Mode

### 1. Install Backend & Frontend Dependencies
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cd frontend
npm install
npm run build
cd ..
```

### 2. Configure `.env`
Copy `.env.example` to `.env`:
```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash
AI_PROVIDER=gemini

# Optional: OpenAI Vision API
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-4o

# Optional: Anthropic Claude Vision API
ANTHROPIC_API_KEY=your_anthropic_api_key_here
ANTHROPIC_MODEL=claude-sonnet-4-20250514

# Optional: Custom OpenAI-Compatible API (OpenRouter, Groq, Together, Azure, vLLM, etc.)
CUSTOM_API_KEY=your_custom_api_key_here
CUSTOM_API_BASE_URL=
CUSTOM_API_MODEL=

DATABASE_URL=sqlite:///./data/ucc_tracker.db
DEFAULT_AUTO_APPROVAL_THRESHOLD=90
```

> **Automatic Database Initialization:** On first startup, the backend automatically creates `data/ucc_tracker.db` (SQLite WAL), `uploads/`, `exports/`, and `data/renders/`, and seeds all 7 Engineering Departments, 13 Broad Classifications, 17 General UCC Error Codes, 19+39 Pipe Support Error Codes, 41 GPD Error Codes, default symbols, and colour conventions. No manual DB migration script is needed.
>
> **Optional Company Templates:** Confidential `.xlsx` files and drawing datasets are excluded from Git via `.gitignore`. If you want exports to append directly into UCC's official formatted `.xlsx` sheets instead of the built-in standalone workbook, copy those 3 `.xlsx` files into `reference/` and `ucc new dataset(gpd and pipe support)/...` locally.

### 3. Run Servers
- **Single-Server Production Mode**:
  ```bash
  uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
  ```
- **Hot-Reload Development Mode**:
  - Terminal 1: `uvicorn backend.app.main:app --reload --port 8000`
  - Terminal 2: `cd frontend && npm run dev` (open **http://localhost:5173**)

---

## Running Automated Tests

```bash
pytest -v backend/tests/test_platform.py
```
