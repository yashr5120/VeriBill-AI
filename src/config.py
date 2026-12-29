"""Central configuration for VeriBill AI.

Strict model allowlist:
- Primary Extractor (fast MoE): gemma-4-26b-a4b-it
- Self-Healing Auditor (dense, thinking mode): gemma-4-31b-it
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from project root .env if present
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# --- Strict Model Allowlist (DO NOT add non-Gemma models) ---
PRIMARY_MODEL: str = "gemma-4-26b-a4b-it"
AUDITOR_MODEL: str = "gemma-4-31b-it"
ALLOWED_MODELS: tuple[str, ...] = (PRIMARY_MODEL, AUDITOR_MODEL)

# --- Extraction & Validation Settings ---
ARITHMETIC_TOLERANCE: float = 0.05
PDF_RENDER_DPI: int = 250  # PRD range: 200-300 DPI
MAX_VISUAL_TOKENS_PER_IMAGE: int = 1120
SUPPORTED_EXTENSIONS: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp", ".pdf")

# --- Persistence Settings ---
DEFAULT_DB_URL: str = f"sqlite:///{PROJECT_ROOT / 'invoices.db'}"


def get_gemini_api_key() -> str | None:
    """Return GEMINI_API_KEY from the environment, or None if missing/placeholder."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key or key == "your_key_here":
        return None
    return key
