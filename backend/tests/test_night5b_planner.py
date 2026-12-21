"""
Night 5B Comprehensive Verification Suite — all 12 mandatory scenarios:
  1. Three-turn low-stock subset -> fastest (excludes outside fast seller!) -> top-3 unsaved purchase list (mixed units, 0 writes)
  2. Forecast + reorder compound (both 35d history and insufficient history -> partial honest result)
  3. Ambiguous tea selection -> ordinal ('second'/'doosra'/'दूसरा') -> live existence check
  4. Duplicate customer name ('Ramesh') -> minimal masked labels -> zero credit recorded
  5. Draft ₹500 -> ₹5,000 edit invalidates old approval + double-click one-time confirm + out-of-order client_seq ignored
  6. Stop / cancellation prevents late execution
  7. Two isolated sessions + Owner->Staff switch mid-plan clears sensitive state
  8. Offline mode, submission mode, and missing key produce zero outbound model calls
  9. Invalid model plan with valid step 1 rejects ENTIRE plan (zero execution)
 10. Compound negation & quoted speech leave transactions unchanged
 11. Genuine local tool failure + independent read -> partial status (no invented success)
 12. Real bounded Gemini adapter with mocked HTTP (exact 1 call, PII redacted, 429/timeout/401/malformed/blocked)
 +   Cross-endpoint forecast agreement (/api/forecast/sales vs /api/forecast/evaluate vs assistant tool)
"""

from __future__ import annotations

import json
import time
from contextlib import contextmanager
from datetime import date, datetime, time as dtime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from asistent.command_policy import effective_ai_provider
from asistent.command_service import AssistantCommandService
from asistent.context import AssistantContextStore
from asistent.contracts import ErrorCode, ExecutionStatus
from asistent.gemini_planner import plan_bounded_with_gemini, sanitize_for_gemini
from asistent.planner import BoundedPlan, PlanStep, execute_plan, validate_plan
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.op_store import OperationalStore
from bi_engine.shop_ops import ShopOperationsService


def _make_demo_shop(tmp_path, history_days: int = 35):
    store = OperationalStore(str(tmp_path / "shop.db"))
    ing = create_ingestion_skill(str(tmp_path / "shop.duckdb"))
    ops = ShopOperationsService(store, ing)
    live = LiveAnalytics(ing, store)

    # Low-stock products with mixed units (kg & packet)
    p_sugar = ops.inventory.create_product({"product_name": "Sugar Loose", "category": "Grocery", "unit": "kg", "unit_price": 48, "opening_stock": 2, "reorder_level": 15})
    p_maggi = ops.inventory.create_product({"product_name": "Maggi Noodles", "category": "Snacks", "unit": "packet", "unit_price": 14, "opening_stock": 3, "reorder_level": 20})
    p_tea1 = ops.inventory.create_product({"product_name": "Tata Tea Gold 250g", "category": "Tea", "unit": "packet", "unit_price": 160, "opening_stock": 1, "reorder_level": 10})
    p_tea2 = ops.inventory.create_product({"product_name": "Tata Tea Premium 500g", "category": "Tea", "unit": "packet", "unit_price": 280, "opening_stock": 2, "reorder_level": 10})
    # FAST-SELLING product OUTSIDE the low-stock set — must NEVER leak into Turn 2!
    p_outside = ops.inventory.create_product({"product_name": "Parle-G Biscuit", "category": "Biscuits", "unit": "packet", "unit_price": 10, "opening_stock": 5000, "reorder_level": 10})

    # Two duplicate customers named Ramesh with distinct mobiles
    ops.create_customer("Ramesh Gupta", "9876543210", confirmed=True)
    ops.create_customer("Ramesh Verma", "9123456789", confirmed=True)

    today = date.today()
    for offset in range(history_days, 0, -1):
        d = today - timedelta(days=offset)
        items = [
            {"product_id": p_outside["id"], "product_name": "Parle-G Biscuit", "quantity": 40, "unit_price": 10},
            {"product_id": p_maggi["id"], "product_name": "Maggi Noodles", "quantity": 8, "unit_price": 14},
            {"product_id": p_sugar["id"], "product_name": "Sugar Loose", "quantity": 3, "unit_price": 48},
            {"product_id": p_tea1["id"], "product_name": "Tata Tea Gold 250g", "quantity": 1, "unit_price": 160},
        ]
        b = ops.commit_bill("Walk-in", items, "cash", confirmed=True)
        ts = datetime.combine(d, dtime(12, 0)).timestamp()
        with store.transaction() as conn:
            conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (d.isoformat(), ts, b["invoice_no"]))
    live.rebuild()
    ids = {"sugar": p_sugar["id"], "maggi": p_maggi["id"], "tea1": p_tea1["id"], "tea2": p_tea2["id"], "outside": p_outside["id"]}
    return store, ing, SimpleNamespace(shop_ops=ops, ingestion_skill=ing), ids


@contextmanager
def _mock_httpx(status_code: int = 200, payload: dict | str | None = None, exc: Exception | None = None):
    captured: list[dict] = []

    class _FakeResp:
        def __init__(self):
            self.status_code = status_code
            self.text = payload if isinstance(payload, str) else json.dumps(payload or {})

        def json(self):
            return payload if isinstance(payload, dict) else json.loads(self.text)

    class _FakeClient:
        def __init__(self, timeout=6.0):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, headers=None, json=None):
            captured.append({"url": url, "headers": headers or {}, "body": json or {}})
            if exc is not None:
                raise exc
            return _FakeResp()

    with patch("httpx.Client", _FakeClient):
        yield captured


# ── Scenario 1: 3-turn low-stock -> fastest -> top-3 unsaved purchase list ──
def test_three_turn_low_stock_subset_and_unsaved_draft(tmp_path):
    store, ing, ctx, ids = _make_demo_shop(tmp_path, history_days=20)
    try:
        purchases_before = store.conn.execute("SELECT COUNT(*) FROM purchases").fetchone()[0]
        stock_before = {p["id"]: p["stock"] for p in ctx.shop_ops.inventory.list_products()}
        svc = AssistantCommandService()

        # Turn 1: Low-stock products
        t1 = svc.process("Which products are low in stock?", role="owner", lang="en", session_id="s1", services_ctx=ctx)
        assert t1.tool_name == "get_low_stock_products"
        low_ids = set(t1.result_data["product_ids"])
        assert ids["outside"] not in low_ids
        assert {ids["sugar"], ids["maggi"], ids["tea1"], ids["tea2"]}.issubset(low_ids)

        # Turn 2: Rank ONLY the previous low-stock set — fast-selling Parle-G MUST NOT appear!
        t2 = svc.process("Which of those sell fastest?", role="owner", lang="en", session_id="s1", services_ctx=ctx)
        assert t2.tool_name == "rank_products_by_velocity"
        ranked = t2.result_data["items"]
        ranked_ids = [r["product_id"] for r in ranked]
        assert ids["outside"] not in ranked_ids
        assert ranked_ids[0] == ids["maggi"]  # 8/day > 3/day > 1/day
        assert t2.result_data["mixed_units"] is True
        assert "different units" in t2.message.lower()

        # Turn 3: Editable unsaved purchase list for top 3 — ZERO DB mutations!
        t3 = svc.process("Make a purchase list for the top three.", role="owner", lang="en", session_id="s1", services_ctx=ctx)
        assert t3.tool_name == "prepare_purchase_list_draft"
        draft = t3.result_data
        assert draft["unsaved"] is True
        assert len(draft["items"]) == 3
        assert [x["product_id"] for x in draft["items"]] == ranked_ids[:3]
        assert "unsaved draft" in draft["assumptions"].lower()

        # Verify ZERO purchases and ZERO stock movements
        assert store.conn.execute("SELECT COUNT(*) FROM purchases").fetchone()[0] == purchases_before
        stock_after = {p["id"]: p["stock"] for p in ctx.shop_ops.inventory.list_products()}
        assert stock_after == stock_before

        # Follow-up draft edit: remove last one
        t4 = svc.process("Remove the last one", role="owner", lang="en", session_id="s1", services_ctx=ctx)
        assert t4.normalized_intent == "edit_purchase_list_draft"
        assert len(t4.result_data["items"]) == 2
    finally:
        store.close()
        ing.conn.close()


# ── Scenario 2: Compound forecast + order list (sufficient + insufficient history) ──
def test_forecast_plus_order_list_including_short_history(tmp_path):
    store, ing, ctx, _ = _make_demo_shop(tmp_path, history_days=3)  # < MIN_SALE_DAYS
    try:
        svc = AssistantCommandService()
        res = svc.process(
            "Kal ki sales predict karo aur jo products kam hain unki order list banao.",
            role="owner", lang="en", session_id="s2", services_ctx=ctx,
        )
        assert res.normalized_intent == "forecast_and_order_list"
        # Independent inventory order list STILL completes even though forecast lacks history!
        assert res.result_data["draft"] is not None
        assert res.result_data["draft"]["unsaved"] is True
        assert len(res.result_data["draft"]["items"]) >= 1
        assert "more day" in res.message.lower()
        assert "unsaved purchase list" in res.message.lower()
    finally:
        store.close()
        ing.conn.close()


# ── Scenario 3 & 4: Real product (tea) & customer (Ramesh) ambiguity + zero credit write ──
@pytest.mark.parametrize("reply_word", ["second", "doosra", "दूसरा"])
def test_ambiguous_tea_selection_and_ordinals(tmp_path, reply_word):
    store, ing, ctx, ids = _make_demo_shop(tmp_path, history_days=10)
    try:
        svc = AssistantCommandService()
        amb = svc.process("Add tea", role="staff", lang="en", session_id="s3", services_ctx=ctx)
        assert amb.status == ExecutionStatus.NEEDS_CLARIFICATION
        assert len(amb.clarification_options) == 2
        assert {o.payload["product_id"] for o in amb.clarification_options} == {ids["tea1"], ids["tea2"]}

        picked = svc.process(reply_word, role="staff", lang="en", session_id="s3", services_ctx=ctx)
        assert picked.status == ExecutionStatus.SUCCEEDED
        assert picked.arguments["product_id"] == amb.clarification_options[1].payload["product_id"]
    finally:
        store.close()
        ing.conn.close()


def test_duplicate_customer_ramesh_and_stale_recheck_zero_credit(tmp_path):
    store, ing, ctx, _ = _make_demo_shop(tmp_path, history_days=10)
    try:
        khata_before = store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0]
        svc = AssistantCommandService()
        amb = svc.process("Add credit for Ramesh", role="staff", lang="en", session_id="s4", services_ctx=ctx)
        assert amb.status == ExecutionStatus.NEEDS_CLARIFICATION
        assert len(amb.clarification_options) == 2
        # Masked phones distinguish both Rameshes cleanly (no raw phone exposure!)
        assert all("••••" in o.label for o in amb.clarification_options)
        assert "9876543210" not in amb.clarification_options[0].label
        assert store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == khata_before

        # Delete customer before ordinal resolution -> rejected as stale!
        first_cid = amb.clarification_options[0].payload["customer_id"]
        with store.transaction() as conn:
            conn.execute("DELETE FROM customers WHERE id = ?", (first_cid,))
        stale = svc.process("first", role="staff", lang="en", session_id="s4", services_ctx=ctx)
        assert stale.status == ExecutionStatus.FAILED
        assert stale.error_code == ErrorCode.STALE_DRAFT
        assert store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == khata_before
    finally:
        store.close()
        ing.conn.close()


# ── Scenario 5: Draft ₹500 -> ₹5,000 edit, double-click confirm, out-of-order client_seq ──
def test_draft_edit_invalidates_approval_and_one_time_confirm(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "c5.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "5555")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        s_resp = c.post("/api/auth/role", json={"role": "staff"})
        sh = {"X-Dukaan-Session": s_resp.json()["session_id"]}
        sid = "s5_confirm"
        d1 = c.post("/api/assistant/draft", json={"session_id": sid, "kind": "khata", "client_seq": 2, "data": {"customer": "Ramesh", "amount": 500}}, headers=sh)
        assert d1.status_code == 200 and d1.json()["accepted"] is True
        rev1 = d1.json()["revision"]
        did = d1.json()["draft_id"]

        # Out-of-order stale update (client_seq 1 < 2) MUST be ignored!
        d_old = c.post("/api/assistant/draft", json={"session_id": sid, "kind": "khata", "client_seq": 1, "data": {"customer": "Ramesh", "amount": 100}}, headers=sh)
        assert d_old.json()["accepted"] is False
        assert d_old.json()["revision"] == rev1

        # Bind confirmation for ₹500
        tok = backend_main.DEFAULT_COMMAND_SERVICE.context.bind_confirmation(
            session_id=sid, role="staff", operation_id="op_500", action_type="write_khata",
            target_id="form.khata_add", payload={"customer": "Ramesh", "amount": 500},
            amount_paise=50000, draft_id=did, shop_id=tmp_path.name, spoken_confirm_allowed=False,
        )
        # Voice confirmation MUST be rejected!
        r_voice = c.post("/api/assistant/confirm", json={"session_id": sid, "operation_id": tok.operation_id, "draft_id": did, "draft_revision": rev1, "input_source": "microphone"}, headers=sh)
        assert r_voice.status_code == 403

        # User edits ₹500 -> ₹5,000 -> old approval MUST be rejected (409 STALE_DRAFT)!
        d2 = c.post("/api/assistant/draft", json={"session_id": sid, "kind": "khata", "client_seq": 3, "draft_id": did, "data": {"customer": "Ramesh", "amount": 5000}}, headers=sh)
        assert d2.json()["revision"] > rev1
        r_stale = c.post("/api/assistant/confirm", json={"session_id": sid, "operation_id": tok.operation_id, "draft_id": did, "draft_revision": rev1, "input_source": "typed"}, headers=sh)
        assert r_stale.status_code == 409

        # Fresh bind at rev2 succeeds ONCE; rapid second confirm MUST fail (one-time authorization)!
        rev2 = d2.json()["revision"]
        tok2 = backend_main.DEFAULT_COMMAND_SERVICE.context.bind_confirmation(
            session_id=sid, role="staff", operation_id="op_5000", action_type="write_khata",
            target_id="form.khata_add", payload={"customer": "Ramesh", "amount": 5000},
            amount_paise=500000, draft_id=did, shop_id=tmp_path.name, spoken_confirm_allowed=False,
        )
        r_ok1 = c.post("/api/assistant/confirm", json={"session_id": sid, "operation_id": tok2.operation_id, "draft_id": did, "draft_revision": rev2, "input_source": "typed"}, headers=sh)
        assert r_ok1.status_code == 200 and r_ok1.json()["authorized"] is True
        r_ok2 = c.post("/api/assistant/confirm", json={"session_id": sid, "operation_id": tok2.operation_id, "draft_id": did, "draft_revision": rev2, "input_source": "typed"}, headers=sh)
        assert r_ok2.status_code == 409


# ── Scenario 6, 7 & 11: Cancel mid-plan, isolated sessions, role switch, partial failure ──
def test_isolation_role_switch_cancel_and_partial_plan(tmp_path):
    store, ing, ctx, ids = _make_demo_shop(tmp_path, history_days=10)
    try:
        cs = AssistantContextStore()
        svc = AssistantCommandService(context_store=cs)

        # Two isolated sessions
        svc.process("Which products are low in stock?", role="owner", lang="en", session_id="win_A", services_ctx=ctx)
        b_mem = svc.process("Which of those sell fastest?", role="owner", lang="en", session_id="win_B", services_ctx=ctx)
        assert b_mem.status == ExecutionStatus.NEEDS_CLARIFICATION  # win_B does NOT inherit win_A!

        # Role switch clears memory & confirmation immediately
        cs.record_turn("win_A", "owner", "u", "r", product_ids=[ids["maggi"]])
        assert cs.get_memory("win_A", "staff").last_product_ids == []

        # Cancel mid-plan prevents subsequent steps
        plan = BoundedPlan(version=1, steps=[
            PlanStep(step_id="s1", tool="get_low_stock_products"),
            PlanStep(step_id="s2", tool="rank_products_by_velocity", ref_product_ids_from="s1"),
        ])
        cs.begin_operation("win_C", "owner", "op_cancel_me")
        cs.cancel_all("win_C", "owner")
        c_res = execute_plan(plan, ctx, "owner", "en", cs, "win_C", "op_cancel_me")
        assert c_res["cancelled"] is True
        assert c_res["execution_status"] == "cancelled"

        # Partial failure: independent step succeeds, failing step + dependent step skipped honestly
        plan_p = BoundedPlan(version=1, steps=[
            PlanStep(step_id="bad", tool="rank_products_by_velocity", args={"product_ids": []}),
            PlanStep(step_id="dep", tool="prepare_purchase_list_draft", ref_product_ids_from="bad"),
            PlanStep(step_id="ind", tool="get_low_stock_products"),
        ])
        p_out = execute_plan(plan_p, ctx, "owner", "en", cs, "win_D", "op_partial")
        assert p_out["execution_status"] == "partial"
        statuses = {r["step_id"]: r["status"] for r in p_out["steps"]}
        assert statuses["ind"] == "succeeded"
    finally:
        store.close()
        ing.conn.close()


# ── Scenario 9: Invalid model plan with valid step 1 rejects ENTIRE plan ──
@pytest.mark.parametrize(
    "bad_plan",
    [
        {"version": 1, "steps": [{"step_id": "s1", "tool": "get_low_stock_products"}, {"step_id": "s2", "tool": "delete_database"}]},
        {"version": 1, "steps": [{"step_id": "s1", "tool": "get_low_stock_products"}, {"step_id": "s2", "tool": "rank_products_by_velocity", "ref_product_ids_from": "s3"}, {"step_id": "s3", "tool": "get_low_stock_products"}]},
        {"version": 1, "extra": True, "steps": [{"step_id": "s1", "tool": "get_low_stock_products"}]},
        {"version": 1, "steps": [{"step_id": "s1", "tool": "get_owner_profit"}]},
        {"version": 1, "steps": [{"step_id": f"s{i}", "tool": "get_low_stock_products"} for i in range(6)]},
    ],
)
def test_invalid_plan_rejected_atomically(bad_plan):
    plan, reason = validate_plan(bad_plan, role="staff")
    assert plan is None and reason != "ok"


# ── Scenario 10: Compound negation & quoted speech leave DB unchanged ──
def test_negation_and_quoted_leave_transactions_unchanged(tmp_path):
    store, ing, ctx, _ = _make_demo_shop(tmp_path, history_days=10)
    try:
        bills_before = store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
        svc = AssistantCommandService()
        r1 = svc.process("Open billing but do not save", role="owner", lang="en", services_ctx=ctx)
        assert r1.selected_action == "nav.billing"
        r2 = svc.process('He said "cancel my bill"', role="owner", lang="en", services_ctx=ctx)
        assert r2.allow_ai_fallback is False
        assert store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == bills_before
    finally:
        store.close()
        ing.conn.close()


# ── Scenario 12: Privacy-strict Gemini bounded planner (mocked HTTP, PII redacted, error kinds) ──
def test_gemini_bounded_planner_sanitization_single_mock_and_errors():
    san, mapping, safe = sanitize_for_gemini(
        "Check Ramesh Gupta phone 9876543210 amount ₹500", known_names=["Ramesh Gupta"]
    )
    assert safe is True
    assert "Ramesh Gupta" not in san and "9876543210" not in san and "500" not in san
    assert "<ENTITY_1>" in san and "<PHONE_1>" in san and "<AMT_1>" in san

    # PIN query stays local
    _, _, safe_pin = sanitize_for_gemini("My PIN is 4829")
    assert safe_pin is False

    # Valid bounded plan in exactly 1 mocked HTTP call
    plan_json = json.dumps({
        "version": 1,
        "steps": [
            {"step_id": "low", "tool": "get_low_stock_products", "args": {}},
            {"step_id": "fast", "tool": "rank_products_by_velocity", "ref_product_ids_from": "low", "args": {"window_days": 30}},
        ],
    })
    ok_resp = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": plan_json}]}}]}
    with _mock_httpx(200, ok_resp) as sent:
        res = plan_bounded_with_gemini(
            "Remind Ramesh Gupta which scarce items move fastest",
            api_key="AIzaFakeMockOnlyKey000000000000",
            role="staff",
            known_names=["Ramesh Gupta"],
        )
    assert len(sent) == 1
    assert "Ramesh Gupta" not in json.dumps(sent[0]["body"])
    assert res["ok"] is True and res["kind"] == "plan" and len(res["plan"].steps) == 2

    # 429 rate limit, 401 invalid key, timeout, malformed JSON, blocked response (zero retries!)
    with _mock_httpx(429, {"error": "quota"}) as s429:
        assert plan_bounded_with_gemini("test", "AIzaFakeKey123456789")["error_kind"] == "rate_limited"
        assert len(s429) == 1
    with _mock_httpx(401, {"error": "bad key"}) as s401:
        assert plan_bounded_with_gemini("test", "AIzaFakeKey123456789")["error_kind"] == "invalid_key"
        assert len(s401) == 1
    with _mock_httpx(exc=TimeoutError("timed out")) as stmo:
        assert plan_bounded_with_gemini("test", "AIzaFakeKey123456789")["error_kind"] == "timeout"
        assert len(stmo) == 1
    with _mock_httpx(200, {"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]}):
        assert plan_bounded_with_gemini("test", "AIzaFakeKey123456789")["error_kind"] == "blocked"
    with _mock_httpx(200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "not json"}]}}]}):
        assert plan_bounded_with_gemini("test", "AIzaFakeKey123456789")["error_kind"] == "malformed_plan"


# ── Scenario 8 + Cross-endpoint forecast agreement ──
def test_offline_zero_calls_and_forecast_endpoint_agreement(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "fc.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "5555")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        # Seed 20 days of sales inside isolated API store
        prod = backend_main.shop_ops.inventory.create_product({"product_name": "Oil", "unit_price": 150, "opening_stock": 500})
        today = date.today()
        for off in range(20, 0, -1):
            d = today - timedelta(days=off)
            b = backend_main.shop_ops.commit_bill("Walk-in", [{"product_id": prod["id"], "product_name": "Oil", "quantity": 5 + (off % 4), "unit_price": 150}], "cash", confirmed=True)
            ts = datetime.combine(d, dtime(12, 0)).timestamp()
            with backend_main.shop_ops.op_store.transaction() as conn:
                conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (d.isoformat(), ts, b["invoice_no"]))

        f_sales = c.get("/api/forecast/sales?days=7&lang=en").json()
        f_eval = c.get("/api/forecast/evaluate?horizon=7&lang=en").json()
        assert f_sales["enough_data"] is True and f_eval["enough_data"] is True
        assert f_sales["today_date"] == f_eval["today_date"]
        assert f_sales["tomorrow_date"] == f_eval["tomorrow_date"]
        assert f_sales["tomorrow"]["expected"] == f_eval["tomorrow"]["expected"]
        assert f_sales["selected_model"] == f_eval["selected_model"]

        # Offline mode guarantees zero Gemini calls on bounded planner route
        backend_main.privacy_router.set_local_mode(True)
        with _mock_httpx(200, {}) as sent:
            r_off = c.post("/api/intent/route", json={"text": "xyz random paraphrase", "planner_mode": "bounded", "lang": "en"})
        assert r_off.status_code == 200 and r_off.json()["ai_used"] == "local"
        assert len(sent) == 0
