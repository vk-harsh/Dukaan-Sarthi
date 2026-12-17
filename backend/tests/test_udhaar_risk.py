"""
Phase 5 Udhaar Risk Scoring, Overdue Buckets, 30-Day Cash-In, and 3-Tone WhatsApp Tests.
"""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def test_udhaar_risk_buckets_and_three_tone_whatsapp(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "udhaar.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        t = c.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"}).json()["table_name"]
        r = c.get(f"/api/ml/udhaar/{t}")
        assert r.status_code == 200
        body = r.json()
        assert body["success"] is True
        assert set(body["buckets"].keys()) == {"0_15", "15_30", "30_plus"}
        assert body["estimated_30d_cash_in"] >= 0.0
        assert "synthetic" in body["scoring_note"].lower()
        assert len(body["customers"]) > 0
        first = body["customers"][0]
        assert 0.0 <= first["risk_score"] <= 100.0
        assert str(first["risk_score"]) in first["kyun"]
        for tone in ("friendly", "firm", "final"):
            assert first["whatsapp_templates"][tone]["url"].startswith("https://wa.me/?text=")
