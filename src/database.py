"""SQLite persistence via SQLModel and ERP-ready JSON/CSV export helpers."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, Session, SQLModel, create_engine, select

from src.config import DEFAULT_DB_URL
from src.schemas import PipelineResult

_engine_cache: dict[str, object] = {}


class InvoiceRecord(SQLModel, table=True):
    """Persisted record for a processed invoice or receipt."""

    __tablename__ = "invoicerecord"

    id: Optional[int] = Field(default=None, primary_key=True)
    filename: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    verification_status: str
    model_used: str
    latency_ms: int
    detected_language: Optional[str] = None
    vendor_name: Optional[str] = None
    tax_id: Optional[str] = None
    currency: Optional[str] = None
    total_amount: Optional[float] = None
    raw_json: str = "{}"
    audit_reasoning: Optional[str] = None
    discrepancies_json: str = "[]"


def get_engine(db_url: str = DEFAULT_DB_URL):
    """Return a cached SQLAlchemy engine for the given DB URL."""
    if db_url not in _engine_cache:
        connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
        _engine_cache[db_url] = create_engine(db_url, connect_args=connect_args)
    return _engine_cache[db_url]


def dispose_engine(db_url: str = DEFAULT_DB_URL) -> None:
    """Dispose and evict a cached engine (useful on Windows test cleanup)."""
    engine = _engine_cache.pop(db_url, None)
    if engine is not None:
        engine.dispose()


def init_db(db_url: str = DEFAULT_DB_URL) -> None:
    """Create database tables if they do not exist."""
    SQLModel.metadata.create_all(get_engine(db_url))


def save_invoice(
    filename: str,
    result: PipelineResult,
    db_url: str = DEFAULT_DB_URL,
) -> InvoiceRecord:
    """Persist a PipelineResult to SQLite and return the saved InvoiceRecord."""
    init_db(db_url)
    data = result.final_data or result.pass1_data
    discrepancies = result.audit_result.discrepancies if result.audit_result else []

    record = InvoiceRecord(
        filename=filename,
        verification_status=result.verification_status.value,
        model_used=result.model_used,
        latency_ms=result.latency_ms,
        detected_language=data.detected_language if data else None,
        vendor_name=data.vendor_name if data else None,
        tax_id=data.tax_id if data else None,
        currency=data.currency if data else None,
        total_amount=data.total_amount if data else None,
        raw_json=data.model_dump_json(indent=2) if data else "{}",
        audit_reasoning=result.audit_reasoning,
        discrepancies_json=json.dumps(discrepancies, ensure_ascii=False),
    )

    with Session(get_engine(db_url)) as session:
        session.add(record)
        session.commit()
        session.refresh(record)
    return record


def list_invoices(
    search: Optional[str] = None,
    status: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> list[InvoiceRecord]:
    """Return stored invoice records ordered newest-first, with optional filters."""
    init_db(db_url)
    stmt = select(InvoiceRecord).order_by(InvoiceRecord.id.desc())
    if status:
        stmt = stmt.where(InvoiceRecord.verification_status == status)

    with Session(get_engine(db_url)) as session:
        records = list(session.exec(stmt).all())

    if search:
        needle = search.strip().lower()
        records = [
            r
            for r in records
            if needle in (r.filename or "").lower()
            or needle in (r.vendor_name or "").lower()
            or needle in (r.detected_language or "").lower()
            or needle in (r.tax_id or "").lower()
        ]
    return records


def get_invoice(invoice_id: int, db_url: str = DEFAULT_DB_URL) -> Optional[InvoiceRecord]:
    """Fetch a single InvoiceRecord by primary key."""
    init_db(db_url)
    with Session(get_engine(db_url)) as session:
        return session.get(InvoiceRecord, invoice_id)


def _record_to_dict(record: InvoiceRecord) -> dict:
    """Convert an InvoiceRecord to an ERP-ready dictionary."""
    try:
        parsed_raw = json.loads(record.raw_json) if record.raw_json else {}
    except json.JSONDecodeError:
        parsed_raw = {}
    try:
        parsed_discrepancies = (
            json.loads(record.discrepancies_json) if record.discrepancies_json else []
        )
    except json.JSONDecodeError:
        parsed_discrepancies = []

    return {
        "id": record.id,
        "filename": record.filename,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "verification_status": record.verification_status,
        "model_used": record.model_used,
        "latency_ms": record.latency_ms,
        "detected_language": record.detected_language,
        "vendor_name": record.vendor_name,
        "tax_id": record.tax_id,
        "currency": record.currency,
        "total_amount": record.total_amount,
        "invoice_data": parsed_raw,
        "audit_reasoning": record.audit_reasoning,
        "discrepancies": parsed_discrepancies,
    }


def export_record_json(record: InvoiceRecord) -> str:
    """Export a single invoice record as formatted JSON."""
    return json.dumps(_record_to_dict(record), indent=2, ensure_ascii=False)


def export_ledger_json(records: list[InvoiceRecord]) -> str:
    """Export multiple invoice records as a formatted JSON array."""
    return json.dumps([_record_to_dict(r) for r in records], indent=2, ensure_ascii=False)


_CSV_FIELDS = (
    "id",
    "filename",
    "created_at",
    "verification_status",
    "model_used",
    "latency_ms",
    "detected_language",
    "vendor_name",
    "tax_id",
    "currency",
    "total_amount",
    "audit_reasoning",
    "discrepancies_json",
)


def export_ledger_csv(records: list[InvoiceRecord]) -> str:
    """Export invoice records to CSV text."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_CSV_FIELDS)
    writer.writeheader()
    for r in records:
        writer.writerow(
            {
                "id": r.id,
                "filename": r.filename,
                "created_at": r.created_at.isoformat() if r.created_at else "",
                "verification_status": r.verification_status,
                "model_used": r.model_used,
                "latency_ms": r.latency_ms,
                "detected_language": r.detected_language or "",
                "vendor_name": r.vendor_name or "",
                "tax_id": r.tax_id or "",
                "currency": r.currency or "",
                "total_amount": r.total_amount if r.total_amount is not None else "",
                "audit_reasoning": r.audit_reasoning or "",
                "discrepancies_json": r.discrepancies_json or "[]",
            }
        )
    return buf.getvalue()


def export_record_csv(record: InvoiceRecord) -> str:
    """Export a single invoice record to CSV text."""
    return export_ledger_csv([record])
