"""Pydantic v2 schemas for structured extraction, validation, and pipeline results."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class VerificationStatus(str, Enum):
    """Outcome of the two-pass verification pipeline."""

    VERIFIED_PASS_1 = "VERIFIED_PASS_1"
    SELF_HEALED_PASS_2 = "SELF_HEALED_PASS_2"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"


class LineItem(BaseModel):
    """A single line item on an invoice or receipt."""

    description: str
    quantity: float = 1.0
    unit_price: float
    line_total: float


class InvoiceData(BaseModel):
    """Structured invoice/receipt payload returned by Gemma 4."""

    detected_language: str = Field(
        description='Detected language(s), e.g., "English", "Hindi + English", "Gujarati + English".'
    )
    vendor_name: str
    tax_id: Optional[str] = Field(default=None, description="GSTIN, VAT, EIN, or None.")
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = Field(default=None, description="ISO YYYY-MM-DD preferred.")
    currency: str = Field(description='3-letter ISO currency code, e.g., "INR", "USD".')
    line_items: List[LineItem] = Field(default_factory=list)
    subtotal: float
    tax_amount: float = 0.0
    discount_amount: float = 0.0
    total_amount: float
    confidence_notes: Optional[str] = Field(
        default=None, description="Flags smudged text, handwriting, or creases."
    )


class AuditResult(BaseModel):
    """Result of deterministic Python arithmetic verification."""

    is_valid: bool
    discrepancies: List[str] = Field(default_factory=list)
    computed_line_sum: float
    computed_grand_total: float


class PipelineResult(BaseModel):
    """Full result returned by the two-pass extraction & audit pipeline."""

    verification_status: VerificationStatus
    model_used: str
    latency_ms: int
    pass1_data: Optional[InvoiceData] = None
    pass1_audit_result: Optional[AuditResult] = None
    final_data: Optional[InvoiceData] = None
    audit_result: Optional[AuditResult] = None
    audit_reasoning: Optional[str] = None
    error: Optional[str] = None
