"""Two-pass Gemma 4 invoice extraction and self-healing audit pipeline.

Strict model allowlist (enforced via src.config):
- Pass 1: gemma-4-26b-a4b-it (fast MoE multimodal extractor)
- Pass 2: gemma-4-31b-it (dense model, Thinking Mode self-healing auditor)
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Optional

from google import genai
from google.genai import types
from PIL import Image

from src.config import (
    AUDITOR_MODEL,
    DEFAULT_DB_URL,
    PRIMARY_MODEL,
    get_gemini_api_key,
)
from src.database import save_invoice
from src.schemas import (
    AuditResult,
    InvoiceData,
    PipelineResult,
    VerificationStatus,
)
from src.validator import validate_invoice

_PASS1_PROMPT = (
    "You are VeriBill AI, a precision multilingual invoice and receipt extractor. "
    "Examine ALL provided document pages carefully in order. Extract every visible line item, "
    "vendor details, tax ID (GSTIN/VAT/EIN), invoice number, date (ISO YYYY-MM-DD preferred), "
    "currency (3-letter ISO code), subtotal, tax_amount, discount_amount, and total_amount. "
    "Preserve original language detection in detected_language (e.g., 'Hindi + English'). "
    "Note any smudged text, handwriting, or creases in confidence_notes. "
    "Return ONLY valid JSON matching the requested schema."
)

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_json_dict(text: str) -> dict[str, Any]:
    """Parse JSON from model text, with fenced-block and brace-span fallbacks."""
    stripped = (text or "").strip()
    if not stripped:
        raise ValueError("Model returned an empty response.")

    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass

    match = _JSON_BLOCK_RE.search(stripped)
    if match:
        return json.loads(match.group(1))

    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(stripped[start : end + 1])

    raise ValueError("No valid JSON object found in model response.")


def _extract_reasoning_and_text(response: Any) -> tuple[Optional[str], str]:
    """Separate thought/reasoning parts from final answer text in a GenAI response."""
    thought_chunks: list[str] = []
    answer_chunks: list[str] = []

    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            text = getattr(part, "text", None)
            if not text:
                continue
            if getattr(part, "thought", False):
                thought_chunks.append(text.strip())
            else:
                answer_chunks.append(text)

    if answer_chunks:
        answer_text = "\n".join(answer_chunks).strip()
    else:
        answer_text = (getattr(response, "text", None) or "").strip()

    reasoning = "\n\n".join(thought_chunks).strip() if thought_chunks else None

    # If no explicit thought parts were returned, use any prose preceding the JSON block.
    if not reasoning and answer_text:
        brace_idx = answer_text.find("{")
        fence_idx = answer_text.find("```")
        cut_candidates = [i for i in (brace_idx, fence_idx) if i > 0]
        if cut_candidates:
            preamble = answer_text[: min(cut_candidates)].strip()
            if preamble:
                reasoning = preamble

    return reasoning, answer_text


def _build_pass2_prompt(pass1_data: InvoiceData, audit: AuditResult) -> str:
    discrepancy_lines = "\n".join(f"- {d}" for d in audit.discrepancies)
    return (
        "You are VeriBill AI's Pass 2 Self-Healing Auditor.\n"
        "A deterministic arithmetic check FAILED on the Pass 1 extraction.\n\n"
        f"Pass 1 JSON:\n{pass1_data.model_dump_json(indent=2)}\n\n"
        f"Detected Discrepancies:\n{discrepancy_lines}\n\n"
        "Instructions:\n"
        "1. Re-examine the original image(s) line by line.\n"
        "2. Locate the root cause (misread decimal, smudged digit, missed tax/service charge, "
        "or handwritten adjustment).\n"
        "3. Provide a brief step-by-step audit explanation.\n"
        "4. Output the corrected JSON matching the InvoiceData schema inside a ```json``` block."
    )


def _is_transient_error(exc: Exception) -> bool:
    """Return True for temporary overload, rate-limit, or dropped connection errors."""
    msg = str(exc).upper()
    return any(
        tok in msg
        for tok in (
            "503",
            "UNAVAILABLE",
            "429",
            "RESOURCE_EXHAUSTED",
            "10053",
            "10054",
            "CONNECTION ABORTED",
            "CONNECTION RESET",
            "TIMEOUT",
        )
    )


def _generate_with_retry(
    active_client: Any,
    *,
    model: str,
    contents: list[Any],
    config: Any,
    max_attempts: int = 3,
    base_delay_s: float = 1.5,
) -> Any:
    """Call generate_content with exponential backoff on transient 503/429 errors."""
    last_exc: Optional[Exception] = None
    for attempt in range(max_attempts):
        try:
            return active_client.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            last_exc = exc
            if not _is_transient_error(exc) or attempt == max_attempts - 1:
                raise
            time.sleep(base_delay_s * (2**attempt))
    raise last_exc  # pragma: no cover


def _create_client() -> genai.Client:
    api_key = get_gemini_api_key()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing or still set to the placeholder in .env. "
            "Please add a valid API key to run Gemma 4 extraction."
        )
    return genai.Client(api_key=api_key)


def run_pipeline(
    images: list[Image.Image],
    filename: str = "uploaded_document",
    *,
    client: Optional[Any] = None,
    persist: bool = True,
    db_url: str = DEFAULT_DB_URL,
) -> PipelineResult:
    """Run Pass 1 (26B) -> deterministic validator -> optional Pass 2 (31B) audit."""
    if not images:
        raise ValueError("At least one page image is required.")

    start_time = time.perf_counter()
    active_client = client or _create_client()

    # --- Pass 1: Fast Multimodal Extraction (gemma-4-26b-a4b-it, fallback to gemma-4-31b-it on 503) ---
    pass1_model_used = PRIMARY_MODEL
    try:
        pass1_config = types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=InvoiceData,
        )
        try:
            pass1_response = _generate_with_retry(
                active_client,
                model=PRIMARY_MODEL,
                contents=[_PASS1_PROMPT, *images],
                config=pass1_config,
            )
        except Exception as primary_exc:
            if not _is_transient_error(primary_exc):
                raise
            pass1_model_used = AUDITOR_MODEL
            pass1_response = _generate_with_retry(
                active_client,
                model=AUDITOR_MODEL,
                contents=[_PASS1_PROMPT, *images],
                config=pass1_config,
                max_attempts=2,
            )
        pass1_raw_text = getattr(pass1_response, "text", None) or ""
        pass1_dict = _extract_json_dict(pass1_raw_text)
        pass1_data = InvoiceData.model_validate(pass1_dict)
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        result = PipelineResult(
            verification_status=VerificationStatus.NEEDS_HUMAN_REVIEW,
            model_used=pass1_model_used,
            latency_ms=elapsed_ms,
            error=f"Pass 1 ({pass1_model_used}) failed: {exc}",
        )
        if persist:
            save_invoice(filename, result, db_url=db_url)
        return result

    pass1_audit = validate_invoice(pass1_data)
    if pass1_audit.is_valid:
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        result = PipelineResult(
            verification_status=VerificationStatus.VERIFIED_PASS_1,
            model_used=pass1_model_used,
            latency_ms=elapsed_ms,
            pass1_data=pass1_data,
            pass1_audit_result=pass1_audit,
            final_data=pass1_data,
            audit_result=pass1_audit,
        )
        if persist:
            save_invoice(filename, result, db_url=db_url)
        return result

    # --- Pass 2: Self-Healing Thinking Audit (gemma-4-31b-it) ---
    pass2_prompt = _build_pass2_prompt(pass1_data, pass1_audit)
    try:
        pass2_config = types.GenerateContentConfig(
            temperature=0.0,
            thinking_config=types.ThinkingConfig(include_thoughts=True),
        )
        pass2_response = _generate_with_retry(
            active_client,
            model=AUDITOR_MODEL,
            contents=[pass2_prompt, *images],
            config=pass2_config,
        )
        audit_reasoning, answer_text = _extract_reasoning_and_text(pass2_response)
        pass2_dict = _extract_json_dict(answer_text)
        pass2_data = InvoiceData.model_validate(pass2_dict)
        pass2_audit = validate_invoice(pass2_data)
        status = (
            VerificationStatus.SELF_HEALED_PASS_2
            if pass2_audit.is_valid
            else VerificationStatus.NEEDS_HUMAN_REVIEW
        )
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        result = PipelineResult(
            verification_status=status,
            model_used=AUDITOR_MODEL,
            latency_ms=elapsed_ms,
            pass1_data=pass1_data,
            pass1_audit_result=pass1_audit,
            final_data=pass2_data,
            audit_result=pass2_audit,
            audit_reasoning=audit_reasoning,
        )
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        result = PipelineResult(
            verification_status=VerificationStatus.NEEDS_HUMAN_REVIEW,
            model_used=AUDITOR_MODEL,
            latency_ms=elapsed_ms,
            pass1_data=pass1_data,
            pass1_audit_result=pass1_audit,
            final_data=pass1_data,
            audit_result=pass1_audit,
            error=f"Pass 2 ({AUDITOR_MODEL}) failed: {exc}",
        )

    if persist:
        save_invoice(filename, result, db_url=db_url)
    return result
