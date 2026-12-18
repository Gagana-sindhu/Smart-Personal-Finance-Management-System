from __future__ import annotations

from backend.services.ml_service import apply_keyword_rules, classify_merchant
from config.categories import UNCATEGORIZED
from config.merchant_rules import normalize_merchant_name


def test_keyword_rules_for_known_merchants():
    assert apply_keyword_rules("Paid to Swiggy") == "Food"
    assert apply_keyword_rules("ZEPTO MARKETPLACE PRIVATE LIMITED") == "Groceries"
    assert apply_keyword_rules("Jai Sriram Filling Station") == "Fuel"
    assert apply_keyword_rules("Mobile recharged 9999999999") == "Recharge"


def test_normalize_strips_paid_to_prefix():
    assert normalize_merchant_name("Paid to Swiggy") == "Swiggy"


def test_unknown_person_name_skips_keyword_rules():
    assert apply_keyword_rules("KETHAVATH LAKMA NAIK") is None
    category, conf = classify_merchant("KETHAVATH LAKMA NAIK")
    assert category != "Food"
    if conf is not None and conf < 0.35:
        assert category == UNCATEGORIZED
