"""Normalized transaction record from any provider parser."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ParsedTransaction:
    txn_date: str  # ISO date YYYY-MM-DD
    txn_time: str | None
    merchant: str
    amount: float
    direction: str  # debit | credit
    status: str = "completed"
    upi_reference: str | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParseResult:
    provider: str
    transactions: list[ParsedTransaction]
    skipped: int = 0
    invalid: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def imported(self) -> int:
        return len(self.transactions)
