"""Comprehensive tests for PDF text extraction and OCR fallback engine."""

from __future__ import annotations

import io
from pathlib import Path

import fitz
import pytest
from PIL import Image, ImageDraw

from config.settings import settings
from parsers.ocr_service import is_ocr_available, ocr_pdf_pages
from parsers.pdf_extractor import extract_pdf_pages_text, is_meaningful_text
from parsers.registry import (
    extract_pdf_text,
    extract_pdf_text_with_metadata,
    parse_pdf,
)

ROOT = Path(__file__).resolve().parent.parent
GPAY_PDF = ROOT / "backend" / "gpay_statement.pdf"


def _create_scanned_image_pdf(text_lines: list[str]) -> io.BytesIO:
    """Helper: Create a pure raster-image PDF with NO text layer (simulating a scan)."""
    # Create an image with the rendered text
    img = Image.new("RGB", (800, 600), color="white")
    draw = ImageDraw.Draw(img)
    y = 50
    for line in text_lines:
        draw.text((50, y), line, fill="black")
        y += 40

    img_bytes = io.BytesIO()
    img.save(img_bytes, format="PNG")
    img_bytes.seek(0)

    # Insert image into a blank PyMuPDF PDF
    doc = fitz.open()
    page = doc.new_page(width=800, height=600)
    rect = fitz.Rect(0, 0, 800, 600)
    page.insert_image(rect, stream=img_bytes.getvalue())

    pdf_out = io.BytesIO()
    doc.save(pdf_out)
    doc.close()
    pdf_out.seek(0)
    return pdf_out


def test_is_meaningful_text_heuristics():
    """Verify detection of meaningful statement text vs empty/sparse scanned artifacts."""
    assert not is_meaningful_text("")
    assert not is_meaningful_text("   \n  ")
    assert not is_meaningful_text("Page 1")
    assert not is_meaningful_text("Google Pay")  # Short, no numbers
    # Meaningful text must have length >= 25, >= 4 words, and contain digits
    assert is_meaningful_text("2026-09-15 Swiggy Food Delivery ₹450.00 Paid")
    assert is_meaningful_text("PhonePe Transaction Statement 01 Sep 2026 to 30 Sep 2026")


def test_text_pdf_bypasses_ocr():
    """Text-based PDFs with native text layers must NOT trigger OCR (zero overhead)."""
    if not GPAY_PDF.is_file():
        pytest.skip("gpay_statement.pdf not available in test workspace")

    with GPAY_PDF.open("rb") as f:
        text, used_ocr, warnings = extract_pdf_text_with_metadata(f)

    assert len(text) > 100
    assert not used_ocr, "Text-based PDF must not invoke OCR"
    assert "Google Pay" in text or "Transaction" in text


def test_scanned_pdf_triggers_ocr_when_available():
    """Image-only PDFs with no embedded text layer must trigger OCR fallback."""
    if not is_ocr_available():
        pytest.skip("Tesseract OCR not installed on host machine")

    lines = [
        "Google Pay Transaction Statement",
        "05 Aug 2026 Paid to Swiggy INR 420.00",
        "10 Aug 2026 Received from Client INR 15000.00",
    ]
    scanned_pdf = _create_scanned_image_pdf(lines)

    # Check scanned page detection
    page_texts, scanned_indices = extract_pdf_pages_text(scanned_pdf)
    assert scanned_indices == [0], "Page 0 should be flagged as scanned (no text layer)"

    # Check full extraction with OCR
    scanned_pdf.seek(0)
    extracted_text, used_ocr, warnings = extract_pdf_text_with_metadata(scanned_pdf)

    assert used_ocr is True, "OCR should have been utilized"
    assert "Swiggy" in extracted_text or "420" in extracted_text or "Google" in extracted_text


def test_ocr_disabled_gracefully_warns_or_raises():
    """When OCR is disabled, scanned PDF raises clear actionable error."""
    lines = ["Transaction 2026-08-01 Amount 500"]
    scanned_pdf = _create_scanned_image_pdf(lines)

    original_enabled = settings.ocr_enabled
    try:
        settings.ocr_enabled = False
        with pytest.raises(ValueError, match="scanned or image-only PDF"):
            extract_pdf_text_with_metadata(scanned_pdf)
    finally:
        settings.ocr_enabled = original_enabled


def test_empty_and_corrupt_pdf_handling():
    """Empty and invalid PDF streams must raise descriptive ValueErrors without crashing."""
    empty_stream = io.BytesIO(b"")
    with pytest.raises(ValueError, match="Empty PDF file"):
        extract_pdf_pages_text(empty_stream)

    corrupt_stream = io.BytesIO(b"%PDF-1.4 not a real pdf content junk data")
    with pytest.raises(Exception):
        extract_pdf_pages_text(corrupt_stream)
