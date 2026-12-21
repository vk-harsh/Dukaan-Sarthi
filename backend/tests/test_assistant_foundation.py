"""
Night 5A comprehensive backend suite covering:
  - Unified contracts & risk classification
  - Scoped negation, compound safe-nav+negated-write, quoted speech, how-to questions, contrastive edits
  - Multilingual + tense-aware `kal` disambiguation + ordinal clarification
  - Allowlisted business tools backed by real synthetic SQLite/DuckDB shop data
  - Role permissions (owner vs staff)
  - Bound confirmation security (spoken/wake_word blocked on writes, draft revision bump, role switch, expiry)
  - Offline privacy enforcement & secret scrubbing
  - Draft corrections (no active draft vs active draft)
  - Cancellation & emergency stop
  - Full 200+ command fixture evaluation harness + latency measurement
"""

from __future__ import annotations

import json
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from asistent.command_policy import effective_ai_provider, is_cloud_allowed, scrub_sensitive_text
from asistent.command_service import AssistantCommandService
from asistent.context import AssistantContextStore
from asistent.contracts import CommandClass, ErrorCode, ExecutionStatus, RiskCategory
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.op_store import OperationalStore
from bi_engine.shop_ops import ShopOperationsService

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "assistant_commands_night5a.json"


def _make_shop_ctx(tmp_path):
    store = OperationalStore(str(tmp_path / "shop.db"))
    ing = create_ingestion_skill(str(tmp_path / "shop.duckdb"))
    ops = ShopOperationsService(store, ing)
    live = LiveAnalytics(ing, store)
    p1 = ops.inventory.create_product({"product_name": "Sugar", "category": "Grocery", "unit_price": 50, "purchase_price": 40, "opening_stock": 200, "reorder_level": 20})
    p2 = ops.inventory.create_product({"product_name": "Tea Pack", "category": "Beverages", "unit_price": 120, "purchase_price": 90, "opening_stock": 3, "reorder_level": 10})

    today = date.today()
    for offset in range(35, 0, -1):
        d = today - timedelta(days=offset)
        b = ops.commit_bill("Walk-in", [{"product_id": p1["id"], "product_name": "Sugar", "quantity": 4 + (offset % 5), "unit_price": 50}], "cash", confirmed=True)
        ts = datetime.combine(d, dtime(12, 0)).timestamp()
        with store.transaction() as conn:
            conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (d.isoformat(), ts, b["invoice_no"]))
    # Today bill
    ops.commit_bill("Walk-in", [{"product_id": p2["id"], "product_name": "Tea Pack", "quantity": 2, "unit_price": 120}], "upi", confirmed=True)
    # FIFO credit: ₹500 aged 45d + ₹1,000 aged 1d
    now_ts = time.time()
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO khata_entries (customer, action, item, quantity, unit, amount_paise, source_type, source_ref, created_at, is_undone) "
            "VALUES ('Ramesh', 'udhaar_debit', '', 1, 'unit', 50000, 'manual', '', ?, 0)",
            (now_ts - 45 * 86400,),
        )
        conn.execute(
            "INSERT INTO khata_entries (customer, action, item, quantity, unit, amount_paise, source_type, source_ref, created_at, is_undone) "
            "VALUES ('Ramesh', 'udhaar_debit', '', 1, 'unit', 100000, 'manual', '', ?, 0)",
            (now_ts - 1 * 86400,),
        )
    live.rebuild()
    return store, ing, SimpleNamespace(shop_ops=ops, ingestion_skill=ing)


@pytest.mark.parametrize(
    "utterance",
    [
        "Do not open billing",
        "Don't open billing",
        "Don't save the bill",
        "Do not cancel this bill",
        "Don't give him credit",
        "Bill mat banao",
        "Billing mat kholo",
        "Save mat karo",
        "Udhaar mat likho",
        "Cancel mat karna",
        "बिल मत बनाओ।",
        "बिल सेव मत करो।",
        "उधार मत लिखो।",
    ],
)
def test_negation_blocks_execution_and_ai_fallback(utterance):
    svc = AssistantCommandService()
    res = svc.process(utterance, role="owner", input_source="typed", lang="en")
    assert res.status == ExecutionStatus.CANCELLED
    assert res.allow_ai_fallback is False
    assert res.error_code == ErrorCode.NEGATED_COMMAND
    assert res.selected_action is None


def test_compound_quoted_howto_and_contrastive():
    svc = AssistantCommandService()
    # Compound: allow safe nav, suppress negated write
    comp = svc.process("Billing kholo, lekin bill save mat karna", role="owner", lang="en")
    assert comp.command_class == CommandClass.NAVIGATION
    assert comp.selected_action == "nav.billing"
    assert "did not run" in comp.message.lower()

    # How-to question: read-only guidance
    ht = svc.process("How do I cancel a bill?", role="owner", lang="en")
    assert ht.command_class == CommandClass.READ
    assert ht.normalized_intent == "help_guidance"
    assert ht.allow_ai_fallback is False

    # Quoted command: ignored
    qt = svc.process('He said "cancel the bill"', role="owner", lang="en")
    assert qt.normalized_intent == "quoted_command_ignored"
    assert qt.allow_ai_fallback is False

    # Contrastive
    ct = svc.process("I said open inventory, not billing", role="owner", lang="en")
    assert ct.command_class == CommandClass.NAVIGATION
    assert ct.selected_action == "nav.maal"


def test_kal_disambiguation_and_ordinal_resolution(tmp_path):
    store, ing, ctx = _make_shop_ctx(tmp_path)
    try:
        svc = AssistantCommandService()
        # Past tense -> yesterday sales directly
        past = svc.process("Kal kitni bikri hui?", role="owner", lang="hinglish", services_ctx=ctx)
        assert past.tool_name == "get_yesterday_sales"
        assert past.status == ExecutionStatus.SUCCEEDED

        # Future tense -> tomorrow forecast directly
        fut = svc.process("Kal kitni bikri ho sakti hai?", role="owner", lang="en", services_ctx=ctx)
        assert fut.tool_name == "get_sales_forecast"
        assert fut.result_data["tomorrow"]["business_date"] == (date.today() + timedelta(days=1)).isoformat()

        # Ambiguous bare `kal ki bikri` -> asks clarification, resolved by ordinal "second" / "doosra"
        amb = svc.process("Kal ki bikri", role="owner", lang="en", session_id="s_kal", services_ctx=ctx)
        assert amb.status == ExecutionStatus.NEEDS_CLARIFICATION
        assert amb.error_code == ErrorCode.AMBIGUOUS_TIME_REFERENCE
        assert len(amb.clarification_options) == 2

        resolved = svc.process("doosra", role="owner", lang="en", session_id="s_kal", services_ctx=ctx)
        assert resolved.tool_name == "get_sales_forecast"
        assert resolved.status == ExecutionStatus.SUCCEEDED
    finally:
        store.close()
        ing.conn.close()


def test_business_tools_and_fifo_credit_ageing_and_rbac(tmp_path):
    store, ing, ctx = _make_shop_ctx(tmp_path)
    try:
        svc = AssistantCommandService()
        # Exact FIFO ageing via assistant tool
        cr = svc.process("How much money is pending for more than 30 days?", role="staff", lang="en", services_ctx=ctx)
        assert cr.tool_name == "get_credit_ageing"
        assert cr.result_data["total_outstanding"] == 1500.0
        assert cr.result_data["overdue_30_plus"] == 500.0
        assert "₹500" in cr.message

        # Low stock
        ls = svc.process("Which products are low in stock?", role="staff", lang="en", services_ctx=ctx)
        assert ls.tool_name == "get_low_stock_products"
        assert any(i["product_name"] == "Tea Pack" for i in ls.result_data["items"])

        # Owner-only profit blocked for staff, allowed for owner
        st_prof = svc.process("What is my profit this month?", role="staff", lang="en", services_ctx=ctx)
        assert st_prof.status == ExecutionStatus.FAILED
        assert st_prof.error_code == ErrorCode.PERMISSION_REQUIRED
        ow_prof = svc.process("What is my profit this month?", role="owner", lang="en", services_ctx=ctx)
        assert ow_prof.status == ExecutionStatus.SUCCEEDED
        assert ow_prof.tool_name == "get_owner_profit"

        # Allowlist rejects unknown tools & SQL injection args
        assert DEFAULT_TOOL_REGISTRY.execute("drop_all_tables", {}, ctx, "owner")["error_code"] == ErrorCode.UNKNOWN_TOOL
        assert DEFAULT_TOOL_REGISTRY.execute("get_today_summary", {"metric": "DROP TABLE bills"}, ctx, "owner")["error_code"] == ErrorCode.INVALID_TOOL_ARGS
    finally:
        store.close()
        ing.conn.close()


def test_confirmation_binding_spoken_block_draft_revision_and_role_switch():
    ctx_store = AssistantContextStore(confirm_ttl=5.0)
    svc = AssistantCommandService(context_store=ctx_store)

    # Create a khata write intent -> binds confirmation token with spoken_confirm_allowed=False
    wr = svc.process("Sharma ji ke 500 udhaar likh do", role="staff", input_source="microphone", lang="en", session_id="sess1")
    assert wr.command_class == CommandClass.FINANCIAL_WRITE
    assert wr.requires_confirmation is True
    assert wr.spoken_confirm_allowed is False
    assert wr.confirmation_token is not None

    # Spoken "yes" MUST be blocked!
    sp_yes = svc.process("yes", role="staff", input_source="microphone", lang="en", session_id="sess1")
    assert sp_yes.error_code == ErrorCode.SPOKEN_CONFIRM_FORBIDDEN
    assert sp_yes.status == ExecutionStatus.AWAITING_CONFIRMATION

    # Wake-word "confirm" MUST be blocked!
    ww_yes = svc.process("confirm", role="staff", input_source="wake_word", lang="en", session_id="sess1")
    assert ww_yes.error_code == ErrorCode.SPOKEN_CONFIRM_FORBIDDEN

    # Draft change invalidates the bound confirmation (STALE_DRAFT)
    ctx_store.set_draft("sess1", "staff", "khata", {"customer": "Sharma", "amount": 750})
    tok, err = ctx_store.validate_confirmation("sess1", "staff", "typed")
    assert tok is None and err == ErrorCode.STALE_DRAFT

    # Role switch clears pending confirmation immediately
    ctx_store.bind_confirmation("sess1", "staff", "op_x", "write_khata", "form.khata_add", {"amount": 500}, spoken_confirm_allowed=False)
    tok2, err2 = ctx_store.validate_confirmation("sess1", "owner", "typed")
    assert tok2 is None and err2 == ErrorCode.PERMISSION_REQUIRED


def test_draft_corrections_and_cancellation():
    svc = AssistantCommandService()
    no_d = svc.process("Make it 5", role="staff", lang="en", session_id="sd")
    assert no_d.error_code == ErrorCode.NO_ACTIVE_DRAFT

    svc.context.set_draft("sd", "staff", "billing", {"items": [{"name": "Maggi", "qty": 2}]})
    ok_d = svc.process("Actually make that five packets", role="staff", lang="en", session_id="sd")
    assert ok_d.status == ExecutionStatus.SUCCEEDED
    assert ok_d.arguments["quantity"] == 5.0

    # Stop before saving vs already completed
    op_id, _ = svc.context.begin_operation("sd", "staff", "op_active")
    st1 = svc.process("Ruk jao", role="staff", lang="en", session_id="sd")
    assert st1.cancelled is True
    assert "before saving" in st1.message.lower()
    assert svc.context.is_cancelled("sd", "staff", op_id) is True

    svc.context.begin_operation("sd", "staff", "op_done")
    svc.context.mark_completed("sd", "staff", "op_done")
    # Force active back only to simulate racing stop right after commit
    st_obj = svc.context._sessions["sd"]
    st_obj.active_operation_id = "op_done"
    st2 = svc.process("Stop", role="staff", lang="en", session_id="sd")
    assert "already finished" in st2.message.lower()


def test_offline_privacy_gate_and_secret_scrubbing():
    assert effective_ai_provider("gemini", local_mode=True, submission_mode=False) == "local"
    assert effective_ai_provider("gemini", local_mode=False, submission_mode=True) == "local"
    assert effective_ai_provider("gemini", local_mode=True, submission_mode=True) == "local"
    assert effective_ai_provider("gemini", local_mode=False, submission_mode=False) == "gemini"
    assert is_cloud_allowed("gemini", local_mode=True, submission_mode=False) is False

    raw = "Failed calling https://api.example?key=AIzaSyDummyFakeSecret1234567890 with Bearer eyJhbGciOiJIUzI1NiJ9.abcdef PIN: 4829\nTraceback (most recent call last):\n  secret line"
    scrubbed = scrub_sensitive_text(raw, ("AIzaSyDummyFakeSecret1234567890",))
    assert "AIzaSyDummy" not in scrubbed
    assert "eyJhbGci" not in scrubbed
    assert "4829" not in scrubbed
    assert "secret line" not in scrubbed


def test_eval_fixture_200_plus_commands():
    cases = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert len(cases) >= 200
    svc = AssistantCommandService()
    latencies_ms = []
    failures = []
    for c in cases:
        role = c.get("role", "owner")
        sid = f"eval_{c['id']}"
        t0 = time.perf_counter()
        res = svc.process(c["text"], role=role, lang=c.get("lang", "en"), session_id=sid, assistant_name="Raju" if c["text"].startswith("Raju") else "Sarthi")
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        ok = True
        if "expect_class" in c and res.command_class.value != c["expect_class"]:
            ok = False
        if "expect_intent" in c and res.normalized_intent != c["expect_intent"]:
            ok = False
        if "expect_action" in c and res.selected_action != c["expect_action"]:
            ok = False
        if "expect_tool" in c and res.tool_name != c["expect_tool"]:
            ok = False
        if "expect_error" in c and (res.error_code.value if res.error_code else None) != c["expect_error"]:
            ok = False
        if "expect_confirm" in c and res.requires_confirmation != c["expect_confirm"]:
            ok = False
        if c.get("expect_no_fallback") and res.allow_ai_fallback is not False:
            ok = False
        if not ok:
            failures.append((c["id"], c["text"], res.command_class.value, res.normalized_intent, res.selected_action, res.tool_name, res.error_code))
    assert not failures, f"Eval failures ({len(failures)}/{len(cases)}): {failures[:10]}"
    avg_ms = sum(latencies_ms) / len(latencies_ms)
    assert avg_ms < 50.0  # pure local deterministic parsing must be blazing fast
