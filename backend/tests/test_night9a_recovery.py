"""Regression cases for save identity and interrupted maintenance."""
import asyncio
import threading
from datetime import datetime, timedelta

import pytest

from bi_engine.forecast_data import prepare_daily_sales
from bi_engine.maintenance import MaintenanceGate, ShopBusy
from tests.test_night7a_money import _bill
from tests.test_night5c_approval import isolated_app  # noqa: F401


@pytest.mark.parametrize("kind", ["backup", "restore"])
def test_gate_outlives_cancelled_caller(kind):
    async def scenario():
        gate = MaintenanceGate()
        started, finish = threading.Event(), threading.Event()

        def worker():
            started.set()
            assert finish.wait(5)

        async with gate.request(True):
            task = asyncio.create_task(gate.exclusive(kind, worker))
            try:
                assert await asyncio.to_thread(started.wait, 2)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert gate.running == kind
                with pytest.raises(ShopBusy):
                    await gate.exclusive("restore", lambda: None)
                if kind == "restore":
                    with pytest.raises(ShopBusy):
                        async with gate.request(True):
                            pytest.fail("write admitted while restore still active")
            finally:
                finish.set()
        async with gate.request(False):  # Reads wait for the worker to exit.
            assert gate.running is None
        async with gate.request(True):
            assert gate.running is None

    asyncio.run(scenario())


def test_exact_replay_only(isolated_app):
    client, app, _ = isolated_app
    bill = _bill("bill-check", 200)
    payment = dict(party_name="Test Grahak", amount=25, confirmed=True, mode="cash", note="A",
                   category="udhaar_received", direction="in", idempotency_key="payment-check")
    credit = dict(customer="Test Grahak", item="Milk", quantity=1, unit="unit", amount=50,
                  action="udhaar_debit", confirmed=True, idempotency_key="credit-check")
    cases = [
        ("/api/bills/commit", bill, [dict(payment_mode="upi"), dict(amount_paid=100),
                                     dict(items=[dict(bill["items"][0], product_name="Other")])]),
        ("/api/khata/commit", credit, [dict(item="Other"), dict(amount=60)]),
        ("/api/daybook/entry", payment, [dict(mode="upi"), dict(note="B")]),
    ]
    for path, payload, edits in cases:
        first = client.post(path, json=payload)
        assert first.status_code == 200, first.text
        for edit in edits:
            conflict = client.post(path, json={**payload, **edit})
            assert conflict.status_code == 409 and "SAVE_CONFLICT" in conflict.text, conflict.text
        assert client.post(path, json=payload).json()["idempotent_replay"]
    assert len(app.shop_ops.list_bills()) == 1
    assert app.shop_ops.daybook_summary()["expected_cash"] == 225


def test_return_does_not_rewrite_forecast_history(isolated_app):
    client, app, _ = isolated_app
    invoice = client.post("/api/bills/commit", json=_bill("asof", 200)).json()["invoice_no"]
    store = app.shop_ops.op_store
    yesterday = datetime.now() - timedelta(days=1)
    sale = yesterday - timedelta(days=1)
    with store.transaction() as conn:
        conn.execute("UPDATE bills SET business_date=?,created_at=? WHERE invoice_no=?",
                     (sale.date().isoformat(), sale.timestamp(), invoice))
    before = prepare_daily_sales(store, now=yesterday).net_sales
    result = client.post(f"/api/bills/{invoice}/returns", json={
        "items": [{"line_no": 0, "quantity": 1}], "refund_mode": "cash", "reason": "size",
        "confirmed": True, "idempotency_key": "dated-return",
    })
    assert result.status_code == 200, result.text
    assert before == prepare_daily_sales(store, now=yesterday).net_sales == [200]
    assert prepare_daily_sales(store, include_partial_today=True).net_sales == [200, 0, -100]
