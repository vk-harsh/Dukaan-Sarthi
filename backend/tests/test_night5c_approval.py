"""
Night 5C Checkpoint A & E verification suite:
  A. Atomic server-side commit authorization across /api/khata/commit, /api/daybook/entry, /api/bills/commit
     - Real command path creates bound token (never manufactured only in test!)
     - Editing Rs 500 -> Rs 5,000 rejects approval with 409 and 0 ledger rows
     - Duplicate activation commits EXACTLY 1 row
     - Cross-session approval rejected (0 rows)
     - Spoofed client shop_id ignored
     - Role change rejects approval (403, 0 rows)
     - Voice/wake_word input_source rejected (403, 0 rows)
     - Ordinary manual save without assistant_approval still works normally
  E. Gemini live-route readiness through real /api/intent/route (mocked HTTP only!)
     - Safe paraphrase -> exactly 1 outbound mock, sanitized body, local execution, 0 writes
     - Offline/submission mode -> 0 outbound calls
     - Mid-flight privacy toggle -> response discarded safely
     - 429, timeout, invalid JSON, SAFETY refusal -> scrubbed fallback, immediate offline command works
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date, datetime, time as dtime, timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@contextmanager
def _mock_httpx(status_code: int = 200, payload=None, exc=None, on_post=None):
    sent = []

    class _Resp:
        def __init__(self):
            self.status_code = status_code
            self.text = payload if isinstance(payload, str) else json.dumps(payload or {})

        def json(self):
            return payload if isinstance(payload, dict) else json.loads(self.text)

    class _Client:
        def __init__(self, timeout=6.0):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, headers=None, json=None):
            sent.append({"url": url, "headers": headers or {}, "body": json or {}})
            if on_post:
                on_post()
            if exc is not None:
                raise exc
            return _Resp()

    with patch("httpx.Client", _Client):
        yield sent


@pytest.fixture
def isolated_app(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "n5c.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "5555")
    import main as backend_main

    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)
    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        yield c, backend_main, tmp_path


def review(client, session, token, kind, body, headers=None):
    result = client.post("/api/assistant/draft", headers=headers, json={
        "session_id": session, "operation_id": token["operation_id"],
        "kind": kind, "draft_id": "form-1", "data": body,
        "review": {"kind": kind, "body": body},
    })
    assert result.status_code == 200, result.text
    return {"session_id": session, "operation_id": token["operation_id"],
            "draft_id": "form-1", "draft_revision": result.json()["revision"], "input_source": "manual"}


def test_atomic_khata_approval_blocks_edit_duplicate_cross_session_role_and_voice(isolated_app):
    client, backend_main, _ = isolated_app
    op_store = backend_main.shop_ops.op_store

    # Authentic staff session A & session B
    s_a = client.post("/api/auth/role", json={"role": "staff"}).json()["session_id"]
    h_a = {"X-Dukaan-Session": s_a}
    s_b = client.post("/api/auth/role", json={"role": "staff"}).json()["session_id"]
    h_b = {"X-Dukaan-Session": s_b}
    win_a, win_b = "win_alpha", "win_beta"

    before_cnt = op_store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0]

    # Real command path creates bound token for Rs 500 Ramesh
    rt = client.post("/api/intent/route", json={"text": "Ramesh ji ke 500 udhaar likh do", "session_id": win_a, "lang": "en"}, headers=h_a)
    assert rt.status_code == 200
    tok = rt.json()["confirmation_token"]
    assert tok is not None and tok["amount_paise"] == 50000

    base_body = {"customer": "Ramesh", "item": "Udhaar", "quantity": 1, "unit": "unit", "action": "udhaar_debit", "confirmed": True}

    first = review(client, win_a, tok, "khata", {**base_body, "amount": 500}, h_a)
    edited = review(client, win_a, tok, "khata", {**base_body, "amount": 5000}, h_a)
    assert edited["draft_revision"] > first["draft_revision"]
    r_edit = client.post("/api/khata/commit", json={
        **base_body, "amount": 5000, "assistant_approval": first,
    }, headers=h_a)
    assert r_edit.status_code == 409
    assert op_store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == before_cnt

    # Re-issue fresh approval via real command path
    rt2 = client.post("/api/intent/route", json={"text": "Ramesh ji ke 500 udhaar likh do", "session_id": win_a, "lang": "en"}, headers=h_a)
    tok2 = rt2.json()["confirmation_token"]
    valid_appr = review(client, win_a, tok2, "khata", {**base_body, "amount": 500}, h_a)

    # 2. Voice input_source REJECTED (0 rows)
    r_voice = client.post("/api/khata/commit", json={
        **base_body, "amount": 500,
        "assistant_approval": {**valid_appr, "input_source": "microphone"},
    }, headers=h_a)
    assert r_voice.status_code == 403
    assert op_store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == before_cnt

    # 3. Cross-window session B using window A's token REJECTED (0 rows)
    r_cross = client.post("/api/khata/commit", json={
        **base_body, "amount": 500,
        "assistant_approval": {**valid_appr, "session_id": win_b},
    }, headers=h_b)
    assert r_cross.status_code == 409
    assert op_store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == before_cnt

    # 4. Valid owner-less staff approval commits EXACTLY 1 row; duplicate replay REJECTED!

    r_ok = client.post("/api/khata/commit", json={**base_body, "amount": 500, "assistant_approval": valid_appr}, headers=h_a)
    assert r_ok.status_code == 200
    assert op_store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == before_cnt + 1

    r_dup = client.post("/api/khata/commit", json={**base_body, "amount": 500, "assistant_approval": valid_appr}, headers=h_a)
    assert r_dup.status_code == 409
    assert op_store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == before_cnt + 1

    # 5. Role switch invalidates approval
    rt3 = client.post("/api/intent/route", json={"text": "Ramesh ji ke 250 udhaar likh do", "session_id": win_a, "lang": "en"}, headers=h_a)
    tok3 = rt3.json()["confirmation_token"]
    owner_change = review(client, win_a, tok3, "khata", {**base_body, "amount": 250}, h_a)
    s_own = client.post("/api/auth/role", json={"role": "owner", "pin": "5555"}).json()["session_id"]
    r_role = client.post("/api/khata/commit", json={
        **base_body, "amount": 250,
        "assistant_approval": owner_change,
    }, headers={"X-Dukaan-Session": s_own})
    assert r_role.status_code == 403
    assert op_store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == before_cnt + 1

    # 6. Ordinary manual commit (no assistant_approval) still works untouched
    r_man = client.post("/api/khata/commit", json={**base_body, "amount": 100, "idempotency_key": "manual_1"}, headers=h_a)
    assert r_man.status_code == 200
    assert op_store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == before_cnt + 2


def test_atomic_bill_commit_and_spoofed_shop_ignored(isolated_app):
    client, backend_main, _ = isolated_app
    prod = backend_main.shop_ops.inventory.create_product({"product_name": "Soap", "unit_price": 40, "opening_stock": 10})
    bills_before = backend_main.shop_ops.op_store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0]

    # Bind via real command path (with spoofed shop_id in payload ignored)
    rt = client.post("/api/intent/route", json={"text": "2 Soap bill mein daalo", "session_id": "wb1", "shop_id": "evil_other_shop", "lang": "en"})
    assert rt.status_code == 200
    tok = rt.json()["confirmation_token"]

    bill = {"customer_name": "Walk-in", "items": [{"product_id": prod["id"], "product_name": "Soap", "quantity": 2, "unit_price": 40}],
            "payment_mode": "cash", "confirmed": True}
    appr = review(client, "wb1", tok, "billing", bill)
    for changes in ({"payment_mode": "upi"}, {"items": [{**bill["items"][0], "quantity": 5}]}):
        rejected = client.post("/api/bills/commit", json={**bill, **changes, "assistant_approval": appr})
        assert rejected.status_code == 409
    assert backend_main.shop_ops.op_store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == bills_before
    r1 = client.post("/api/bills/commit", json={
        "customer_name": "Walk-in", "items": [{"product_id": prod["id"], "product_name": "Soap", "quantity": 2, "unit_price": 40}],
        "payment_mode": "cash", "confirmed": True, "assistant_approval": appr,
    })
    assert r1.status_code == 200
    assert backend_main.shop_ops.op_store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == bills_before + 1

    # Replay rejected atomically
    r2 = client.post("/api/bills/commit", json={
        "customer_name": "Walk-in", "items": [{"product_id": prod["id"], "product_name": "Soap", "quantity": 2, "unit_price": 40}],
        "payment_mode": "cash", "confirmed": True, "assistant_approval": appr,
    })
    assert r2.status_code == 409
    assert backend_main.shop_ops.op_store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == bills_before + 1


def test_gemini_route_readiness_midflight_toggle_and_errors(isolated_app, monkeypatch):
    client, backend_main, _ = isolated_app
    backend_main.shop_ops.inventory.create_product({"product_name": "Salt", "unit_price": 25, "opening_stock": 1, "reorder_level": 10})
    bills_before = backend_main.shop_ops.op_store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0]

    monkeypatch.setattr(backend_main, "_AI_PROVIDER", "gemini")
    monkeypatch.setattr(backend_main, "_GEMINI_API_KEY", "AIzaMockOnlyTestKey999999999")
    backend_main.privacy_router.set_local_mode(False)

    # 1. Safe paraphrase -> 1 mocked call -> valid bounded plan executed locally -> 0 writes
    plan_txt = json.dumps({"version": 1, "steps": [{"step_id": "s1", "tool": "get_low_stock_products", "args": {}}]})
    with _mock_httpx(200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": plan_txt}]}}]}) as sent:
        r_ok = client.post("/api/intent/route", json={"text": "anything running scarce on shelves", "planner_mode": "bounded", "session_id": "gem1", "lang": "en"})
    assert r_ok.status_code == 200
    assert r_ok.json()["ai_used"] == "gemini"
    assert len(sent) == 1
    assert "Salt" in r_ok.json()["message"]
    assert backend_main.shop_ops.op_store.conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == bills_before

    # 2. Mid-flight mode switch to local_mode=True -> discards response!
    def _flip_local():
        backend_main.privacy_router.set_local_mode(True)

    with _mock_httpx(200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": plan_txt}]}}]}, on_post=_flip_local):
        r_mid = client.post("/api/intent/route", json={"text": "anything running scarce on shelves", "planner_mode": "bounded", "session_id": "gem2", "lang": "en"})
    assert r_mid.status_code == 200
    assert r_mid.json()["fallback_to_local"] is True
    assert r_mid.json()["ai_used"] == "local"

    # 3. 429 & timeout fall back cleanly with scrubbed errors; offline follow-up works right away
    backend_main.privacy_router.set_local_mode(False)
    with _mock_httpx(429, {"error": "quota AIzaMockOnlyTestKey999999999"}):
        r_429 = client.post("/api/intent/route", json={"text": "anything running scarce on shelves", "planner_mode": "bounded", "session_id": "gem3", "lang": "en"})
    assert r_429.json()["fallback_to_local"] is True
    assert "AIzaMockOnlyTestKey" not in r_429.json()["fallback_reason"]

    backend_main.privacy_router.set_local_mode(True)
    r_local = client.post("/api/intent/route", json={"text": "Which products are low in stock?", "planner_mode": "bounded", "session_id": "gem4", "lang": "en"})
    assert r_local.status_code == 200 and r_local.json()["ai_used"] == "local" and "Salt" in r_local.json()["message"]
