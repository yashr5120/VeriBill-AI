"""Unit tests for Phase 3: src/database.py."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.config import PRIMARY_MODEL
from src.database import (
    dispose_engine,
    export_ledger_csv,
    export_ledger_json,
    export_record_csv,
    export_record_json,
    get_invoice,
    init_db,
    list_invoices,
    save_invoice,
)
from src.schemas import AuditResult, InvoiceData, LineItem, PipelineResult, VerificationStatus


def _sample_result(vendor: str = "Bharat Mart", total: float = 118.0) -> PipelineResult:
    data = InvoiceData(
        detected_language="Hindi + English",
        vendor_name=vendor,
        tax_id="27ABCDE1234F1Z5",
        invoice_number="BM-42",
        invoice_date="2026-12-29",
        currency="INR",
        line_items=[LineItem(description="Rice Bag", quantity=1, unit_price=100.0, line_total=100.0)],
        subtotal=100.0,
        tax_amount=18.0,
        discount_amount=0.0,
        total_amount=total,
    )
    audit = AuditResult(
        is_valid=True,
        discrepancies=[],
        computed_line_sum=100.0,
        computed_grand_total=118.0,
    )
    return PipelineResult(
        verification_status=VerificationStatus.VERIFIED_PASS_1,
        model_used=PRIMARY_MODEL,
        latency_ms=1450,
        pass1_data=data,
        pass1_audit_result=audit,
        final_data=data,
        audit_result=audit,
    )


class TestDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_url = f"sqlite:///{Path(self._tmp.name) / 'test_invoices.db'}"
        init_db(self.db_url)

    def tearDown(self) -> None:
        dispose_engine(self.db_url)
        self._tmp.cleanup()

    def test_save_get_and_search(self) -> None:
        r1 = save_invoice("bharat.jpg", _sample_result("Bharat Mart"), db_url=self.db_url)
        r2 = save_invoice("acme.pdf", _sample_result("Acme Corp"), db_url=self.db_url)
        self.assertIsNotNone(r1.id)
        self.assertIsNotNone(r2.id)

        fetched = get_invoice(r1.id, db_url=self.db_url)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.vendor_name, "Bharat Mart")
        self.assertEqual(fetched.verification_status, "VERIFIED_PASS_1")

        all_rows = list_invoices(db_url=self.db_url)
        self.assertEqual(len(all_rows), 2)
        self.assertEqual(all_rows[0].vendor_name, "Acme Corp")  # newest first

        filtered = list_invoices(search="bharat", db_url=self.db_url)
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].filename, "bharat.jpg")

    def test_exports(self) -> None:
        rec = save_invoice("bharat.jpg", _sample_result("Bharat Mart"), db_url=self.db_url)

        rec_json = json.loads(export_record_json(rec))
        self.assertEqual(rec_json["vendor_name"], "Bharat Mart")
        self.assertEqual(rec_json["invoice_data"]["currency"], "INR")

        ledger_json = json.loads(export_ledger_json([rec]))
        self.assertEqual(len(ledger_json), 1)

        csv_text = export_ledger_csv([rec])
        self.assertIn("vendor_name", csv_text)
        self.assertIn("Bharat Mart", csv_text)
        self.assertEqual(export_record_csv(rec), csv_text)


if __name__ == "__main__":
    unittest.main()
