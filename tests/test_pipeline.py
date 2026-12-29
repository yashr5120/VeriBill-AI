"""Unit tests for Phase 4: src/pipeline.py (mocked Gemini client)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from src.config import ALLOWED_MODELS, AUDITOR_MODEL, PRIMARY_MODEL
from src.database import dispose_engine, list_invoices
from src.pipeline import run_pipeline
from src.schemas import VerificationStatus


def _valid_payload(subtotal: float = 100.0, tax: float = 18.0, total: float = 118.0) -> dict:
    return {
        "detected_language": "English",
        "vendor_name": "Demo Store",
        "tax_id": "27ABCDE1234F1Z5",
        "invoice_number": "INV-1",
        "invoice_date": "2026-12-29",
        "currency": "INR",
        "line_items": [
            {"description": "Widget", "quantity": 2, "unit_price": 50.0, "line_total": 100.0}
        ],
        "subtotal": subtotal,
        "tax_amount": tax,
        "discount_amount": 0.0,
        "total_amount": total,
        "confidence_notes": None,
    }


class _FakeModels:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if not self._responses:
            raise AssertionError("Unexpected extra model call")
        resp = self._responses.pop(0)
        if isinstance(resp, Exception):
            raise resp
        return resp


class _FakeClient:
    def __init__(self, responses: list[object]) -> None:
        self.models = _FakeModels(responses)


def _resp(text: str, thought: str | None = None) -> object:
    parts = []
    if thought:
        parts.append(SimpleNamespace(text=thought, thought=True))
    parts.append(SimpleNamespace(text=text, thought=False))
    return SimpleNamespace(
        text=text,
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=parts))],
    )


class TestPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_url = f"sqlite:///{Path(self._tmp.name) / 'pipeline.db'}"
        self.img = Image.new("RGB", (64, 64), color=(255, 255, 255))

    def tearDown(self) -> None:
        dispose_engine(self.db_url)
        self._tmp.cleanup()

    def test_pass1_valid_skips_pass2(self) -> None:
        client = _FakeClient([_resp(json.dumps(_valid_payload()))])
        result = run_pipeline([self.img], "valid.png", client=client, db_url=self.db_url)

        self.assertEqual(result.verification_status, VerificationStatus.VERIFIED_PASS_1)
        self.assertEqual(result.model_used, PRIMARY_MODEL)
        self.assertEqual(len(client.models.calls), 1)
        self.assertEqual(client.models.calls[0]["model"], PRIMARY_MODEL)
        self.assertEqual(len(list_invoices(db_url=self.db_url)), 1)

    def test_pass1_mismatch_healed_by_pass2(self) -> None:
        bad_pass1 = _valid_payload(subtotal=120.0, total=138.0)  # sum is 100.0
        good_pass2 = _valid_payload(subtotal=100.0, total=118.0)
        client = _FakeClient([
            _resp(json.dumps(bad_pass1)),
            _resp(
                f"```json\n{json.dumps(good_pass2)}\n```",
                thought="Recounted line items: 2 x 50 = 100, so subtotal was misread as 120.",
            ),
        ])
        result = run_pipeline([self.img], "trap.png", client=client, db_url=self.db_url)

        self.assertEqual(result.verification_status, VerificationStatus.SELF_HEALED_PASS_2)
        self.assertEqual(result.model_used, AUDITOR_MODEL)
        self.assertEqual(len(client.models.calls), 2)
        self.assertIn("misread as 120", result.audit_reasoning or "")
        self.assertEqual(result.pass1_data.subtotal, 120.0)
        self.assertEqual(result.final_data.subtotal, 100.0)
        for call in client.models.calls:
            self.assertIn(call["model"], ALLOWED_MODELS)

    def test_pass2_still_invalid_marks_human_review(self) -> None:
        bad = _valid_payload(subtotal=120.0, total=138.0)
        client = _FakeClient([_resp(json.dumps(bad)), _resp(json.dumps(bad))])
        result = run_pipeline([self.img], "bad.png", client=client, db_url=self.db_url)

        self.assertEqual(result.verification_status, VerificationStatus.NEEDS_HUMAN_REVIEW)
        self.assertEqual(result.model_used, AUDITOR_MODEL)
        self.assertFalse(result.audit_result.is_valid)

    def test_api_error_handled_without_crash(self) -> None:
        client = _FakeClient([RuntimeError("400 Invalid argument")])
        result = run_pipeline([self.img], "err.png", client=client, db_url=self.db_url)

        self.assertEqual(result.verification_status, VerificationStatus.NEEDS_HUMAN_REVIEW)
        self.assertIn("400 Invalid argument", result.error or "")


if __name__ == "__main__":
    unittest.main()
