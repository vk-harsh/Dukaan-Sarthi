"""
Phase 12 Offline Proof & Privacy Tests (D1, D2, D3).
- D1: Blocks every non-loopback, non-private outbound connection at socket level
      and verifies full workflows (ingest, NL2SQL, explain, forecast, alerts,
      pricing, udhaar, khata, exports, offline WAV transcription fallback).
- D2: Runs static URL scan asserting zero unexpected external URLs / CDNs.
- D3: Verifies WhatsApp templates never auto-send and contain no threatening/legal claims.
"""

import base64
import io
import ipaddress
import socket
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _is_loopback_or_private(host: str) -> bool:
    h = str(host or "").split(":")[0].strip().lower()
    if h in {"", "127.0.0.1", "localhost", "::1", "testserver"}:
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


def test_d1_strict_no_outbound_network_full_flows(tmp_path, monkeypatch):
    real_connect = socket.socket.connect
    real_create_conn = socket.create_connection

    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if not _is_loopback_or_private(host):
            raise AssertionError(f"Outbound non-loopback socket.connect blocked: {address}")
        return real_connect(self, address)

    def guarded_create_connection(address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) and address else ""
        if not _is_loopback_or_private(host):
            raise AssertionError(f"Outbound non-loopback create_connection blocked: {address}")
        return real_create_conn(address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)

    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "offline.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    # Synthesize 0.5s WAV clip cleanly in memory (D1 offline voice check)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 8000)
    wav_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        t = c.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"}).json()["table_name"]
        nl = c.post("/api/nl2sql", json={"question": "top selling products", "active_tables": [t]})
        assert nl.status_code == 200
        rows = nl.json()["rows"]
        assert c.post("/api/explain", json={"sql": nl.json()["sql"]}).status_code == 200
        assert c.post("/api/ml/forecast", json={"table_name": t, "target_month": 3}).status_code == 200
        assert c.get(f"/api/ml/alerts/{t}").status_code == 200
        assert c.get(f"/api/ml/pricing/{t}").status_code == 200
        assert c.get(f"/api/ml/udhaar/{t}").status_code == 200
        assert c.post("/api/insights", json={"rows": rows, "question": "top", "export_format": "pdf"}).status_code == 200
        p = c.post("/api/khata/parse", json={"text": "Sharma ko 2 kilo chini udhaar likh do", "active_table": t}).json()
        assert c.post("/api/khata/commit", json={"customer": "Sharma", "item": "Chini", "quantity": 2, "unit": "kg", "amount": 90.0, "confirmed": True}).status_code == 200
        v = c.post("/api/asistent/voice", json={"audio_base64": wav_b64, "language": "hi"})
        assert v.status_code == 200


def test_d2_static_url_scan_zero_cdns():
    sys.path.insert(0, str(ROOT / "scripts"))
    from scan_urls import scan_urls
    res = scan_urls()
    # Only documented loopback/LAN-template regex in backend/main.py CORSMiddleware allowed
    bad = [
        item for item in res["non_loopback_urls"]
        if not (item["file"] == "backend/main.py" and item["url"] == r"http://(localhost|127\.0\.0\.1")
    ]
    assert bad == [], f"Unexpected external/CDN URLs in codebase: {bad}"


def test_d3_whatsapp_templates_polite_no_threats_no_autosend(tmp_path):
    sys.path.insert(0, str(BACKEND_DIR))
    from bi_engine.ingestion import create_ingestion_skill
    from bi_engine.ml_engine import create_ml_engine

    ing = create_ingestion_skill(str(tmp_path / "d3.duckdb"))
    ing.ingest_file(str(BACKEND_DIR / "sample_data" / "supermart_2yr_sales.csv"), table_name="s")
    ml = create_ml_engine(ing)
    res = ml.udhaar_risk("s")

    banned = ("legal", "court", "police", "lawyer", "sue", "threat", "blacklist", "urgent notice", "rokna padega", "case kar")
    assert len(res["customers"]) > 0
    for cust in res["customers"]:
        templates = cust["whatsapp_templates"]
        assert set(templates.keys()) == {"friendly", "firm", "final"}
        for tone, obj in templates.items():
            msg = obj["message"].lower()
            for phrase in banned:
                assert phrase not in msg, f"Banned phrase '{phrase}' found in {tone} message: {obj['message']}"
            assert obj["url"].startswith("https://wa.me/?text=")
            assert "auto_send" not in obj
    ing.close()
