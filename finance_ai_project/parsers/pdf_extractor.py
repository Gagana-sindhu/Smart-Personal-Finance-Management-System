"""Direct text extraction from PDF documents using PyMuPDF (fitz)."""

from __future__ import annotations

import io
import re
from typing import BinaryIO

import fitz

# Minimum requirements to consider a page's extracted text meaningful
MIN_PAGE_CHARS = 25
MIN_PAGE_WORDS = 4


def is_meaningful_text(text: str) -> bool:
    """Determine whether extracted text contains meaningful transaction/statement content."""
    clean = text.strip()
    if len(clean) < MIN_PAGE_CHARS:
        return False
    words = clean.split()
    if len(words) < MIN_PAGE_WORDS:
        return False
    # Check if there are digits (dates, amounts, reference numbers)
    if not re.search(r"\d", clean):
        return False
    return True


def extract_pdf_pages_text(pdf_stream: BinaryIO) -> tuple[list[str], list[int]]:
    """Extract embedded text page-by-page from a PDF stream.

    Returns:
        tuple[list[str], list[int]]:
            - list of text strings per page.
            - list of page indices (0-indexed) where text is missing or insufficient (candidate for OCR).
    """
    pdf_stream.seek(0)
    data = pdf_stream.read()
    if not data:
        raise ValueError("Empty PDF file")

    doc = fitz.open(stream=data, filetype="pdf")
    if doc.page_count == 0:
        doc.close()
        raise ValueError("PDF has no pages")

    page_texts: list[str] = []
    scanned_page_indices: list[int] = []

    for idx, page in enumerate(doc):
        text = page.get_text()
        page_texts.append(text)
        if not is_meaningful_text(text):
            scanned_page_indices.append(idx)

    doc.close()
    return page_texts, scanned_page_indices
