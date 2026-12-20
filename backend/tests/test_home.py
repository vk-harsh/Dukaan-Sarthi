"""Home and Hisaab numbers must match the bills: fair comparison, no cancelled bills or returned items, no gaps, no profit for staff."""

from datetime import datetime, timedelta

import pytest

from bi_engine.home_summary import hisaab, home_summary
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.returns import ReturnService
from tests.test_connected_core import _matches, _ok, api, shop  # noqa: F401  (pytest fixtures)

NOW = datetime(2026, 7, 18, 16, 30)  # a Saturday


@pytest.fixture
def seeded(shop):  # noqa: F811
    """`bill(when, amount)` saves a real bill and moves it to `when`."""
    shop.rice = shop.inv.create_product({"product_name": "Rice", "category": "Grocery", "cost_price": 60, "opening_stock": 1000})["id"]
    shop.soap = shop.inv.create_product({"product_name": "Soap", "opening_stock": 1000})["id"]

    def bill(when, amount, pid=None, **kw):
        inv = shop.sell(pid or shop.rice, 1, price=amount, **kw)["invoice_no"]
        shop.store.conn.execute(
            "UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (when.date().isoformat(), when.timestamp(), inv)
        )
        return inv

    def report(days=30, profit=True):
        LiveAnalytics(shop.duck, shop.store).rebuild()
        return hisaab(shop.ops, shop.duck, days, include_profit=profit, now=NOW)

    shop.bill, shop.report = bill, report
    return shop


def test_home_compares_with_the_same_weekday_up_to_the_same_time(seeded):
    seeded.bill(NOW.replace(hour=10), 500)
    seeded.ops.cancel_bill(seeded.bill(NOW.replace(hour=11), 999), "galat")
    last_week = NOW - timedelta(days=7)
    seeded.bill(last_week.replace(hour=16, minute=29), 300)
    seeded.bill(last_week.replace(hour=19), 4000)  # the evening has not happened yet today

    home = home_summary(seeded.ops, NOW)
    assert (home["sales"], home["bills"]) == (500.0, 1)
    assert (home["last_week_sales"], home["last_week_date"]) == (300.0, "2026-07-11")
    assert [d["total"] for d in home["last_7_days"]] == [0, 0, 0, 0, 0, 0, 500.0]


def test_home_tells_no_bills_last_week_apart_from_none_by_this_hour(seeded):
    assert home_summary(seeded.ops, NOW)["last_week_sales"] is None
    seeded.bill((NOW - timedelta(days=7)).replace(hour=20), 100)
    assert home_summary(seeded.ops, NOW)["last_week_sales"] == 0.0


def test_hisaab_fills_empty_days_and_compares_equal_periods(seeded):
    seeded.bill(NOW - timedelta(days=2), 200)
    assert seeded.report(7)["previous_total"] is None
    seeded.bill(NOW - timedelta(days=7, hours=1), 50)
    seeded.bill(NOW - timedelta(days=7) + timedelta(hours=1), 700)  # later in the day than now

    h = seeded.report(7)
    assert (h["from_date"], h["to_date"]) == ("2026-07-12", "2026-07-18")
    assert [d["total"] for d in h["by_day"]] == [0, 0, 0, 0, 200.0, 0, 0]
    assert (h["total"], h["bills"], h["previous_total"]) == (200.0, 1, 50.0)


def test_hisaab_hours_are_local_and_averaged_over_days_the_shop_was_open(seeded):
    seeded.bill(NOW.replace(hour=9, minute=59), 100)
    seeded.bill(NOW.replace(hour=10, minute=0), 10)
    assert seeded.report()["by_hour"] == [
        {"weekday": 5, "hour": 9, "total": 100.0},  # open for one Saturday, so not divided by the month's four
        {"weekday": 5, "hour": 10, "total": 10.0},
    ]
    seeded.bill((NOW - timedelta(days=7)).replace(hour=9), 300)
    assert seeded.report()["by_hour"][0] == {"weekday": 5, "hour": 9, "total": 200.0}


def test_hisaab_splits_part_paid_bills_and_ranks_products(seeded):
    seeded.bill(NOW, 100, customer_name="Ramesh", amount_paid=30, payment_mode="upi")
    seeded.bill(NOW, 80, customer_name="Sita", payment_mode="udhaar")
    seeded.bill(NOW, 40, customer_name="Sita", payment_mode="udhaar", amount_paid=15)
    seeded.bill(NOW, 50, pid=seeded.soap)
    h = seeded.report()
    assert h["by_payment"] == [
        {"name": "udhaar", "total": 175.0}, {"name": "cash", "total": 65.0}, {"name": "upi", "total": 30.0},
    ]
    assert sum(p["total"] for p in h["by_payment"]) == h["total"] == 270.0
    assert h["top_products"] == [
        {"product_name": "Rice", "quantity": 3.0, "total": 220.0}, {"product_name": "Soap", "quantity": 1.0, "total": 50.0},
    ]
    assert h["by_category"] == [{"name": "Grocery", "total": 220.0}, {"name": "Other", "total": 50.0}]


def test_profit_says_how_much_of_sales_it_covers(seeded):
    seeded.bill(NOW, 50, pid=seeded.soap)
    h = seeded.report()
    assert (h["profit"], h["profit_covers_pct"]) == (None, 0.0)  # no cost price known: no made-up number
    seeded.bill(NOW, 150)
    h = seeded.report()
    assert (h["profit"], h["profit_covers_pct"]) == (90.0, 75.0)
    assert not {"profit", "profit_covers_pct"} & set(seeded.report(profit=False))


def test_returned_items_lower_every_figure_and_the_totals_agree(seeded):
    def take_back(invoice_no, qty):
        ReturnService(seeded.ops).commit(invoice_no, [{"line_no": 0, "quantity": qty}], reason="kharab", confirmed=True)

    last_week = (NOW - timedelta(days=7)).replace(hour=9)
    before = NOW - timedelta(days=30)
    take_back(seeded.bill(last_week, 400), 0.25)
    take_back(seeded.bill(before, 100), 0.5)
    seeded.bill(NOW, 100)
    take_back(seeded.bill(NOW.replace(hour=10), 200), 1)  # everything came back
    credit = seeded.bill(NOW.replace(hour=11), 500, customer_name="Ramesh", payment_mode="upi", amount_paid=300)
    take_back(credit, 0.2)  # 100 of the 200 still owed
    take_back(credit, 0.4)  # the other 100 owed, then 100 of the UPI money

    home = home_summary(seeded.ops, NOW)
    assert (home["sales"], home["last_week_sales"]) == (300.0, 300.0)
    h = seeded.report()
    assert (h["total"], h["previous_total"]) == (600.0, 50.0)
    assert h["by_payment"] == [{"name": "cash", "total": 400.0}, {"name": "upi", "total": 200.0}]
    assert {(c["hour"], c["total"]) for c in h["by_hour"]} == {(9, 60.0), (11, 40.0), (16, 20.0)}  # five Saturdays
    assert h["top_products"] == [{"product_name": "Rice", "quantity": 2.15, "total": 600.0}]
    assert (h["profit"], h["profit_covers_pct"]) == (600 - 60 * 2.15, 100.0)
    for part in ("by_day", "by_payment", "by_category", "top_products"):
        assert sum(row["total"] for row in h[part]) == h["total"], part


def test_home_routes_match_the_contract_and_hide_profit_from_staff(api):  # noqa: F811
    _matches("HomeSummary", _body(api, "/api/home"))
    empty = _body(api, "/api/hisaab")
    _matches("Hisaab", empty)
    assert empty["total"] == 0 and len(empty["by_day"]) == 30 and empty["top_products"] == []

    pid = _ok(api.post("/api/products", json={"product_name": "Ghee", "unit_price": 600, "cost_price": 500, "opening_stock": 5, "reorder_level": 5}))["product"]["id"]
    item = {"product_id": pid, "product_name": "Ghee", "quantity": 1, "unit_price": 600}
    saved = _ok(api.post("/api/bills/commit", json={"customer_name": "Walk-in", "payment_mode": "cash", "confirmed": True, "items": [item]}))

    home = _body(api, "/api/home")
    assert (home["sales"], home["bills"], home["cash_in_drawer"], home["low_stock_count"]) == (600.0, 1, 600.0, 1)
    _matches("DayTotal", home["last_7_days"][0])
    owner = _body(api, "/api/hisaab?days=7")
    _matches("Hisaab", owner)
    assert (owner["profit"], owner["profit_covers_pct"]) == (100.0, 100.0)
    for name, key in (("DayTotal", "by_day"), ("HourTotal", "by_hour"), ("ProductTotal", "top_products"),
                      ("NamedTotal", "by_category"), ("NamedTotal", "by_payment")):
        _matches(name, owner[key][0])

    _ok(api.post("/api/auth/role", json={"role": "staff"}))
    staff = api.get("/api/hisaab")
    _matches("Hisaab", {k: v for k, v in _ok(staff).items() if k != "success"})
    assert "profit" not in staff.text
    assert api.get("/api/hisaab?days=0").status_code == 422

    _ok(api.post("/api/auth/role", json={"role": "owner", "pin": "5555"}))
    _ok(api.post(f"/api/bills/{saved['invoice_no']}/cancel", json={"reason": "galat"}))
    assert _body(api, "/api/home")["sales"] == 0.0
    assert _body(api, "/api/hisaab")["top_products"] == []


def _body(client, path):
    return {k: v for k, v in _ok(client.get(path)).items() if k != "success"}
