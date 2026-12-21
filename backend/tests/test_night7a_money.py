"""Night 7A: the shop's money stays right through retries, lost replies, undo and day close."""

from __future__ import annotations

import threading
from datetime import date, timedelta

import pytest

from bi_engine.home_summary import home_summary
from bi_engine.khata import KhataSkill
from tests.test_night5c_approval import isolated_app, review  # noqa: F401  (shared fixture)

YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


def _owed(ops, name):
    return next((b["balance"] for b in ops.khata_balances() if b["customer"].lower() == name.lower()), 0)


def _bill(key, paid=120):
    return {
        "customer_name": "Test Grahak", "payment_mode": "cash", "gst_inclusive": False, "confirmed": True, "amount_paid": paid,
        "items": [{"product_name": "Ledger Item", "quantity": 2, "unit_price": 100, "gst_rate": 0, "discount_pct": 0}],
        "idempotency_key": key,
    }


def _token(client, text, window="win_money"):
    out = client.post("/api/intent/route", json={"text": text, "session_id": window, "planner_mode": "bounded"}).json()
    assert out["confirmation_token"], out
    return out["confirmation_token"]


def test_tiny_ledger_reconciles_and_every_retry_is_free(isolated_app):
    """₹1,000 opening; ₹200 sale with ₹120 cash and ₹80 due; ₹30 collected -> drawer ₹1,150, debt ₹50, sales ₹200, stock -2."""
    client, app, _ = isolated_app
    ops = app.shop_ops
    item = client.post("/api/products", json={"product_name": "Ledger Item", "unit_price": 100, "opening_stock": 10}).json()["product"]["id"]
    ops.close_day(1000, opening_balance=1000, business_date=YESTERDAY)
    payment = {"confirmed": True, "idempotency_key": "pay-1", "party_name": "Test Grahak", "category": "udhaar_received",
               "direction": "in", "amount": 30, "mode": "cash", "note": ""}
    for _ in range(3):  # first save, a retry, and a retry after reload
        assert client.post("/api/bills/commit", json=_bill("bill-1")).status_code == 200
        assert client.post("/api/daybook/entry", json=payment).status_code == 200
        home = home_summary(ops)
        assert home["cash_in_drawer"] == 1150
        assert ops.daybook_summary()["expected_cash"] == 1150
        assert _owed(ops, "test grahak") == 50
        assert ops.get_dashboard_summary()["todays_sales"] == 200
        assert ops.inventory.find_row(item)["stock_milli"] == 8000
        assert len(ops.list_bills()) == 1


@pytest.mark.parametrize("paid", [100, 40], ids=["fully-paid", "part-paid"])
def test_return_takes_off_debt_first_then_pays_cash_back(isolated_app, paid):
    client, app, _ = isolated_app
    ops = app.shop_ops
    client.post("/api/products", json={"product_name": "Ledger Item", "unit_price": 100, "opening_stock": 10})
    body = _bill("bill-r", paid=2 * paid)
    invoice = client.post("/api/bills/commit", json=body).json()["invoice_no"]
    ops.close_day(0, opening_balance=0, business_date=YESTERDAY)
    returned = client.post(f"/api/bills/{invoice}/returns", json={
        "items": [{"line_no": 0, "quantity": 1}], "refund_mode": "cash", "reason": "size", "confirmed": True, "idempotency_key": "ret-1"})
    assert returned.status_code == 200, returned.text
    due = 200 - 2 * paid
    assert _owed(ops, "Test Grahak") == max(0, due - 100)
    assert ops.daybook_summary()["expected_cash"] == 2 * paid - max(0, 100 - due)
    assert ops.get_dashboard_summary()["todays_sales"] == 100


# ---- a lost reply must not become a second bill, debt or payment

@pytest.mark.parametrize("text,kind,path,body,table", [
    ("2 Ledger Item bill mein daalo", "billing", "/api/bills/commit", _bill("form-key"), "bills"),
    ("Ramesh ji ke 500 udhaar likh do", "khata", "/api/khata/commit",
     {"confirmed": True, "idempotency_key": "form-key", "customer": "Ramesh", "item": "Udhaar", "action": "udhaar_debit",
      "amount": 500, "quantity": 1, "unit": "unit"}, "khata_entries"),
    ("Ramesh se 500 vasooli aayi", "payment", "/api/daybook/entry",
     {"confirmed": True, "idempotency_key": "form-key", "party_name": "Ramesh", "category": "udhaar_received",
      "direction": "in", "amount": 500, "mode": "cash", "note": ""}, "daybook_entries"),
])
def test_manual_retry_after_lost_assistant_reply_saves_once(isolated_app, text, kind, path, body, table):
    client, app, _ = isolated_app
    client.post("/api/products", json={"product_name": "Ledger Item", "unit_price": 100, "opening_stock": 10})
    token = _token(client, text)
    synced = client.post("/api/assistant/draft", json={
        "session_id": "win_money", "operation_id": token["operation_id"], "kind": "billing" if kind == "billing" else "khata",
        "draft_id": "form-key", "data": body, "review": {"kind": kind, "body": body}}).json()
    approval = {"session_id": "win_money", "operation_id": token["operation_id"], "draft_id": "form-key",
                "draft_revision": synced["revision"], "input_source": "manual"}
    count = lambda: app.op_store.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    before = count()
    assert client.post(path, json={**body, "assistant_approval": approval}).status_code == 200  # durable; the reply is lost
    assert client.post(path, json={**body, "assistant_approval": approval}).status_code == 409  # approval is single use
    retry = client.post(path, json=body)  # the shopkeeper presses Save on the same form
    assert retry.status_code == 200 and retry.json()["idempotent_replay"] is True
    assert count() == before + 1


def test_simultaneous_saves_of_one_form_create_one_bill(isolated_app):
    client, app, _ = isolated_app
    item = client.post("/api/products", json={"product_name": "Ledger Item", "unit_price": 100, "opening_stock": 10}).json()["product"]["id"]
    codes = []
    threads = [threading.Thread(target=lambda: codes.append(client.post("/api/bills/commit", json=_bill("same")).status_code)) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert codes == [200] * 6
    assert len(app.shop_ops.list_bills()) == 1 and _owed(app.shop_ops, "Test Grahak") == 80
    assert app.shop_ops.inventory.find_row(item)["stock_milli"] == 8000


def test_failed_bill_leaves_nothing_behind(isolated_app, monkeypatch):
    client, app, _ = isolated_app
    ops = app.shop_ops
    item = client.post("/api/products", json={"product_name": "Ledger Item", "unit_price": 100, "opening_stock": 10}).json()["product"]["id"]
    monkeypatch.setattr(ops, "_post_khata", lambda *a, **k: (_ for _ in ()).throw(ValueError("disk full")))
    assert client.post("/api/bills/commit", json=_bill("fail")).status_code == 400
    monkeypatch.undo()
    assert ops.list_bills() == [] and ops.inventory.find_row(item)["stock_milli"] == 10000
    assert ops.daybook_summary()["expected_cash"] == 0


def test_undo_never_separates_a_payment_from_its_cash(isolated_app):
    client, app, _ = isolated_app
    ops = app.shop_ops
    khata = KhataSkill(app.ingestion_skill, op_store=app.op_store)
    khata.commit_entry(customer="Ramesh", item="Udhaar", quantity=1, unit="unit", action="udhaar_debit", amount=500, confirmed=True)
    ops.add_daybook_entry("in", 200, "cash", "udhaar_received", "Ramesh", confirmed=True)
    out = khata.undo_last_entry()
    assert out["undone"] is False
    assert _owed(ops, "Ramesh") == 300 and ops.daybook_summary()["expected_cash"] == 200


def test_closed_day_is_not_silently_rewritten(isolated_app):
    _, app, _ = isolated_app
    ops = app.shop_ops
    ops.add_daybook_entry("in", 500, "cash", "other", confirmed=True, business_date=YESTERDAY)
    first = ops.close_day(480, opening_balance=0, business_date=YESTERDAY)
    assert ops.close_day(480, opening_balance=0, business_date=YESTERDAY) == first  # retry after a lost reply
    with pytest.raises(ValueError):
        ops.close_day(100, opening_balance=0, business_date=YESTERDAY)
    assert ops.daybook_status()["opening"] == 480
    ops.reopen_day(YESTERDAY, reason="recount")
    assert ops.close_day(500, opening_balance=0, business_date=YESTERDAY)["difference"] == 0


def test_failed_close_does_not_block_the_next_save(isolated_app, monkeypatch):
    """A half-open transaction would make later saves join it and vanish on restart."""
    _, app, _ = isolated_app
    ops = app.shop_ops
    import bi_engine.shop_ops as mod
    monkeypatch.setattr(mod.json, "dumps", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        ops.close_day(0, opening_balance=0)
    monkeypatch.undo()
    assert not app.op_store.conn.in_transaction
    assert not ops.daybook_status()["is_closed"]
