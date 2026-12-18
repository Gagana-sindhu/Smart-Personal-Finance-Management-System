"""Regression tests using local PDF samples when present (optional)."""

from __future__ import annotations

from pathlib import Path

import pytest

from parsers.registry import extract_pdf_text, parse_statement_text

ROOT = Path(__file__).resolve().parent.parent
GPAY_PDF = ROOT / "backend" / "gpay_statement.pdf"
PHONEPE_PDF = ROOT / "backend" / "PhonePe_Statement.pdf"


@pytest.mark.skipif(not GPAY_PDF.is_file(), reason="Google Pay sample PDF not in workspace")
def test_gpay_pdf_regression():
    text = extract_pdf_text(GPAY_PDF.open("rb"))
    result = parse_statement_text(text)
    assert result.provider == "google_pay"
    assert result.imported >= 50
    assert result.invalid == 0


@pytest.mark.skipif(not PHONEPE_PDF.is_file(), reason="PhonePe sample PDF not in workspace")
def test_phonepe_pdf_regression():
    text = extract_pdf_text(PHONEPE_PDF.open("rb"))
    result = parse_statement_text(text)
    assert result.provider == "phonepe"
    assert result.imported >= 50
    assert result.invalid == 0
