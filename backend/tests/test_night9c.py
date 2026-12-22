"""Night 9C regression tests:
1. B1: Refund-date difference between Reports (/api/hisaab) and Forecasting (/api/forecast/sales,
   /api/forecast/evaluate, and assistant tool explanations), plus undated legacy cancellations.
2. B2: Safe amount corrections while a customer clarification is open (EN/HI/Hinglish),
   invalid/ambiguous corrections never silently keeping the old amount, ordinal vs amount
   distinction, Meena vs मीना non-merging, cancellation, new-topic escape, stale approval
   invalidation, and zero ledger writes.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from asistent.command_service import AssistantCommandService
from asistent.context import AssistantContextStore
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY
from bi_engine.forecast_data import prepare_daily_sales
from bi_engine.forecast_eval import ForecastCache, forecast_with_selection
from bi_engine.home_summary import hisaab
from bi_engine.ingestion import DataIngestionSkill
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.op_store import OperationalStore
from bi_engine.returns import ReturnService
from bi_engine.shop_ops import ShopOperationsService


class _Ctx:
    def __init__(self, ops: ShopOperationsService, ingestion: DataIngestionSkill):
        self.shop_ops = ops
        self.ingestion_skill = ingestion
        self.forecast_cache = ForecastCache()


@pytest.fixture()
def env():
    d = Path(tempfile.mkdtemp(prefix="dukaan_n9c_"))
    store = OperationalStore(d / "ops.db")
    ops = ShopOperationsService(store)
    ingestion = DataIngestionSkill(str(d / "analytics.duckdb"))
    ctx = _Ctx(ops, ingestion)
    try:
        yield d, store, ops, ingestion, ctx
    finally:
        store.conn.close()
        shutil.rmtree(d, ignore_errors=True)


def _seed_two_meenas(ops: ShopOperationsService):
    ops.create_customer("Meena Gupta", "9000000031", confirmed=True)
    ops.create_customer("Meena Sharma", "9000000032", confirmed=True)


def _seed_sale_and_later_refund(ops: ShopOperationsService, store: OperationalStore, sale_day: date, refund_day: date):
    ops.inventory.create_product({"product_name": "Sugar", "unit": "kg", "unit_price": 50.0, "opening_stock": 100.0})
    sale_ts = datetime.combine(sale_day, datetime.min.time()).replace(hour=11).timestamp()
    res = ops.commit_bill(
        customer_name="Walk-in",
        items=[{"product_name": "Sugar", "quantity": 4, "unit_price": 50.0}],
        payment_mode="cash",
        confirmed=True,
    )
    inv = res["invoice_no"]
    with store._lock:
        store.conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (sale_day.isoformat(), sale_ts, inv))
        store.conn.commit()
    ret = ReturnService(ops).commit(
        invoice_no=inv,
        items=[{"line_no": 0, "quantity": 2, "restock": True}],
        refund_mode="cash",
        reason="Returned 2kg",
        confirmed=True,
    )
    ret_ts = datetime.combine(refund_day, datetime.min.time()).replace(hour=12).timestamp()
    with store._lock:
        store.conn.execute(
            "UPDATE bill_returns SET business_date = ?, created_at = ? WHERE return_no = ?",
            (refund_day.isoformat(), ret_ts, ret["return_no"]),
        )
        store.conn.commit()
    return inv, ret["return_no"]


def _count_writes(store: OperationalStore) -> int:
    with store._lock:
        b = store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
        k = store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0]
    return int(b) + int(k)


# ── B1: Refund-date semantics & undated cancellations ────────────────────

def test_refund_date_difference_reports_vs_forecast(env):
    _d, store, ops, ingestion, ctx = env
    today = date.today()
    sale_day = today - timedelta(days=3)
    refund_day = today - timedelta(days=1)
    _seed_sale_and_later_refund(ops, store, sale_day, refund_day)
    LiveAnalytics(ingestion, store).rebuild()

    # Reports (/api/hisaab): ₹200 sale adjusted by ₹100 refund on the ORIGINAL sale day
    rep = hisaab(ops, ingestion, days=7, now=datetime.combine(today, datetime.min.time()).replace(hour=15))
    rep_map = {r["business_date"]: r["total"] for r in rep["by_day"]}
    assert rep_map[sale_day.isoformat()] == pytest.approx(100.0)
    assert rep_map[refund_day.isoformat()] == pytest.approx(0.0)

    # Forecasting (prepare_daily_sales): ₹200 on sale day, -₹100 on refund day
    ds = prepare_daily_sales(store, now=datetime.combine(today, datetime.min.time()).replace(hour=15), window_days=30)
    fc_map = {r["business_date"]: r["net_sales"] for r in ds.rows}
    assert fc_map[sale_day.isoformat()] == pytest.approx(200.0)
    assert fc_map[refund_day.isoformat()] == pytest.approx(-100.0)
    assert ds.undated_cancellations == 0


def test_undated_cancellation_count_surfaced_in_forecast_and_assistant(env):
    _d, store, ops, ingestion, ctx = env
    today = date.today()
    ops.inventory.create_product({"product_name": "Tea", "unit": "packet", "unit_price": 100.0, "opening_stock": 200.0})
    # Seed 35 days of sales so forecast & backtest evaluation both run, plus 1 legacy undated cancellation
    for i in range(1, 36):
        day = (today - timedelta(days=i)).isoformat()
        ts = datetime.combine(today - timedelta(days=i), datetime.min.time()).replace(hour=12).timestamp()
        inv = ops.commit_bill(
            customer_name="Walk-in",
            items=[{"product_name": "Tea", "quantity": 2, "unit_price": 100.0}],
            payment_mode="cash",
            confirmed=True,
        )["invoice_no"]
        with store._lock:
            store.conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (day, ts, inv))
            store.conn.commit()
    old_bill = ops.commit_bill(
        customer_name="Walk-in",
        items=[{"product_name": "Tea", "quantity": 1, "unit_price": 100.0}],
        payment_mode="cash",
        confirmed=True,
    )["invoice_no"]
    with store._lock:
        store.conn.execute(
            "UPDATE bills SET business_date = ?, is_cancelled = 1, cancel_business_date = NULL WHERE invoice_no = ?",
            ((today - timedelta(days=5)).isoformat(), old_bill),
        )
        store.conn.commit()

    fc = forecast_with_selection(store, horizon=7, lang="en")
    assert fc["enough_data"] is True
    assert fc["undated_cancellations"] == 1

    for lang, needle_fc, needle_ev in (
        ("en", "without a cancellation date", "original sale day"),
        ("hi", "बिना रद्द तारीख वाले", "असली बिक्री वाले दिन"),
        ("hinglish", "Bina cancel tareekh wale", "asli bikri wale din"),
    ):
        res_fc = DEFAULT_TOOL_REGISTRY.execute("get_sales_forecast", {"horizon": 1}, ctx, role="owner", lang=lang)
        assert res_fc["ok"] is True
        assert res_fc["data"]["undated_cancellations"] == 1
        assert needle_fc in res_fc["summary"]

        res_ev = DEFAULT_TOOL_REGISTRY.execute("get_forecast_evaluation", {"horizon": 7}, ctx, role="owner", lang=lang)
        assert res_ev["ok"] is True
        assert res_ev["data"]["undated_cancellations"] == 1
        assert needle_ev in res_ev["summary"]
        assert needle_fc in res_ev["summary"]


def test_undated_cancellation_count_when_insufficient_history(env):
    _d, store, ops, _ingestion, _ctx = env
    today = date.today()
    ops.inventory.create_product({"product_name": "Salt", "unit": "kg", "unit_price": 20.0, "opening_stock": 50.0})
    inv = ops.commit_bill(
        customer_name="Walk-in",
        items=[{"product_name": "Salt", "quantity": 1, "unit_price": 20.0}],
        payment_mode="cash",
        confirmed=True,
    )["invoice_no"]
    with store._lock:
        store.conn.execute(
            "UPDATE bills SET business_date = ?, is_cancelled = 1, cancel_business_date = NULL WHERE invoice_no = ?",
            ((today - timedelta(days=1)).isoformat(), inv),
        )
        store.conn.commit()
    fc = forecast_with_selection(store, horizon=7, lang="en")
    assert fc["enough_data"] is False
    assert fc["undated_cancellations"] == 1


# ── B2: Safe amount corrections while customer clarification is open ─────

@pytest.mark.parametrize(
    "lang,initial,correction,pick,want_customer,want_amount",
    [
        ("en", "Put 450 on Meena's credit account", "No, 350", "1", "Meena Gupta", 350),
        ("en", "Put 450 on Meena's credit account", "Actually 350", "2", "Meena Sharma", 350),
        ("en", "Put 450 on Meena's credit account", "No, it was ₹1,250.50", "Meena Sharma", "Meena Sharma", 1250.5),
        ("hi", "मीना के 450 उधार लिखो", "नहीं, 350", "पहली वाली", "Meena Gupta", 350),
        ("hinglish", "Meena ke 450 udhaar likho", "nahi, 350", "pehli wali", "Meena Gupta", 350),
        ("hinglish", "Meena ke 450 udhaar likho", "nahi 350 rupaye", "2", "Meena Sharma", 350),
    ],
)
def test_correction_during_customer_clarification_keeps_choices_and_applies_revised_amount(
    env, lang, initial, correction, pick, want_customer, want_amount
):
    _d, store, ops, _ingestion, ctx = env
    _seed_two_meenas(ops)
    svc = AssistantCommandService(context_store=AssistantContextStore())
    before_writes = _count_writes(store)

    r1 = svc.process(initial, role="owner", lang=lang, session_id="s1", services_ctx=ctx)
    assert r1.status.value == "needs_clarification"
    labels_1 = [c.label for c in r1.clarification_options]
    assert any("Meena Gupta" in l for l in labels_1) and any("Meena Sharma" in l for l in labels_1)
    assert "450" in r1.message

    r2 = svc.process(correction, role="owner", lang=lang, session_id="s1", services_ctx=ctx)
    assert r2.status.value == "needs_clarification"
    assert [c.label for c in r2.clarification_options] == labels_1
    assert str(int(want_amount)) in r2.message or f"{want_amount:g}" in r2.message

    r3 = svc.process(pick, role="owner", lang=lang, session_id="s1", services_ctx=ctx)
    step_payload = r3.legacy_payload["ui_plan"][-1]["payload"]
    if pick in ("1", "pehli wali", "पहली वाली"):
        assert step_payload["customer"] == r1.clarification_options[0].payload["customer_name"]
    elif pick == "2":
        assert step_payload["customer"] == r1.clarification_options[1].payload["customer_name"]
    else:
        assert step_payload["customer"] == want_customer
    assert step_payload["amount"] == pytest.approx(want_amount)
    assert step_payload["entry_type"] == "debit"
    # Never saves automatically!
    assert _count_writes(store) == before_writes


def test_devanagari_meena_not_silently_merged_into_latin_customer(env):
    _d, _store, ops, _ingestion, ctx = env
    _seed_two_meenas(ops)
    svc = AssistantCommandService(context_store=AssistantContextStore())
    r = svc.process("मीना के 450 उधार लिखो", role="owner", lang="hi", session_id="s2", services_ctx=ctx)
    assert r.status.value == "needs_clarification"
    labels = [c.label for c in r.clarification_options]
    assert any("Meena Gupta" in l for l in labels) and any("Meena Sharma" in l for l in labels)
    assert any("मीना" in lbl or "naya" in c.stable_id.lower() or "new" in c.stable_id.lower() for c, lbl in zip(r.clarification_options, labels))


@pytest.mark.parametrize(
    "bad_correction",
    ["No, 0", "No, -350", "No, 350.123", "No, three fifty", "No, 350 or 400", "nahi, galat rakam"],
)
def test_invalid_correction_clears_old_amount_and_never_silently_applies_450(env, bad_correction):
    _d, store, ops, _ingestion, ctx = env
    _seed_two_meenas(ops)
    svc = AssistantCommandService(context_store=AssistantContextStore())

    r1 = svc.process("Put 450 on Meena's credit account", role="owner", lang="en", session_id="s3", services_ctx=ctx)
    assert r1.status.value == "needs_clarification"

    r2 = svc.process(bad_correction, role="owner", lang="en", session_id="s3", services_ctx=ctx)
    assert r2.status.value == "needs_clarification"
    assert len(r2.clarification_options) == 2

    # If the user now picks a customer without supplying a valid amount, 450 MUST NOT appear!
    r3 = svc.process("1", role="owner", lang="en", session_id="s3", services_ctx=ctx)
    assert r3.status.value == "needs_clarification"
    assert "Meena Gupta" in r3.message and "450" not in r3.message
    assert not r3.legacy_payload.get("ui_plan")
    assert r3.legacy_payload["intent_type"] == "READ"
    assert _count_writes(store) == 0


def test_amount_correction_after_invalid_correction_and_choice_vs_amount(env):
    _d, store, ops, _ingestion, ctx = env
    _seed_two_meenas(ops)
    svc = AssistantCommandService(context_store=AssistantContextStore())

    # 1. Invalid then valid correction then pick
    svc.process("Put 450 on Meena's credit account", role="owner", lang="en", session_id="s4", services_ctx=ctx)
    svc.process("No, 0", role="owner", lang="en", session_id="s4", services_ctx=ctx)
    r_fix = svc.process("350", role="owner", lang="en", session_id="s4", services_ctx=ctx)
    assert r_fix.status.value == "needs_clarification" and "350" in r_fix.message
    r_pick = svc.process("1", role="owner", lang="en", session_id="s4", services_ctx=ctx)
    assert r_pick.legacy_payload["ui_plan"][-1]["payload"]["amount"] == pytest.approx(350.0)

    # 2. "no 2" (meaning number 2) stays an ordinal choice with ₹450
    svc.process("Put 450 on Meena's credit account", role="owner", lang="en", session_id="s5", services_ctx=ctx)
    r_ord = svc.process("no 2", role="owner", lang="en", session_id="s5", services_ctx=ctx)
    assert r_ord.legacy_payload["ui_plan"][-1]["payload"]["customer"] == "Meena Sharma"
    assert r_ord.legacy_payload["ui_plan"][-1]["payload"]["amount"] == pytest.approx(450.0)

    # 3. "no, 2" (comma, no currency/verb) asks to disambiguate choice 2 vs ₹2 without picking
    svc.process("Put 450 on Meena's credit account", role="owner", lang="en", session_id="s6", services_ctx=ctx)
    r_amb = svc.process("no, 2", role="owner", lang="en", session_id="s6", services_ctx=ctx)
    assert r_amb.status.value == "needs_clarification"
    assert "option 2" in r_amb.message.lower() and "₹2" in r_amb.message
    assert len(r_amb.clarification_options) == 2

    # 4. Cancellation drops clarification cleanly
    r_cancel = svc.process("Rehne do", role="owner", lang="en", session_id="s6", services_ctx=ctx)
    assert r_cancel.cancelled is True
    assert svc.context.get_clarification("s6", "owner") is None

    # 5. New topic drops clarification and answers the new question
    svc.process("Put 450 on Meena's credit account", role="owner", lang="en", session_id="s7", services_ctx=ctx)
    r_topic = svc.process("How much did I sell today?", role="owner", lang="en", session_id="s7", services_ctx=ctx)
    assert r_topic.normalized_intent == "get_today_summary"
    assert svc.context.get_clarification("s7", "owner") is None
    assert _count_writes(store) == 0


def test_update_clarification_invalidates_stale_confirmation(env):
    _d, _store, ops, _ingestion, ctx = env
    _seed_two_meenas(ops)
    cs = AssistantContextStore()
    svc = AssistantCommandService(context_store=cs)

    svc.process("Put 450 on Meena's credit account", role="owner", lang="en", session_id="s8", services_ctx=ctx)
    tok = cs.bind_confirmation("s8", "owner", "op_stale", "write_khata", "khata.save", {"amount": 450}, amount_paise=45000)
    assert cs.validate_confirmation("s8", "owner", "typed", operation_id=tok.operation_id)[0] is not None

    r2 = svc.process("No, 350", role="owner", lang="en", session_id="s8", services_ctx=ctx)
    assert r2.status.value == "needs_clarification"
    # Stale confirmation MUST have been invalidated when amount changed!
    got_tok, err = cs.validate_confirmation("s8", "owner", "typed", operation_id=tok.operation_id)
    assert got_tok is None and err is not None


def test_fresh_shop_full_cycle_independent_reconciliation(env):
    """Independent hand-checked math for: product -> partial-payment bill -> credit collection -> return -> day close."""
    _d, store, ops, _ingestion, _ctx = env
    today = date.today().isoformat()
    ops.create_customer("Raju Verma", "9000000099", confirmed=True)
    prod = ops.inventory.create_product(
        {"product_name": "Atta 5kg", "unit": "bag", "unit_price": 100.0, "purchase_price": 70.0, "opening_stock": 20.0}
    )
    pid = int(prod["id"])

    def _stock_of(name: str) -> float:
        return next(float(p["stock"]) for p in ops.inventory.list_products(include_cost=False) if p["product_name"] == name)

    # Bill: 3 bags @ ₹100 = ₹300, payment_mode='udhaar', partial paid ₹100 -> ₹100 cash in drawer, ₹200 credit due, stock 17
    bill = ops.commit_bill(
        customer_name="Raju Verma",
        items=[{"product_name": "Atta 5kg", "quantity": 3, "unit_price": 100.0}],
        payment_mode="udhaar",
        amount_paid=100.0,
        confirmed=True,
    )
    inv = bill["invoice_no"]
    assert ops.khata_account("Raju Verma")["balance"] == pytest.approx(200.0)
    assert ops.daybook_summary(today)["expected_cash"] == pytest.approx(100.0)
    assert _stock_of("Atta 5kg") == pytest.approx(17.0)

    # Collect ₹120 credit repayment in cash via daybook (updates BOTH khata & drawer atomically) -> drawer ₹220, due ₹80
    ops.add_daybook_entry(direction="in", amount=120.0, mode="cash", category="udhaar_received", party_name="Raju Verma", note="Part payment", confirmed=True)
    assert ops.khata_account("Raju Verma")["balance"] == pytest.approx(80.0)
    assert ops.daybook_summary(today)["expected_cash"] == pytest.approx(220.0)

    # Return 1 bag (₹100, restock=True): reduces remaining ₹80 owed on the bill, then refunds ₹20 cash -> drawer ₹200, due ₹0, stock 18
    ret = ReturnService(ops).commit(
        invoice_no=inv,
        items=[{"line_no": 0, "quantity": 1, "restock": True}],
        refund_mode="cash",
        reason="1 bag returned",
        confirmed=True,
    )
    assert ret["khata_reduced"] == pytest.approx(80.0)
    assert ret["money_back"] == pytest.approx(20.0)
    assert ops.khata_account("Raju Verma")["balance"] == pytest.approx(0.0)
    assert ops.daybook_summary(today)["expected_cash"] == pytest.approx(200.0)
    assert _stock_of("Atta 5kg") == pytest.approx(18.0)

    # Close day with counted cash ₹200 -> exact match, difference ₹0
    closed = ops.close_day(counted_cash=200.0, business_date=today)
    assert closed["expected_cash"] == pytest.approx(200.0)
    assert closed["difference"] == pytest.approx(0.0)
    assert ops.daybook_status(today)["is_closed"] is True
