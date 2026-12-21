"""Night 5A API integration tests: offline privacy gate, role derivation, tools allowlist, draft/cancel endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def isolated_api(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "api.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "5555")
    import main as backend_main

    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)
    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        yield c, backend_main


def test_intent_route_blocks_gemini_in_local_and_submission_and_negation(isolated_api, monkeypatch):
    client, backend_main = isolated_api
    calls = {"n": 0}

    def _spy_gemini(*args, **kwargs):
        calls["n"] += 1
        return {"intent_type": "CONTROL", "sub_intent": "switch_screen", "target_id": "nav.billing"}

    monkeypatch.setattr(backend_main, "plan_with_gemini", _spy_gemini)
    monkeypatch.setattr(backend_main, "_AI_PROVIDER", "gemini")
    monkeypatch.setattr(backend_main, "_GEMINI_API_KEY", "AIzaFakeTestKeyForMockOnly123456")

    # 1. local_mode=True blocks Gemini even if ai_provider='gemini'
    backend_main.privacy_router.set_local_mode(True)
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    cfg = client.get("/api/ai/config").json()
    assert cfg["effective_provider"] == "local"
    r1 = client.post("/api/intent/route", json={"text": "tell me a bedtime story", "lang": "en"})
    assert r1.status_code == 200
    assert r1.json()["ai_used"] == "local"
    assert calls["n"] == 0

    # 2. submission_mode=True blocks Gemini even when local_mode=False
    backend_main.privacy_router.set_local_mode(False)
    monkeypatch.setenv("SUBMISSION_MODE", "1")
    cfg2 = client.get("/api/ai/config").json()
    assert cfg2["effective_provider"] == "local"
    r2 = client.post("/api/intent/route", json={"text": "tell me a bedtime story", "lang": "en"})
    assert r2.status_code == 200
    assert calls["n"] == 0

    # 3. Negated command NEVER calls Gemini even when both privacy flags are OFF
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    r3 = client.post("/api/intent/route", json={"text": "Do not open billing", "lang": "en"})
    assert r3.status_code == 200
    assert r3.json()["sub_intent"] == "negated_command"
    assert r3.json()["allow_ai_fallback"] is False
    assert calls["n"] == 0

    backend_main.privacy_router.set_local_mode(True)


def test_assistant_tools_rbac_and_spoofed_role_ignored(isolated_api):
    client, _ = isolated_api
    # Create an authentic staff session
    s_resp = client.post("/api/auth/role", json={"role": "staff"})
    assert s_resp.status_code == 200
    staff_headers = {"X-Dukaan-Session": s_resp.json()["session_id"]}

    tools_res = client.get("/api/assistant/tools", headers=staff_headers)
    assert tools_res.status_code == 200
    names = {t["name"] for t in tools_res.json()["tools"]}
    assert "get_sales_forecast" in names
    assert "get_credit_ageing" in names
    assert "get_owner_profit" not in names

    # Spoofing role='owner' in JSON body MUST NOT grant owner access for staff session
    r_spoof = client.post("/api/intent/route", json={"text": "Open settings", "role": "owner", "lang": "en"}, headers=staff_headers)
    assert r_spoof.status_code == 403

    # Owner session unlocked with PIN sees owner-only profit tool
    o_resp = client.post("/api/auth/role", json={"role": "owner", "pin": "5555"})
    assert o_resp.status_code == 200
    owner_headers = {"X-Dukaan-Session": o_resp.json()["session_id"]}
    owner_tools = client.get("/api/assistant/tools", headers=owner_headers).json()["tools"]
    assert "get_owner_profit" in {t["name"] for t in owner_tools}

    # Cancel and draft sync endpoints work cleanly
    d_res = client.post("/api/assistant/draft", json={"session_id": "t_api", "kind": "khata", "data": {"amount": 200}}, headers=staff_headers)
    assert d_res.status_code == 200 and d_res.json()["revision"] >= 1
    c_res = client.post("/api/assistant/cancel", json={"session_id": "t_api"}, headers=staff_headers)
    assert c_res.status_code == 200 and c_res.json()["success"] is True
