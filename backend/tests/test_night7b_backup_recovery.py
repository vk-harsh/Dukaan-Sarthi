"""
Night 7B Section 2: Full Backup & Recovery Drill (Shop A -> Shop B) + Failure Modes.
Uses isolated temporary directories only; never touches real shop profiles.
"""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bi_engine.backup import restore_duckdb


def _open_shop(data_dir: Path, monkeypatch):
    data_dir.mkdir(parents=True, exist_ok=True)
    db_dir = data_dir / "data"
    db_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(data_dir))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(db_dir / "dukaan.duckdb"))
    monkeypatch.setenv("DUKAAN_OP_DB_PATH", str(db_dir / "dukaan_op.sqlite"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.delenv("DUKAAN_OWNER_PIN", raising=False)
    import main as backend_main

    backend_main = importlib.reload(backend_main)
    return TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}), backend_main


def test_full_backup_restore_shop_a_to_b_and_failure_drills(tmp_path, monkeypatch):
    shop_a = tmp_path / "shop_a"
    shop_b = tmp_path / "shop_b"

    # ── 1. Populate Shop A via real APIs ──
    ca, _ma = _open_shop(shop_a, monkeypatch)
    with ca:
        prod = ca.post("/api/products", json={
            "product_name": "Recovery Rice", "unit_price": 60, "cost_price": 45, "opening_stock": 20, "unit": "kg",
        }).json()["product"]
        ca.post("/api/customers", json={"name": "Asha Verma", "mobile": "9000000011"})

        # Partial-payment bill: 5 kg * 60 = 300, paid 120, credit 180
        bill_r = ca.post("/api/bills/commit", json={
            "customer_name": "Asha Verma",
            "items": [{"product_id": prod["id"], "product_name": "Recovery Rice", "quantity": 5, "unit_price": 60}],
            "payment_mode": "udhaar",
            "amount_paid": 120,
            "confirmed": True,
            "idempotency_key": "n7b-a-bill-1",
        })
        assert bill_r.status_code == 200, bill_r.text
        inv_a = bill_r.json()["invoice_no"]

        # Credit collection: ₹80 cash received -> due becomes 100
        pay_r = ca.post("/api/daybook/entry", json={
            "party_name": "Asha Verma", "category": "udhaar_received", "direction": "in",
            "amount": 80, "mode": "cash", "confirmed": True, "idempotency_key": "n7b-a-pay-1",
        })
        assert pay_r.status_code == 200, pay_r.text

        # Purchase: +10 kg at ₹46 -> stock 25
        sup = ca.post("/api/suppliers", json={"name": "Kisan Wholesale", "mobile": "9000000022"}).json()["supplier"]
        pur_r = ca.post("/api/purchases", json={
            "supplier_id": sup["id"], "bill_no": "PUR-A1", "paid": 200, "confirmed": True,
            "items": [{"product_id": prod["id"], "product_name": "Recovery Rice", "quantity": 10, "unit_cost": 46, "unit_price": 60}],
            "idempotency_key": "n7b-a-pur-1",
        })
        assert pur_r.status_code == 200, pur_r.text

        # Return: 1 kg of inv_a refunded in cash (₹60) -> stock 26
        line_no = int(ca.get(f"/api/bills/{inv_a}").json()["bill"]["lines"][0]["line_no"])
        ret_r = ca.post(f"/api/bills/{inv_a}/returns", json={
            "items": [{"line_no": line_no, "quantity": 1, "restock": True}],
            "refund_mode": "cash", "reason": "torn bag", "confirmed": True, "idempotency_key": "n7b-a-ret-1",
        })
        assert ret_r.status_code == 200, ret_r.text

        # Close day with ₹500 opening cash
        day_sum = ca.get("/api/daybook/summary?opening_balance=500").json()
        close_r = ca.post("/api/daybook/close", json={"opening_balance": 500, "counted_cash": day_sum["expected_cash"]})
        assert close_r.status_code == 200, close_r.text

        # Snapshot Shop A expectations
        exp_bills = ca.get("/api/bills").json()["bills"]
        exp_stock = ca.get("/api/products").json()["products"][0]["stock"]
        exp_acc = ca.get("/api/khata/account?customer=Asha+Verma").json()["balance"]
        exp_drawer = ca.get("/api/daybook/summary").json()

        # Real backup of A
        bk_r = ca.post("/api/backup")
        assert bk_r.status_code == 200, bk_r.text
        bk_file = bk_r.json()["backup_file"]

        # Verify unavailable destination fails cleanly without crashing A
        bad_dest = tmp_path / "not_a_dir.txt"
        bad_dest.write_text("file blocking dir", encoding="utf-8")
        r_unavail = ca.post("/api/backup", json={"extra_folder": str(bad_dest)})
        assert r_unavail.status_code == 400

    # Copy backup artifacts from A -> B
    b_backups = shop_b / "backups"
    b_backups.mkdir(parents=True, exist_ok=True)
    stem = Path(bk_file).stem
    for suffix in (".duckdb", ".sqlite", ".manifest.json"):
        src = shop_a / "backups" / f"{stem}{suffix}"
        if src.exists():
            shutil.copy2(src, b_backups / src.name)

    # ── 2. Prepare Shop B with its own sentinel data, then run failure drills ──
    cb, mb = _open_shop(shop_b, monkeypatch)
    with cb:
        b_prod = cb.post("/api/products", json={"product_name": "B Sentinel Soap", "unit_price": 30, "opening_stock": 7}).json()["product"]

        # Truncated .duckdb
        trunc = b_backups / "dukaan_backup_trunc.duckdb"
        trunc.write_bytes(b"corrupt")
        assert cb.post("/api/restore", json={"filename": trunc.name}).status_code == 400

        # Invalid manifest JSON
        bad_m = b_backups / "dukaan_backup_badm.duckdb"
        shutil.copy2(b_backups / bk_file, bad_m)
        bad_m.with_suffix(".manifest.json").write_text("{broken json", encoding="utf-8")
        assert cb.post("/api/restore", json={"filename": bad_m.name}).status_code == 400

        # Missing file & path traversal
        assert cb.post("/api/restore", json={"filename": "dukaan_backup_missing.duckdb"}).status_code == 400
        assert cb.post("/api/restore", json={"filename": "../secret.duckdb"}).status_code == 400

        # Corrupted companion SQLite checksum
        bad_sq = b_backups / "dukaan_backup_badsq.duckdb"
        shutil.copy2(b_backups / bk_file, bad_sq)
        bad_sq_file = b_backups / "dukaan_backup_badsq.sqlite"
        bad_sq_file.write_bytes(b"truncated sqlite")
        m_doc = json.loads((b_backups / f"{stem}.manifest.json").read_text(encoding="utf-8"))
        m_doc["duckdb_file"] = bad_sq.name
        m_doc["op_sqlite_file"] = bad_sq_file.name
        bad_sq.with_suffix(".manifest.json").write_text(json.dumps(m_doc), encoding="utf-8")
        assert cb.post("/api/restore", json={"filename": bad_sq.name}).status_code == 400

        # B's sentinel data MUST remain intact after all failed restores
        still = cb.get("/api/products").json()["products"]
        assert any(p["id"] == b_prod["id"] and p["product_name"] == "B Sentinel Soap" for p in still)

        # Simulated interrupted restore mid-copy -> rollback preserves B completely!
        real_copy2 = shutil.copy2

        def boom_copy2(src_p, dst_p, *a, **kw):
            if Path(dst_p).resolve() == Path(mb.ingestion_skill.db_path).resolve() and b_backups.resolve() in Path(src_p).resolve().parents:
                raise RuntimeError("simulated interruption")
            return real_copy2(src_p, dst_p, *a, **kw)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("bi_engine.backup.shutil.copy2", boom_copy2)
            with pytest.raises(ValueError, match="rolled back"):
                restore_duckdb(b_backups, bk_file, mb.ingestion_skill, op_store=mb.op_store)

        still_after_boom = cb.get("/api/products").json()["products"]
        assert any(p["product_name"] == "B Sentinel Soap" for p in still_after_boom)

        # ── 3. Valid restore A -> B ──
        rs = cb.post("/api/restore", json={"filename": bk_file})
        assert rs.status_code == 200, rs.text

    # ── 4. Restart B completely (fresh connections!) and verify full equality ──
    cb2, _mb2 = _open_shop(shop_b, monkeypatch)
    with cb2:
        b_bills = cb2.get("/api/bills").json()["bills"]
        assert len(b_bills) == len(exp_bills)
        assert b_bills[0]["invoice_no"] == inv_a
        b_stock = cb2.get("/api/products").json()["products"][0]["stock"]
        assert b_stock == exp_stock
        b_acc = cb2.get("/api/khata/account?customer=Asha+Verma").json()["balance"]
        assert abs(b_acc - exp_acc) < 0.01
        b_drawer = cb2.get("/api/daybook/summary").json()
        assert abs(b_drawer["expected_cash"] - exp_drawer["expected_cash"]) < 0.01

        # Next invoice in B must be unique and not collide with inv_a
        b_prod_restored = cb2.get("/api/products").json()["products"][0]
        new_bill = cb2.post("/api/bills/commit", json={
            "customer_name": "Walk-in",
            "items": [{"product_id": b_prod_restored["id"], "product_name": "Recovery Rice", "quantity": 1, "unit_price": 60}],
            "payment_mode": "cash", "confirmed": True,
        })
        assert new_bill.status_code == 200
        assert new_bill.json()["invoice_no"] != inv_a

    # ── 5. Verify Shop A was completely unchanged ──
    ca2, _ma2 = _open_shop(shop_a, monkeypatch)
    with ca2:
        assert len(ca2.get("/api/bills").json()["bills"]) == len(exp_bills)
        assert ca2.get("/api/products").json()["products"][0]["stock"] == exp_stock
