"""Shared expense category definitions and mappings."""

from __future__ import annotations

# Labels supported by the expense prediction model (column order matters for inference).
PREDICTION_CATEGORY_COLUMNS: tuple[str, ...] = (
    "Food",
    "Healthcare",
    "Others",
    "Recharge",
    "Shopping",
    "Transport",
)

# Labels from the trained merchant classifier pipeline + extended system categories.
CLASSIFIER_LABELS: tuple[str, ...] = (
    "Education",
    "Entertainment",
    "Finance",
    "Food",
    "Fuel",
    "Groceries",
    "Healthcare",
    "Personal Transfer",
    "Own Account Transfer",
    "Refund",
    "Recharge",
    "Shopping",
    "Transport",
    "Utilities",
)

# UI / manual entry uses classifier labels (excluding transfers when not applicable).
MANUAL_ENTRY_CATEGORIES: tuple[str, ...] = CLASSIFIER_LABELS + ("Others", "Uncategorized")

# Map classifier (or manual) labels into prediction-model buckets.
CATEGORY_TO_PREDICTION_BUCKET: dict[str, str] = {
    "Food": "Food",
    "Healthcare": "Healthcare",
    "Recharge": "Recharge",
    "Shopping": "Shopping",
    "Transport": "Transport",
    "Fuel": "Transport",
    "Groceries": "Others",
    "Education": "Others",
    "Entertainment": "Others",
    "Finance": "Others",
    "Utilities": "Others",
    "Personal Transfer": "Others",
    "Own Account Transfer": "Others",
    "Refund": "Others",
    "Others": "Others",
    "Uncategorized": "Others",
}

DEFAULT_CATEGORY = "Others"
# Used when ML confidence is below threshold — distinct from explicit "Others" labels.
UNCATEGORIZED = "Uncategorized"

# Debits in these categories are excluded from consumption expense totals.
NON_CONSUMPTION_DEBIT_CATEGORIES: frozenset[str] = frozenset(
    {"Personal Transfer", "Own Account Transfer", "Refund"}
)

# Categories considered non-essential / discretionary for spending guidance.
DISCRETIONARY_CATEGORIES: frozenset[str] = frozenset(
    {"Shopping", "Food", "Entertainment", "Others", "Uncategorized"}
)

# Categories considered essential / nondiscretionary (preserved from reduction suggestions).
ESSENTIAL_CATEGORIES: frozenset[str] = frozenset(
    {"Education", "Healthcare", "Utilities", "Bills & Utilities", "Fuel", "Groceries", "Finance"}
)

