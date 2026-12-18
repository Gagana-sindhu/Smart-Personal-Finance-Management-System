from __future__ import annotations

import re
from datetime import datetime

from parsers.base import StatementParser, is_summary_line, parse_amount
from parsers.normalize import ParseResult, ParsedTransaction

GPAY_DATE_RE = re.compile(r"^(\d{1,2}\s+\w{3},?\s+\d{4})$")
GPAY_TIME_RE = re.compile(r"^\d{1,2}:\d{2}\s*(?:AM|PM)$", re.I)
UPI_ID_RE = re.compile(
    r"(?:UPI\s+Transaction\s+ID|Google\s+Transaction\s+ID|Transaction\s+ID|UPI\s+Ref(?:\s*No)?|UTR(?:\s*No)?|Ref(?:\s*No)?)\s*[:\-]?\s*([A-Za-z0-9_\-]+)",
    re.I,
)


class GooglePayParser(StatementParser):
    provider_name = "google_pay"

    def can_parse(self, text: str) -> bool:
        lower = text.lower()
        return "google pay" in lower or (
            "paid to" in lower and "upi transaction id" in lower and "transaction statement" in lower
        )

    def parse(self, text: str) -> ParseResult:
        lines = [ln.strip() for ln in text.splitlines()]
        transactions: list[ParsedTransaction] = []
        warnings: list[str] = []
        skipped = invalid = 0

        i = 0
        while i < len(lines):
            line = lines[i]
            if not line or is_summary_line(line):
                i += 1
                continue

            date_match = GPAY_DATE_RE.match(line)
            if not date_match:
                i += 1
                continue

            date_raw = date_match.group(1).replace(",", "")
            txn_time = None
            i += 1
            if i < len(lines) and GPAY_TIME_RE.match(lines[i]):
                txn_time = lines[i]
                i += 1

            detail_lines: list[str] = []
            amount_line = None
            amount_val = None
            upi_ref = None
            while i < len(lines):
                cur = lines[i]
                if GPAY_DATE_RE.match(cur):
                    break
                if cur.startswith("Transaction statement") or (
                    cur.startswith("Page ") and " of " in cur
                ) or is_summary_line(cur):
                    i += 1
                    continue
                uid = UPI_ID_RE.search(cur)
                if uid and not upi_ref:
                    upi_ref = uid.group(1).strip()
                amt = parse_amount(cur)
                if amt is not None and amount_line is None:
                    amount_line = cur
                    amount_val = amt
                else:
                    detail_lines.append(cur)
                i += 1

            if amount_line is None or amount_val is None:
                invalid += 1
                continue

            joined = " ".join(detail_lines)
            lower_joined = joined.lower()
            direction = "debit"
            if "received from" in lower_joined:
                direction = "credit"
                parts = re.split(r"received\s+from\s+", joined, flags=re.I, maxsplit=1)
                merchant = parts[-1]
            elif "paid to" in lower_joined:
                direction = "debit"
                parts = re.split(r"paid\s+to\s+", joined, flags=re.I, maxsplit=1)
                merchant = parts[-1]
            else:
                merchant = joined

            # Strip trailing UPI ID and bank metadata from merchant name
            merchant = re.split(
                r"(?:UPI\s+Transaction\s+ID|Google\s+Transaction\s+ID|Transaction\s+ID|UPI\s+Ref(?:\s*No)?|UTR(?:\s*No)?|Ref(?:\s*No)?)",
                merchant,
                flags=re.I,
            )[0]
            merchant = re.split(r"\s+Paid\s+(?:to|by)\s+", merchant, flags=re.I)[0]
            merchant = re.split(r"\s+Deposited\s+to\s+", merchant, flags=re.I)[0]
            merchant = re.split(r"\s+Debited\s+from\s+", merchant, flags=re.I)[0]
            merchant = re.split(r"\s+Credited\s+to\s+", merchant, flags=re.I)[0]
            merchant = re.sub(r"\s+", " ", merchant).strip()
            if not merchant:
                merchant = "Received Funds" if direction == "credit" else "Google Pay Payment"

            try:
                parsed_date = datetime.strptime(date_raw, "%d %b %Y").date().isoformat()
            except ValueError:
                invalid += 1
                continue

            if "failed" in lower_joined:
                skipped += 1
                continue

            transactions.append(
                ParsedTransaction(
                    txn_date=parsed_date,
                    txn_time=txn_time,
                    merchant=merchant,
                    amount=amount_val,
                    direction=direction,
                    upi_reference=upi_ref,
                    raw_metadata={"provider": self.provider_name},
                )
            )

        return ParseResult(
            provider=self.provider_name,
            transactions=transactions,
            skipped=skipped,
            invalid=invalid,
            warnings=warnings,
        )
