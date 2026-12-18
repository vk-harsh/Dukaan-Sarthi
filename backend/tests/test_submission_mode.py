"""
Tests for SUBMISSION_MODE=1 (ON by default on `submission` branch):
1) Verifies all 6 unverified prototype feature groups return HTTP 404.
2) Verifies kept features (PC-mic voice, A4 billing print, print preview, PDF export,
   Setup Assistant PC check as recommendation-only, Guide/Approve, Forecast/Alerts/Udhaar,
   Khata/Daybook/Customers, NL-to-SQL + Samjhao) continue returning HTTP 200 cleanly.
"""

from __future__ import annotations

import base64
import io
import sys
import wave
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def test_submission_mode_defaults_on_and_gates_hidden_routes_with_404(tmp_path, monkeypatch):
    monkeypatch.delenv("SUBMISSION_MODE", raising=False)
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "sub_test.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "1234")

    import main as backend_main

    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)
    assert backend_main.is_submission_mode() is True

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        # 0. /health and /api/system/capabilities advertise submission_mode + recommendation_only
        h = c.get("/health")
        assert h.status_code == 200
        assert h.json()["submission_mode"] is True

        caps = c.get("/api/system/capabilities")
        assert caps.status_code == 200
        caps_json = caps.json()
        assert caps_json["submission_mode"] is True
        assert caps_json["recommendation_only"] is True
        assert caps_json["hardware"]["cpu_cores"] >= 1

        # Load sample demo table & create one A4 bill for print checks
        s_res = c.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"})
        assert s_res.status_code == 200
        tbl = s_res.json()["table_name"]

        bill = c.post(
            "/api/bills/commit",
            json={
                "customer_name": "Test Customer",
                "payment_mode": "cash",
                "items": [{"product_name": "Tata Salt 1kg", "quantity": 1, "unit_price": 28, "gst_rate": 0}],
                "confirmed": True,
                "active_table": tbl,
            },
        )
        assert bill.status_code == 200
        inv_no = bill.json()["invoice_no"]

        # 1) Phone-mic gateway -> 404
        assert c.get("/api/phone-mic/status").status_code == 404
        assert c.post("/api/phone-mic/start", json={"bind_ip": "192.168.1.50"}).status_code == 404
        assert c.post("/api/phone-mic/disconnect").status_code == 404
        assert c.post("/api/phone-mic/stop").status_code == 404

        # 2) Option A: Safe in-app Auto mode (handsfree/auto) allowed ONLY via confirmed UI click (200);
        #    unconfirmed/voice still 403; external desktop UIA/vision/takeover remain 404.
        assert c.post("/api/asistent/mode", json={"mode": "handsfree", "confirmed": False, "source": "ui"}).status_code == 403
        assert c.post("/api/asistent/mode", json={"mode": "handsfree", "confirmed": True, "source": "voice"}).status_code == 403
        m_hf = c.post("/api/asistent/mode", json={"mode": "handsfree", "confirmed": True, "source": "ui"})
        assert m_hf.status_code == 200 and m_hf.json()["in_app_only"] is True
        assert c.post("/api/asistent/mode", json={"mode": "auto", "confirmed": True, "source": "ui"}).status_code == 200
        assert c.post("/api/asistent/uia", json={"window_title_regex": "Notepad", "action": "inspect"}).status_code == 404
        assert c.get("/api/asistent/uia/windows").status_code == 404
        assert c.post("/api/asistent/vision", json={"goal": "inspect"}).status_code == 404
        assert c.get("/api/asistent/action-log").status_code == 404
        assert c.get("/api/asistent/takeover/status").status_code == 404
        assert c.post("/api/asistent/takeover/trigger").status_code == 404
        assert c.post("/api/asistent/takeover/reset").status_code == 404

        assert c.post("/api/asistent/mode", json={"mode": "guide"}).status_code == 200
        assert c.post("/api/asistent/mode", json={"mode": "approve"}).status_code == 200

        # 3) Ollama / hybrid option & local-mode override -> 404
        assert c.post("/api/privacy/local-mode", json={"enabled": False}).status_code == 404
        assert c.get("/api/ollama/status").status_code == 404
        assert c.post("/api/nl2sql/hybrid").status_code == 404

        # 4) Thermal 58/80 mm print layouts -> 404 (while A4, default print, preview & PDF stay 200)
        assert c.get(f"/api/bills/{inv_no}/print?layout=58mm").status_code == 404
        assert c.get(f"/api/bills/{inv_no}/print?layout=80mm").status_code == 404
        pa4 = c.get(f"/api/bills/{inv_no}/print?layout=a4")
        assert pa4.status_code == 200 and "210mm" in pa4.text
        pdefault = c.get(f"/api/bills/{inv_no}/print")
        assert pdefault.status_code == 200 and "210mm" in pdefault.text
        phtml = c.post("/api/bill/preview-html", json={"shop_name": "Test", "items": [], "total_rupees": 28.0})
        assert phtml.status_code == 200

        # 5) Pricing optimizer, festival planner, clearance combos -> 404
        assert c.get(f"/api/ml/pricing/{tbl}").status_code == 404
        assert c.post("/api/pricing/adjust", json={"product_name": "Salt", "current_price": 20, "new_price": 22}).status_code == 404
        assert c.get(f"/api/ml/festivals/{tbl}").status_code == 404
        assert c.get(f"/api/ml/clearance/{tbl}").status_code == 404

        # 6) Offline licence activation -> 404
        assert c.post("/api/license/activate", json={"payload": {"plan": "pro"}, "signature": "abc"}).status_code == 404

        # Verify kept features still work: PC-mic voice, alerts, forecast, udhaar, PDF export, NL2SQL + Samjhao
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 8000)
        wav_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        assert c.post("/api/asistent/voice", json={"audio_base64": wav_b64, "language": "hi"}).status_code == 200
        assert c.get(f"/api/ml/alerts/{tbl}").status_code == 200
        assert c.post("/api/ml/forecast", json={"table_name": tbl, "target_month": 3}).status_code == 200
        assert c.get(f"/api/ml/udhaar/{tbl}").status_code == 200
        nl = c.post("/api/nl2sql", json={"question": "top 5 selling products", "active_tables": [tbl]})
        assert nl.status_code == 200
        assert c.post("/api/explain", json={"sql": nl.json()["sql"]}).status_code == 200
        assert c.post("/api/insights", json={"rows": nl.json()["rows"], "question": "top", "export_format": "pdf"}).status_code == 200
