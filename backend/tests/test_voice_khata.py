"""
Phase 6 Supervised Voice Khata Tests:
- Hinglish command parsing ("Sharma ji ko 2 kilo chini udhaar likh do")
- Ambiguous customer names trigger clarification
- Rejection when confirmed=False
- Commit when confirmed=True + audit log + undo last entry
- Proof that NLToSQLSkill still blocks any write to khata_entries
"""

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
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "khata.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    csv_path = tmp_path / "shop.csv"
    csv_path.write_text(
        "date,customer_name,product_name,quantity,unit_price,total_amount\n"
        "2026-10-01,Ramesh Sharma,Madhur Sugar 1kg,2,45,90\n"
        "2026-10-02,Suresh Sharma,Aashirvaad Atta 5kg,1,235,235\n"
        "2026-10-03,Anita Verma,Tata Salt 1kg,1,25,25\n",
        encoding="utf-8",
    )
    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        c.post("/api/ingest", json={"file_path": str(csv_path), "table_name": "shop"})
        yield c


def test_khata_parse_ambiguous_reject_commit_undo(client):
    # 1. Ambiguous customer ("Sharma" matches Ramesh Sharma & Suresh Sharma)
    p = client.post("/api/khata/parse", json={"text": "Sharma ji ko 2 kilo chini udhaar likh do", "active_table": "shop"})
    assert p.status_code == 200
    pb = p.json()
    assert pb["ambiguous"] is True
    assert len(pb["customer_candidates"]) == 2
    assert pb["preview"]["quantity"] == 2.0
    assert pb["preview"]["unit"] == "kg"
    assert "Madhur Sugar" in pb["preview"]["item"]

    # 2. Unambiguous customer ("Anita Verma")
    p2 = client.post("/api/khata/parse", json={"text": "Anita Verma ko 2 kilo chini udhaar likh do", "active_table": "shop"})
    assert p2.status_code == 200
    assert p2.json()["ambiguous"] is False
    assert p2.json()["preview"]["customer"] == "Anita Verma"

    # 3. Reject when confirmed=False
    rej = client.post("/api/khata/commit", json={**p2.json()["preview"], "confirmed": False})
    assert rej.status_code == 400

    # 4. Commit when confirmed=True
    ok = client.post("/api/khata/commit", json={**p2.json()["preview"], "confirmed": True})
    assert ok.status_code == 200
    assert ok.json()["saved"] is True

    entries = client.get("/api/khata/entries").json()
    assert len(entries["entries"]) == 1
    assert entries["audit_log"][0]["op"] == "INSERT"

    # 5. Undo last entry
    u = client.post("/api/khata/undo")
    assert u.status_code == 200
    assert u.json()["undone"] is True
    after = client.get("/api/khata/entries").json()
    assert len(after["entries"]) == 0
    assert after["audit_log"][0]["op"] == "UNDO"


def test_nl2sql_cannot_write_khata(client):
    r1 = client.post("/api/nl2sql", json={"question": "INSERT INTO khata_entries VALUES (1,0,'x','y',1,'kg','udhaar',0)", "active_tables": ["shop"]})
    assert r1.status_code == 400
    r2 = client.post("/api/nl2sql", json={"question": "DELETE FROM khata_entries", "active_tables": ["shop"]})
    assert r2.status_code == 400
