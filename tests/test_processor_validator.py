"""Unit tests for Phase 2: src/processor.py and src/validator.py."""

from __future__ import annotations

import io
import unittest

import pymupdf
from PIL import Image

from src.processor import process_document
from src.schemas import InvoiceData, LineItem
from src.validator import validate_invoice


def _make_valid_invoice(**overrides) -> InvoiceData:
    base = {
        "detected_language": "English",
        "vendor_name": "Acme Supplies",
        "tax_id": "27ABCDE1234F1Z5",
        "invoice_number": "INV-001",
        "invoice_date": "2026-12-29",
        "currency": "INR",
        "line_items": [
            LineItem(description="Paper Ream", quantity=2, unit_price=150.0, line_total=300.0),
            LineItem(description="Toner Cartridge", quantity=1, unit_price=150.0, line_total=150.0),
        ],
        "subtotal": 450.0,
        "tax_amount": 81.0,
        "discount_amount": 31.0,
        "total_amount": 500.0,
    }
    base.update(overrides)
    return InvoiceData(**base)


class TestValidator(unittest.TestCase):
    def test_valid_invoice_passes(self) -> None:
        result = validate_invoice(_make_valid_invoice())
        self.assertTrue(result.is_valid)
        self.assertEqual(result.discrepancies, [])
        self.assertEqual(result.computed_line_sum, 450.0)
        self.assertEqual(result.computed_grand_total, 500.0)

    def test_mismatched_line_item_fails(self) -> None:
        inv = _make_valid_invoice(
            line_items=[
                LineItem(description="Paper Ream", quantity=2, unit_price=150.0, line_total=310.0),
                LineItem(description="Toner", quantity=1, unit_price=140.0, line_total=140.0),
            ]
        )
        result = validate_invoice(inv)
        self.assertFalse(result.is_valid)
        self.assertTrue(any("Line item #1" in d for d in result.discrepancies))

    def test_mismatched_subtotal_fails(self) -> None:
        inv = _make_valid_invoice(subtotal=480.0, total_amount=530.0)
        result = validate_invoice(inv)
        self.assertFalse(result.is_valid)
        self.assertTrue(any("Subtotal mismatch" in d for d in result.discrepancies))

    def test_mismatched_grand_total_fails(self) -> None:
        inv = _make_valid_invoice(total_amount=510.0)
        result = validate_invoice(inv)
        self.assertFalse(result.is_valid)
        self.assertTrue(any("Grand total mismatch" in d for d in result.discrepancies))

    def test_tolerance_boundary(self) -> None:
        # 0.05 diff should pass
        within = _make_valid_invoice(total_amount=500.05)
        self.assertTrue(validate_invoice(within).is_valid)

        # 0.06 diff should fail
        outside = _make_valid_invoice(total_amount=500.06)
        self.assertFalse(validate_invoice(outside).is_valid)


class TestProcessor(unittest.TestCase):
    def test_image_converted_to_rgb(self) -> None:
        buf = io.BytesIO()
        Image.new("RGBA", (120, 80), color=(255, 0, 0, 128)).save(buf, format="PNG")
        images, meta = process_document(buf.getvalue(), filename="receipt.png")
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0].mode, "RGB")
        self.assertEqual(meta["page_count"], 1)
        self.assertEqual(meta["original_filename"], "receipt.png")

    def test_multipage_pdf_rendered(self) -> None:
        doc = pymupdf.open()
        doc.new_page(width=300, height=400)
        doc.new_page(width=300, height=400)
        pdf_bytes = doc.tobytes()
        doc.close()

        images, meta = process_document(pdf_bytes, filename="invoice.pdf", dpi=200)
        self.assertEqual(len(images), 2)
        self.assertEqual(meta["page_count"], 2)
        self.assertTrue(all(img.mode == "RGB" for img in images))

    def test_unsupported_extension_raises(self) -> None:
        with self.assertRaises(ValueError):
            process_document(b"hello", filename="notes.txt")


if __name__ == "__main__":
    unittest.main()
