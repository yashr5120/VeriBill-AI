Product Requirements Document (PRD): VeriBill AI

1. Executive Summary

Product Name: VeriBill AI — Automated Multilingual Invoice & Receipt Ingestion Pipeline


Core Value Proposition: An end-to-end, zero-template document ingestion pipeline that transforms crumpled thermal receipts, handwritten invoices, and multi-page regional-language PDFs directly into mathematically verified, database-ready JSON records using Google DeepMind's Gemma 4 models exclusively via the Gemini API.

Differentiator: Eliminates brittle Tesseract -> LayoutLM -> LLM chains and silently hallucinated numbers by pairing Gemma 4 native multimodal vision with deterministic Python arithmetic guardrails and a self-healing Pass 2 Thinking Audit.

2. Hard Constraints & Model Compliance (Critical)

Strict Model Allowlist: Every API call in the entire codebase MUST use only:

Primary Extractor (fast MoE): gemma-4-26b-a4b-it

Self-Healing Auditor (dense, thinking mode): gemma-4-31b-it

Forbidden Models: Zero references to gemini-2.5-*, gemini-3-*, gemini-flash, gemini-pro, or any non-Gemma model anywhere in code, fallbacks, configs, or .env.

Zero External System Dependencies: Use PyMuPDF (fitz) and Pillow instead of pdf2image so the app runs cleanly on any machine without Poppler.

SDK & Environment: Use Python 3.11+ and the official google-genai SDK (>= 2.3.0) reading GEMINI_API_KEY from .env.

3. Target Repository Structure

veribill-ai/
├── .env.example              # GEMINI_API_KEY=your_key_here
├── requirements.txt          # Minimal pinned dependencies
├── app.py                    # Streamlit Command Center UI (front-end demo)
├── api.py                    # Optional FastAPI server (POST /api/v1/extract, GET /api/v1/invoices)
├── src/
│   ├── __init__.py
│   ├── config.py             # Model IDs, tolerance, visual resolution settings
│   ├── schemas.py            # Pydantic schemas for structured JSON output & validation results
│   ├── processor.py          # PyMuPDF PDF->PNG splitter + Pillow EXIF auto-orient & RGB prep
│   ├── validator.py          # Deterministic arithmetic & schema verification engine
│   ├── pipeline.py           # Pass 1 (26B extraction) -> Validator -> Pass 2 (31B self-heal)
│   └── database.py           # SQLite + SQLModel persistence and JSON/CSV export helpers
└── sample_invoices/          # 4 curated demo files (multilingual, crumpled, math-trap, multi-page)

4. Functional Requirements

FR-1: Document Ingestion & Normalization (src/processor.py)

Accept .jpg, .jpeg, .png, .webp, and .pdf uploads.

For PDFs: render every page at 200–300 DPI using fitz (pymupdf) into RGB PIL.Image objects.

For images: apply ImageOps.exif_transpose() to fix mobile rotation and convert to RGB.

Return a List[PIL.Image.Image] alongside metadata (page_count, original_filename).

FR-2: Structured Extraction Schema (src/schemas.py)

Define strict Pydantic v2 models reused for both Gemini Structured Outputs and API validation:

LineItem:

description: str

quantity: float (default 1.0)

unit_price: float

line_total: float

InvoiceData:

detected_language: str (e.g., "English", "Hindi + English", "Gujarati + English")

vendor_name: str

tax_id: Optional[str] (GSTIN, VAT, EIN, or None)

invoice_number: Optional[str]

invoice_date: Optional[str] (ISO YYYY-MM-DD preferred)

currency: str (3-letter ISO code, e.g., "INR", "USD")

line_items: List[LineItem]

subtotal: float

tax_amount: float (default 0.0)

discount_amount: float (default 0.0)

total_amount: float

confidence_notes: Optional[str] (flags smudged text, handwriting, or creases)

AuditResult:

is_valid: bool

discrepancies: List[str] (human-readable math errors)

computed_line_sum: float

computed_grand_total: float

FR-3: Deterministic Arithmetic Guardrails (src/validator.py)

Run pure Python checks with a rounding tolerance of 0.05 (to handle GST/VAT rounding):

Line-Item Check: For each item, verify abs((item.quantity * item.unit_price) - item.line_total) <= 0.05.

Subtotal Check: Verify abs(sum(item.line_total for item in line_items) - subtotal) <= 0.05.

Grand Total Check: Verify abs((subtotal + tax_amount - discount_amount) - total_amount) <= 0.05.

Return AuditResult with exact discrepancy strings (e.g., "Subtotal mismatch: line items sum to 450.00, extracted subtotal is 480.00 (diff: -30.00)").

FR-4: Two-Pass Gemma 4 Pipeline (src/pipeline.py)

Pass 1 — Fast Multimodal Extraction:

Model: gemma-4-26b-a4b-it

Parameters: temperature=0.0, response_mime_type="application/json", response_schema=InvoiceData.

Pass all page images in a single prompt (leveraging Gemma 4's interleaved multimodal input and up to 1,120 visual tokens per image).

Immediately run validator.validate_invoice(pass1_data).

If is_valid == True: mark status VERIFIED_PASS_1, persist to SQLite, and return.

Pass 2 — Self-Healing Thinking Audit (Triggered ONLY on mismatch):

Model: gemma-4-31b-it (with Thinking Mode enabled).

Input: Original image(s) + Pass 1 JSON + exact discrepancies list from validator.py.

Prompt instruction: Re-examine the original image line by line to locate the arithmetic discrepancy (misread decimal, smudged digit, missed tax/service charge, or handwritten adjustment). Output a brief step-by-step audit explanation followed by the corrected JSON matching InvoiceData.

Extract both the reasoning trace (audit_reasoning) and the corrected InvoiceData.

Re-run validator.validate_invoice(pass2_data).

If valid: mark status SELF_HEALED_PASS_2.

If still invalid: mark status NEEDS_HUMAN_REVIEW (never silently corrupt the database).

FR-5: Persistence & Export (src/database.py)

Use SQLite (sqlite:///invoices.db) via SQLModel.

Table InvoiceRecord: id, filename, created_at, verification_status, model_used, latency_ms, detected_language, vendor_name, tax_id, currency, total_amount, raw_json, audit_reasoning, discrepancies_json.

Provide helper functions to export the entire ledger or a single record as ERP-ready JSON or CSV.

FR-6: Streamlit Command Center UI (app.py)

Clean, minimalist dark-friendly layout matching a fintech/ERP aesthetic.

Sidebar: API key status indicator, upload widget (single/multi-page PDF or image), and quick-select buttons for curated demo invoices.

Main View (2-Column Split):

Left Column: High-res preview of uploaded receipt/PDF pages.

Right Column:

Status banner: Green (VERIFIED PASS 1 — gemma-4-26b-a4b-it), Amber/Blue (SELF-HEALED PASS 2 — gemma-4-31b-it), or Red (NEEDS HUMAN REVIEW).

Metadata badges (Language, Currency, Tax ID, Latency ms).

Formatted Line-Items Table + Subtotal / Tax / Discount / Total summary card.

Expandable "Self-Healing Audit Trace" panel (shown when Pass 2 runs) displaying the exact math discrepancy caught and Gemma 4's reasoning trace.

Collapsible "Raw ERP-Ready JSON" viewer with 1-click Copy/Download.

Bottom Section: Live Processed Invoice Ledger (from SQLite) with search filter and 1-click Export CSV / JSON buttons.

5. Non-Functional Requirements

Latency Target: Pass 1 under 6–10 seconds for a single-page receipt; Pass 2 self-healing under 15–20 seconds.

Resilience: Wrap Gemini API calls with clean try/except error handling (rate limits, invalid JSON recovery via json.loads regex fallback if needed).

No Silent Failures: Always display exact error banners and keep Pass 1 output visible for comparison against Pass 2.

6. Agent Execution Checklist (Build Order)

Instruct your coding agent to execute in this exact sequence, testing each step before moving on:

Create requirements.txt (google-genai>=2.3.0, pydantic>=2.0, pymupdf, pillow, streamlit, sqlmodel, fastapi, uvicorn, python-dotenv, pandas) and .env.example.

Implement src/config.py and src/schemas.py.

Implement src/processor.py and src/validator.py (include a quick unit test asserting that a mismatched subtotal triggers is_valid=False).

Implement src/database.py (SQLite init + CRUD + CSV/JSON export).

Implement src/pipeline.py (wire gemma-4-26b-a4b-it Pass 1 -> validator.py -> gemma-4-31b-it Pass 2 thinking audit).

Implement app.py (Streamlit 2-column command center + ledger).

Implement api.py (FastAPI wrapper exposing POST /api/v1/extract and GET /api/v1/invoices).

Run a final repo-wide grep check confirming zero non-Gemma model strings exist anywhere in the project.

7. Ready-to-Use Demo & Judge Script Verification

For the live pitch, ensure the UI cleanly demonstrates these 3 scenarios:

Multilingual / Mixed-Script Receipt: Shows detected_language badge + clean table without OCR scrambling.

Handwritten Math-Trap Bill: Triggers the Amber/Blue Self-Healed Pass 2 banner and opens the reasoning trace live.

Multi-Page PDF: Proves PyMuPDF splits pages and extracts a unified JSON ledger record ready for 1-click ERP export.