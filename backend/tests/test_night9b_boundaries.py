"""Night 9B: save identity across same-price bills, and data an earlier date must never see."""
from datetime import datetime, timedelta

from bi_engine.forecast_data import prepare_daily_sales, prepare_product_daily_demand
from tests.test_night5c_approval import isolated_app  # noqa: F401


def _sale(name, price, key, qty=1, mode="cash", paid=None):
    return {
        "customer_name": "Ramesh" if mode == "udhaar" else "Walk-in", "payment_mode": mode, "gst_inclusive": False, "confirmed": True,
        "amount_paid": price * qty if paid is None else paid, "idempotency_key": key,
        "items": [{"product_name": name, "quantity": qty, "unit_price": price, "gst_rate": 0, "discount_pct": 0}],
    }


def _moves(store, product_id):
    with store._lock:
        return store.conn.execute("SELECT COUNT(*) FROM stock_movements WHERE product_id = ?", (product_id,)).fetchone()[0]


def test_lost_reply_then_same_price_bills_stay_separate(isolated_app):
    client, app, _ = isolated_app
    store = app.shop_ops.op_store
    ids = {n: client.post("/api/products", json={"product_name": n, "unit_price": p, "opening_stock": 10}).json()["product"]["id"]
           for n, p in (("Tea", 100), ("Coffee", 100), ("Soap", 30))}
    tea = client.post("/api/bills/commit", json=_sale("Tea", 100, "tea-1")).json()  # the reply is "lost"
    coffee = client.post("/api/bills/commit", json=_sale("Coffee", 100, "coffee-1")).json()
    soap = client.post("/api/bills/commit", json=_sale("Soap", 30, "soap-1")).json()
    assert len({tea["invoice_no"], coffee["invoice_no"], soap["invoice_no"]}) == 3

    again = client.post("/api/bills/commit", json=_sale("Tea", 100, "tea-1")).json()
    assert again["invoice_no"] == tea["invoice_no"] and again["idempotent_replay"]

    for edit in (_sale("Tea", 100, "tea-1", qty=2), _sale("Tea", 100, "tea-1", mode="upi"),
                 _sale("Tea", 100, "tea-1", mode="udhaar", paid=40), _sale("Coffee", 100, "tea-1")):
        r = client.post("/api/bills/commit", json=edit)
        assert r.status_code == 409 and "SAVE_CONFLICT" in r.text, r.text

    scope = client.get("/health").json()["shop_scope"]
    look = client.get("/api/saves/lookup", params={"kind": "bill", "key": "tea-1", "role": "owner", "scope": scope}).json()
    assert look["found"] and look["reference"] == tea["invoice_no"]
    assert len(app.shop_ops.list_bills()) == 3
    stock = {p["id"]: p["stock"] for p in client.get("/api/products").json()["products"]}
    assert [stock[ids[n]] for n in ("Tea", "Coffee", "Soap")] == [9, 9, 9]
    assert [_moves(store, ids[n]) for n in ("Tea", "Coffee", "Soap")] == [2, 2, 2]  # opening stock, then one sale each


def test_a_return_retry_with_other_lines_is_refused(isolated_app):
    client, app, _ = isolated_app
    client.post("/api/products", json={"product_name": "Tea", "unit_price": 100, "opening_stock": 10})
    inv = client.post("/api/bills/commit", json=_sale("Tea", 100, "tea-r", qty=3)).json()["invoice_no"]
    body = {"items": [{"line_no": 0, "quantity": 1}], "refund_mode": "cash", "reason": "x", "confirmed": True, "idempotency_key": "ret-1"}
    first = client.post(f"/api/bills/{inv}/returns", json=body)
    assert first.status_code == 200, first.text
    assert client.post(f"/api/bills/{inv}/returns", json=body).json()["bill_return"]["idempotent_replay"]
    for edit in ({"items": [{"line_no": 0, "quantity": 2}]}, {"refund_mode": "upi"}):
        r = client.post(f"/api/bills/{inv}/returns", json={**body, **edit})
        assert r.status_code == 409 and "SAVE_CONFLICT" in r.text, r.text
    with app.shop_ops.op_store._lock:
        assert app.shop_ops.op_store.conn.execute("SELECT returned_paise FROM bills WHERE invoice_no=?", (inv,)).fetchone()[0] == 10000


def _move(store, invoice, day):
    with store.transaction() as conn:
        conn.execute("UPDATE bills SET business_date=?, created_at=? WHERE invoice_no=?", (day.date().isoformat(), day.timestamp(), invoice))


def test_later_cancellation_and_return_leave_earlier_days_alone(isolated_app):
    client, app, _ = isolated_app
    store = app.shop_ops.op_store
    pid = client.post("/api/products", json={"product_name": "Tea", "unit_price": 100, "opening_stock": 50}).json()["product"]["id"]
    now = datetime.now()
    sale_day, cutoff = now - timedelta(days=3), now - timedelta(days=1)
    kept = client.post("/api/bills/commit", json=_sale("Tea", 100, "keep", qty=4)).json()["invoice_no"]
    undo = client.post("/api/bills/commit", json=_sale("Tea", 100, "undo", qty=2, mode="udhaar", paid=0)).json()["invoice_no"]
    for inv in (kept, undo):
        _move(store, inv, sale_day)
    sales_before = prepare_daily_sales(store, now=cutoff).net_sales
    demand_before = prepare_product_daily_demand(store, now=cutoff)[1][pid]["quantities"]
    assert sales_before[0] == 600 and demand_before[0] == 6

    assert client.post(f"/api/bills/{undo}/cancel", json={"reason": "wrong bill"}).status_code == 200
    r = client.post(f"/api/bills/{kept}/returns", json={"items": [{"line_no": 0, "quantity": 1}], "refund_mode": "cash",
                                                        "reason": "x", "confirmed": True, "idempotency_key": "late"})
    assert r.status_code == 200, r.text

    assert prepare_daily_sales(store, now=cutoff).net_sales == sales_before
    assert prepare_product_daily_demand(store, now=cutoff)[1][pid]["quantities"] == demand_before
    today = prepare_daily_sales(store, include_partial_today=True)
    assert today.net_sales[0] == 600 and today.net_sales[-1] == -300  # one cup back, two cups cancelled


def test_old_cancellations_get_a_date_only_from_a_dated_record(isolated_app):
    client, app, _ = isolated_app
    store = app.shop_ops.op_store
    cash = client.post("/api/bills/commit", json=_sale("Tea", 100, "old-cash")).json()["invoice_no"]
    credit = client.post("/api/bills/commit", json=_sale("Tea", 100, "old-credit", mode="udhaar", paid=0)).json()["invoice_no"]
    for inv in (cash, credit):
        assert client.post(f"/api/bills/{inv}/cancel", json={"reason": "x"}).status_code == 200
    with store.transaction() as conn:  # as a shop from before Night 9B would have them
        conn.execute("UPDATE bills SET cancel_business_date = NULL, cancelled_at = NULL")
    app.shop_ops._date_old_cancellations()
    with store._lock:
        dated = dict(store.conn.execute("SELECT invoice_no, cancel_business_date FROM bills").fetchall())
    assert dated[cash] == app.shop_ops.next_open_date() and dated[credit] is None
    assert prepare_daily_sales(store, include_partial_today=True).undated_cancellations == 1


def test_an_empty_shelf_is_not_zero_demand(isolated_app):
    client, app, _ = isolated_app
    store = app.shop_ops.op_store
    pid = client.post("/api/products", json={"product_name": "Milk", "unit_price": 30, "opening_stock": 2}).json()["product"]["id"]
    day = datetime.now() - timedelta(days=5)
    with store.transaction() as conn:
        conn.execute("UPDATE products SET created_at=? WHERE id=?", (day.timestamp(), pid))
        conn.execute("UPDATE stock_movements SET created_at=? WHERE product_id=?", (day.timestamp(), pid))
    inv = client.post("/api/bills/commit", json=_sale("Milk", 30, "milk", qty=2)).json()["invoice_no"]
    _move(store, inv, day)
    with store.transaction() as conn:
        conn.execute("UPDATE stock_movements SET created_at=? WHERE source_ref=?", (day.timestamp() + 60, inv))
    info = prepare_product_daily_demand(store)[1][pid]
    assert info["quantities"] == [2] and info["stockout_days"] == 4  # four empty-shelf days, not four days of no demand
