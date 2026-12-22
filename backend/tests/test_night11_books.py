"""
Night 11: saves asked for again, days nobody closed, and the last evening of March. All shops are disposable.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

import pytest

from test_night10_ledger import shop  # noqa: F401  (fixture)


# ------------------------------------------------------------------ a key stands for one thing that was saved
def test_a_return_asked_again_with_the_damaged_box_changed_is_not_called_saved(shop):
    tea = shop.product("Chai", 5000, 20_000)
    inv, _ = shop.sell([(tea, 3000, 5000)])
    body = shop.give_back(inv, [(0, 1000)])
    path = f"/api/bills/{inv}/returns"
    assert shop.app.post(path, body)["bill_return"]["idempotent_replay"]
    damaged = dict(body, items=[dict(body["items"][0], restock=False)])
    got = shop.app.post(path, damaged, status=409)
    assert "SAVE_CONFLICT" in got["detail"]
    shop.reconcile()


def test_a_return_asked_again_with_more_decimals_is_the_same_return(shop):
    sugar = shop.product("Cheeni", 4500, 20_000)
    inv, _ = shop.sell([(sugar, 1000, 4500)])
    body = dict(items=[dict(line_no=0, quantity=0.3335)], refund_mode="cash", reason="kharab", confirmed=True, idempotency_key="dec")
    first = shop.app.post(f"/api/bills/{inv}/returns", body)["bill_return"]
    again = shop.app.post(f"/api/bills/{inv}/returns", body)["bill_return"]
    assert again["idempotent_replay"] and again["return_no"] == first["return_no"]


@pytest.mark.parametrize("change", ["mrp", "name", "delete"])
def test_a_saved_bill_asked_again_after_the_product_changed_is_never_called_unsaved(shop, change):
    """400 means "not saved" to the window. The bill is in the books, so that would invite a second one."""
    tea = shop.product("Chai", 5000, 20_000, mrp=50)
    inv, body = shop.sell([(tea, 2000, 5000)])
    if change == "delete":
        shop.app.http.delete(f"/api/products/{tea}")
    else:
        new = {"mrp": 40, "unit_price": 40} if change == "mrp" else {"product_name": "Chai Nayi"}
        r = shop.app.http.patch(f"/api/products/{tea}", json=new)
        r = r if r.status_code != 405 else shop.app.http.put(f"/api/products/{tea}", json=new)
        assert r.status_code == 200, r.text
    r = shop.app.http.post("/api/bills/commit", json=body)
    assert r.status_code == 409 and "SAVE_CONFLICT" in r.text or r.json().get("idempotent_replay"), r.text
    assert len(shop.app.get("/api/bills")["bills"]) == 1
    # The same mistake under a key that saved nothing is still an ordinary refusal.
    if change == "mrp":
        shop.app.post("/api/bills/commit", dict(body, idempotency_key="other"), status=400)


@pytest.mark.parametrize("amount", ["NaN", "Infinity", None, "abc", -5, 0])
def test_a_bad_amount_is_refused_as_a_bad_amount(shop, amount):
    """Not as a server fault, which the window has to treat as "may be saved"."""
    tea = shop.product("Chai", 5000, 20_000)
    sup = shop.app.post("/api/suppliers", {"name": "Doodh"})["supplier"]["id"]
    sent = [
        (f"/api/suppliers/{sup}/payments", dict(amount=amount)),
        ("/api/purchases", dict(supplier_name="Doodh", items=[dict(product_id=tea, quantity=amount, unit_cost=5)])),
    ]
    for n, (path, body) in enumerate(sent):
        r = shop.app.http.post(path, json=dict(body, confirmed=True, idempotency_key=f"bad{n}"))
        assert 400 <= r.status_code < 500, (path, amount, r.status_code, r.text)
    assert not shop.app.rows("SELECT * FROM purchases") and not shop.app.rows("SELECT * FROM supplier_ledger")


# ------------------------------------------------------------------ 31 March
def test_the_last_evening_of_march(shop):
    tea = shop.product("Chai", 5000, 90_000)
    shop.app.clock.set(datetime(2027, 3, 31, 20))
    before, _ = shop.sell([(tea, 3000, 5000)])
    shop.give_back(before, [(0, 1000)])
    shop.close(shop.book.drawer("2027-03-31"))
    # The day is closed: what comes now belongs to 1 April, so to the new year, on every paper.
    after, _ = shop.sell([(tea, 2000, 5000)])
    shop.give_back(before, [(0, 1000)])
    shop.give_back(after, [(0, 1000)])
    shop.app.clock.set(datetime(2027, 4, 1, 9))
    next_day, _ = shop.sell([(tea, 1000, 5000)])
    assert (before, after, next_day) == ("DS-2627-00001", "DS-2728-00001", "DS-2728-00002")
    notes = [(r["return_no"], r["business_date"]) for r in shop.app.rows("SELECT * FROM bill_returns ORDER BY id")]
    assert notes == [("CN-2627-00001", "2027-03-31"), ("CN-2728-00001", "2027-04-01"), ("CN-2728-00002", "2027-04-01")]
    shop.reconcile()


# ------------------------------------------------------------------ days nobody closed
def should_be(book, day):
    """Cash that ought to be there that morning: walk back to the last day somebody counted or typed, then add what moved."""
    known = [d for d in {*book.opening, *(d for d, n in book.closed.items() if n is not None)} if d < day]
    if not known:
        return sum(a for d, m, a in book.money if m == "cash" and d < day)
    last = max(known)
    counted = book.closed.get(last)
    if counted is not None:
        return counted + sum(a for d, m, a in book.money if m == "cash" and last < d < day)
    return book.opening[last] + sum(a for d, m, a in book.money if m == "cash" and last <= d < day)


@pytest.mark.parametrize("seed", range(6))
def test_estimate_after_skipped_days(shop, seed):
    rng = random.Random(seed)
    tea = shop.product("Chai", 5000, 900_000)
    start = datetime(2026, 5, 14, 10)
    seen = 0
    for n in range(14):
        now = start + timedelta(days=n)
        shop.app.clock.set(now)
        today = now.date().isoformat()
        got = shop.app.get("/api/daybook/summary")
        expected, opening = should_be(shop.book, today), shop.book.start_of(today)
        # The count stays the opening. The estimate is only ever shown beside it.
        assert round(got["opening"] * 100) == opening
        shown = got["estimated_opening"]
        assert (shown is None and expected == opening) or round(shown * 100) == expected, (today, got)
        seen += shown is not None
        if rng.random() < .25:
            shop.set_opening(rng.choice([0, 0, 25000, 40000]))
            assert shop.app.get("/api/daybook/summary")["estimated_opening"] is None
        shop.sell([(tea, rng.choice([1000, 2000, 2500]), 5000)], mode=rng.choice(["cash", "cash", "upi"]))
        if rng.random() < .5:
            shop.entry("out", rng.choice([1500, 90000]), "expense", rng.choice(["cash", "upi"]))
        act = rng.random()
        if act < .3:
            shop.close(max(0, shop.book.drawer(today) + rng.choice([-500, 0, 700])))
            if rng.random() < .5:
                shop.app.post("/api/daybook/reopen", dict(business_date=today, reason="galat ginti"))
                shop.book.closed[today] = None
        shop.reconcile()
    assert seen


def test_payment_mix_is_by_how_the_sale_was_paid_and_the_drawer_by_how_it_went_back(shop):
    tea = shop.product("Chai", 5000, 90_000)
    shop.set_opening(20000)
    upi, _ = shop.sell([(tea, 4000, 5000)], mode="upi")
    shop.sell([(tea, 1000, 5000)])
    shop.give_back(upi, [(0, 1000)], mode="cash")
    mix = {p["name"]: p["total"] for p in shop.app.get("/api/hisaab", days=7)["by_payment"]}
    assert (mix["upi"], mix["cash"]) == (150.0, 50.0)
    assert shop.app.get("/api/home")["cash_in_drawer"] == 200 + 50 - 50
    shop.reconcile()


def test_staff_cannot_look_up_the_owners_saves(shop):
    app = shop.app
    tea = shop.product("Chai", 5000, 20_000)
    body = dict(supplier_name="Doodh", items=[dict(product_id=tea, quantity=2, unit_cost=30)], confirmed=True, idempotency_key="buy-1")
    app.post("/api/purchases", body)
    before = app.rows("SELECT COUNT(*) AS n FROM purchases")[0]["n"]
    assert app.http.post("/api/auth/pin", json={"pin": "4826"}).status_code == 200  # this throwaway shop only
    token = app.http.post("/api/auth/role", json={"role": "staff"})
    assert token.status_code == 200, token.text
    for kind in ("purchase", "supplier_payment", "refund"):
        for role in ("staff", "owner"):
            r = app.http.get("/api/saves/lookup", params=dict(kind=kind, key="buy-1", role=role, scope=app.main._scope))
            assert r.status_code == 403 and "Doodh" not in r.text, (kind, role, r.text)
    assert app.http.post("/api/purchases", json=body).status_code == 403
    assert app.rows("SELECT COUNT(*) AS n FROM purchases")[0]["n"] == before
