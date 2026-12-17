"""
Phase 14 Core Shop Features & Permissions Matrix Tests (F0-F6).
"""

import json
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.intent_router import (
    format_inr,
    parse_indian_mobile,
    route_utterance,
    strip_assistant_prefix,
    validate_assistant_name,
)


def test_f0_unified_intent_router_60_plus_and_dangerous_confusions():
    path = BACKEND_DIR / "tests" / "intent_eval.jsonl"
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(cases) >= 60

    # Dangerous pair check: READ vs WRITE
    r_read = route_utterance("Sharma ji ka udhaar kitna hai")
    r_write = route_utterance("Sharma ji ko 500 udhaar likho")
    assert r_read["intent_type"] == "READ" and r_read["requires_confirmation"] is False
    assert r_write["intent_type"] == "WRITE" and r_write["requires_confirmation"] is True
    assert r_write["confirmation_mode"] == "click_or_enter"

    # Evaluate full 64-case corpus
    wrong = []
    for c in cases:
        res = route_utterance(c["text"], assistant_name="Raju")
        if res["intent_type"] != c["expected_intent"]:
            wrong.append((c["id"], c["text"], c["expected_intent"], res["intent_type"]))
    assert len(wrong) == 0, f"Intent routing mismatches: {wrong}"


def test_f2_spoken_indian_mobile_parser_50_utterances():
    valid_cases = [
        ("nau aath saat chhe paanch char teen do ek zero", "9876543210"),
        ("nine eight seven six five four three two one zero", "9876543210"),
        ("double nine eight eight seven seven six six five five", "9988776655"),
        ("triple nine eight seven six five four three two", "9998765432"),
        ("aath double zero seven six five four three two one", "8007654321"),
        ("saat shunya paanch do teen char chhe saat aath nau", "7052346789"),
        ("chhe triple five four three two one zero zero", "6555432100"),
        ("nine double zero one two three four five six seven", "9001234567"),
        ("98 76 54 32 10", "9876543210"),
        ("+91 98765-43210", "9876543210"),
        ("09876543210", "9876543210"),
        ("naya customer Ramesh mobile nau aath ek ek do do teen teen char char", "9811223344"),
        ("ek minute phone double seven six six five five four four three three", "7766554433"),
        ("aath char teen do ek zero paanch chhe saat aath", "8432105678"),
        ("six zero zero double one double two triple three", "6001122333"),
        ("seven nine zero double eight seven seven six six five", "7908877665"),
        ("nine four one five zero double two three three four", "9415022334"),
        ("eight eight zero two four six eight zero one three", "8802468013"),
        ("nine one nine two nine three nine four nine five", "9192939495"),
        ("seven zero one four five six seven eight nine zero", "7014567890"),
        ("six two eight three nine four zero five one six", "6283940516"),
        ("nine triple eight two one zero nine eight seven", "9888210987"),
        ("eight double seven zero five zero five zero five zero", "8770505050"),
        ("seven four double nine zero one two three four five", "7499012345"),
        ("six three five eight nine zero one two three four", "6358901234"),
        ("nau sifar ek do teen char paanch chhe saat aath", "9012345678"),
        ("dabal aath tripal saat chhe paanch char teen do", "8877765432"),
        ("nau aath do zero ek teen paanch saat nau char", "9820135794"),
        ("saat aath chhe paanch char teen do ek shunya nau", "7865432109"),
        ("chhe paanch char teen do ek zero nau aath saat", "6543210987"),
        ("nine two zero five six seven eight nine one two", "9205678912"),
        ("eight one two three four five six seven eight nine", "8123456789"),
        ("seven three four five six seven eight nine zero one", "7345678901"),
        ("six four five six seven eight nine zero one two", "6456789012"),
        ("nine five six seven eight nine zero one two three", "9567890123"),
        ("eight six seven eight nine zero one two three four", "8678901234"),
        ("seven seven eight nine zero one two three four five", "7789012345"),
        ("six eight nine zero one two three four five six", "6890123456"),
        ("nine nine zero zero one one two two three three", "9900112233"),
        ("eight zero zero zero one one two two three three", "8000112233"),
    ]
    invalid_cases = [
        "1234567890",      # starts with 1 (invalid Indian mobile)
        "5876543210",      # starts with 5
        "0123456789",      # starts with 0
        "987654321",       # 9 digits only
        "98765432101",     # 11 digits
        "paanch char teen do ek",  # too short
        "five nine eight seven six five four three two one",
        "zero zero zero zero zero zero zero zero zero zero",
        "2345678901",
        "4455667788",
    ]
    assert len(valid_cases) + len(invalid_cases) >= 50
    for phrase, expected in valid_cases:
        out = parse_indian_mobile(phrase)
        assert out["valid"] is True and out["digits"] == expected, f"Failed: {phrase} -> {out}"
        assert len(out["readback"].split()) == 10
    for bad in invalid_cases:
        out = parse_indian_mobile(bad)
        assert out["valid"] is False, f"Should fail: {bad} -> {out}"


def test_f5_assistant_name_validation_and_collision():
    assert validate_assistant_name("Raju 2") == "Raju 2"
    assert validate_assistant_name("राजू") == "राजू"
    with pytest.raises(ValueError):
        validate_assistant_name("admin")
    with pytest.raises(ValueError):
        validate_assistant_name("A" * 21)

    # Prefix stripping vs customer/product collision guard
    stripped, did = strip_assistant_prefix("Raju, aaj ki sale batao", assistant_name="Raju")
    assert did is True and stripped == "aaj ki sale batao"
    kept, did2 = strip_assistant_prefix("Raju ko 500 udhaar likho", assistant_name="Raju")
    assert did2 is False and kept == "Raju ko 500 udhaar likho"


def test_f2_f3_f4_f6_end_to_end_shop_ops_and_permissions_matrix(tmp_path, monkeypatch):
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "p14.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "5555")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        c.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"})

        # 1. F2 Customer draft + duplicate detection + save
        draft = c.post("/api/customers/parse", json={"text": "naya customer Ramesh Gupta mobile nau aath saat chhe paanch char teen do ek zero"}).json()
        assert draft["draft"]["mobile"] == "9876543210"
        c_ok = c.post("/api/customers", json={"name": "Ramesh Gupta", "mobile": "9876543210", "confirmed": True})
        assert c_ok.status_code == 200
        # Duplicate mobile refused
        c_dup = c.post("/api/customers", json={"name": "Ramesh Two", "mobile": "9876543210", "confirmed": True})
        assert c_dup.status_code == 400

        # 2. F3 Daybook property: opening + in - out == closing + atomic udhaar payment
        assert c.post("/api/daybook/entry", json={"direction": "out", "amount": 500, "mode": "cash", "category": "expense", "note": "chai", "confirmed": True}).status_code == 200
        pay = c.post("/api/daybook/entry", json={"direction": "in", "amount": 2000, "mode": "cash", "category": "udhaar_received", "party_name": "Ramesh Gupta", "confirmed": True})
        assert pay.status_code == 200 and pay.json()["khata_entry_id"] is not None
        summ = c.get("/api/daybook/summary?opening_balance=1000").json()
        assert summ["opening"] == 1000.0 and summ["total_in"] == 2000.0 and summ["total_out"] == 500.0
        assert summ["closing"] == 2500.0  # 1000 + 2000 - 500
        assert summ["closing_formatted"] == "Rs 2,500.00"

        # 3. F4 Billing: unconfirmed refused, confirmed immutable FY invoice, 58/80/A4 & DUPLICATE reprint
        assert c.post("/api/bills/commit", json={"customer_name": "Walk-in", "items": [{"product_name": "Atta", "quantity": 1, "unit_price": 250}], "confirmed": False}).status_code == 400
        b1 = c.post("/api/bills/commit", json={
            "customer_name": "Ramesh Gupta",
            "payment_mode": "cash",
            "items": [{"product_name": "Madhur Sugar 1kg", "quantity": 2, "unit_price": 45, "gst_rate": 5}],
            "confirmed": True,
            "active_table": "supermart_2yr_sales",
        }).json()
        assert b1["invoice_no"].startswith("DS-") and b1["doc_type"] == "Tax Invoice"
        assert format_inr(123456.78) == "Rs 1,23,456.78"

        # Print 58mm, then 80mm reprint must stamp DUPLICATE, A4 renders too
        p58 = c.get(f"/api/bills/{b1['invoice_no']}/print?layout=58mm")
        assert p58.status_code == 200 and "DUPLICATE" not in p58.text and "58mm" in p58.text
        p80 = c.get(f"/api/bills/{b1['invoice_no']}/print?layout=80mm")
        assert p80.status_code == 200 and "DUPLICATE" in p80.text
        pa4 = c.get(f"/api/bills/{b1['invoice_no']}/print?layout=a4")
        assert pa4.status_code == 200 and "210mm" in pa4.text
        # Unconfirmed/non-existent invoice print rejected
        assert c.get("/api/bills/DS-9999-99999/print").status_code == 400

        # Concurrent sequential invoice generation -> zero duplicates or gaps
        inv_nos = []
        lock = threading.Lock()
        def _save_bill(i: int):
            r = c.post("/api/bills/commit", json={
                "customer_name": f"Cust{i}",
                "items": [{"product_name": "Salt", "quantity": 1, "unit_price": 20, "gst_rate": 0}],
                "confirmed": True,
            }).json()
            with lock:
                inv_nos.append(r["invoice_no"])
        ths = [threading.Thread(target=_save_bill, args=(i,)) for i in range(6)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        assert len(inv_nos) == 6 and len(set(inv_nos)) == 6

        # 4. F6 Owner vs Staff Permissions Matrix across endpoints
        sw_staff = c.post("/api/auth/role", json={"role": "staff"}).json()
        st_hdr = {"X-Dukaan-Session": sw_staff["session_id"]}

        # Staff CAN: create bill, add customer, add daybook entry, adjust price <=5%
        assert c.post("/api/bills/commit", json={"customer_name": "C", "items": [{"product_name": "Tea", "quantity": 1, "unit_price": 100}], "confirmed": True}, headers=st_hdr).status_code == 200
        assert c.post("/api/customers", json={"name": "Sita", "mobile": "9123456789", "confirmed": True}, headers=st_hdr).status_code == 200
        assert c.post("/api/daybook/entry", json={"direction": "out", "amount": 50, "confirmed": True}, headers=st_hdr).status_code == 200
        assert c.post("/api/pricing/adjust", json={"product_name": "Tea", "current_price": 100, "new_price": 104}, headers=st_hdr).status_code == 200

        # Staff DENIED (403): cancel bill, close/reopen day, edit shop profile, setup/plan, backups, price >5%, delete customer
        assert c.post(f"/api/bills/{b1['invoice_no']}/cancel", json={"reason": "mistake"}, headers=st_hdr).status_code == 403
        assert c.post("/api/daybook/close", json={"counted_cash": 2500}, headers=st_hdr).status_code == 403
        assert c.post("/api/daybook/reopen", json={"reason": "audit"}, headers=st_hdr).status_code == 403
        assert c.post("/api/shop/profile", json={"shop_name": "Hacked"}, headers=st_hdr).status_code == 403
        assert c.post("/api/system/setup", json={"completed": True}, headers=st_hdr).status_code == 403
        assert c.post("/api/backup", headers=st_hdr).status_code == 403
        assert c.post("/api/pricing/adjust", json={"product_name": "Tea", "current_price": 100, "new_price": 120}, headers=st_hdr).status_code == 403
        assert c.delete(f"/api/customers/{c_ok.json()['id']}", headers=st_hdr).status_code == 403

        # Owner (via PIN) CAN cancel bill & close/reopen day
        sw_own = c.post("/api/auth/role", json={"role": "owner", "pin": "5555"}).json()
        own_hdr = {"X-Dukaan-Session": sw_own["session_id"]}
        assert c.post(f"/api/bills/{b1['invoice_no']}/cancel", json={"reason": "Wrong item"}, headers=own_hdr).status_code == 200
        assert c.post("/api/daybook/close", json={"counted_cash": 2450}, headers=own_hdr).status_code == 200
        # Closed day rejects daybook writes until reopened with reason
        assert c.post("/api/daybook/entry", json={"direction": "out", "amount": 20, "confirmed": True}, headers=own_hdr).status_code == 400
        assert c.post("/api/daybook/reopen", json={"reason": "Forgot evening tea entry"}, headers=own_hdr).status_code == 200
        assert c.post("/api/daybook/entry", json={"direction": "out", "amount": 20, "confirmed": True}, headers=own_hdr).status_code == 200
