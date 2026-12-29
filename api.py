"""FastAPI REST wrapper for VeriBill AI."""

from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile

from src.config import ALLOWED_MODELS, get_gemini_api_key
from src.database import init_db, list_invoices
from src.pipeline import run_pipeline
from src.processor import process_document

app = FastAPI(
    title="VeriBill AI API",
    version="1.0.0",
    description="Multilingual invoice & receipt ingestion pipeline powered by Gemma 4.",
)


@app.on_event("startup")
def _on_startup() -> None:
    init_db()


@app.get("/health")
def health() -> dict[str, Any]:
    """Lightweight health check exposing allowed models and API key status."""
    return {
        "status": "ok",
        "allowed_models": list(ALLOWED_MODELS),
        "api_key_configured": get_gemini_api_key() is not None,
    }


@app.post("/api/v1/extract")
async def extract_invoice(file: UploadFile = File(...)) -> dict[str, Any]:
    """Upload an image or PDF invoice, run the two-pass Gemma 4 pipeline, and return JSON."""
    filename = file.filename or "uploaded_document"
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        images, metadata = process_document(raw_bytes, filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if get_gemini_api_key() is None:
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY is not configured in .env.",
        )

    try:
        result = run_pipeline(images, filename=filename)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Pipeline failed: {exc}") from exc

    payload = result.model_dump()
    payload["metadata"] = metadata
    return payload


@app.get("/api/v1/invoices")
def get_invoices(
    search: Optional[str] = Query(default=None, description="Filter by filename, vendor, language, or tax ID."),
    status: Optional[str] = Query(default=None, description="Filter by verification_status."),
) -> list[dict[str, Any]]:
    """Return stored invoice records from SQLite, newest first."""
    records = list_invoices(search=search, status=status)
    output: list[dict[str, Any]] = []
    for r in records:
        try:
            raw_parsed = json.loads(r.raw_json) if r.raw_json else {}
        except json.JSONDecodeError:
            raw_parsed = {}
        try:
            discrepancies = json.loads(r.discrepancies_json) if r.discrepancies_json else []
        except json.JSONDecodeError:
            discrepancies = []

        output.append(
            {
                "id": r.id,
                "filename": r.filename,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "verification_status": r.verification_status,
                "model_used": r.model_used,
                "latency_ms": r.latency_ms,
                "detected_language": r.detected_language,
                "vendor_name": r.vendor_name,
                "tax_id": r.tax_id,
                "currency": r.currency,
                "total_amount": r.total_amount,
                "invoice_data": raw_parsed,
                "audit_reasoning": r.audit_reasoning,
                "discrepancies": discrepancies,
            }
        )
    return output
