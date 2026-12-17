"""
FastAPI REST, WebSocket, and 10-Skill Registry integration tests.
"""

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "test.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")

    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        yield c


def test_health_and_skills_inventory(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "healthy"
    assert body["local_mode"] is True
    assert body["skills_count"] == 10

    skills_resp = client.get("/api/skills")
    assert skills_resp.status_code == 200
    names = {s["name"] for s in skills_resp.json()["skills"]}
    assert names == {
        "data_ingestion",
        "nl_to_sql",
        "insight_and_export",
        "in_app_guide",
        "windows_uia_control",
        "vision_screen_inspect",
        "voice_command",
        "approval_gate",
        "human_takeover",
        "privacy_router",
    }


def test_sample_datasets_and_nl2sql_and_exports(client):
    samples = client.get("/api/sample-datasets").json()["datasets"]
    assert "sales_data.csv" in samples
    assert "inventory.xlsx" in samples
    assert "tally_export.csv" in samples

    load_res = client.post("/api/sample-datasets/load", json={"filename": "sales_data.csv"})
    assert load_res.status_code == 200
    assert load_res.json()["row_count"] == 30

    # NL2SQL query
    q = client.post("/api/nl2sql", json={"question": "top selling products", "active_tables": ["sales_data"]})
    assert q.status_code == 200
    q_data = q.json()
    assert len(q_data["rows"]) > 0
    assert q_data["execution_ms"] >= 1

    # Destructive query blocked
    bad_q = client.post("/api/nl2sql", json={"question": "delete all sales rows", "active_tables": ["sales_data"]})
    assert bad_q.status_code == 400

    # Raw SQL safety check: SELECT allowed, DELETE blocked
    ok_sql = client.post("/api/query", json={"sql": "SELECT COUNT(*) AS cnt FROM sales_data"})
    assert ok_sql.status_code == 200
    assert ok_sql.json()["rows"][0]["cnt"] == 30

    bad_sql = client.post("/api/query", json={"sql": "DELETE FROM sales_data"})
    assert bad_sql.status_code == 400

    # Insights + real PDF export download
    ins = client.post(
        "/api/insights",
        json={"rows": q_data["rows"], "question": "top selling products", "currency": "INR", "export_format": "pdf"},
    )
    assert ins.status_code == 200
    filename = ins.json()["export_filename"]
    assert filename.endswith(".pdf")

    dl = client.get(f"/api/exports/{filename}")
    assert dl.status_code == 200
    assert dl.content[:4] == b"%PDF"


def test_multipart_upload(client):
    csv_bytes = b"item,sales,stock\nAtta,4500,8\nRice,3200,25\n"
    r = client.post(
        "/api/ingest/upload",
        files={"file": ("kirana_test.csv", csv_bytes, "text/csv")},
    )
    assert r.status_code == 200
    assert r.json()["row_count"] == 2
    assert "kirana_test" in client.get("/api/tables").json()["tables"]


def test_asistent_endpoints_and_websocket(client, monkeypatch):
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    assert client.get("/api/asistent/mode").json()["mode"] == "guide"
    assert client.post("/api/asistent/mode", json={"mode": "approve"}).status_code == 200
    assert client.get("/api/asistent/mode").json()["mode"] == "approve"

    guide = client.post(
        "/api/asistent/guide",
        json={
            "target_agent_id": "export-pdf",
            "step_title": "Export PDF",
            "instruction": "Click Export PDF to save your report",
        },
    )
    assert guide.status_code == 200
    assert guide.json()["rendered"] is True

    priv = client.post("/api/privacy/local-mode", json={"enabled": False})
    assert priv.status_code == 200
    assert client.get("/api/privacy/status").json()["local_mode_enabled"] is False
    client.post("/api/privacy/local-mode", json={"enabled": True})

    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
