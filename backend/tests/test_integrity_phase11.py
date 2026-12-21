"""
Phase 11 Data Integrity & Survival Tests (C1-C8).
"""

import csv
import shutil
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.backup import backup_duckdb, restore_duckdb
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.khata import KhataSkill, convert_unit
from bi_engine.op_store import OperationalStore, StorageIntegrityError


def test_c1_khata_paise_idempotency_concurrency_units_expiry(tmp_path):
    ing = create_ingestion_skill(str(tmp_path / "analytics.duckdb"))
    store = OperationalStore(tmp_path / "op.sqlite")
    kh = KhataSkill(ing, op_store=store, confirmation_ttl_s=30.0)

    # Unit conversion & validation
    assert convert_unit(500, "gram", "kg") == 0.5
    assert convert_unit(2, "dozen", "pcs") == 24.0
    with pytest.raises(ValueError, match="Unknown unit"):
        kh.commit_entry("Ram", "Chini", 1, unit="buckets", confirmed=True)
    with pytest.raises(ValueError, match="Invalid quantity"):
        kh.commit_entry("Ram", "Chini", 0, unit="kg", confirmed=True)
    with pytest.raises(ValueError, match="Invalid quantity"):
        kh.commit_entry("Ram", "Chini", -2, unit="kg", confirmed=True)
    with pytest.raises(ValueError, match="Invalid quantity"):
        kh.commit_entry("Ram", "Chini", 500000, unit="kg", confirmed=True)

    # Confirmation expiry check
    parsed = kh.parse_command("Ram ko 2 kilo chini udhaar likh do", _now=1000.0)
    cid = parsed["preview"]["confirmation_id"]
    with pytest.raises(ValueError, match="expired"):
        kh.commit_entry("Ram", "Chini", 2, unit="kg", amount=90.50, confirmed=True, confirmation_id=cid, _now=1031.0)

    # Idempotency replay returns identical entry without creating duplicates
    r1 = kh.commit_entry("Ram", "Chini", 2, unit="kg", amount=90.55, confirmed=True, idempotency_key="k1")
    r2 = kh.commit_entry("Ram", "Chini", 2, unit="kg", amount=90.55, confirmed=True, idempotency_key="k1")
    assert r1["entry"]["id"] == r2["entry"]["id"]
    assert r1["entry"]["amount_paise"] == 9055
    assert r2["idempotent_replay"] is True
    assert len(kh.list_entries()["entries"]) == 1

    # Concurrent threads committing distinct keys stay consistent
    errs = []
    def _worker(idx: int):
        try:
            kh.commit_entry(f"Party{idx}", "Salt", 1, unit="kg", amount=25.0, confirmed=True, idempotency_key=f"thr-{idx}")
        except Exception as exc:
            errs.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errs == []
    assert len(kh.list_entries()["entries"]) == 11

    # Undo only undoes latest non-undone entry cleanly and logs UNDO
    u = kh.undo_last_entry()
    assert u["undone"] is True
    assert len(kh.list_entries()["entries"]) == 10
    assert kh.list_entries()["audit_log"][0]["op"] == "UNDO"
    store.close()
    ing.close()


def test_c2_ingestion_torture_fixtures(tmp_path):
    ing = create_ingestion_skill(str(tmp_path / "ingest.duckdb"))

    # 1. UTF-8 BOM + Rupee + thousands commas + day-first dates + Excel serial dates + Hindi + duplicate cols
    bom_csv = tmp_path / "messy.csv"
    bom_csv.write_bytes(
        "\ufeffNote: Tally Export\nDate,Item,Item,Price,Qty,Stock\n"
        "31/12/2025,आटा 5kg,Extra,\"₹1,250.50\",2,10\n"
        "45658,नमक 1kg,Extra,\"₹25\",1,5\n".encode("utf-8")
    )
    res_bom = ing.ingest_file(str(bom_csv), table_name="messy")
    assert res_bom.row_count == 2
    assert "item_1" in [c["name"] for c in res_bom.columns]
    rows = ing.execute_query("SELECT date, price, item FROM messy ORDER BY price DESC")
    assert rows[0]["price"] == 1250.5
    assert rows[0]["date"] == "2025-12-31"
    assert rows[1]["date"] == "2025-01-01"  # Excel serial 45658 == 2025-01-01

    # 2. cp1252 encoded file
    cp_csv = tmp_path / "cp1252.csv"
    cp_csv.write_bytes("Product,City,Sales\nTea,Café Delhi,1200\n".encode("cp1252"))
    res_cp = ing.ingest_file(str(cp_csv), table_name="cp")
    assert res_cp.row_count == 1

    # 3. Empty file & wrong extension raise clear ValueError
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        ing.ingest_file(str(empty_csv))

    bad_ext = tmp_path / "bad.txt"
    bad_ext.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file format"):
        ing.ingest_file(str(bad_ext))

    # 4. 100k rows ingestion fixture succeeds without crash
    big_csv = tmp_path / "big100k.csv"
    with big_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "product_name", "quantity", "unit_price", "total_amount", "stock"])
        for i in range(100_000):
            w.writerow(["2026-06-01", "Atta", 1, 240.0, 240.0, 10])
    res_100k = ing.ingest_file(str(big_csv), table_name="big100k")
    assert res_100k.row_count == 100_000
    ing.close()


def test_c3_backup_checksum_corrupt_rejection_and_pendrive_copy(tmp_path):
    ing = create_ingestion_skill(str(tmp_path / "shop.duckdb"))
    store = OperationalStore(tmp_path / "dukaan_op.sqlite")
    kh = KhataSkill(ing, op_store=store)

    p = tmp_path / "s.csv"
    p.write_text("product_name,price\nAtta,240\nSalt,25\n", encoding="utf-8")
    ing.ingest_file(str(p), table_name="sales")
    kh.commit_entry("Sita", "Atta", 1, unit="kg", amount=240.0, confirmed=True)

    bdir = tmp_path / "backups"
    pendrive = tmp_path / "pendrive"
    bk = backup_duckdb(ing, bdir, op_store=store, extra_folder=pendrive)
    assert bk["backed_up"] is True
    assert bk["extra_folder_copied"] is True
    assert (pendrive / bk["backup_file"]).exists()

    # Corrupt a backup copy -> restore MUST reject cleanly without hurting live DB
    corrupt_name = "dukaan_backup_corrupt.duckdb"
    corrupt_path = bdir / corrupt_name
    shutil.copy2(bdir / bk["backup_file"], corrupt_path)
    shutil.copy2((bdir / bk["backup_file"]).with_suffix(".manifest.json"), corrupt_path.with_suffix(".manifest.json"))
    shutil.copy2((bdir / bk["backup_file"]).with_suffix(".sqlite"), corrupt_path.with_suffix(".sqlite"))
    corrupt_path.write_bytes(b"corrupted bytes")
    with pytest.raises(ValueError, match="Corrupted backup"):
        restore_duckdb(bdir, corrupt_name, ing, op_store=store)

    # Wipe data -> valid restore restores exact row counts
    ing.conn.execute("DROP TABLE sales")
    assert "sales" not in ing.list_tables()
    res = restore_duckdb(bdir, bk["backup_file"], ing, op_store=store)
    assert res["restored"] is True
    assert ing.execute_query("SELECT COUNT(*) AS c FROM sales")[0]["c"] == 2
    assert len(kh.list_entries()["entries"]) == 1
    store.close()
    ing.close()


def test_c4_powercut_survival():
    sys.path.insert(0, str(ROOT / "scripts"))
    from test_powercut import run_powercut_test
    res = run_powercut_test(cycles=6)
    assert res["all_passed"] is True
    assert res["final_db_entries"] > 0


def test_c5_c7_c8_clock_sanity_disk_errors_and_migrations(tmp_path):
    store = OperationalStore(tmp_path / "op_mig.sqlite")
    assert store.current_version() == store.LATEST_VERSION

    # C5: Advance clock then jump backwards -> warning recorded cleanly in audit log
    ok1 = store.check_clock_sanity(now_epoch=1780000000.0)
    assert ok1["clock_sane"] is True
    bad_back = store.check_clock_sanity(now_epoch=1770000000.0)
    assert bad_back["clock_sane"] is False
    assert any("jumped backwards" in w.lower() for w in bad_back["warnings"])

    # C8: Rollback from v2 to v1 and migrate forward again after automatic backup
    rb = store.migrate_to(1)
    assert rb["to"] == 1
    assert store.current_version() == 1
    assert rb["backup"] is not None and Path(rb["backup"]).exists()
    up = store.migrate_to(2)
    assert up["to"] == 2
    assert store.current_version() == 2

    # C7: Low disk check and read-only / locked translation
    ok_disk, free_mb = store.check_free_disk_mb(min_free_mb=1.0)
    assert ok_disk is True and free_mb > 1.0
    from bi_engine.op_store import _translate_os_db_error
    err_ro = _translate_os_db_error(sqlite3.OperationalError("attempt to write a readonly database"), tmp_path / "x.sqlite")
    assert isinstance(err_ro, StorageIntegrityError) and "read-only" in str(err_ro).lower()
    store.close()


@pytest.mark.parametrize(
    ("dates", "expected", "bad"),
    [
        (["05/03/2026", "13/03/2026", "31/03/2026"], ["2026-03-05", "2026-03-13", "2026-03-31"], 0),
        (["05/03/2026", "2026-03-25", "7 Mar 2026"], ["2026-03-05", "2026-03-25", "2026-03-07"], 0),
        (["45992", "45993", "46022"], ["2025-12-01", "2025-12-02", "2025-12-31"], 0),
        (
            ["05/03/2026", "13/03/2026", "25/03/2026", "31/02/2026", "kal"],
            ["2026-03-05", "2026-03-13", "2026-03-25", "31/02/2026", "kal"],
            2,
        ),
    ],
)
def test_date_health_report_agrees_with_stored_dates(tmp_path, dates, expected, bad):
    csv_p = tmp_path / "dates.csv"
    csv_p.write_text("bill_date,product_name\n" + "\n".join(f"{d},Atta" for d in dates), encoding="utf-8")
    skill = create_ingestion_skill(":memory:")
    res = skill.ingest_file(str(csv_p), "dates")
    assert [r["bill_date"] for r in skill.execute_query("SELECT bill_date FROM dates")] == expected
    assert res.health_report["bad_date_rows"] == bad
