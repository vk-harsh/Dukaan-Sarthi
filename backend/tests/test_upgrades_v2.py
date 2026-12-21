"""Tests for the 5 v2 upgrades: Hinglish lexicon, BYOK Gemini planner, Billing POS, Dashboard summary, and Auto mode persistence."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from asistent.gemini_planner import mask_api_key, plan_with_gemini, sanitize_api_error, validate_gemini_plan
from bi_engine.hinglish_lexicon import normalize_indian_numbers_and_units, preprocess_kirana_utterance
from bi_engine.intent_router import route_utterance
import main as backend_main


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUBMISSION_MODE", "1")
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "test_v2.duckdb"))
    monkeypatch.setenv("DUKAAN_OP_DB_PATH", str(tmp_path / "test_v2_op.sqlite"))
    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        yield c


HEADERS: dict[str, str] = {}


@pytest.mark.parametrize(
    "utterance,expected_type,expected_sub",
    [
        ("bhai zara dashboard kholo", "CONTROL", "switch_screen"),
        ("home pe jao please", "CONTROL", "switch_screen"),
        ("yaar billing kholo", "CONTROL", "switch_screen"),
        ("naya bill banana hai", "CONTROL", "switch_screen"),
        ("ek kaam kar parchi kato", "CONTROL", "switch_screen"),
        ("sun khata dikhao", "CONTROL", "switch_screen"),
        ("udhaar wala page kholo", "CONTROL", "switch_screen"),
        ("insights dikhao bhai", "CONTROL", "switch_screen"),
        ("charts kholo", "CONTROL", "switch_screen"),
        ("data sources kholo", "CONTROL", "switch_screen"),
        ("excel upload karna hai", "CONTROL", "switch_screen"),
        ("help dikhao", "CONTROL", "switch_screen"),
        ("neeche scroll karo", "CONTROL", "scroll_page"),
        ("upar jao", "CONTROL", "scroll_page"),
        ("peeche jao", "CONTROL", "switch_screen"),
        ("pdf export karo", "CONTROL", "export_pdf"),
        ("excel nikalo", "CONTROL", "export_excel"),
        ("csv download karo", "CONTROL", "export_excel"),
        ("guide mode lagao", "CONTROL", "set_copilot_mode"),
        ("approve mode karo", "CONTROL", "set_copilot_mode"),
        ("auto mode chalu karo", "CONTROL", "set_copilot_mode"),
        ("staff mode mein jao", "CONTROL", "switch_role"),
        ("owner mode kholo", "CONTROL", "switch_role"),
        ("hindi mein dikhao", "CONTROL", "set_ui_lang"),
        ("english karo", "CONTROL", "set_ui_lang"),
        ("bill clear karo", "CONTROL", "clear_bill_cart"),
        ("bill save karo", "CONTROL", "save_bill_cart"),
        ("2 kilo chini bill mein daalo", "WRITE", "write_bill"),
        ("Sharma ji ke paanch sau udhaar likh do", "WRITE", "write_khata"),
        ("Gupta ji ne hazaar jama kar diye", "WRITE", "write_khata"),
        ("Verma ji se 500 vasooli aayi", "WRITE", "write_khata"),
        ("200 chai pani kharcha likho", "WRITE", "write_daybook"),
        ("aaj ki bikri kitni hui", "READ", "nl2sql"),
        ("aaj ka galla dikhao", "READ", "nl2sql"),
        ("aaj kitne bill kate", "READ", "nl2sql"),
        ("sabse zyada kya bika", "READ", "nl2sql"),
        ("jinka stock kam hai unki list dikhao", "READ", "nl2sql"),
        ("GST kitna bana", "READ", "nl2sql"),
    ],
)
def test_hinglish_kirana_lexicon_38_variations(utterance: str, expected_type: str, expected_sub: str):
    routed = route_utterance(utterance)
    assert routed["intent_type"] == expected_type, f"Failed for {utterance!r}: {routed}"
    assert routed["sub_intent"] == expected_sub, f"Failed sub_intent for {utterance!r}: {routed}"


def test_normalizer_indian_numbers_and_devanagari():
    norm = preprocess_kirana_utterance("भाई ज़रा चीनी का हिसाब बताओ")
    assert "chini" in norm
    assert "hisab" in norm
    num_norm = normalize_indian_numbers_and_units("dedh kilo chini aur paanch sau rupay")
    assert "1.5" in num_norm
    assert "500" in num_norm


def test_staff_rbac_blocks_profit_analytics():
    routed = route_utterance("pichle mahine kitna munafa hua")
    assert routed["intent_type"] == "READ"
    assert routed["allowed_roles"] == ["owner"]


def test_gemini_planner_validation_and_safety_boundaries():
    key = "mock-gemini-FakeSecretKeyForTesting123456"
    assert "FakeSecret" not in mask_api_key(key)
    assert "FakeSecret" not in sanitize_api_error(f"Error calling Gemini with {key}", key)

    # Reject unknown target_id
    bad = validate_gemini_plan(
        {"intent_type": "CONTROL", "sub_intent": "hack", "target_id": "os.shell_exec"},
        role="owner",
        original_utterance="hack shell",
    )
    assert bad is None or bad.get("intent_type") == "UNKNOWN"

    # Reject owner-only target for staff
    with pytest.raises(PermissionError):
        validate_gemini_plan(
            {"intent_type": "CONTROL", "sub_intent": "switch_screen", "target_id": "nav.settings"},
            role="staff",
            original_utterance="settings kholo",
        )

    # Force write_confirm + prefill_confirm on WRITE actions even if Gemini suggests auto-click
    write_plan = validate_gemini_plan(
        {
            "intent_type": "WRITE",
            "sub_intent": "write_khata",
            "target_id": "form.khata_add",
            "customer": "Sharma ji",
            "amount": 500,
        },
        role="owner",
        original_utterance="Sharma ji ke 500 udhaar likh do",
    )
    assert write_plan is not None
    assert write_plan["risk"] == "write_confirm"
    assert write_plan["ui_plan"][-1]["action"] == "prefill_confirm"


UNKNOWN_PHRASE = "kuch ajeeb sa bolo yaar"


@contextmanager
def _fake_gemini_http(plan=None, *, raw=None, status=200, text="", exc=None):
    """Replace only the planner's HTTP client; yields the request bodies it sent."""
    sent: list[dict] = []
    reply = raw if raw is not None else json.dumps(plan or {})

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, _url, headers=None, json=None):
            sent.append(json)
            if exc:
                raise exc
            return SimpleNamespace(
                status_code=status,
                text=text,
                json=lambda: {"candidates": [{"content": {"parts": [{"text": reply}]}}]},
            )

    with patch("httpx.Client", FakeClient):
        yield sent


def _enable_gemini(client: TestClient) -> None:
    # Night 5A enforces PrivacyRouterSkill: local_mode must be explicitly turned off before cloud Gemini runs.
    r_priv = client.post("/api/privacy/local-mode", headers=HEADERS, json={"enabled": False})
    assert r_priv.status_code == 200
    r = client.post(
        "/api/ai/config",
        headers=HEADERS,
        json={"ai_provider": "gemini", "api_key": "mock-gemini-MockedKeyForUnitTests999"},
    )
    assert r.status_code == 200


def _disable_gemini(client: TestClient) -> None:
    client.post("/api/ai/config", headers=HEADERS, json={"ai_provider": "local", "clear_key": True})
    client.post("/api/privacy/local-mode", headers=HEADERS, json={"enabled": True})


def test_gemini_prompt_has_schema_but_no_row_values_and_unknown_keeps_local_help(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    r_load = client.post("/api/sample-datasets/load", headers=HEADERS, json={"filename": "general_store_sales.csv"})
    table = r_load.json()["table_name"]
    product = client.get(f"/api/bills/catalog?table={table}", headers=HEADERS).json()["items"][0]["product_name"]
    _enable_gemini(client)
    try:
        with _fake_gemini_http({"intent_type": "UNKNOWN"}) as sent:
            r = client.post("/api/intent/route", headers=HEADERS, json={"text": UNKNOWN_PHRASE})
    finally:
        _disable_gemini(client)
    prompt = sent[0]["contents"][0]["parts"][0]["text"]
    assert table in prompt and "product_name" in prompt
    assert product not in prompt
    assert r.status_code == 200
    assert r.json()["ai_used"] == "local"
    assert "Samajh nahi aaya" in r.json()["message"]


def test_gemini_owner_only_plan_is_403_for_staff(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    _enable_gemini(client)
    try:
        with patch("main._current_role", return_value="staff"):
            for plan in (
                {"intent_type": "CONTROL", "target_id": "nav.settings"},
                {"intent_type": "READ", "nl_question": "total profit"},
            ):
                with _fake_gemini_http(plan):
                    r = client.post("/api/intent/route", headers=HEADERS, json={"text": UNKNOWN_PHRASE})
                assert r.status_code == 403
                assert "Owner permission required" in r.json()["detail"]
    finally:
        _disable_gemini(client)


def test_gemini_byok_api_and_offline_fallback(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    # 1. Default must be Local Offline
    cfg0 = client.get("/api/ai/config", headers=HEADERS).json()
    assert cfg0["ai_provider"] == "local"
    assert cfg0["effective_provider"] == "local"

    # 2. Cannot enable Gemini without key
    r_nokey = client.post("/api/ai/config", headers=HEADERS, json={"ai_provider": "gemini"})
    assert r_nokey.status_code == 400

    # 3. Enable Gemini with key (also requires explicit opt-out of Local Mode)
    client.post("/api/privacy/local-mode", headers=HEADERS, json={"enabled": False})
    r_set = client.post(
        "/api/ai/config",
        headers=HEADERS,
        json={"ai_provider": "gemini", "api_key": "mock-gemini-MockedKeyForUnitTests999"},
    )
    assert r_set.status_code == 200
    assert r_set.json()["effective_provider"] == "gemini"
    assert "MockedKey" not in r_set.json()["masked_key"]

    # 4. Gemini resolves a phrase the offline rules do not understand.
    #    Only the HTTP layer is faked, so the real planner call and its contract are exercised.
    plan = {"intent_type": "CONTROL", "sub_intent": "switch_screen", "target_id": "nav.billing"}
    with _fake_gemini_http(plan) as sent:
        r_ok = client.post("/api/intent/route", headers=HEADERS, json={"text": UNKNOWN_PHRASE})
    assert r_ok.status_code == 200
    assert r_ok.json()["ai_used"] == "gemini"
    assert r_ok.json()["target_id"] == "nav.billing"
    assert r_ok.json()["ui_plan"][0]["target_id"] == "nav.billing"
    assert len(sent) == 1
    assert UNKNOWN_PHRASE in sent[0]["contents"][0]["parts"][0]["text"]

    # 5. Network failure, bad key or bad JSON falls back to Local Offline without leaking the key
    leaky = "Timeout contacting Gemini with key=mock-gemini-MockedKeyForUnitTests999"
    for failure in (
        {"exc": RuntimeError(leaky)},
        {"status": 400, "text": leaky},
        {"raw": "not json"},
    ):
        with _fake_gemini_http(**failure):
            r_fb = client.post("/api/intent/route", headers=HEADERS, json={"text": UNKNOWN_PHRASE})
        assert r_fb.status_code == 200
        body = r_fb.json()
        assert body["ai_used"] == "local"
        assert body["intent_type"] == "UNKNOWN"
        assert body["fallback_to_local"] is True
        assert body["fallback_reason"]
        assert "MockedKey" not in body["fallback_reason"]

    # 6. Clear key restores clean Local Offline
    r_clr = client.post("/api/ai/config", headers=HEADERS, json={"ai_provider": "local", "clear_key": True})
    assert r_clr.status_code == 200
    assert r_clr.json()["has_key"] is False


def test_obsidian_summary_is_private_and_owner_only(client: TestClient):
    with patch("main._current_role", return_value="staff"):
        assert client.get("/api/obsidian/daily").status_code == 403
    with patch("main._current_role", return_value="owner"):
        result = client.get("/api/obsidian/daily")
        assert result.status_code == 200
        assert set(result.json()) == {
            "business_date", "todays_sales", "todays_bills_count", "cash_in_galla", "pending_udhaar"
        }


def test_billing_pos_mrp_cap_cgst_sgst_idempotency_and_dashboard(client: TestClient):
    # Load sample dataset so catalog has items
    r_sample = client.post("/api/sample-datasets/load", headers=HEADERS, json={"filename": "general_store_sales.csv"})
    assert r_sample.status_code == 200
    table_name = r_sample.json()["table_name"]

    r_cat = client.get(f"/api/bills/catalog?table={table_name}", headers=HEADERS)
    assert r_cat.status_code == 200
    items = r_cat.json()["items"]
    assert len(items) > 0
    first = items[0]
    assert "cost_price" not in first
    assert "profit" not in first

    # MRP cap enforcement when mrp exists
    if first.get("mrp"):
        bad_bill = client.post(
            "/api/bills/commit",
            headers=HEADERS,
            json={
                "customer_name": "Walk-in",
                "items": [{"item": first["item"], "qty": 1, "rate": float(first["mrp"]) + 25.0, "gst_rate": 5}],
                "payment_mode": "cash",
                "confirmed": True,
                "active_table": table_name,
            },
        )
        assert bad_bill.status_code == 400
        assert "MRP" in bad_bill.json()["detail"]

    # Valid bill with idempotency_key -> integer paise CGST + SGST & replay protection
    idem = "idem-bill-test-001"
    b1 = client.post(
        "/api/bills/commit",
        headers=HEADERS,
        json={
            "customer_name": "Ramesh",
            "items": [{"item": "Madhur Sugar 1kg", "qty": 2, "rate": 50.0, "gst_rate": 5}],
            "payment_mode": "cash",
            "confirmed": True,
            "idempotency_key": idem,
        },
    )
    assert b1.status_code == 200
    j1 = b1.json()
    assert j1["taxable"] == 100.0
    assert j1["cgst"] == 2.5
    assert j1["sgst"] == 2.5
    assert j1["total"] == 105.0
    assert "105.00" in j1["total_formatted"]

    # Replay same idempotency_key -> returns same invoice_no without duplicate
    b2 = client.post(
        "/api/bills/commit",
        headers=HEADERS,
        json={
            "customer_name": "Ramesh",
            "items": [{"item": "Madhur Sugar 1kg", "qty": 2, "rate": 50.0, "gst_rate": 5}],
            "payment_mode": "cash",
            "confirmed": True,
            "idempotency_key": idem,
        },
    )
    assert b2.status_code == 200
    assert b2.json()["invoice_no"] == j1["invoice_no"]
    assert b2.json()["idempotent_replay"] is True

    # Dashboard summary reflects saved bill
    dash = client.get(f"/api/dashboard/summary?table={table_name}", headers=HEADERS).json()
    assert dash["todays_bills_count"] >= 1
    assert dash["todays_sales"] >= 105.0
    assert len(dash["recent_activity"]) >= 1


def test_auto_mode_persists_under_option_a(client: TestClient):
    r_set = client.post(
        "/api/asistent/mode",
        headers=HEADERS,
        json={"mode": "handsfree", "confirmed": True, "source": "ui"},
    )
    assert r_set.status_code == 200
    assert r_set.json()["mode"] == "handsfree"

    r_get = client.get("/api/asistent/mode", headers=HEADERS)
    assert r_get.status_code == 200
    assert r_get.json()["mode"] == "handsfree"
