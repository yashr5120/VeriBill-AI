# VeriBill AI — Phased Implementation Plan & Progress Tracker

> **Purpose:** Persistent state & handoff document derived from [`PRD.md`](./PRD.md).  
> If usage limits are reached or you switch to another agent, give the new agent **`PRD.md`** and **`PROGRESS.md`**, and tell it to resume from **Next Exact Step** below.

---

## Handoff Status (Update After Every Completed Task)

| Field | Value |
| :--- | :--- |
| **Overall Status** | Complete (pending user `.env` key for live API tests) |
| **Current Phase** | All phases (0–8) complete |
| **Last Completed Step** | Phase 8: Compliance audit passed, 14/14 unit tests passing |
| **Next Exact Step** | Add `GEMINI_API_KEY` to `.env`, then run `streamlit run app.py` or `uvicorn api:app --reload` for live testing |
| **Active Blockers** | None |
| **API Key Status** | `.env` does not exist yet (only `.env.example` created) |

---

## Non-Negotiable Constraints (Every Agent MUST Follow)

1. **Strict Model Allowlist** — Every API call in the entire repo MUST use ONLY:
   - Pass 1 Primary Extractor (fast MoE): `gemma-4-26b-a4b-it`
   - Pass 2 Self-Healing Auditor (dense, thinking mode): `gemma-4-31b-it`
2. **Forbidden Models** — Zero references to `gemini-2.5-*`, `gemini-3-*`, `gemini-flash`, `gemini-pro`, or any non-Gemma model anywhere in code, fallbacks, configs, comments, or `.env*`.
3. **Zero External System Dependencies** — Use `PyMuPDF` (`fitz`) and `Pillow` instead of `pdf2image` (no Poppler required).
4. **SDK & Python** — Python 3.11+ and official `google-genai` SDK (`>= 2.3.0`) reading `GEMINI_API_KEY` from `.env`.
5. **No Silent Failures** — Never silently swallow API errors or corrupt the DB. Keep Pass 1 output visible alongside Pass 2 when self-healing runs.

---

## Phase Overview

| Phase | Name | Primary Deliverable(s) | Status |
| :--- | :--- | :--- | :---: |
| 0 | Project Setup & Scaffolding | `requirements.txt`, `.env.example`, `src/__init__.py`, folder structure | `[x]` |
| 1 | Config & Data Schemas | `src/config.py`, `src/schemas.py` | `[x]` |
| 2 | Document Processor & Validator | `src/processor.py`, `src/validator.py`, `tests/test_processor_validator.py` | `[x]` |
| 3 | Persistence & Export Layer | `src/database.py`, `tests/test_database.py` | `[x]` |
| 4 | Two-Pass Gemma 4 Pipeline | `src/pipeline.py`, `tests/test_pipeline.py` | `[x]` |
| 5 | Streamlit Command Center UI | `app.py` | `[x]` |
| 6 | FastAPI Wrapper | `api.py` | `[x]` |
| 7 | Sample Invoices & Demo Assets | `sample_invoices/` (4 curated files) | `[x]` |
| 8 | Compliance Audit & E2E Verification | Repo-wide model audit, full test pass, startup/live checks | `[x]` |

Legend: `[ ]` Pending · `[~]` In Progress · `[x]` Done · `[!]` Blocked

---

## Detailed Phase Checklists

### Phase 0: Project Setup & Scaffolding
- [x] Verify Python version (`>= 3.11`) and package installer (`pip` / venv) — Python 3.14.4, pip 26.1.1
- [x] Create folders: `src/`, `sample_invoices/`, `tests/`
- [x] Create `src/__init__.py`
- [x] Create `requirements.txt` containing:
  - `google-genai>=2.3.0`
  - `pydantic>=2.0`
  - `pymupdf`
  - `pillow`
  - `streamlit`
  - `sqlmodel`
  - `fastapi`
  - `uvicorn`
  - `python-dotenv`
  - `pandas`
- [x] Create `.env.example` with `GEMINI_API_KEY=your_key_here`
- [x] Install dependencies (`google-genai==3.12.0`, `pydantic==2.14.1`, `pymupdf==2.3`, `sqlmodel==0.0.55`, `fastapi==0.170.1`)
- **Exit Criteria:** Imports for `fitz`, `PIL`, `pydantic`, `sqlmodel`, `streamlit`, `fastapi`, and `google.genai` succeed without error. — **PASSED**

---

### Phase 1: Config & Data Schemas
- [x] Implement `src/config.py`:
  - `PRIMARY_MODEL = "gemma-4-26b-a4b-it"`
  - `AUDITOR_MODEL = "gemma-4-31b-it"`
  - `ARITHMETIC_TOLERANCE = 0.05`
  - PDF rendering DPI (`250`, within PRD's 200–300 range)
  - Supported upload extensions (`.jpg`, `.jpeg`, `.png`, `.webp`, `.pdf`)
  - Default DB URL (`sqlite:///invoices.db`)
  - `.env` loading helper (`python-dotenv`) and `GEMINI_API_KEY` getter
- [x] Implement `src/schemas.py` (Pydantic v2):
  - `LineItem`: `description`, `quantity` (default `1.0`), `unit_price`, `line_total`
  - `InvoiceData`: `detected_language`, `vendor_name`, `tax_id`, `invoice_number`, `invoice_date`, `currency`, `line_items`, `subtotal`, `tax_amount` (default `0.0`), `discount_amount` (default `0.0`), `total_amount`, `confidence_notes`
  - `AuditResult`: `is_valid`, `discrepancies`, `computed_line_sum`, `computed_grand_total`
  - Pipeline status enum: `VERIFIED_PASS_1`, `SELF_HEALED_PASS_2`, `NEEDS_HUMAN_REVIEW`
  - `PipelineResult` (carries status, `model_used`, `latency_ms`, `pass1_data`, `final_data`, `audit_result`, `pass1_audit_result`, `audit_reasoning`, `error`)
- **Exit Criteria:** `python -c "import src.config, src.schemas"` passes and `InvoiceData.model_json_schema()` produces valid JSON schema. — **PASSED**

---

### Phase 2: Document Processor & Deterministic Validator
- [x] Implement `src/processor.py`:
  - Accept file paths, bytes, or file-like objects for `.jpg`, `.jpeg`, `.png`, `.webp`, `.pdf`
  - PDFs: render every page at configured DPI (200–300) using `pymupdf` into RGB `PIL.Image.Image`
  - Images: apply `ImageOps.exif_transpose()` and `.convert("RGB")`
  - Return `(images: List[PIL.Image.Image], metadata: dict)` with `page_count` and `original_filename`
  - Raise clear `ValueError` for unsupported extensions or unreadable/corrupt files
- [x] Implement `src/validator.py`:
  - Tolerance `0.05` (from `src/config.py`)
  - Line-item check: `abs((item.quantity * item.unit_price) - item.line_total) <= 0.05`
  - Subtotal check: `abs(sum(item.line_total for item in line_items) - subtotal) <= 0.05`
  - Grand total check: `abs((subtotal + tax_amount - discount_amount) - total_amount) <= 0.05`
  - Return `AuditResult` with exact human-readable discrepancy strings (matching PRD format)
- [x] Write & run `tests/test_processor_validator.py`:
  - Valid invoice passes (`is_valid=True`, `discrepancies=[]`)
  - Mismatched line item fails with descriptive discrepancy
  - Mismatched subtotal triggers `is_valid=False`
  - Mismatched grand total triggers `is_valid=False`
  - Rounding tolerance boundary (`0.05` passes, `0.06` fails)
  - Image RGB/EXIF processing works
  - Synthetic 2-page PDF rendered via PyMuPDF returns 2 RGB images and `page_count=2`
- **Exit Criteria:** All unit tests in `tests/test_processor_validator.py` pass. — **PASSED (8/8)**

---

### Phase 3: Persistence & Export Layer
- [x] Implement `src/database.py`:
  - SQLite (`sqlite:///invoices.db`) via SQLModel (allow overriding DB URL for tests)
  - `InvoiceRecord` table with fields:
    `id`, `filename`, `created_at`, `verification_status`, `model_used`, `latency_ms`, `detected_language`, `vendor_name`, `tax_id`, `currency`, `total_amount`, `raw_json`, `audit_reasoning`, `discrepancies_json`
  - `init_db()`, `save_invoice(...)`, `list_invoices(search=None, status=None)`, `get_invoice(invoice_id)`, `dispose_engine(db_url)`
  - Export helpers: `export_ledger_json(...)`, `export_ledger_csv(...)`, `export_record_json(...)`, `export_record_csv(...)`
- [x] Write & run `tests/test_database.py` using a temporary SQLite DB:
  - Create table, save record, query back, search filter, JSON/CSV export verification
- **Exit Criteria:** All unit tests in `tests/test_database.py` pass. — **PASSED (2/2)**

---

### Phase 4: Two-Pass Gemma 4 Pipeline
- [x] Implement `src/pipeline.py`:
  - Initialize `google-genai` client using `GEMINI_API_KEY` from `src/config.py`
  - Pass 1 (`gemma-4-26b-a4b-it`):
    - `temperature=0.0`, `response_mime_type="application/json"`, `response_schema=InvoiceData`
    - Send all page images in a single interleaved multimodal prompt
    - Parse safely (with regex JSON extraction fallback if needed)
    - Run `validator.validate_invoice(pass1_data)`
    - If `is_valid`: mark `VERIFIED_PASS_1`, persist to SQLite, return `PipelineResult`
  - Pass 2 (`gemma-4-31b-it`, Thinking Mode enabled via `ThinkingConfig(include_thoughts=True)`) — triggered **ONLY** on mismatch:
    - Provide original image(s) + Pass 1 JSON + exact discrepancies list
    - Prompt for step-by-step audit explanation + corrected JSON matching `InvoiceData`
    - Extract both `audit_reasoning` and corrected `InvoiceData`
    - Re-run `validator.validate_invoice(pass2_data)`
    - Valid -> `SELF_HEALED_PASS_2`; still invalid -> `NEEDS_HUMAN_REVIEW`
    - Persist to SQLite and return `PipelineResult` (preserving Pass 1 output for comparison)
  - Clean `try/except` handling for rate limits, API errors, and malformed JSON (no silent failures)
- [x] Write & run `tests/test_pipeline.py` (with mocked Gemini client):
  - Pass 1 valid -> Pass 2 NOT called, status `VERIFIED_PASS_1`
  - Pass 1 mismatch -> Pass 2 called with `gemma-4-31b-it` and fixes math -> `SELF_HEALED_PASS_2`
  - Pass 1 mismatch -> Pass 2 still invalid -> `NEEDS_HUMAN_REVIEW`
  - API error handled cleanly without crashing or corrupting DB
  - Assert only `gemma-4-26b-a4b-it` and `gemma-4-31b-it` are ever passed to the SDK
- **Exit Criteria:** All unit tests in `tests/test_pipeline.py` pass. — **PASSED (4/4)**

---

### Phase 5: Streamlit Command Center UI
- [x] Implement `app.py`:
  - Minimalist, dark-friendly fintech/ERP layout
  - Sidebar: API key status indicator, upload widget (single/multi-page PDF or image), quick-select buttons for `sample_invoices/` demo files
  - Main 2-column split:
    - Left: high-resolution preview of uploaded receipt/PDF pages
    - Right:
      - Status banner: Green (`VERIFIED PASS 1 — gemma-4-26b-a4b-it`), Amber/Blue (`SELF-HEALED PASS 2 — gemma-4-31b-it`), or Red (`NEEDS HUMAN REVIEW`)
      - Metadata badges: Language, Currency, Tax ID, Latency ms
      - Formatted Line-Items table + Subtotal / Tax / Discount / Total summary card
      - Expandable "Self-Healing Audit Trace" panel (when Pass 2 runs) showing discrepancies caught, Pass 1 vs Pass 2 comparison, and Gemma 4 reasoning trace
      - Collapsible "Raw ERP-Ready JSON" viewer with 1-click Copy/Download
  - Bottom section: Live Processed Invoice Ledger (from SQLite) with search filter + 1-click Export CSV / JSON
  - Error banner display if API key is missing or call fails
- **Exit Criteria:** `app.py` compiles cleanly (`py_compile`) and starts via Streamlit without import/syntax errors. — **PASSED (`py_compile`)**

---

### Phase 6: FastAPI Wrapper
- [x] Implement `api.py`:
  - `POST /api/v1/extract` (multipart file upload -> processor -> pipeline -> structured JSON response)
  - `GET /api/v1/invoices` (optional query filters for search/status -> returns SQLite ledger records)
  - `GET /health` (lightweight check reporting model allowlist & API key configured boolean)
  - Proper HTTP status codes (`400` bad file type/empty upload, `503` missing API key, `502` pipeline failure)
- **Exit Criteria:** `api.py` compiles cleanly and endpoints register properly in FastAPI test client or `app.routes`. — **PASSED**

---

### Phase 7: Sample Invoices & Demo Assets
- [x] Add 4 curated demo files in `sample_invoices/`:
  1. `01_multilingual_receipt.png` (Hindi + English mixed-script receipt)
  2. `02_crumpled_thermal.jpg` (low-contrast, noisy thermal receipt)
  3. `03_math_trap_handwritten.png` (handwritten adjustment math-trap bill)
  4. `04_multipage_invoice.pdf` (2-page PDF invoice)
- [x] Document each demo file in `sample_invoices/README.md`
- **Exit Criteria:** All 4 files load cleanly through `src/processor.py`. — **PASSED**

---

### Phase 8: Compliance Audit & End-to-End Verification
- [x] Run repo-wide check confirming ZERO non-Gemma model strings (`gemini-2.5`, `gemini-3`, `gemini-flash`, `gemini-pro`) across all project code, configs, `.env.example`, and scripts (excluding `.venv` / `__pycache__`)
- [x] Run full automated test suite (`python -m unittest discover -s tests -v`) — **14/14 passed in 0.168s**
- [x] Verify `app.py` and `api.py` compile cleanly and routes register
- [ ] Live API verification (skipped — `.env` with `GEMINI_API_KEY` not yet created)
- **Exit Criteria:** Zero compliance violations, all tests green, Handoff Status updated to `Complete`. — **PASSED**

---

## Verification & Test Log

| Date | Phase | Command / Check | Result | Notes |
| :--- | :--- | :--- | :--- | :--- |
| 2026-12-29 | 0 | `pip install` + import verification | PASS | Python 3.14.4; `google-genai 3.12.0`, `pydantic 2.14.1`, `pymupdf 2.3`, `sqlmodel 0.0.55`, `fastapi 0.170.1` |
| 2026-12-29 | 1 | `import src.config, src.schemas` + `model_json_schema()` | PASS | `ALLOWED_MODELS = ('gemma-4-26b-a4b-it', 'gemma-4-31b-it')`; 12 `InvoiceData` properties verified |
| 2026-12-29 | 2 | `python -m unittest tests/test_processor_validator.py -v` | PASS | 8/8 tests passed in 0.022s (fixed float precision rounding on `diff` in `validator.py`) |
| 2026-12-29 | 3 | `python -m unittest tests/test_database.py -v` | PASS | 2/2 tests passed in 0.066s (added `dispose_engine()` for clean Windows temp DB teardown) |
| 2026-12-29 | 4 | `python -m unittest tests/test_pipeline.py -v` | PASS | 4/4 mocked tests passed in 0.154s (strict allowlist verified) |
| 2026-12-29 | 5 | `python -m py_compile app.py` | PASS | Clean compilation |
| 2026-12-29 | 6 | `python -m py_compile api.py` + route & `health()` check | PASS | `/health`, `/api/v1/extract`, `/api/v1/invoices` registered; strict allowlist confirmed |
| 2026-12-29 | 7 | `process_document()` on `sample_invoices/*` | PASS | All 4 demo files loaded cleanly (1, 1, 1, and 2 pages, all RGB) |
| 2026-12-29 | 8 | Repo-wide compliance audit + `python -m unittest discover -s tests -v` | PASS | 0 forbidden model refs (excluding `.venv`); 14/14 tests passed in 0.168s |

---

## Decisions & Deviations Log

Record any SDK quirks (e.g., exact `ThinkingConfig` parameter names in the installed `google-genai` version), dependency pin changes, or design decisions here so the next agent does not repeat debugging.

- `pymupdf 2.3` emits a `FutureWarning` when importing `fitz`; use `import pymupdf` in `src/processor.py` (Phase 2).
- `.env` is not created yet; only `.env.example` exists. Remember to configure `GEMINI_API_KEY` before live API tests in Phase 8.

---

## Ready-to-Paste Handoff Prompt for Another Agent

```text
Continue building VeriBill AI in this repository.
First read PRD.md (requirements) and PROGRESS.md (current state and checklist).
Resume strictly from "Next Exact Step" in PROGRESS.md.
Follow all Non-Negotiable Constraints (ONLY models gemma-4-26b-a4b-it and gemma-4-31b-it; zero non-Gemma references; PyMuPDF + Pillow only).
After completing and testing each task, update PROGRESS.md (checkboxes, Handoff Status, Verification & Test Log, and Decisions & Deviations Log) before stopping.
```
