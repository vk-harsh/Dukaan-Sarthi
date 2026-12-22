"""Regression cases for the consolidated offline release. All shops are disposable."""
from datetime import datetime

import numpy as np
import pytest

from bi_engine import forecast_eval as fe
from test_night10_language import shops, talk
from test_night10_ledger import shop


@pytest.mark.parametrize("query,name,amount", [
    ("फ़ारूक़ ने सात सौ पचास रुपये दे दिए", "Farooq", 750),
    ("सुनील कुमार ने पूरे दो हज़ार लौटा दिए", "Sunil Kumar", 2000),
    ("मोहन लाल ने छह सौ दिए", "Mohan Lal", 600),
    ("लक्ष्मी आज एक सौ चालीस देकर गई", "Lakshmi", 140),
    ("फ़ारूक़ भाई ने UPI से 380 भेजे", "Farooq", 380),
    ("रेखा जैन दो सौ रुपये देकर गई", "Rekha Jain", 200),
])
def test_confirm_existing_customer(shops, query, name, amount):
    form, first = talk(shops, "base", query)
    assert not form.khata and first["sub_intent"] == "clarify_customer"
    form, _ = talk(shops, "base", query, "पुराना खाता")
    assert (form.khata["customer"], form.khata["amount"], form.khata["entry_type"]) == (name, amount, "credit")


def test_correction_before_customer_choice(shops):
    query = "लक्ष्मी को आठ सौ उधार लिखो"
    form, _ = talk(shops, "base", query, "नहीं, 350", "उधार नहीं, जमा", "पुराना खाता")
    assert (form.khata["customer"], form.khata["amount"], form.khata["entry_type"]) == ("Lakshmi", 350, "credit")
    form, _ = talk(shops, "two_meenas", "मीना के 450 उधार लिखो", "पुराना खाता")
    assert not form.khata
    form, _ = talk(shops, "two_meenas", "मीना के 450 उधार लिखो", "विकल्प दो")
    assert form.khata["customer"] == "Meena Sharma" and form.khata["amount"] == 450


def test_today_and_ambiguous_kal(shops):
    for text in ("आज का हिसाब", "aaj ka hisaab"):
        _, result = talk(shops, "base", text)
        assert result["sub_intent"] == "get_today_summary"
    _, result = talk(shops, "base", "कल का हिसाब")
    assert len(result["clarification_options"]) == 2
    _, result = talk(shops, "base", "आज का मुनाफा")
    assert result["sub_intent"] == "get_owner_profit"
    assert result["result_data"]["days"] == 1


def test_unclosed_day_and_reset(shop):
    shop.set_opening(50000)
    shop.entry("out", 1500, "other")
    shop.entry("in", 6000, "other", "upi")
    shop.app.clock.set(datetime(2026, 5, 15, 12))
    ops = shop.app.main.shop_ops
    assert ops.daybook_status()["opening"] == 0
    assert ops.daybook_summary()["estimated_opening"] == 485
    shop.set_opening(0)
    shop.app.clock.set(datetime(2026, 5, 16, 12))
    assert ops.daybook_status()["opening"] == 0


def test_year_boundary_and_bad_input(shop):
    shop.app.clock.set(datetime(2027, 3, 31, 21))
    shop.close(0)
    product = shop.product("Salt", 1200, 10000)
    invoice, _ = shop.sell([(product, 1000, 1200)])
    assert invoice.startswith("DS-2728-")
    shop.app.post("/api/bills/commit", dict(items=[dict(product_id=product, unit_price=12)], confirmed=True), status=400)
    for amount in (None, "", "NaN", True):
        shop.app.post("/api/daybook/entry", dict(direction="out", amount=amount, confirmed=True), status=400)


def test_owner_lookup_and_price_replay(shop):
    product = shop.product("Tea", 5000, 20000)
    item = dict(product_id=product, quantity=3, unit_cost=30, unit_price=50, mrp=60)
    buy = dict(supplier_name="Milk Shop", items=[item], idempotency_key="buy-test", confirmed=True)
    purchase = shop.app.post("/api/purchases", buy)["purchase"]
    assert shop.app.post("/api/purchases", buy)["purchase"]["idempotent_replay"]
    for field in ("unit_price", "mrp"):
        changed = dict(item, **{field: item[field]+1})
        shop.app.post("/api/purchases", dict(buy, items=[changed]), status=409)
    shop.app.post(f"/api/suppliers/{purchase['supplier_id']}/payments",
                  dict(amount=40, confirmed=True, idempotency_key="paid-test"))
    other = shop.app.post("/api/suppliers", {"name": "Other Shop"})["supplier"]
    shop.app.post(f"/api/suppliers/{other['id']}/payments",
                  dict(amount=40, confirmed=True, idempotency_key="paid-test"), status=409)
    inv, _ = shop.sell([(product, 1000, 5000)])
    shop.give_back(inv, [(0, 1000)], key="refund-test")
    shop.app.restart()
    for kind, key, amount in [("purchase", "buy-test", 90), ("supplier_payment", "paid-test", 40),
                              ("refund", "refund-test", 50)]:
        args = dict(kind=kind, key=key, role="owner", scope=shop.app.main._scope)
        result = shop.app.get("/api/saves/lookup", **args)
        assert result["found"] and result["amount"] == amount and result["reference"]
        assert not shop.app.get("/api/saves/lookup", **dict(args, key="other-key"))["found"]
        assert shop.app.http.get("/api/saves/lookup", params=dict(args, scope="old")).status_code == 409


@pytest.mark.parametrize("text", ["300 udhaar likho", "Sunil Kumar ko 15 kilo cheeni udhaar",
                                  "teen kilo aloo aur do Lux daalo"])
def test_incomplete_requests_do_not_overwrite_a_form(shops, text):
    form, result = talk(shops, "base", text)
    assert not form.khata and not form.bill
    assert result["execution_status"] == "needs_clarification"
    assert not result.get("ui_plan")


def test_calibration_excludes_future_and_uses_both_tails():
    assert fe.residual_band([2]*9) is None
    assert fe.residual_band([-10] + [2]*9) == (-10, 10)
    y = np.tile([10., 20., 30., 40., 50., 100., 110.], 14)
    for h in (1, 7):
        before = fe.evaluate_and_select(y, h)
        other = y.copy()
        other[-before["holdout_days"]:] += 50000
        after = fe.evaluate_and_select(other, h)
        assert before["selected_model"] == after["selected_model"]
        assert before["_residuals"] == after["_residuals"]
        assert before["evaluation"]["mae"] < after["evaluation"]["mae"]
    assert np.allclose(fe.model_robust_weekly(y, 7), y[-7:])
    assert np.all(fe.model_median_28(np.array([0., 0., 0., 800.]), 7) == 0)
