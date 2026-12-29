"""Document ingestion and normalization using PyMuPDF and Pillow (no Poppler needed)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, BinaryIO, Tuple, Union

import pymupdf
from PIL import Image, ImageOps

from src.config import PDF_RENDER_DPI, SUPPORTED_EXTENSIONS

DocumentInput = Union[str, Path, bytes, BinaryIO]


def _read_bytes_and_name(source: DocumentInput, filename: str | None = None) -> tuple[bytes, str]:
    """Read raw bytes and infer original filename from a path, bytes, or file-like object."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"Document not found: {path}")
        return path.read_bytes(), filename or path.name

    if isinstance(source, bytes):
        return source, filename or "uploaded_document"

    # File-like object (e.g., Streamlit UploadedFile or io.BytesIO)
    inferred_name = filename or getattr(source, "name", None) or "uploaded_document"
    if hasattr(source, "seek"):
        source.seek(0)
    data = source.read()
    if isinstance(data, str):
        raise ValueError("Expected binary stream, got text stream.")
    return data, inferred_name


def _render_pdf(pdf_bytes: bytes, dpi: int) -> list[Image.Image]:
    """Render every page of a PDF into RGB PIL.Image objects at the given DPI."""
    images: list[Image.Image] = []
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Failed to open PDF: {exc}") from exc

    try:
        if doc.page_count == 0:
            raise ValueError("PDF contains zero pages.")
        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)
        for page in doc:
            pixmap = page.get_pixmap(matrix=matrix, alpha=False)
            img = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            images.append(img)
    finally:
        doc.close()
    return images


def _load_image(img_bytes: bytes) -> Image.Image:
    """Load an image, auto-orient via EXIF metadata, and convert to RGB."""
    try:
        with Image.open(io.BytesIO(img_bytes)) as img:
            transposed = ImageOps.exif_transpose(img)
            return transposed.convert("RGB")
    except Exception as exc:
        raise ValueError(f"Failed to decode image: {exc}") from exc


def process_document(
    source: DocumentInput,
    filename: str | None = None,
    dpi: int = PDF_RENDER_DPI,
) -> Tuple[list[Image.Image], dict[str, Any]]:
    """Normalize an invoice image or multi-page PDF into RGB PIL images.

    Returns:
        (images, metadata) where metadata includes `page_count` and `original_filename`.
    """
    raw_bytes, original_filename = _read_bytes_and_name(source, filename)
    if not raw_bytes:
        raise ValueError(f"Empty document: {original_filename}")

    ext = Path(original_filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{ext or '<none>'}'. "
            f"Supported: {', '.join(SUPPORTED_EXTENSIONS)}"
        )

    if ext == ".pdf":
        images = _render_pdf(raw_bytes, dpi=dpi)
    else:
        images = [_load_image(raw_bytes)]

    metadata: dict[str, Any] = {
        "original_filename": original_filename,
        "page_count": len(images),
        "extension": ext,
    }
    return images, metadata
