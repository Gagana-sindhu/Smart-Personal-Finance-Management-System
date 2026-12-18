"""Parser registry and PDF extraction orchestration with OCR fallback."""

from __future__ import annotations

import io
import logging
from typing import BinaryIO

from config.settings import settings
from parsers.csv_parser import preview_csv
from parsers.google_pay import GooglePayParser
from parsers.normalize import ParseResult
from parsers.ocr_service import is_ocr_available, ocr_pdf_pages
from parsers.pdf_extractor import extract_pdf_pages_text
from parsers.phonepe import PhonePeParser

logger = logging.getLogger(__name__)

PARSERS = [GooglePayParser(), PhonePeParser()]


def extract_pdf_text_with_metadata(
    pdf_stream: BinaryIO,
) -> tuple[str, bool, list[str]]:
    """Extract text from a PDF stream, falling back to OCR for scanned pages if needed.

    Returns:
        tuple[str, bool, list[str]]:
            - Combined extracted statement text.
            - Boolean flag indicating whether OCR fallback was utilized.
            - List of warnings (e.g., OCR notices, low text volume).
    """
    page_texts, scanned_indices = extract_pdf_pages_text(pdf_stream)
    used_ocr = False
    warnings: list[str] = []

    # Case A: Direct extraction succeeded on all pages
    if not scanned_indices:
        combined = "\n".join(page_texts)
        if combined.strip():
            return combined, False, []

    # Case B: Some or all pages are scanned/image-only
    if scanned_indices:
        logger.info(
            "Scanned/image-only pages detected (%s of %s pages). Evaluating OCR fallback...",
            len(scanned_indices),
            len(page_texts),
        )

        if settings.ocr_enabled and is_ocr_available():
            used_ocr = True
            ocr_results, ocr_warnings = ocr_pdf_pages(
                pdf_stream, page_indices=scanned_indices
            )
            warnings.extend(ocr_warnings)
            for idx, text in ocr_results.items():
                page_texts[idx] = text
        else:
            if not any(t.strip() for t in page_texts):
                raise ValueError(
                    "No extractable text found (scanned or image-only PDF). "
                    "Tesseract OCR is not installed or configured. "
                    "Please install Tesseract-OCR and verify TESSERACT_CMD to enable scanned statement processing."
                )
            warnings.append(
                f"Pages {', '.join(str(i + 1) for i in scanned_indices)} contain scanned images. "
                "Tesseract OCR was unavailable; only embedded text was extracted."
            )

    combined = "\n".join(page_texts).strip()
    if not combined:
        raise ValueError(
            "No extractable text found in PDF (scanned/image-only or unsupported format)."
        )

    return combined, used_ocr, warnings


def extract_pdf_text(pdf_stream: BinaryIO) -> str:
    """Extract text directly or via OCR fallback (backward compatible helper)."""
    text, _, _ = extract_pdf_text_with_metadata(pdf_stream)
    return text


def detect_provider(text: str) -> str | None:
    """Detect whether text represents Google Pay, PhonePe, or unsupported provider."""
    for parser in PARSERS:
        if parser.can_parse(text):
            return parser.provider_name
    return None


def parse_statement_text(text: str, provider: str | None = None) -> ParseResult:
    """Parse text using the requested or detected provider parser."""
    if provider and provider.lower() not in {"auto", "all", "none", ""}:
        target = provider.lower().strip()
        matched = next((p for p in PARSERS if p.provider_name.lower() == target), None)
        if matched is None:
            raise ValueError(f"Unknown or unsupported statement provider: '{provider}'")
        return matched.parse(text)

    for parser in PARSERS:
        if parser.can_parse(text):
            return parser.parse(text)
    raise ValueError(
        "Unsupported statement format. Supported providers: Google Pay, PhonePe."
    )


def parse_pdf(pdf_stream: BinaryIO, provider: str | None = None) -> ParseResult:
    """Full PDF parsing pipeline: text extraction / OCR fallback -> provider detection/selection -> parse."""
    text, used_ocr, warnings = extract_pdf_text_with_metadata(pdf_stream)
    result = parse_statement_text(text, provider=provider)
    if used_ocr:
        result.warnings.append("Statement processed using OCR fallback engine.")
    if warnings:
        result.warnings.extend(warnings)
    return result


def preview_pdf(pdf_stream: BinaryIO, provider: str | None = None) -> dict[str, Any]:
    """Inspect and preview a statement PDF without persisting to database."""
    from backend.services.ml_service import classify_merchant
    text, used_ocr, warnings = extract_pdf_text_with_metadata(pdf_stream)
    detected = detect_provider(text)
    result = parse_statement_text(text, provider=provider)
    txns = result.transactions
    min_date = min((t.txn_date for t in txns), default=None)
    max_date = max((t.txn_date for t in txns), default=None)
    all_warnings = list(result.warnings)
    if used_ocr:
        all_warnings.append("Statement processed using OCR fallback engine.")
    all_warnings.extend(warnings)

    all_txns_dicts = []
    for t in txns:
        cat, _ = classify_merchant(t.merchant, direction=t.direction)
        all_txns_dicts.append(
            {
                "txn_date": t.txn_date,
                "txn_time": t.txn_time,
                "merchant": t.merchant,
                "amount": t.amount,
                "direction": t.direction,
                "category": cat or "Uncategorized",
                "upi_reference": t.upi_reference,
                "source_provider": result.provider,
            }
        )

    return {
        "provider": result.provider,
        "detected_provider": detected,
        "total_extracted": len(txns),
        "transaction_count": len(txns),
        "invalid_count": result.invalid,
        "skipped_count": result.skipped,
        "used_ocr": used_ocr,
        "date_range": {"start": min_date, "end": max_date},
        "transactions": all_txns_dicts,
        "sample_transactions": all_txns_dicts[:6],
        "warnings": all_warnings,
    }
