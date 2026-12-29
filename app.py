"""VeriBill AI — Streamlit Command Center UI."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd
import streamlit as st

from src.config import (
    AUDITOR_MODEL,
    PRIMARY_MODEL,
    PROJECT_ROOT,
    SUPPORTED_EXTENSIONS,
    get_gemini_api_key,
)
from src.database import (
    export_ledger_csv,
    export_ledger_json,
    init_db,
    list_invoices,
)
from src.pipeline import run_pipeline
from src.processor import process_document
from src.schemas import PipelineResult, VerificationStatus

SAMPLE_DIR = PROJECT_ROOT / "sample_invoices"

st.set_page_config(
    page_title="VeriBill AI — Command Center",
    page_icon="🧾",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
    .vb-badge {
        display: inline-block;
        padding: 0.25rem 0.65rem;
        margin-right: 0.4rem;
        margin-bottom: 0.4rem;
        border-radius: 999px;
        font-size: 0.8rem;
        font-weight: 600;
        background: rgba(148, 163, 184, 0.16);
        border: 1px solid rgba(148, 163, 184, 0.35);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

init_db()


def _render_status_banner(result: PipelineResult) -> None:
    if result.verification_status == VerificationStatus.VERIFIED_PASS_1:
        st.success(f"**VERIFIED PASS 1** — `{result.model_used}`")
    elif result.verification_status == VerificationStatus.SELF_HEALED_PASS_2:
        st.info(f"**SELF-HEALED PASS 2** — `{result.model_used}`")
    else:
        st.error(f"**NEEDS HUMAN REVIEW** — `{result.model_used}`")

    if result.error:
        st.error(result.error)


def _render_metadata_badges(result: PipelineResult) -> None:
    data = result.final_data or result.pass1_data
    lang = data.detected_language if data else "—"
    currency = data.currency if data else "—"
    tax_id = (data.tax_id if data and data.tax_id else "N/A")
    badges = [
        f"Language: {lang}",
        f"Currency: {currency}",
        f"Tax ID: {tax_id}",
        f"Latency: {result.latency_ms} ms",
    ]
    html = "".join(f'<span class="vb-badge">{b}</span>' for b in badges)
    st.markdown(html, unsafe_allow_html=True)


def _render_invoice_details(result: PipelineResult, filename: str) -> None:
    data = result.final_data or result.pass1_data
    if not data:
        st.warning("No structured invoice data extracted.")
        return

    st.markdown(f"#### {data.vendor_name}")
    meta_parts = []
    if data.invoice_number:
        meta_parts.append(f"Invoice #: `{data.invoice_number}`")
    if data.invoice_date:
        meta_parts.append(f"Date: `{data.invoice_date}`")
    if meta_parts:
        st.caption(" · ".join(meta_parts))

    if data.line_items:
        df_items = pd.DataFrame([item.model_dump() for item in data.line_items])
        st.dataframe(df_items, use_container_width=True, hide_index=True)
    else:
        st.info("No line items detected.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Subtotal", f"{data.currency} {data.subtotal:,.2f}")
    c2.metric("Tax", f"{data.currency} {data.tax_amount:,.2f}")
    c3.metric("Discount", f"{data.currency} {data.discount_amount:,.2f}")
    c4.metric("Total", f"{data.currency} {data.total_amount:,.2f}")

    if data.confidence_notes:
        st.caption(f"Notes: {data.confidence_notes}")

    # Pass 2 Self-Healing Audit Trace
    if result.model_used == AUDITOR_MODEL or (
        result.pass1_audit_result and not result.pass1_audit_result.is_valid
    ):
        with st.expander("Self-Healing Audit Trace", expanded=True):
            if result.pass1_audit_result and result.pass1_audit_result.discrepancies:
                st.markdown("**Pass 1 Discrepancies Caught:**")
                for d in result.pass1_audit_result.discrepancies:
                    st.markdown(f"- {d}")
            if result.audit_reasoning:
                st.markdown("**Gemma 4 Reasoning Trace:**")
                st.write(result.audit_reasoning)
            if result.pass1_data and result.final_data and result.pass1_data != result.final_data:
                st.markdown("**Pass 1 vs Pass 2 Totals:**")
                st.write(
                    f"Subtotal: `{result.pass1_data.subtotal:.2f}` → `{result.final_data.subtotal:.2f}` | "
                    f"Total: `{result.pass1_data.total_amount:.2f}` → `{result.final_data.total_amount:.2f}`"
                )
            if result.audit_result and result.audit_result.discrepancies:
                st.warning("Remaining discrepancies after Pass 2:")
                for d in result.audit_result.discrepancies:
                    st.markdown(f"- {d}")

    # Collapsible ERP-Ready JSON
    raw_json = data.model_dump_json(indent=2)
    with st.expander("Raw ERP-Ready JSON", expanded=False):
        st.code(raw_json, language="json")
        st.download_button(
            label="Download JSON",
            data=raw_json,
            file_name=f"{Path(filename).stem}_veribill.json",
            mime="application/json",
        )


def _load_sample_files() -> list[Path]:
    if not SAMPLE_DIR.is_dir():
        return []
    return sorted(
        p for p in SAMPLE_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )


# --- Sidebar ---
with st.sidebar:
    st.title("VeriBill AI")
    st.caption("Zero-template multilingual invoice & receipt ingestion powered by Gemma 4.")

    api_key = get_gemini_api_key()
    if api_key:
        st.success("GEMINI_API_KEY configured")
    else:
        st.error("GEMINI_API_KEY missing in `.env`")

    st.caption(f"Pass 1: `{PRIMARY_MODEL}`\n\nPass 2: `{AUDITOR_MODEL}`")
    st.divider()

    uploaded_file = st.file_uploader(
        "Upload Invoice / Receipt",
        type=[ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS],
        help="Supports JPG, JPEG, PNG, WEBP, and single/multi-page PDF.",
    )

    selected_sample: Optional[Path] = None
    samples = _load_sample_files()
    if samples:
        st.markdown("**Demo Invoices**")
        for sample in samples:
            if st.button(sample.name, use_container_width=True, key=f"sample_{sample.name}"):
                selected_sample = sample


# --- Resolve Active Document ---
active_source = None
active_filename: Optional[str] = None

if selected_sample is not None:
    active_source = selected_sample
    active_filename = selected_sample.name
    st.session_state["active_source_path"] = str(selected_sample)
    st.session_state["active_filename"] = selected_sample.name
elif uploaded_file is not None:
    active_source = uploaded_file
    active_filename = uploaded_file.name
    st.session_state.pop("active_source_path", None)
    st.session_state["active_filename"] = uploaded_file.name
elif "active_source_path" in st.session_state:
    candidate = Path(st.session_state["active_source_path"])
    if candidate.is_file():
        active_source = candidate
        active_filename = candidate.name

st.title("VeriBill AI Command Center")

if active_source is not None and active_filename is not None:
    try:
        images, metadata = process_document(active_source, filename=active_filename)
    except Exception as exc:
        st.error(f"Failed to process `{active_filename}`: {exc}")
        images, metadata = [], {}

    left_col, right_col = st.columns([1, 1.15], gap="large")

    with left_col:
        st.subheader(f"Document Preview ({metadata.get('page_count', 0)} page(s))")
        for idx, img in enumerate(images, start=1):
            st.image(img, caption=f"{active_filename} — Page {idx}", use_container_width=True)

    with right_col:
        st.subheader("Extraction & Verification")
        run_clicked = st.button("Extract & Verify with Gemma 4", type="primary", use_container_width=True)

        cache_key = f"result::{active_filename}"
        if run_clicked:
            if not api_key:
                st.error("Add a valid `GEMINI_API_KEY` to `.env` before running extraction.")
            else:
                with st.spinner("Running Pass 1 (Gemma 4 26B) and arithmetic guardrails..."):
                    result = run_pipeline(images, filename=active_filename)
                st.session_state[cache_key] = result

        cached_result: Optional[PipelineResult] = st.session_state.get(cache_key)
        if cached_result is not None:
            _render_status_banner(cached_result)
            _render_metadata_badges(cached_result)
            _render_invoice_details(cached_result, active_filename)
        else:
            st.info("Click **Extract & Verify with Gemma 4** to run the two-pass pipeline.")
else:
    st.info("Upload an invoice/receipt or choose a demo file from the sidebar to begin.")


# --- Bottom Section: Live Processed Invoice Ledger ---
st.divider()
st.subheader("Processed Invoice Ledger (SQLite)")

search_query = st.text_input("Search ledger (filename, vendor, language, tax ID)", "")
records = list_invoices(search=search_query or None)

if records:
    exp1, exp2, _ = st.columns([1, 1, 4])
    with exp1:
        st.download_button(
            "Export CSV",
            data=export_ledger_csv(records),
            file_name="veribill_ledger.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with exp2:
        st.download_button(
            "Export JSON",
            data=export_ledger_json(records),
            file_name="veribill_ledger.json",
            mime="application/json",
            use_container_width=True,
        )

    ledger_rows = [
        {
            "ID": r.id,
            "Filename": r.filename,
            "Status": r.verification_status,
            "Model": r.model_used,
            "Language": r.detected_language or "—",
            "Vendor": r.vendor_name or "—",
            "Currency": r.currency or "—",
            "Total": r.total_amount,
            "Latency (ms)": r.latency_ms,
            "Created": r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "—",
        }
        for r in records
    ]
    st.dataframe(pd.DataFrame(ledger_rows), use_container_width=True, hide_index=True)
else:
    st.caption("No invoices processed yet.")
