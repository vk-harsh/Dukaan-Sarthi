"""
Night 10: the shop's books recomputed from scratch and compared with what the app stored, returned and printed.

`Book` below is a second, separate implementation in integer paise and thousandths. It must not import the app's money
code. The rules it follows, which are the app's documented ones:

- A bill line is price x quantity x (1 - discount), rounded half up to a paisa; GST on that is rounded half up again. When
  prices include GST the line total is rounded and the taxable part is worked out from it.
- A sale belongs to the business date of the bill. A later return or cancellation is taken off that same day in Reports,
  while the money leaves the drawer on the day it is given back.
- Returning part of a line takes the rounded share of the running total, so the parts add up to the line.
- A return first clears what is still owed for that bill (never more than the customer owes in all). The rest is money.
- Money received against credit is not a sale. Credit is not cash.
- The drawer starts with the saved opening cash, else the count of the last closed day, else zero.
- After a day is closed, new bills and payments go to the next open day.
"""

from __future__ import annotations

import random
import re
from datetime import datetime, timedelta
from fractions import Fraction

import pytest

from night10_clock import App


def half_up(x: Fraction) -> int:
    assert x >= 0
    return (2 * x.numerator + x.denominator) // (2 * x.denominator)


def line_paise(price_p, qty_m, disc=0, gst=0, inclusive=False):
    """(taxable, gst, total)"""
    gross = Fraction(price_p * qty_m, 1000) * Fraction(100 - disc, 100)
    if inclusive:
        total = half_up(gross)
        taxable = half_up(gross * 100 / (100 + gst))
        return taxable, total - taxable, total
    taxable = half_up(gross)
    tax = half_up(Fraction(taxable * gst, 100))
    return taxable, tax, taxable + tax


def rupees(paise):
    return paise / 100


def paise(value):
    out = round(value * 100)
    assert abs(value * 100 - out) < 1e-6, f"{value} is not a whole number of paise"
    return out


class Book:
    def __init__(self):
        self.stock, self.bills, self.money, self.khata = {}, {}, [], {}
        self.opening, self.closed, self.refunds = {}, {}, []
        self.supplier = {}

    def open_day(self, today):
        d = datetime.fromisoformat(today).date()
        while self.closed.get(d.isoformat()) is not None:
            d += timedelta(days=1)
        return d.isoformat()

    def cash_in(self, day, mode, amount):
        if amount:
            self.money.append((day, mode, amount))

    def owe(self, name, amount):
        if amount:
            self.khata[name] = self.khata.get(name, 0) + amount

    def sale(self, inv, day, mode, customer, lines, paid):
        total = sum(x["total"] for x in lines)
        self.bills[inv] = dict(day=day, mode=mode, customer=customer, total=total, paid=paid, credited=0, returned=0,
                               cancelled=False, lines=[dict(x, back=0) for x in lines])
        for x in lines:
            self.stock[x["pid"]] -= x["qty"]
        self.cash_in(day, "cash" if mode == "udhaar" else mode, paid)
        self.owe(customer, total - paid)

    def give_back(self, inv, day, parts, mode, restock=True):
        """Returns (value, taken off credit, money back)."""
        b, value = self.bills[inv], 0
        for n, qty in parts:
            x = b["lines"][n]
            share = lambda q: half_up(Fraction(x["total"] * q, x["qty"]))
            value += share(x["back"] + qty) - share(x["back"])
            x["back"] += qty
            if restock:
                self.stock[x["pid"]] += qty
        owed = max(0, min(b["total"] - b["paid"] - b["credited"], self.khata.get(b["customer"], 0)))
        credit = value if mode == "khata" else min(value, owed)
        self.owe(b["customer"], -credit)
        b["credited"] += credit
        b["returned"] += value
        self.cash_in(day, mode, -(value - credit))
        self.refunds.append((day, value))
        return value, credit, value - credit

    def cancel(self, inv, day):
        b = self.bills[inv]
        assert not b["returned"]
        b["cancelled"] = True
        for x in b["lines"]:
            self.stock[x["pid"]] += x["qty"]
        self.cash_in(day, "cash" if b["mode"] == "udhaar" else b["mode"], -b["paid"])
        self.owe(b["customer"], -(b["total"] - b["paid"]))

    def sales_on(self, day):
        return sum(b["total"] - b["returned"] for b in self.bills.values() if b["day"] == day and not b["cancelled"])

    def moved(self, day, mode="cash"):
        return sum(a for d, m, a in self.money if d == day and m == mode)

    def start_of(self, day):
        if day in self.opening:
            return self.opening[day]
        earlier = [d for d, counted in self.closed.items() if d < day and counted is not None]
        return self.closed[max(earlier)] if earlier else 0

    def drawer(self, day):
        return self.start_of(day) + self.moved(day)


class Shop:
    """Does each thing in the app and in the book."""

    def __init__(self, app: App):
        self.app, self.book, self.n = app, Book(), 0

    def key(self):
        self.n += 1
        return f"n10-{self.n}"

    @property
    def day(self):
        return self.book.open_day(self.app.clock.today())

    def product(self, name, price_p, stock_m, **extra):
        p = self.app.post("/api/products", dict(product_name=name, unit_price=rupees(price_p), opening_stock=stock_m / 1000, **extra))
        self.book.stock[p["product"]["id"]] = stock_m
        return p["product"]["id"]

    def sell(self, lines, mode="cash", customer="Walk-in", paid=None, inclusive=False, key=None):
        """lines: (product id, thousandths, paise, discount %, GST %)"""
        day, items, booked = self.day, [], []
        for pid, qty, price, *rest in lines:
            disc, gst = (rest + [0, 0])[:2]
            taxable, tax, total = line_paise(price, qty, disc, gst, inclusive)
            items.append(dict(product_id=pid, quantity=qty / 1000, unit_price=rupees(price), discount_pct=disc, gst_rate=gst))
            booked.append(dict(pid=pid, qty=qty, total=total, taxable=taxable))
        total = sum(x["total"] for x in booked)
        paid_p = (0 if mode == "udhaar" else total) if paid is None else paid
        body = dict(customer_name=customer, items=items, payment_mode=mode, gst_inclusive=inclusive, confirmed=True,
                    idempotency_key=key or self.key())
        if paid is not None:
            body["amount_paid"] = rupees(paid)
        got = self.app.post("/api/bills/commit", body)
        assert paise(got["total"]) == total and paise(got["amount_paid"]) == paid_p, got
        assert got["business_date"] == day
        self.book.sale(got["invoice_no"], day, mode, customer, booked, paid_p)
        return got["invoice_no"], body

    def entry(self, direction, amount, category, mode="cash", party=""):
        day = self.day
        body = dict(direction=direction, amount=rupees(amount), mode=mode, category=category, party_name=party,
                    confirmed=True, idempotency_key=self.key())
        if category != "udhaar_received" and day != self.app.clock.today():
            body["business_date"] = day
        got = self.app.post("/api/daybook/entry", body)
        assert got["business_date"] == day
        self.book.cash_in(day, mode, amount if direction == "in" else -amount)
        if category == "udhaar_received":
            self.book.owe(party, -amount)
        return body

    def udhaar(self, customer, amount):
        self.app.post("/api/khata/commit", dict(customer=customer, item="Samaan", quantity=1, amount=rupees(amount),
                                                action="udhaar_debit", confirmed=True, idempotency_key=self.key()))
        self.book.owe(customer, amount)

    def give_back(self, inv, parts, mode="cash", restock=True, key=None):
        day = self.day
        items = [dict(line_no=n, quantity=q / 1000, restock=restock) for n, q in parts]
        shown = self.app.post(f"/api/bills/{inv}/returns/preview", dict(items=items, refund_mode=mode))
        body = dict(items=items, refund_mode=mode, reason="kharab", confirmed=True, idempotency_key=key or self.key())
        got = self.app.post(f"/api/bills/{inv}/returns", body)["bill_return"]
        value, credit, money = self.book.give_back(inv, day, parts, mode, restock)
        for answer in (shown, got):
            assert (paise(answer["total"]), paise(answer["khata_reduced"]), paise(answer["money_back"])) == (value, credit, money)
        assert got["business_date"] == day
        return body

    def cancel(self, inv):
        day = self.day
        self.app.post(f"/api/bills/{inv}/cancel", dict(reason="galat bill"))
        self.book.cancel(inv, day)

    def set_opening(self, amount, day=None):
        day = day or self.app.clock.today()
        self.app.post("/api/daybook/opening", dict(opening_balance=rupees(amount), business_date=day))
        self.book.opening[day] = amount

    def close(self, counted, day=None):
        day = day or self.app.clock.today()
        expected, start = self.book.drawer(day), self.book.start_of(day)
        got = self.app.post("/api/daybook/close", dict(counted_cash=rupees(counted), business_date=day))
        assert (paise(got["expected_cash"]), paise(got["difference"])) == (expected, counted - expected)
        self.book.opening[day], self.book.closed[day] = start, counted

    def reconcile(self, days=60):
        app, book, today = self.app, self.book, self.app.clock.today()

        # What is stored.
        stored = {r["id"]: r["stock_milli"] for r in app.rows("SELECT id, stock_milli FROM products")}
        assert stored == book.stock
        for r in app.rows("SELECT product_id, SUM(delta_milli) AS d FROM stock_movements GROUP BY product_id"):
            assert r["d"] == book.stock[r["product_id"]]
        assert app.rows("SELECT COUNT(*) AS n FROM bills")[0]["n"] == len(book.bills)
        for r in app.rows("SELECT * FROM bills"):
            b = book.bills[r["invoice_no"]]
            assert (r["business_date"], r["total_paise"], r["paid_paise"], r["returned_paise"], bool(r["is_cancelled"])) == (
                b["day"], b["total"], b["paid"], b["returned"], b["cancelled"])
        ledger = {(r["business_date"], r["mode"]): r["p"] for r in app.rows(
            "SELECT business_date, mode, SUM(CASE direction WHEN 'in' THEN amount_paise ELSE -amount_paise END) AS p "
            "FROM daybook_entries GROUP BY business_date, mode")}
        mine = {}
        for day, mode, amount in book.money:
            mine[day, mode] = mine.get((day, mode), 0) + amount
        assert ledger == mine

        # What the screens are told.
        home = app.get("/api/home")
        assert paise(home["sales"]) == book.sales_on(today)
        assert paise(home["cash_in_drawer"]) == book.drawer(today)
        due = sum(max(0, v) for v in book.khata.values())
        assert paise(home["khata_due"]) == due
        balances = {b["customer"]: paise(b["balance"]) for b in app.get("/api/khata/balances")["balances"]}
        assert {k: v for k, v in balances.items() if v} == {k: v for k, v in book.khata.items() if v}
        for name in book.khata:
            assert paise(app.get("/api/khata/account", customer=name)["balance"]) == book.khata[name]
        report = app.get("/api/hisaab", days=days)
        for d in report["by_day"]:
            assert paise(d["total"]) == book.sales_on(d["business_date"]), d
        assert paise(report["total"]) == sum(paise(d["total"]) for d in report["by_day"])
        assert paise(sum(p["total"] for p in report["by_payment"])) == paise(report["total"])
        if len(report["top_products"]) < 10:
            assert paise(round(sum(p["total"] for p in report["top_products"]), 2)) == paise(report["total"])
        for day in {today, *(d for d, _, _ in book.money)}:
            s = app.get("/api/daybook/summary", business_date=day)
            assert paise(s["opening"]) == book.start_of(day), day
            assert paise(s["expected_cash"]) == book.drawer(day), day
        # Papers in the drawer for the assistant and Home must agree on what is owed.
        aged = app.main.shop_ops.khata_ageing()
        assert paise(aged["total_outstanding"]) == due


@pytest.fixture
def shop(tmp_path, monkeypatch):
    app = App(tmp_path, monkeypatch, datetime(2026, 5, 14, 10, 0))
    yield Shop(app)
    app.close()


def three_sales(shop):
    tea = shop.product("Chai", 5000, 20_000)
    coffee = shop.product("Coffee", 10000, 5_000)
    soap = shop.product("Sabun", 3000, 8_000)
    shop.set_opening(50000)
    tea_bill, _ = shop.sell([(tea, 2000, 5000)])
    shop.sell([(coffee, 1000, 10000)], mode="upi")
    shop.sell([(soap, 1000, 3000)], mode="udhaar", customer="Meena")
    shop.entry("in", 1000, "udhaar_received", party="Meena")
    shop.entry("out", 1500, "expense")
    return tea, coffee, soap, tea_bill


# ---------------------------------------------------------------- 1. one ordinary day, in rupees anyone can add up
def test_one_day_by_hand(shop):
    tea, coffee, soap, _ = three_sales(shop)
    shop.reconcile()
    home, book = shop.app.get("/api/home"), shop.app.get("/api/daybook/summary")
    assert (home["sales"], home["bills"], home["khata_due"], home["cash_in_drawer"]) == (230.0, 3, 20.0, 595.0)
    assert (book["opening"], book["expected_cash"]) == (500.0, 595.0)
    upi = [e for e in book["entries"] if e["mode"] == "upi"]
    assert [(e["direction"], e["amount"]) for e in upi] == [("in", 100.0)]
    stock = {p["id"]: p["stock"] for p in shop.app.get("/api/products")["products"]}
    assert (stock[tea], stock[coffee], stock[soap]) == (18.0, 4.0, 7.0)
    # Money received against credit is not one more sale.
    assert len(shop.app.get("/api/bills")["bills"]) == 3
    pay = {p["name"]: p["total"] for p in shop.app.get("/api/hisaab", days=1)["by_payment"]}
    assert pay == {"cash": 100.0, "upi": 100.0, "udhaar": 30.0}


# ---------------------------------------------------------------- 2. closing the day
def test_close_reopen_and_carry_forward_once(shop):
    three_sales(shop)
    shop.close(59000)  # five rupees short
    again = shop.app.post("/api/daybook/close", dict(counted_cash=590))
    assert again["difference"] == -5.0
    shop.app.post("/api/daybook/close", dict(counted_cash=600), status=400)
    assert len(shop.app.rows("SELECT * FROM daybook_closures")) == 1
    # A bill after closing belongs to tomorrow, and yesterday's count does not move.
    inv, _ = shop.sell([(1, 1000, 5000)])
    assert shop.book.bills[inv]["day"] == "2026-05-15"
    assert shop.app.get("/api/daybook/summary", business_date="2026-05-14")["expected_cash"] == 595.0
    shop.app.clock.set(datetime(2026, 5, 15, 9, 0))
    shop.reconcile()
    assert shop.app.get("/api/home")["cash_in_drawer"] == 590.0 + 50.0
    shop.app.restart()
    shop.reconcile()
    # A wrong count is corrected by reopening with a reason, then the new count is what carries.
    shop.app.post("/api/daybook/reopen", dict(business_date="2026-05-14", reason=" "), status=400)
    shop.app.post("/api/daybook/reopen", dict(business_date="2026-05-14", reason="gaddi phir se gini"))
    shop.book.closed["2026-05-14"] = None
    shop.close(59500, "2026-05-14")
    shop.reconcile()
    assert shop.app.get("/api/home")["cash_in_drawer"] == 595.0 + 50.0


def test_opening_left_out_is_not_the_same_as_zero(shop):
    shop.set_opening(50000)
    shop.close(50000)
    shop.app.clock.set(datetime(2026, 5, 15, 9, 0))
    assert shop.app.get("/api/daybook/status")["opening"] == 500.0  # carried
    left_out = shop.app.post("/api/daybook/close", dict(counted_cash=500, business_date="2026-05-15"))
    assert left_out["difference"] == 0.0
    shop.app.post("/api/daybook/reopen", dict(business_date="2026-05-15", reason="phir se"))
    zero = shop.app.post("/api/daybook/close", dict(counted_cash=0, opening_balance=0, business_date="2026-05-15"))
    assert (zero["expected_cash"], zero["difference"]) == (0.0, 0.0)
    shop.app.clock.set(datetime(2026, 5, 16, 9, 0))
    assert shop.app.get("/api/daybook/status")["opening"] == 0.0


def test_quiet_day_and_a_drawer_that_goes_below_zero(shop):
    shop.close(0)
    assert shop.app.get("/api/home")["sales"] == 0.0
    shop.app.clock.set(datetime(2026, 5, 15, 9, 0))
    shop.entry("out", 12550, "expense")  # paid from the owner's pocket: shown as it is, not hidden as zero
    shop.reconcile()
    assert shop.app.get("/api/home")["cash_in_drawer"] == -125.5


@pytest.mark.parametrize("body", [{}, {"counted_cash": None}, {"counted_cash": -5}, {"counted_cash": 100, "opening_balance": -1}])
def test_a_day_is_not_closed_on_a_missing_or_negative_count(shop, body):
    shop.set_opening(50000)
    shop.app.post("/api/daybook/close", body, status=400)
    assert shop.app.get("/api/daybook/status")["is_closed"] is False


def test_midnight_at_month_end(shop):
    rice = shop.product("Chawal", 6000, 50_000)
    shop.app.clock.set(datetime(2026, 5, 31, 23, 59, 40))
    before, _ = shop.sell([(rice, 1000, 6000)])
    shop.app.clock.set(datetime(2026, 6, 1, 0, 0, 5))
    after, _ = shop.sell([(rice, 2000, 6000)])
    assert (shop.book.bills[before]["day"], shop.book.bills[after]["day"]) == ("2026-05-31", "2026-06-01")
    shop.reconcile()
    days = {d["business_date"]: d["total"] for d in shop.app.get("/api/hisaab", days=2)["by_day"]}
    assert days == {"2026-05-31": 60.0, "2026-06-01": 120.0}


# ---------------------------------------------------------------- 3. giving money back on a later day
def forecast_days(shop):
    from bi_engine.forecast_data import prepare_daily_sales

    s = prepare_daily_sales(shop.app.main.op_store, window_days=28, include_partial_today=True)
    return {d.isoformat(): round(v, 2) for d, v in zip(s.dates, s.net_sales) if v}


def test_refund_on_the_next_day_in_every_report(shop):
    tea, _, _, bill = three_sales(shop)
    shop.close(59500)
    shop.app.clock.set(datetime(2026, 5, 15, 11, 0))
    body = shop.give_back(bill, [(0, 1000)])
    # The same request again (its answer was lost) must not pay twice.
    again = shop.app.post(f"/api/bills/{bill}/returns", body)["bill_return"]
    assert again["idempotent_replay"] is True
    shop.app.post(f"/api/bills/{bill}/returns", dict(body, items=[dict(line_no=0, quantity=2)]), status=409)
    # Only one of the two is left.
    shop.app.post(f"/api/bills/{bill}/returns", dict(body, items=[dict(line_no=0, quantity=2)], idempotency_key="x-more"), status=400)
    shop.reconcile()
    assert shop.book.stock[tea] == 19_000
    assert shop.app.get("/api/home")["cash_in_drawer"] == 595.0 - 50.0
    assert shop.app.get("/api/daybook/summary", business_date="2026-05-14")["expected_cash"] == 595.0
    # Reports take it off the day of the sale; the forecast takes it off the day the money went back.
    days = {d["business_date"]: d["total"] for d in shop.app.get("/api/hisaab", days=2)["by_day"]}
    assert days == {"2026-05-14": 180.0, "2026-05-15": 0.0}
    assert forecast_days(shop) == {"2026-05-14": 230.0, "2026-05-15": -50.0}
    shop.app.restart()
    shop.reconcile()


def test_cancelling_on_a_later_day(shop):
    tea, coffee, _, _ = three_sales(shop)
    upi = next(i for i, b in shop.book.bills.items() if b["mode"] == "upi")
    credit = next(i for i, b in shop.book.bills.items() if b["mode"] == "udhaar")
    shop.app.clock.set(datetime(2026, 5, 16, 11, 0))
    shop.cancel(upi)
    shop.cancel(credit)
    shop.app.post(f"/api/bills/{upi}/cancel", dict(reason="phir se"), status=400)
    shop.app.post(f"/api/bills/{upi}/returns", dict(items=[dict(line_no=0, quantity=1)], reason="x", confirmed=True), status=400)
    shop.reconcile()
    # Ten rupees of the thirty were already paid, so the shop now owes Meena ten.
    assert shop.book.khata["Meena"] == -1000
    assert shop.app.get("/api/home")["khata_due"] == 0.0
    rows = shop.app.rows("SELECT cancel_business_date FROM bills WHERE is_cancelled = 1")
    assert {r["cancel_business_date"] for r in rows} == {"2026-05-16"}
    assert forecast_days(shop) == {"2026-05-14": 230.0, "2026-05-16": -130.0}


def test_an_old_cancellation_without_a_date_is_not_given_one(shop):
    three_sales(shop)
    credit = next(i for i, b in shop.book.bills.items() if b["mode"] == "udhaar")
    shop.cancel(credit)
    with shop.app.main.op_store.transaction() as conn:
        conn.execute("UPDATE bills SET cancelled_at = NULL, cancel_business_date = NULL WHERE invoice_no = ?", (credit,))
    shop.app.restart()
    shop.app.clock.set(datetime(2026, 5, 15, 9, 0))  # the forecast never reads a day that is not over
    assert shop.app.rows("SELECT cancel_business_date AS d FROM bills WHERE invoice_no = ?", credit) == [{"d": None}]
    assert shop.app.get("/api/forecast/sales")["undated_cancellations"] == 1
    shop.reconcile()


# ---------------------------------------------------------------- 4. paise, parts of a kilo, discounts, split payment
@pytest.mark.parametrize("price,qty,disc,gst,inclusive", [
    (3333, 333, 0, 5, False), (9999, 1755, 12.5, 18, True), (105, 500, 0, 0, False), (4999, 250, 33, 12, False), (1, 1, 0, 28, True),
])
def test_rounding_and_returning_in_three_parts(shop, price, qty, disc, gst, inclusive):
    disc = Fraction(disc)
    pid = shop.product("Dal", price, 100_000)
    shop.app.post("/api/products", dict(product_name="Dal ", unit_price=1), status=400)  # same label twice is refused
    inv, _ = shop.sell([(pid, qty, price, float(disc) if disc.denominator > 1 else int(disc), gst)], inclusive=inclusive) \
        if disc.denominator == 1 else sell_exact(shop, pid, qty, price, disc, gst, inclusive)
    total = shop.book.bills[inv]["total"]
    a = qty // 3
    for part in ([a, a, qty - 2 * a] if a else [qty]):
        shop.app.clock.set(datetime.fromtimestamp(shop.app.clock.time()) + timedelta(days=1))
        shop.give_back(inv, [(0, part)])
        shop.reconcile()
    assert shop.book.bills[inv]["returned"] == total
    assert shop.book.stock[pid] == 100_000


def sell_exact(shop, pid, qty, price, disc, gst, inclusive):
    """A discount like 12.5% needs an exact fraction in the book and a decimal in the request."""
    taxable, tax, total = line_paise(price, qty, disc, gst, inclusive)
    body = dict(customer_name="Walk-in", payment_mode="cash", gst_inclusive=inclusive, confirmed=True, idempotency_key=shop.key(),
                items=[dict(product_id=pid, quantity=qty / 1000, unit_price=price / 100, discount_pct=float(disc), gst_rate=gst)])
    got = shop.app.post("/api/bills/commit", body)
    assert paise(got["total"]) == total and paise(got["taxable"]) == taxable
    shop.book.sale(got["invoice_no"], shop.day, "cash", "Walk-in", [dict(pid=pid, qty=qty, total=total, taxable=taxable)], total)
    return got["invoice_no"], body


def test_part_paid_bill_then_more_paid_then_goods_back(shop):
    oil = shop.product("Tel", 15000, 10_000)
    inv, _ = shop.sell([(oil, 2000, 15000)], mode="upi", customer="Ramesh", paid=10000)
    shop.reconcile()
    shop.entry("in", 15000, "udhaar_received", mode="cash", party="Ramesh")
    # 50 is still owed. One bottle back is worth 150: 50 off the khata, 100 in cash.
    shop.give_back(inv, [(0, 1000)])
    assert (shop.book.khata["Ramesh"], shop.book.moved("2026-05-14")) == (0, 5000)
    shop.reconcile()
    shop.give_back(inv, [(0, 1000)], mode="khata", restock=False)
    assert shop.book.khata["Ramesh"] == -15000
    assert shop.book.stock[oil] == 9_000
    shop.reconcile()


def test_credit_is_thirty_days_old_on_day_30_and_overdue_on_day_31(shop):
    shop.udhaar("Asha", 10000)
    shop.app.clock.set(datetime(2026, 5, 20, 10, 0))
    shop.udhaar("Asha", 5000)
    shop.entry("in", 4000, "udhaar_received", party="Asha")  # clears part of the older one first
    ageing = shop.app.main.shop_ops.khata_ageing
    shop.app.clock.set(datetime(2026, 6, 13, 10, 5))  # 30 days after 14 May
    a = ageing()
    assert (a["overdue_30_plus"], a["buckets"]["8_30"], a["total_outstanding"]) == (0.0, 110.0, 110.0)
    shop.app.clock.set(datetime(2026, 6, 14, 10, 5))  # 31 days
    a = ageing()
    assert (a["overdue_30_plus"], a["buckets"]["31_60"], a["buckets"]["8_30"]) == (60.0, 60.0, 50.0)
    assert shop.app.get("/api/khata/balances")["balances"][0]["oldest_due_days"] == 31


def test_receipts_match_the_book_and_printing_changes_nothing(shop):
    _, _, _, bill = three_sales(shop)
    shop.give_back(bill, [(0, 1000)])
    before = [shop.app.rows(f"SELECT * FROM {t}") for t in ("daybook_entries", "stock_movements", "khata_entries", "bill_items")]
    for lang, word in (("en", "Total"), ("hi", "कुल"), ("hinglish", "Total")):
        for _ in range(2):
            r = shop.app.http.get(f"/api/bills/{bill}/print", params={"layout": "a4", "lang": lang})
            text = re.sub(r"<[^>]+>", " ", r.text)
            assert re.search(rf"{word}:\s*Rs 100\.00", text), text
            assert re.search(r"CN-2627-00001:\s*Rs 50\.00", text), text
    after = [shop.app.rows(f"SELECT * FROM {t}") for t in ("daybook_entries", "stock_movements", "khata_entries", "bill_items")]
    assert before == after and len(shop.book.bills) == 3
    shop.reconcile()


def test_staff_never_receive_cost_or_profit(shop):
    pid = shop.product("Ghee", 60000, 5_000, cost_price=511.37)
    shop.sell([(pid, 1000, 60000)])
    assert shop.app.get("/api/hisaab", days=1)["profit"] == 88.63
    shop.app.post("/api/auth/pin", dict(pin="4071"))
    staff = shop.app.post("/api/auth/role", dict(role="staff"))
    shop.app.http.headers["X-Dukaan-Session"] = staff["session_id"]
    for path in ("/api/hisaab", "/api/products", "/api/stock/status", "/api/bills", "/api/home", "/api/home/jobs", "/api/bills/catalog",
                 "/api/insights/business", "/api/demand/products", "/api/dashboard/summary", "/api/ml/alerts/shop_sales",
                 "/api/forecast/evaluate", f"/api/products/{pid}/movements"):
        r = shop.app.http.get(path)
        assert "511.37" not in r.text and "88.63" not in r.text, path
        if r.status_code == 200:
            for word in ('"cost_price"', '"profit"', '"margin'):
                assert word not in r.text or re.search(word + r'[^,}]*null', r.text), (path, word)
    q = shop.app.http.post("/api/query", json={"sql": "SELECT cost_price, profit_amount FROM shop_sales"})
    assert "511.37" not in q.text and "88.63" not in q.text


def test_the_same_form_sent_again_after_a_change_is_not_called_saved(shop):
    """A lost answer, then the amount is corrected and sent with the same key: the app must say the correction is not saved."""
    atta = shop.product("Atta", 4000, 0)
    buy = dict(supplier_name="Gupta Traders", bill_no="G-1", paid_amount=100, payment_mode="cash", confirmed=True,
               idempotency_key="buy-1", items=[dict(product_id=atta, quantity=10, unit_cost=30)])
    first = shop.app.post("/api/purchases", buy)["purchase"]
    assert shop.app.post("/api/purchases", buy)["purchase"]["idempotent_replay"] is True
    line = buy["items"][0]
    for change in (dict(paid_amount=300), dict(payment_mode="upi"), dict(bill_no="G-2"), dict(supplier_name="Other"),
                   dict(items=[dict(line, quantity=12)]), dict(items=[dict(line, unit_cost=31)]), dict(items=[line, line])):
        r = shop.app.post("/api/purchases", {**buy, **change}, status=409)
        assert r["detail"].startswith("SAVE_CONFLICT:")
    pay = dict(amount=50, payment_mode="cash", note="", confirmed=True, idempotency_key="pay-1")
    path = f"/api/suppliers/{first['supplier_id']}/payments"
    assert shop.app.post(path, pay)["balance_due"] == 150.0
    assert shop.app.post(path, pay)["balance_due"] == 150.0
    for change in (dict(amount=60), dict(payment_mode="upi"), dict(note="aur")):
        assert shop.app.post(path, {**pay, **change}, status=409)["detail"].startswith("SAVE_CONFLICT:")
    assert [s["name"] for s in shop.app.get("/api/suppliers")["suppliers"]] == ["Gupta Traders"]
    assert len(shop.app.get("/api/purchases")["purchases"]) == 1
    shop.book.stock[atta] = 10_000
    shop.book.cash_in("2026-05-14", "cash", -15000)
    shop.reconcile()


# ---------------------------------------------------------------- 5. many ordinary actions in a random order
@pytest.mark.parametrize("seed", range(8))
def test_a_busy_fortnight(shop, seed):
    rng = random.Random(1000 + seed)
    goods = [(shop.product(f"Maal {n}", price, 40_000), price) for n, price in enumerate((1000, 4550, 9999, 27, 33333))]
    people = ["Meena", "Ramesh Gupta", "रीना"]
    when = datetime(2026, 5, 24, 8, 0)
    shop.app.clock.set(when)
    if rng.random() < 0.7:
        shop.set_opening(rng.randrange(0, 100000))
    log = []
    try:
        for step in range(70):
            act = rng.choices(["sell", "collect", "expense", "udhaar", "back", "cancel", "close", "later", "restart"],
                              [30, 10, 8, 6, 14, 5, 4, 20, 1])[0]
            log.append(act)
            if act == "sell":
                lines = [(pid, rng.choice([1000, 2000, 250, 333, 1505]), price, rng.choice([0, 0, 5, 10]), rng.choice([0, 5, 18]))
                         for pid, price in rng.sample(goods, rng.randint(1, 3))]
                inclusive = rng.random() < 0.3
                total = sum(line_paise(p, q, d, g, inclusive)[2] for _, q, p, d, g in lines)
                mode = rng.choice(["cash", "cash", "upi", "bank", "udhaar"])
                who = rng.choice(people) if mode == "udhaar" or rng.random() < 0.4 else "Walk-in"
                paid = rng.randrange(0, total + 1) if who != "Walk-in" and rng.random() < 0.4 else None
                shop.sell(lines, mode, who, paid, inclusive)
            elif act == "collect":
                shop.entry("in", rng.randrange(1, 60000), "udhaar_received", rng.choice(["cash", "upi"]), rng.choice(people))
            elif act == "expense":
                shop.entry(rng.choice(["out", "out", "in"]), rng.randrange(1, 40000), "other", rng.choice(["cash", "upi"]))
            elif act == "udhaar":
                shop.udhaar(rng.choice(people), rng.randrange(1, 30000))
            elif act in ("back", "cancel"):
                live = [i for i, b in shop.book.bills.items() if not b["cancelled"] and any(x["back"] < x["qty"] for x in b["lines"])]
                if act == "cancel":
                    live = [i for i in live if not shop.book.bills[i]["returned"]]
                if live:
                    inv = rng.choice(live)
                    if act == "cancel":
                        shop.cancel(inv)
                    else:
                        b = shop.book.bills[inv]
                        parts = [(n, rng.randint(1, x["qty"] - x["back"])) for n, x in enumerate(b["lines"]) if x["back"] < x["qty"]]
                        modes = ["cash", "upi"] + (["khata"] if b["customer"] != "Walk-in" else [])
                        shop.give_back(inv, parts[: rng.randint(1, len(parts))], rng.choice(modes), rng.random() < 0.8)
            elif act == "close":
                day = shop.app.clock.today()
                if shop.book.closed.get(day) is None:
                    shop.close(max(0, shop.book.drawer(day) + rng.choice([0, 0, -500, 250])))
            elif act == "later":
                when += timedelta(hours=rng.choice([1, 3, 9, 20]))
                shop.app.clock.set(when)
            else:
                shop.app.restart()
            if step % 10 == 9:
                shop.reconcile()
        shop.app.restart()
        shop.reconcile()
    except AssertionError as exc:
        raise AssertionError(f"seed {seed}, step {len(log)}: {' '.join(log)}\n{exc}") from exc
