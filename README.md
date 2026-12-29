# VeriBill AI

Automated multilingual invoice & receipt ingestion pipeline powered exclusively by Google DeepMind's **Gemma 4** models via the Gemini API.

VeriBill AI transforms crumpled thermal receipts, handwritten invoices, and multi-page regional-language PDFs directly into mathematically verified, ERP-ready JSON records—without brittle Tesseract → LayoutLM → LLM chains.

## Key Features

- **Two-Pass Gemma 4 Pipeline**
  - **Pass 1 (`gemma-4-26b-a4b-it`)**: Fast multimodal extraction with structured JSON output (`response_schema=InvoiceData`) across all pages in a single call.
  - **Deterministic Arithmetic Guardrails**: Pure Python verification (`0.05` rounding tolerance) checking line-item math (`qty × unit_price`), subtotal sum, and grand total (`subtotal + tax - discount`).
  - **Pass 2 (`gemma-4-31b-it`, Thinking Mode)**: Triggered *only* on math mismatches to re-examine the original image(s), explain the discrepancy, and self-heal the extracted JSON.
  - **No Silent Failures**: Statuses are explicitly tracked as `VERIFIED_PASS_1`, `SELF_HEALED_PASS_2`, or `NEEDS_HUMAN_REVIEW`.
- **Zero External System Dependencies**: Uses **PyMuPDF** and **Pillow** (no Poppler required).
- **Dual UI Options**:
  - **FastAPI + Single-Page Web Frontend** (`api.py` + `static/index.html`) served at `http://127.0.0.1:8000`
  - **Streamlit Command Center** (`app.py`)
- **SQLite Ledger & ERP Export**: Persists every processed invoice via SQLModel with live search, status filtering, and 1-click **CSV / JSON** export.

## Repository Structure

```text
VeriBill-AI/
├── api.py                 # FastAPI REST backend + serves static/index.html
├── app.py                 # Streamlit Command Center UI
├── static/
│   └── index.html         # Dark-mode single-page web frontend
├── src/
│   ├── config.py          # Strict Gemma 4 model allowlist, tolerance, DPI, env loader
│   ├── schemas.py         # Pydantic v2 schemas (LineItem, InvoiceData, AuditResult, PipelineResult)
│   ├── processor.py       # PyMuPDF PDF->RGB renderer + Pillow EXIF auto-orient
│   ├── validator.py       # Deterministic arithmetic verification engine
│   ├── pipeline.py        # Pass 1 (26B) -> Validator -> Pass 2 (31B) + retry/backoff
│   └── database.py        # SQLite + SQLModel persistence and JSON/CSV export helpers
├── sample_invoices/       # 4 curated demo files (multilingual, thermal, math-trap, multi-page PDF)
├── tests/                 # Unit tests for processor, validator, database, and pipeline
├── requirements.txt
└── .env.example
```

## Quick Start

### 1. Install Dependencies
```bash
python -m pip install -r requirements.txt
```

### 2. Configure Environment
Copy `.env.example` to `.env` and add your Gemini API key:
```env
GEMINI_API_KEY=your_key_here
```

### 3. Run the App

**Option A — FastAPI + Web UI (Recommended)**
```bash
uvicorn api:app --reload
```
Open `http://127.0.0.1:8000` (API docs at `http://127.0.0.1:8000/docs`).

**Option B — Streamlit Command Center**
```bash
streamlit run app.py
```

## REST API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service status, allowed models, and API key status |
| `GET` | `/api/v1/samples` | List curated demo invoices |
| `POST` | `/api/v1/extract` | Upload an image or PDF and run the two-pass pipeline |
| `POST` | `/api/v1/extract/sample/{filename}` | Run extraction directly on a demo invoice |
| `GET` | `/api/v1/invoices` | List ledger records (supports `?search=` and `?status=`) |
| `GET` | `/api/v1/invoices/{id}` | Fetch a single invoice record |
| `DELETE` | `/api/v1/invoices/{id}` | Delete a single invoice record |
| `GET` | `/api/v1/invoices/export/csv` | Download filtered ledger as CSV |
| `GET` | `/api/v1/invoices/export/json` | Download filtered ledger as JSON |

## Deploying Frontend to Cloudflare Pages

1. Connect this GitHub repo in **Cloudflare Pages**.
2. Use these build settings:
   - **Build command:** *(leave empty)*
   - **Build output directory:** `static`
3. After deploying your FastAPI backend (`api.py`), point the Cloudflare site to it by opening:
   ```text
   https://<your-project>.pages.dev/?api=https://<your-backend-url>
   ```
   The URL is saved in `localStorage` automatically.

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Model Compliance

All inference calls strictly use only:
- `gemma-4-26b-a4b-it` (Pass 1)
- `gemma-4-31b-it` (Pass 2 Thinking Audit)
