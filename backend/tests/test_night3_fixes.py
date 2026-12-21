"""Night 3 regression tests: voice language routing, cheat sheet verification, and receipt localization."""

from __future__ import annotations

import pytest

from bi_engine.hinglish_lexicon import ENGLISH_COMMAND_CATEGORIES
from bi_engine.intent_router import route_utterance
from bi_engine.op_store import OperationalStore
from bi_engine.shop_ops import ShopOperationsService


@pytest.mark.parametrize(
    ("phrase", "expected_target"),
    [
        ("english karo", "lang.en"),
        ("english mein dikhao", "lang.en"),
        ("switch to english", "lang.en"),
        ("change language to english", "lang.en"),
        ("hindi karo", "lang.hi"),
        ("hindi mein dikhao", "lang.hi"),
        ("switch to hindi", "lang.hi"),
        ("change language to hindi", "lang.hi"),
        ("hinglish karo", "lang.hinglish"),
        ("hinglish mein dikhao", "lang.hinglish"),
        ("switch to hinglish", "lang.hinglish"),
        ("change language to hinglish", "lang.hinglish"),
    ],
)
def test_voice_language_routing_all_variants(phrase: str, expected_target: str):
    routed = route_utterance(phrase)
    assert routed["intent_type"] == "CONTROL"
    assert routed["sub_intent"] == "set_ui_lang"
    assert routed["ui_plan"][0]["target_id"] == expected_target


def test_every_english_command_example_is_actually_understood():
    for group in ENGLISH_COMMAND_CATEGORIES:
        for phrase in group["commands"]:
            routed = route_utterance(phrase)
            assert routed.get("intent_type") not in (None, "", "UNKNOWN", "FALLBACK"), (
                f"Cheat-sheet command not recognized: {phrase!r} -> {routed}"
            )
            assert routed.get("sub_intent") not in (None, "", "unknown", "fallback"), (
                f"Cheat-sheet command fell back: {phrase!r} -> {routed}"
            )


def test_receipt_print_optional_lang_preserves_defaults_and_totals(tmp_path):
    store = OperationalStore(db_path=str(tmp_path / "shop.db"))
    ops = ShopOperationsService(store)
    bill = ops.commit_bill(
        customer_name="Meera Verma",
        items=[{"product_name": "Aata 5kg", "quantity": 2, "unit_price": 240.0, "gst_rate": 5.0}],
        payment_mode="udhaar",
        amount_paid=100.0,
        gst_inclusive=True,
        confirmed=True,
    )
    inv = bill["invoice_no"]

    default_html = ops.render_bill_print(inv, layout="a4")
    en_html = ops.render_bill_print(inv, layout="a4", lang="en")
    hi_html = ops.render_bill_print(inv, layout="a4", lang="hi")

    # Default (omitted lang) preserves original Hinglish label
    assert "Udhaar:" in default_html
    assert "Total:" in default_html
    assert inv in default_html
    assert "Meera Verma" in default_html
    assert "Aata 5kg" in default_html

    # English uses plain English labels and same invoice/total
    assert "Credit due:" in en_html
    assert "Total:" in en_html
    assert "DUPLICATE" in en_html
    assert inv in en_html

    # Hindi uses Devanagari labels and keeps bundled Devanagari font stack + same invoice/total
    assert "कुल:" in hi_html
    assert "बिल सं.:" in hi_html
    assert "उधार बाकी:" in hi_html
    assert "डुप्लिकेट" in hi_html
    assert "Noto Sans Devanagari" in hi_html
    assert inv in hi_html
    assert "Meera Verma" in hi_html
