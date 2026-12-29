# Sample Invoices — VeriBill AI Demo Suite

Curated synthetic demo documents for testing and pitching the 3 core PRD scenarios:

| File | Scenario | What to Show |
| :--- | :--- | :--- |
| `01_multilingual_receipt.png` | Multilingual / Mixed-Script Receipt | Shows `detected_language` badge + clean extracted table |
| `02_crumpled_thermal.jpg` | Crumpled / Noisy Thermal Receipt | Shows robust vision extraction on low-contrast, noisy thermal paper |
| `03_math_trap_handwritten.png` | Math-Trap / Adjustment Bill | Triggers Pass 2 `gemma-4-31b-it` Self-Healing Audit Trace |
| `04_multipage_invoice.pdf` | Multi-Page PDF (2 pages) | Proves PyMuPDF splits pages and extracts one unified JSON ledger record |

> Note: You can also drop real photographed receipts or PDFs into this folder and they will automatically appear in the Streamlit sidebar under **Demo Invoices**.
