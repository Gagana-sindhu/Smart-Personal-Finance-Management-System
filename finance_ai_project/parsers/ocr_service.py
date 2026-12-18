"""OCR fallback service for scanned and image-only PDF statements."""

from __future__ import annotations

import io
import logging
from typing import BinaryIO

import fitz
from PIL import Image

from config.settings import settings

logger = logging.getLogger(__name__)

# Check pytesseract availability
try:
    import pytesseract

    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
    _PYTESSERACT_AVAILABLE = True
except ImportError:
    pytesseract = None  # type: ignore[assignment]
    _PYTESSERACT_AVAILABLE = False


def is_ocr_available() -> bool:
    """Check if Tesseract OCR is installed, configured, and operable."""
    if not _PYTESSERACT_AVAILABLE or pytesseract is None:
        return False
    try:
        if settings.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
        _ = pytesseract.get_tesseract_version()
        return True
    except Exception as exc:
        logger.debug("Tesseract check failed: %s", exc)
        return False


def ocr_page(page: fitz.Page, dpi: int = 200) -> str:
    """Render a single PDF page to an image and perform optical character recognition.

    Args:
        page: A PyMuPDF fitz.Page instance.
        dpi: Target resolution for page rendering (default 200 dpi).

    Returns:
        Extracted text string from OCR.
    """
    if not is_ocr_available():
        raise RuntimeError(
            "Tesseract OCR is not installed or configured. "
            "Please install Tesseract-OCR and ensure it is in PATH or set TESSERACT_CMD."
        )

    # Render page to pixmap at specified DPI
    pixmap = page.get_pixmap(dpi=dpi)
    img_bytes = pixmap.tobytes("png")
    image = Image.open(io.BytesIO(img_bytes))

    # Perform OCR
    text = pytesseract.image_to_string(image, lang="eng", config="--psm 6")
    return text.strip()


def ocr_pdf_pages(
    pdf_stream: BinaryIO,
    page_indices: list[int] | None = None,
    dpi: int | None = None,
) -> tuple[dict[int, str], list[str]]:
    """Perform OCR on selected pages of a PDF document.

    Args:
        pdf_stream: Stream containing PDF bytes.
        page_indices: List of page numbers to OCR (0-indexed). If None, all pages are processed.
        dpi: Rendering DPI (defaults to settings.ocr_dpi).

    Returns:
        tuple[dict[int, str], list[str]]:
            - Mapping of page_index to extracted text.
            - List of warnings generated during OCR.
    """
    target_dpi = dpi or settings.ocr_dpi
    warnings: list[str] = []
    ocr_results: dict[int, str] = {}

    if not is_ocr_available():
        warnings.append(
            "OCR fallback requested for scanned pages, but Tesseract OCR is not available. "
            "Install Tesseract-OCR to enable image-based statement extraction."
        )
        return ocr_results, warnings

    pdf_stream.seek(0)
    data = pdf_stream.read()
    if not data:
        return ocr_results, ["Empty PDF file provided for OCR"]

    doc = fitz.open(stream=data, filetype="pdf")
    try:
        pages_to_process = (
            page_indices if page_indices is not None else list(range(doc.page_count))
        )
        for idx in pages_to_process:
            if 0 <= idx < doc.page_count:
                try:
                    page = doc[idx]
                    page_text = ocr_page(page, dpi=target_dpi)
                    ocr_results[idx] = page_text
                    if len(page_text) < 30:
                        warnings.append(
                            f"Page {idx + 1}: OCR extracted low text volume ({len(page_text)} chars); verify scanned image clarity."
                        )
                except Exception as exc:
                    warnings.append(f"Page {idx + 1}: OCR processing error: {exc}")
    finally:
        doc.close()

    return ocr_results, warnings
