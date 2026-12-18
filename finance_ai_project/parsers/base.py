from __future__ import annotations

import re
from abc import ABC, abstractmethod

from parsers.normalize import ParseResult


class StatementParser(ABC):
    provider_name: str

    @abstractmethod
    def can_parse(self, text: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def parse(self, text: str) -> ParseResult:
        raise NotImplementedError


AMOUNT_RE = re.compile(r"^₹[\d,]+(?:\.\d+)?$")


def parse_amount(line: str) -> float | None:
    line = line.strip()
    if not line:
        return None
    # Strip currency symbols and prefixes (₹, INR, Rs., Rs, $)
    cleaned = re.sub(r"^(?:₹|inr|rs\.?|\$)\s*", "", line, flags=re.I).replace(",", "").strip()
    try:
        val = float(cleaned)
        return val if val > 0 else None
    except ValueError:
        return None


def is_summary_line(line: str) -> bool:
    lower = line.strip().lower()
    if (
        lower.startswith("received from")
        or lower.startswith("sent to")
        or lower.startswith("paid to")
        or lower.startswith("paid by")
    ):
        return False
    if lower in {"sent", "received"}:
        return True
    if re.search(r"^(?:sent|received)\s*(?:[₹\$]|inr|rs\.?)?\s*[\d,]+(?:\.\d+)?$", lower):
        return True
    if "transaction statement period" in lower:
        return True
    if lower.startswith("page ") and " of " in lower:
        return True
    if "system generated statement" in lower:
        return True
    return False
