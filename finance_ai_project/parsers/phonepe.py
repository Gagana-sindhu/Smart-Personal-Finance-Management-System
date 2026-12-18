"""PhonePe statement parser with multi-page, decimal, masked account, and reference support."""

from __future__ import annotations

import re
from datetime import datetime

from parsers.base import StatementParser, is_summary_line, parse_amount
from parsers.normalize import ParseResult, ParsedTransaction

PP_DATE_RE = re.compile(r"^([A-Za-z]{3}\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]{3},?\s+\d{4})$")
PP_TIME_RE = re.compile(r"^\d{1,2}[\:\.ࡉ\s\-\:]+\d{2}(?::\d{2})?\s*(?:am|pm)$", re.I)
TXN_ID_RE = re.compile(r"Transaction\s+ID\s*[:\-]?\s*([A-Za-z0-9]+)", re.I)
UTR_RE = re.compile(r"UTR(?:\s+No\.?|\s+Number)?\s*[:\-]?\s*([A-Za-z0-9]+)", re.I)
RECHARGE_RE = re.compile(r"(?:recharge\s+(?:of|for)|mobile\s+recharge(?:\s+for)?)\s*[:\-]?\s*([0-9]{10})", re.I)


class PhonePeParser(StatementParser):
    provider_name = "phonepe"

    def can_parse(self, text: str) -> bool:
        lower = text.lower()
        return "phonepe" in lower or (
            "transaction statement for" in lower and "debit" in lower and "credit" in lower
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

            date_match = PP_DATE_RE.match(line)
            if not date_match:
                i += 1
                continue

            date_raw = date_match.group(1).replace(",", "")
            txn_time: str | None = None
            i += 1
            if i >= len(lines):
                invalid += 1
                break
            if PP_TIME_RE.match(lines[i]):
                txn_time = lines[i]
                i += 1

            if i >= len(lines):
                invalid += 1
                break

            direction_token = lines[i].strip().upper()
            if direction_token not in {"DEBIT", "CREDIT"}:
                invalid += 1
                i += 1
                continue
            direction = "debit" if direction_token == "DEBIT" else "credit"
            i += 1

            if i >= len(lines):
                invalid += 1
                break
            amount_val = parse_amount(lines[i])
            if amount_val is None:
                invalid += 1
                i += 1
                continue
            i += 1

            detail_lines: list[str] = []
            txn_id: str | None = None
            utr_num: str | None = None
            recharge_num: str | None = None

            while i < len(lines):
                cur = lines[i]
                if PP_DATE_RE.match(cur):
                    break
                if cur.startswith("Page ") or "phonepe.com" in cur.lower():
                    i += 1
                    continue
                if is_summary_line(cur):
                    i += 1
                    continue

                tid = TXN_ID_RE.search(cur)
                if tid and not txn_id:
                    txn_id = tid.group(1)

                utr = UTR_RE.search(cur)
                if utr and not utr_num:
                    utr_num = utr.group(1)

                rech = RECHARGE_RE.search(cur)
                if rech and not recharge_num:
                    recharge_num = rech.group(1)

                if cur.lower() in {"date", "transaction details", "type", "amount"}:
                    i += 1
                    continue
                detail_lines.append(cur)
                i += 1

            joined = " ".join(detail_lines)
            lower = joined.lower()

            # Identify reference identifier
            upi_ref = txn_id or utr_num or recharge_num

            # Extract merchant/beneficiary
            merchant = joined
            if "paid to" in lower:
                merchant = re.split(r"paid\s+to\s+", joined, flags=re.I, maxsplit=1)[-1]
            elif "received from" in lower:
                merchant = re.split(r"received\s+from\s+", joined, flags=re.I, maxsplit=1)[-1]
            elif "transfer to" in lower:
                merchant = re.split(r"transfer\s+to\s+", joined, flags=re.I, maxsplit=1)[-1]
            elif "recharge of" in lower and recharge_num:
                merchant = f"Mobile Recharge {recharge_num}"

            # Strip trailing metadata clauses
            merchant = re.split(
                r"Transaction\s+ID|UTR\s+No|UTR\s+Number|Paid\s+by|Debited\s+from|Credited\s+to|Charged\s+to",
                merchant,
                flags=re.I,
            )[0]
            merchant = re.sub(r"\s+", " ", merchant).strip()

            # Handle blank merchant, masked account numbers, or emojis
            if not merchant:
                masked_match = re.search(r"(?:[xX]{4,}\d{2,4}|A/c\s*(?:No\.?)?\s*\S+)", joined)
                if recharge_num:
                    merchant = f"Mobile Recharge {recharge_num}"
                elif masked_match:
                    merchant = f"Account {masked_match.group(0)}"
                elif direction == "credit":
                    merchant = "Received Funds"
                else:
                    merchant = "PhonePe Transfer"

            try:
                parsed_date = datetime.strptime(date_raw, "%b %d %Y").date().isoformat()
            except ValueError:
                try:
                    parsed_date = datetime.strptime(date_raw, "%d %b %Y").date().isoformat()
                except ValueError:
                    invalid += 1
                    continue

            if "failed" in lower or " reversed" in lower:
                skipped += 1
                continue

            metadata = {"provider": self.provider_name}
            if txn_id:
                metadata["transaction_id"] = txn_id
            if utr_num:
                metadata["utr"] = utr_num
            if recharge_num:
                metadata["recharge_number"] = recharge_num

            transactions.append(
                ParsedTransaction(
                    txn_date=parsed_date,
                    txn_time=txn_time,
                    merchant=merchant,
                    amount=amount_val,
                    direction=direction,
                    upi_reference=upi_ref,
                    raw_metadata=metadata,
                )
            )

        return ParseResult(
            provider=self.provider_name,
            transactions=transactions,
            skipped=skipped,
            invalid=invalid,
            warnings=warnings,
        )
