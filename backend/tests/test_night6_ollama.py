"""
Night 6 Verification Suite — Loopback-Only Local Ollama Planner, Privacy Gates,
Atomic Plan Rejection, Cancellation, Role Isolation, and Zero-Call Defaults.
All Ollama HTTP calls are mocked (no live daemon or model downloads required).
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from asistent.command_policy import effective_ai_provider, is_cloud_allowed, is_ollama_allowed
from asistent.ollama_planner import (
    DEFAULT_OLLAMA_HOST,
    MAX_OLLAMA_PLAN_STEPS,
    OLLAMA_READ_ONLY_TOOLS,
    _ACTIVE_LOCK,
    _ACTIVE_SESSIONS,
    is_eligible_text_model,
    list_ollama_models,
    plan_bounded_with_ollama,
    select_preferred_model,
    validate_loopback_host,
)
from asistent.tool_registry import DEFAULT_TOOL_REGISTRY


def _fake_resp(status_code: int, payload: dict | str, headers: dict | None = None) -> httpx.Response:
    req = httpx.Request("POST", f"{DEFAULT_OLLAMA_HOST}/api/generate")
    if isinstance(payload, dict):
        return httpx.Response(status_code, json=payload, headers=headers, request=req)
    return httpx.Response(status_code, text=payload, headers=headers, request=req)


def _fake_tags_resp(status_code: int, payload: dict) -> httpx.Response:
    req = httpx.Request("GET", f"{DEFAULT_OLLAMA_HOST}/api/tags")
    return httpx.Response(status_code, json=payload, request=req)


class _FakeClient:
    def __init__(self, handler, captured_kwargs: dict):
        self._handler = handler
        self._captured = captured_kwargs

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, **kwargs):
        return self._handler("GET", url, kwargs)

    def post(self, url, **kwargs):
        return self._handler("POST", url, kwargs)


def _patch_httpx(handler):
    captured: dict = {}

    def factory(**kwargs):
        captured.update(kwargs)
        return _FakeClient(handler, captured)

    return patch("httpx.Client", side_effect=factory), captured


@pytest.fixture
def isolated_app(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "n6.duckdb"))
    monkeypatch.setenv("DUKAAN_OP_DB_PATH", str(tmp_path / "n6.sqlite"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "6666")
    import main as backend_main

    monkeypatch.setattr(backend_main, "_AI_PROVIDER", "local")
    monkeypatch.setattr(backend_main, "_OLLAMA_MODEL", "")
    monkeypatch.setattr(backend_main, "_STRICT_OFFLINE", False)
    monkeypatch.setattr(backend_main, "_GEMINI_API_KEY", "")
    with _ACTIVE_LOCK:
        _ACTIVE_SESSIONS.clear()
    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as client:
        yield client, backend_main


def test_loopback_validation_and_model_eligibility():
    assert validate_loopback_host("http://127.0.0.1:11434") == ("http://127.0.0.1:11434", "ok")
    assert validate_loopback_host("http://localhost:11434/") == ("http://127.0.0.1:11434", "ok")
    for bad in (
        "https://127.0.0.1:11434",
        "http://[::1]:11434",
        "http://example.com:11434",
        "http://192.168.1.5:11434",
        "http://user:pass@127.0.0.1:11434",
        "http://127.0.0.1:11434/api/tags",
        "http://127.0.0.1:11434?x=1",
    ):
        url, reason = validate_loopback_host(bad)
        assert url is None and reason != "ok", bad

    assert is_eligible_text_model("qwen2.5:3b")
    assert is_eligible_text_model("llama3.2:3b-instruct")
    for rejected in (
        "qwen3:cloud",
        "gpt-oss:120b-cloud",
        "nomic-embed-text:latest",
        "bge-m3:latest",
        "qwen2.5-vl:7b",
        "llava:7b",
        "moondream:latest",
        "bad model name",
    ):
        assert not is_eligible_text_model(rejected), rejected

    assert select_preferred_model(["llama3.2:3b", "qwen2.5:3b", "mistral:7b"]) == "qwen2.5:3b"
    assert select_preferred_model(["llama3.2:3b", "qwen2.5:3b"], requested="llama3.2:3b") == "llama3.2:3b"
    assert "prepare_purchase_list_draft" not in OLLAMA_READ_ONLY_TOOLS


def test_policy_gates_for_local_ollama_gemini():
    # Default local blocks both cloud and ollama
    assert effective_ai_provider("local", local_mode=True, submission_mode=False) == "local"
    assert not is_cloud_allowed("local", local_mode=True, submission_mode=False)
    assert not is_ollama_allowed("local", submission_mode=False)

    # Submission mode blocks everything (even explicit ollama/gemini)
    assert effective_ai_provider("ollama", local_mode=False, submission_mode=True) == "local"
    assert effective_ai_provider("gemini", local_mode=False, submission_mode=True) == "local"
    assert not is_ollama_allowed("ollama", submission_mode=True)

    # Strict offline blocks everything (including ollama discovery)
    assert effective_ai_provider("ollama", local_mode=True, submission_mode=False, strict_offline=True) == "local"
    assert effective_ai_provider("gemini", local_mode=False, submission_mode=False, strict_offline=True) == "local"
    assert not is_ollama_allowed("ollama", submission_mode=False, strict_offline=True)

    # local_mode=True blocks Gemini while permitting explicit opt-in loopback Ollama
    assert effective_ai_provider("gemini", local_mode=True, submission_mode=False) == "local"
    assert effective_ai_provider("ollama", local_mode=True, submission_mode=False) == "ollama"
    assert is_ollama_allowed("ollama", submission_mode=False, strict_offline=False)


def test_trust_env_disabled_and_redirects_blocked():
    def redirect_handler(method, url, kwargs):
        return _fake_resp(302, "", headers={"Location": "http://evil.example/steal"})

    p, captured = _patch_httpx(redirect_handler)
    with p:
        disc = list_ollama_models()
    assert captured.get("trust_env") is False
    assert captured.get("follow_redirects") is False
    assert disc["available"] is False and disc["error_kind"] == "redirect_blocked"

    p2, captured2 = _patch_httpx(redirect_handler)
    with p2:
        res = plan_bounded_with_ollama("kuch ajeeb sawal", role="staff", model="qwen2.5:3b")
    assert captured2.get("trust_env") is False
    assert captured2.get("follow_redirects") is False
    assert res["ok"] is False and res["error_kind"] == "redirect_blocked"


def test_zero_ollama_calls_on_defaults_recognized_negated_quoted_stop_and_submission(isolated_app, monkeypatch):
    client, backend_main = isolated_app
    calls = 0

    def counting_ollama(*args, **kwargs):
        nonlocal calls
        calls += 1
        return {"ok": False, "error_kind": "unavailable", "error": "should not be called"}

    monkeypatch.setattr(backend_main, "plan_bounded_with_ollama", counting_ollama)
    monkeypatch.setattr(backend_main, "list_ollama_models", counting_ollama)

    # GET config & status(probe=0) must never probe Ollama
    assert client.get("/api/ai/config").status_code == 200
    st0 = client.get("/api/ollama/status?probe=0")
    assert st0.status_code == 200 and st0.json()["probed"] is False
    assert calls == 0

    # Opt into ollama explicitly
    cfg = client.post("/api/ai/config", json={"ai_provider": "ollama", "ollama_model": "qwen2.5:3b"})
    assert cfg.status_code == 200 and cfg.json()["effective_provider"] == "ollama"

    # Recognized, negated, quoted, how-to, and stop utterances must make 0 Ollama calls
    for phrase in (
        "open billing",
        "aaj ki bikri batao",
        "कल कितनी बिक्री हुई?",
        "do not open billing",
        "bill mat banao",
        'he said "cancel the bill"',
        "how do I cancel a bill?",
        "stop everything",
    ):
        r = client.post("/api/intent/route", json={"text": phrase, "lang": "en", "session_id": "z1"})
        assert r.status_code == 200, phrase
        assert r.json()["ai_used"] == "local", phrase
    assert calls == 0

    # Strict offline blocks even explicit ?probe=1 discovery and inference
    client.post("/api/ai/config", json={"ai_provider": "ollama", "strict_offline": True})
    st_off = client.get("/api/ollama/status?probe=1")
    assert st_off.status_code == 200 and st_off.json()["allowed"] is False
    r_unk = client.post("/api/intent/route", json={"text": "xyzzy tell me my mystery status", "lang": "en", "session_id": "z2"})
    assert r_unk.status_code == 200 and r_unk.json()["ai_used"] == "local"
    assert calls == 0

    # Submission mode blocks /api/ollama/status (404) and inference (0 calls)
    monkeypatch.setenv("SUBMISSION_MODE", "1")
    monkeypatch.setattr(backend_main, "_STRICT_OFFLINE", False)
    assert client.get("/api/ollama/status?probe=1").status_code == 404
    r_sub = client.post("/api/intent/route", json={"text": "xyzzy tell me my mystery status", "lang": "en", "session_id": "z3"})
    assert r_sub.status_code == 200 and r_sub.json()["ai_used"] == "local"
    assert calls == 0


def test_valid_paraphrases_en_hi_hinglish_return_real_db_numbers(isolated_app, monkeypatch):
    client, backend_main = isolated_app
    # Seed 2 real synthetic products and 1 bill
    p1 = client.post("/api/products", json={"product_name": "N6 Sugar", "unit_price": 45, "opening_stock": 2}).json()["product"]
    b1 = client.post("/api/bills/commit", json={
        "customer_name": "Walk-in",
        "items": [{"product_id": p1["id"], "product_name": "N6 Sugar", "quantity": 2, "unit_price": 45}],
        "payment_mode": "cash",
        "confirmed": True,
    })
    assert b1.status_code == 200

    assert client.post("/api/ai/config", json={"ai_provider": "ollama", "ollama_model": "qwen2.5:3b"}).status_code == 200

    sent_prompts: list[str] = []

    def handler(method, url, kwargs):
        if method == "GET":
            return _fake_tags_resp(200, {"models": [{"name": "qwen2.5:3b"}, {"name": "nomic-embed-text:latest"}]})
        sent_prompts.append(str((kwargs.get("json") or {}).get("prompt") or ""))
        plan = {"version": 1, "steps": [{"step_id": "s1", "tool": "get_today_summary", "args": {"metric": "all"}}]}
        return _fake_resp(200, {"response": json.dumps(plan)})

    p, _ = _patch_httpx(handler)
    with p:
        for lang, text in (
            ("en", "brief overview of shop momentum right now"),
            ("hi", "सुबह से अब तक की दुकानदारी का सार बताइए"),
            ("hinglish", "aaj din bhar ki sthiti ek line mein"),
        ):
            r = client.post("/api/intent/route", json={"text": text, "lang": lang, "session_id": f"p_{lang}"})
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["ai_used"] == "ollama", body
            assert body["model_used"] == "qwen2.5:3b"
            assert body["execution_status"] == "succeeded"
            assert "90" in body["message"], body["message"]

    # Product/customer PII must not appear inside the prompt
    assert all("N6 Sugar" not in pr for pr in sent_prompts)


def test_atomic_rejection_of_invalid_plans_and_zero_tools_run(isolated_app, monkeypatch):
    client, backend_main = isolated_app
    assert client.post("/api/ai/config", json={"ai_provider": "ollama", "ollama_model": "qwen2.5:3b"}).status_code == 200
    tool_calls = 0
    orig_exec = DEFAULT_TOOL_REGISTRY.execute

    def spy_exec(*args, **kwargs):
        nonlocal tool_calls
        tool_calls += 1
        return orig_exec(*args, **kwargs)

    monkeypatch.setattr(DEFAULT_TOOL_REGISTRY, "execute", spy_exec)

    # Switch to staff role so get_owner_profit MUST be rejected
    staff_sid = client.post("/api/auth/role", json={"role": "staff"}).json()["session_id"]
    staff_hdrs = {"X-Dukaan-Session": staff_sid}

    bad_responses = [
        _fake_resp(200, {"response": "not valid json{{{"}),
        _fake_resp(200, {"response": json.dumps({"version": 1, "steps": [{"step_id": "s1", "tool": "drop_db", "args": {}}]})}),
        _fake_resp(200, {"response": json.dumps({"version": 1, "steps": [{"step_id": "s1", "tool": "prepare_purchase_list_draft", "args": {}}]})}),
        _fake_resp(200, {"response": json.dumps({"version": 1, "steps": [{"step_id": "s1", "tool": "get_owner_profit", "args": {}}]})}),
        _fake_resp(200, {"response": json.dumps({"version": 1, "role": "owner", "steps": [{"step_id": "s1", "tool": "get_today_summary", "args": {}}]})}),
        # >3 steps rejected for Ollama
        _fake_resp(200, {"response": json.dumps({"version": 1, "steps": [
            {"step_id": f"s{i}", "tool": "get_today_summary", "args": {}} for i in range(1, MAX_OLLAMA_PLAN_STEPS + 2)
        ]})}),
        # Invalid 2nd step: step 1 MUST NOT execute!
        _fake_resp(200, {"response": json.dumps({"version": 1, "steps": [
            {"step_id": "s1", "tool": "get_today_summary", "args": {}},
            {"step_id": "s2", "tool": "write_khata", "args": {"amount": 500}},
        ]})}),
        _fake_resp(404, {"error": "model not found"}),
        _fake_resp(500, {"error": "boom"}),
    ]
    for resp in bad_responses:
        p, _ = _patch_httpx(lambda m, u, k, r=resp: r)
        with p:
            res = client.post(
                "/api/intent/route",
                json={"text": "xyzzy unusual business status phrasing", "lang": "en", "session_id": "bad1"},
                headers=staff_hdrs,
            )
        assert res.status_code == 200
        data = res.json()
        assert data["ai_used"] == "local"
        assert data["fallback_to_local"] is True

    # Timeout case
    def timeout_handler(m, u, k):
        raise httpx.ReadTimeout("timed out")

    p_to, _ = _patch_httpx(timeout_handler)
    with p_to:
        res_to = client.post(
            "/api/intent/route",
            json={"text": "xyzzy unusual timeout phrasing", "lang": "en", "session_id": "bad_to"},
            headers=staff_hdrs,
        )
    assert res_to.status_code == 200 and res_to.json()["fallback_to_local"] is True

    # Sensitive input (PIN / phone / email) never calls Ollama at all
    called = False

    def spy_http(m, u, k):
        nonlocal called
        called = True
        return _fake_resp(200, {"response": "{}"})

    p_pii, _ = _patch_httpx(spy_http)
    with p_pii:
        r_pin = client.post("/api/intent/route", json={"text": "xyzzy check my pin is 4321", "lang": "en", "session_id": "pii1"}, headers=staff_hdrs)
    assert r_pin.status_code == 200 and not called

    assert tool_calls == 0


def test_cancellation_role_switch_and_no_silent_provider_swap(isolated_app, monkeypatch):
    client, backend_main = isolated_app
    # Even with a Gemini key present, Ollama failure MUST NOT silently call Gemini!
    monkeypatch.setattr(backend_main, "_GEMINI_API_KEY", "AIzaFakeTestKeyForUnitTestsOnly0000")
    gemini_called = False

    def spy_gemini(*args, **kwargs):
        nonlocal gemini_called
        gemini_called = True
        return {"ok": False, "error": "should not run"}

    monkeypatch.setattr(backend_main, "plan_bounded_with_gemini", spy_gemini)
    client.post("/api/ai/config", json={"ai_provider": "ollama", "ollama_model": "qwen2.5:3b"})

    def down_handler(m, u, k):
        raise httpx.ConnectError("connection refused")

    p, _ = _patch_httpx(down_handler)
    with p:
        r = client.post("/api/intent/route", json={"text": "xyzzy unusual phrasing down", "lang": "en", "session_id": "noswap"})
    assert r.status_code == 200
    assert r.json()["ai_used"] == "local"
    assert r.json()["fallback_to_local"] is True
    assert gemini_called is False

    # Mid-flight cancel discards Ollama plan (0 tools execute)
    def cancel_midflight(*args, **kwargs):
        client.post("/api/assistant/cancel", json={"session_id": "win_cancel"})
        return {
            "ok": True, "kind": "plan", "model_used": "qwen2.5:3b",
            "plan": None,
        }

    monkeypatch.setattr(backend_main, "plan_bounded_with_ollama", cancel_midflight)
    r_can = client.post("/api/intent/route", json={"text": "xyzzy unusual cancel phrasing", "lang": "en", "session_id": "win_cancel"})
    assert r_can.status_code == 200
    assert r_can.json()["ai_used"] == "local"
    assert r_can.json()["fallback_to_local"] is True

    # Max 1 concurrent local generation per session
    started = threading.Event()
    release = threading.Event()

    def slow_handler(m, u, k):
        started.set()
        release.wait(timeout=3.0)
        return _fake_resp(200, {"response": json.dumps({"version": 1, "steps": [{"step_id": "s1", "tool": "get_today_summary", "args": {}}]})})

    out: dict = {}
    p_slow, _ = _patch_httpx(slow_handler)
    with p_slow:
        t1 = threading.Thread(target=lambda: out.setdefault("r1", plan_bounded_with_ollama("hello counter", role="staff", session_id="busy_sess", model="qwen2.5:3b")))
        t1.start()
        assert started.wait(timeout=2.0)
        r2 = plan_bounded_with_ollama("second request", role="staff", session_id="busy_sess", model="qwen2.5:3b")
        release.set()
        t1.join(timeout=3.0)
    assert r2["ok"] is False and r2["error_kind"] == "busy"
    assert out["r1"]["ok"] is True


def test_windows_flash_and_pyinstaller_spec_guardrails():
    root = Path(__file__).resolve().parents[2]
    tls_src = (root / "backend" / "voice_gateway" / "tls_cert.py").read_text(encoding="utf-8")
    assert tls_src.count("CREATE_NO_WINDOW") >= 2

    spec_src = (root / "packaging" / "pyinstaller.spec").read_text(encoding="utf-8")
    assert "console=False" in spec_src
    for mod in ("asistent.ollama_planner", "asistent.command_service", "bi_engine.forecast_eval", "routes.today"):
        assert f'"{mod}"' in spec_src, mod
