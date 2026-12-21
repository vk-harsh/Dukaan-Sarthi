"""Night 4 Checkpoint A regression tests: opening cash, carry-forward, explicit zero, and full cash reconciliation."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from bi_engine.home_summary import home_summary
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.op_store import OperationalStore
from bi_engine.purchases import PurchaseService
from bi_engine.returns import ReturnService
from bi_engine.shop_ops import ShopOperationsService


def _make_shop(tmp_path):
    store = OperationalStore(str(tmp_path / "shop.db"))
    ing = create_ingestion_skill(str(tmp_path / "shop.duckdb"))
    ops = ShopOperationsService(store, ing)
    pur = PurchaseService(store, ops.inventory, ops)
    ret = ReturnService(ops)
    return store, ing, ops, pur, ret


def test_opening_cash_states_and_carry_forward(tmp_path):
    store, ing, ops, _, _ = _make_shop(tmp_path)
    try:
        today = date.today().isoformat()
        yesterday = (date.today() - timedelta(days=1)).isoformat()

        # 1. No opening cash saved -> 0
        assert ops.daybook_summary(today)["opening"] == 0.0
        assert home_summary(ops)["cash_in_drawer"] == 0.0

        # 2. Historical closed day carries its counted closing cash forward
        ops.close_day(counted_cash=1500.0, opening_balance=1000.0, business_date=yesterday)
        assert ops.daybook_status(today)["opening"] == 1500.0
        assert ops.daybook_summary(today)["opening"] == 1500.0
        assert home_summary(ops)["cash_in_drawer"] == 1500.0

        # 3. Saved positive opening cash overrides carry-forward
        ops.set_opening(2000.0, today)
        assert ops.daybook_summary(today)["opening"] == 2000.0
        assert home_summary(ops)["cash_in_drawer"] == 2000.0

        # 4. Explicit zero opening balance overrides saved opening cash (must NOT fall back to 2000!)
        assert ops.daybook_summary(today, opening_balance=0.0)["opening"] == 0.0
        assert ops.daybook_summary(today, opening_balance=0.0)["expected_cash"] == 0.0

        # 5. Saved explicit zero persists and overrides carry-forward in Home too
        ops.set_opening(0.0, today)
        assert ops.daybook_summary(today)["opening"] == 0.0
        assert home_summary(ops)["cash_in_drawer"] == 0.0
    finally:
        store.close()
        ing.close()


def test_full_cash_drawer_reconciliation_and_genuine_negative(tmp_path):
    store, ing, ops, pur, ret = _make_shop(tmp_path)
    try:
        today = date.today().isoformat()
        ops.set_opening(2000.0, today)

        p = ops.inventory.create_product({
            "product_name": "Oil 1L",
            "unit_price": 150,
            "cost_price": 120,
            "opening_stock": 20,
        })

        # Cash sale (+300)
        cash_bill = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Oil 1L", "quantity": 2, "unit_price": 150}], "cash", confirmed=True)
        # UPI sale (0 cash)
        ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Oil 1L", "quantity": 1, "unit_price": 150}], "upi", confirmed=True)
        # Credit sale (0 cash)
        ops.commit_bill("Ramesh", [{"product_id": p["id"], "product_name": "Oil 1L", "quantity": 2, "unit_price": 150}], "udhaar", amount_paid=0, confirmed=True)
        # Cash repayment (+100)
        ops.add_daybook_entry("in", 100.0, "cash", "udhaar_received", party_name="Ramesh", note="Repay", confirmed=True)
        # Cash refund (-150)
        ret.commit(cash_bill["invoice_no"], [{"line_no": 0, "quantity": 1, "restock": True}], refund_mode="cash", reason="Damaged", confirmed=True)
        # Cash purchase (-500)
        pur.commit_purchase([{"product_id": p["id"], "quantity": 5, "unit_cost": 100}], supplier_name="Test Sup", paid_amount=500.0, payment_mode="cash", confirmed=True)
        # Cancelled cash sale (net 0 cash)
        canc = ops.commit_bill("Walk-in", [{"product_id": p["id"], "product_name": "Oil 1L", "quantity": 1, "unit_price": 150}], "cash", confirmed=True)
        ops.cancel_bill(canc["invoice_no"], "Wrong item")

        # Expected: 2000 + 300 + 100 - 150 - 500 + (150 - 150) = 1750
        summ = ops.daybook_summary(today)
        assert summ["opening"] == 2000.0
        assert summ["expected_cash"] == 1750.0
        assert home_summary(ops)["cash_in_drawer"] == 1750.0

        # Genuine negative cash balance must NEVER be clamped to 0
        ops.add_daybook_entry("out", 2500.0, "cash", "expense", note="Rent", confirmed=True)
        assert ops.daybook_summary(today)["expected_cash"] == -750.0
        assert home_summary(ops)["cash_in_drawer"] == -750.0
    finally:
        store.close()
        ing.close()


def test_close_day_uses_saved_opening_without_double_counting(tmp_path):
    store, ing, ops, _, _ = _make_shop(tmp_path)
    try:
        today = date.today().isoformat()
        ops.set_opening(1000.0, today)
        ops.add_daybook_entry("in", 250.0, "cash", "sale", note="Misc", confirmed=True)
        res = ops.close_day(counted_cash=1250.0, opening_balance=None, business_date=today)
        assert res["expected_cash"] == 1250.0
        assert res["difference"] == 0.0
    finally:
        store.close()
        ing.close()
