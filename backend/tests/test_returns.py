"""Returning some items must put stock, khata, cash and charts right, to the last paisa."""

import random

import pytest

from bi_engine.live_analytics import LiveAnalytics
from bi_engine.returns import ReturnService, share_paise
from bi_engine.sales_forecast import forecast_sales
from test_connected_core import _matches, _ok, api, shop  # noqa: F401  (pytest fixtures)


@pytest.fixture
def ret(shop):  # noqa: F811
    return ReturnService(shop.ops)


def test_cash_bill_part_return(shop, ret):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Kurta", "opening_stock": 10})["id"]
    no = shop.sell(pid, 3)["invoice_no"]
    r = ret.commit(no, [{"line_no": 0, "quantity": 1}], reason="size chhota", confirmed=True)
    assert (r["total"], r["money_back"], r["khata_reduced"]) == (100.0, 100.0, 0.0)
    assert r["return_no"].startswith("CN-") and r["return_no"].endswith("-00001")
    assert (shop.stock(pid), shop.cash()) == (8.0, 200.0)
    assert shop.ops.get_dashboard_summary()["todays_sales"] == 200.0
    assert shop.ops.list_bills()[0]["returned"] == 100.0


def test_damaged_item_is_refunded_but_not_put_back_in_stock(shop, ret):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Cup", "opening_stock": 10})["id"]
    no = shop.sell(pid, 2)["invoice_no"]
    ret.commit(no, [{"line_no": 0, "quantity": 1, "restock": False}], reason="toota", confirmed=True)
    assert (shop.stock(pid), shop.cash()) == (8.0, 100.0)


def test_unpaid_udhaar_is_reduced_before_any_cash_leaves_the_drawer(shop, ret):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Shirt", "opening_stock": 10})["id"]
    no = shop.sell(pid, 5, customer_name="Ramesh", amount_paid=200)["invoice_no"]  # owes 300
    assert ret.preview(no, [{"line_no": 0, "quantity": 2}]) == {"total": 200.0, "khata_reduced": 200.0, "money_back": 0.0}
    ret.commit(no, [{"line_no": 0, "quantity": 2}], reason="x", confirmed=True)
    assert (shop.owed("Ramesh"), shop.cash()) == (100.0, 200.0)
    r = ret.commit(no, [{"line_no": 0, "quantity": 3}], reason="x", confirmed=True)
    assert (r["khata_reduced"], r["money_back"]) == (100.0, 200.0)
    assert (shop.owed("Ramesh"), shop.cash(), shop.stock(pid)) == (0.0, 0.0, 10.0)


def test_udhaar_already_repaid_is_given_back_as_money(shop, ret):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Jeans", "opening_stock": 10})["id"]
    no = shop.sell(pid, 1, customer_name="Sita", payment_mode="udhaar")["invoice_no"]
    shop.ops.add_daybook_entry("in", 100, mode="cash", category="udhaar_received", party_name="Sita", confirmed=True)
    r = ret.commit(no, [{"line_no": 0, "quantity": 1}], reason="x", confirmed=True)
    assert (r["khata_reduced"], r["money_back"]) == (0.0, 100.0)
    assert (shop.owed("Sita"), shop.cash()) == (0.0, 0.0)


def test_store_credit_needs_a_named_customer(shop, ret):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Bag", "opening_stock": 10})["id"]
    anon, named = shop.sell(pid, 1)["invoice_no"], shop.sell(pid, 1, customer_name="Gita")["invoice_no"]
    with pytest.raises(ValueError, match="naam"):
        ret.commit(anon, [{"line_no": 0, "quantity": 1}], "khata", "x", True)
    ret.commit(named, [{"line_no": 0, "quantity": 1}], "khata", "x", True)
    assert shop.owed("Gita") == -100.0


def test_wrong_returns_are_refused_and_change_nothing(shop, ret):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Pen", "opening_stock": 10})["id"]
    no = shop.sell(pid, 2)["invoice_no"]
    one = [{"line_no": 0, "quantity": 1}]
    for kw in (
        {"items": [{"line_no": 0, "quantity": 2.001}]},
        {"items": [{"line_no": 0, "quantity": 0}]},
        {"items": [{"line_no": 7, "quantity": 1}]},
        {"items": one + one},
        {"items": []},
        {"items": one, "refund_mode": "gold"},
        {"items": one, "reason": " "},
        {"items": one, "confirmed": False},
    ):
        with pytest.raises(ValueError):
            ret.commit(no, **{"reason": "x", "confirmed": True, **kw})
    assert (shop.stock(pid), shop.cash(), shop.count("bill_returns")) == (8.0, 200.0, 0)


def test_cancel_and_return_cannot_both_refund_the_same_bill(shop, ret):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Book", "opening_stock": 10})["id"]
    a, b = shop.sell(pid, 2)["invoice_no"], shop.sell(pid, 2)["invoice_no"]
    ret.commit(a, [{"line_no": 0, "quantity": 1}], reason="x", confirmed=True)
    with pytest.raises(ValueError, match="wapas"):
        shop.ops.cancel_bill(a, "x")
    shop.ops.cancel_bill(b, "x")
    with pytest.raises(ValueError, match="cancelled"):
        ret.commit(b, [{"line_no": 0, "quantity": 1}], reason="x", confirmed=True)
    assert (shop.stock(pid), shop.cash()) == (9.0, 100.0)


def test_retry_returns_once_and_failure_returns_nothing(shop, ret, monkeypatch):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Toy", "opening_stock": 10})["id"]
    no = shop.sell(pid, 3)["invoice_no"]
    with monkeypatch.context() as m:
        m.setattr(shop.ops, "post_daybook", lambda *a, **k: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            ret.commit(no, [{"line_no": 0, "quantity": 1}], reason="x", confirmed=True)
    assert (shop.stock(pid), shop.count("bill_returns")) == (7.0, 0)
    for _ in range(2):
        ret.commit(no, [{"line_no": 0, "quantity": 1}], reason="x", confirmed=True, idempotency_key="k")
    assert (shop.stock(pid), shop.cash(), shop.count("bill_returns")) == (8.0, 200.0, 1)


def test_returning_bit_by_bit_always_adds_up_to_the_bill(shop, ret):  # noqa: F811
    rng = random.Random(7)
    live = LiveAnalytics(shop.duck, shop.store)
    for _ in range(40):
        lines = [
            {"product_name": f"L{i}", "quantity": rng.randint(2, 5000) / 1000, "unit_price": rng.randint(1, 99999) / 100,
             "gst_rate": rng.choice([0, 5, 12, 18]), "discount_pct": rng.choice([0, 7.5])}
            for i in range(3)
        ]
        bill = shop.ops.commit_bill("Walk-in", lines, confirmed=True, gst_inclusive=rng.random() < 0.5)
        no = bill["invoice_no"]
        ret.commit(no, [{"line_no": 0, "quantity": lines[0]["quantity"] / 2 + 0.001}], reason="x", confirmed=True)
        live.rebuild()
        net = shop.duck.execute_query("SELECT SUM(total_amount) AS t FROM shop_sales")[0]["t"]
        assert round(net, 2) == round(bill["total"] - ret.get_bill(no)["returned"], 2)
        while left := [(ln["line_no"], round((ln["quantity"] - ln["returned_quantity"]) * 1000)) for ln in ret.get_bill(no)["lines"] if ln["returned_quantity"] < ln["quantity"]]:
            line_no, milli = rng.choice(left)
            ret.commit(no, [{"line_no": line_no, "quantity": rng.randint(1, milli) / 1000 if rng.random() < 0.6 else milli / 1000}], reason="x", confirmed=True)
        assert ret.get_bill(no)["returned"] == bill["total"]
    assert shop.cash() == 0.0
    live.rebuild()
    assert shop.duck.execute_query("SELECT COUNT(*) AS n FROM shop_sales")[0]["n"] == 0


def test_share_paise_rounds_half_up_and_never_overshoots():
    assert share_paise(5, 1, 2) == 3
    assert share_paise(999, 3, 3) == 999
    assert share_paise(100, 0, 3) == 0


def test_charts_show_net_sales_after_a_return(shop, ret):  # noqa: F811
    live = LiveAnalytics(shop.duck, shop.store)
    pid = shop.inv.create_product({"product_name": "Lamp", "cost_price": 60, "opening_stock": 10})["id"]
    no = shop.sell(pid, 4)["invoice_no"]
    live.rebuild()
    ret.commit(no, [{"line_no": 0, "quantity": 1}], reason="x", confirmed=True)
    live.sync(no, [pid])
    row = shop.duck.execute_query("SELECT quantity AS q, total_amount AS t, profit_amount AS p, stock AS s FROM shop_sales")[0]
    assert row == {"q": 3.0, "t": 300.0, "p": 120.0, "s": 7.0}


def test_returned_items_do_not_count_as_demand_or_income(shop, ret):  # noqa: F811
    pid = shop.inv.create_product({"product_name": "Fan", "opening_stock": 50})["id"]
    no = shop.sell(pid, 40)["invoice_no"]
    before = shop.inv.stock_status()["items"][0]
    ret.commit(no, [{"line_no": 0, "quantity": 40}], reason="x", confirmed=True)
    after = shop.inv.stock_status()["items"][0]
    assert before["avg_daily_sales"] > 0 and before["status"] == "low"
    assert (after["avg_daily_sales"], after["status"], after["suggested_order_qty"]) == (0.0, "ok", 0)

    shop.store.conn.execute("UPDATE bills SET business_date = date(business_date, '-1 day')")
    assert forecast_sales(shop.store)["basis_days"] == 0


def test_api_names_roles_and_route_order(api):  # noqa: F811
    product = _ok(api.post("/api/products", json={"product_name": "Saree", "opening_stock": 5}))["product"]
    no = _ok(api.post("/api/bills/commit", json={
        "customer_name": "Rani", "confirmed": True, "items": [{"product_id": product["id"], "product_name": "Saree", "quantity": 2, "unit_price": 900}],
    }))["invoice_no"]
    assert _ok(api.get("/api/bills/catalog"))["items"]  # not swallowed by /api/bills/{invoice_no}
    body = {"items": [{"line_no": 0, "quantity": 1}], "refund_mode": "cash"}
    preview = _ok(api.post(f"/api/bills/{no}/returns/preview", json=body))
    _matches("ReturnAmounts", {k: v for k, v in preview.items() if k != "success"})
    saved = _ok(api.post(f"/api/bills/{no}/returns", json={**body, "reason": "rang alag", "confirmed": True}))["bill_return"]
    _matches("BillReturn", {k: v for k, v in saved.items() if k != "idempotent_replay"})
    detail = _ok(api.get(f"/api/bills/{no}"))["bill"]
    _matches("BillDetail", detail)
    _matches("BillLine", detail["lines"][0])
    _matches("BillReturn", detail["returns"][0])
    assert _ok(api.get("/api/stock/status"))["items"][0]["stock"] == 4.0
    assert api.get("/api/bills/DS-0-0").status_code == 400

    staff = {"X-Dukaan-Session": _ok(api.post("/api/auth/role", json={"role": "staff"}))["session_id"]}
    assert api.post(f"/api/bills/{no}/returns", json={**body, "reason": "x", "confirmed": True}, headers=staff).status_code == 403
    assert api.post(f"/api/bills/{no}/returns/preview", json=body, headers=staff).status_code == 403
