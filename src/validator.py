"""Deterministic Python arithmetic guardrails for extracted invoice data."""

from __future__ import annotations

from src.config import ARITHMETIC_TOLERANCE
from src.schemas import AuditResult, InvoiceData


def validate_invoice(
    invoice: InvoiceData,
    tolerance: float = ARITHMETIC_TOLERANCE,
) -> AuditResult:
    """Verify line-item math, subtotal sum, and grand total within rounding tolerance."""
    discrepancies: list[str] = []

    # 1. Line-item check: quantity * unit_price == line_total
    for idx, item in enumerate(invoice.line_items, start=1):
        expected_line = round(item.quantity * item.unit_price, 2)
        diff = round(expected_line - item.line_total, 2)
        if abs(diff) > tolerance:
            discrepancies.append(
                f"Line item #{idx} ('{item.description}') mismatch: "
                f"{item.quantity} x {item.unit_price:.2f} = {expected_line:.2f}, "
                f"extracted line_total is {item.line_total:.2f} (diff: {diff:+.2f})"
            )

    # 2. Subtotal check: sum(line_total) == subtotal
    computed_line_sum = round(sum(item.line_total for item in invoice.line_items), 2)
    subtotal_diff = round(computed_line_sum - invoice.subtotal, 2)
    if abs(subtotal_diff) > tolerance:
        discrepancies.append(
            f"Subtotal mismatch: line items sum to {computed_line_sum:.2f}, "
            f"extracted subtotal is {invoice.subtotal:.2f} (diff: {subtotal_diff:+.2f})"
        )

    # 3. Grand total check: subtotal + tax - discount == total_amount
    computed_grand_total = round(
        invoice.subtotal + invoice.tax_amount - invoice.discount_amount, 2
    )
    total_diff = round(computed_grand_total - invoice.total_amount, 2)
    if abs(total_diff) > tolerance:
        discrepancies.append(
            f"Grand total mismatch: subtotal ({invoice.subtotal:.2f}) + "
            f"tax ({invoice.tax_amount:.2f}) - discount ({invoice.discount_amount:.2f}) = "
            f"{computed_grand_total:.2f}, extracted total_amount is "
            f"{invoice.total_amount:.2f} (diff: {total_diff:+.2f})"
        )

    return AuditResult(
        is_valid=len(discrepancies) == 0,
        discrepancies=discrepancies,
        computed_line_sum=computed_line_sum,
        computed_grand_total=computed_grand_total,
    )
