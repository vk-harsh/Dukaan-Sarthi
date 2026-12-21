"""
Phase 11 C4: Power-Cut / Process Force-Kill Survival Test.
Spawns a child Python process continuously writing ACID khata transactions into
SQLite (WAL + synchronous=FULL) and force-kills the child mid-write repeatedly.
Verifies PRAGMA integrity_check == 'ok', zero half entries, and 100% survival of
every acknowledged commit. Writes results/powercut_test.json.
"""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.op_store import OperationalStore

WORKER_CODE = r"""
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from bi_engine.op_store import OperationalStore

db_file = sys.argv[2]
ack_file = Path(sys.argv[3])
cycle = int(sys.argv[4])

store = OperationalStore(db_file)
i = 0
while True:
    key = f"c{cycle}_i{i}"
    store.conn.execute("BEGIN IMMEDIATE")
    cur = store.conn.execute(
        "INSERT INTO khata_entries (created_at, customer, item, quantity, unit, action, amount_paise, idempotency_key, is_undone, base_quantity, base_unit) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
        (time.time(), "PowerTest", "Atta", 1.0, "kg", "udhaar_debit", 25000, key, 1.0, "kg"),
    )
    eid = cur.lastrowid
    store.conn.execute(
        "INSERT INTO khata_audit_log (created_at, op, entry_id, details) VALUES (?, 'INSERT', ?, ?)",
        (time.time(), eid, f'{{"key":"{key}"}}'),
    )
    store.conn.execute("COMMIT")
    with ack_file.open("a", encoding="utf-8") as f:
        f.write(key + "\n")
        f.flush()
    i += 1
"""


def run_powercut_test(cycles: int = 8) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="dukaan_powercut_"))
    db_file = tmp / "op_powercut.sqlite"
    ack_file = tmp / "acked_keys.txt"
    worker_py = tmp / "worker.py"
    worker_py.write_text(WORKER_CODE, encoding="utf-8")

    # Initialize schema before power-cut loop
    init_store = OperationalStore(db_file)
    init_store.close()

    py_exe = sys.executable
    cycle_reports = []
    for cyc in range(cycles):
        proc = subprocess.Popen(
            [py_exe, str(worker_py), str(BACKEND_DIR), str(db_file), str(ack_file), str(cyc)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        # Count from this child's first commit. On a busy computer a fixed wait could end before anything was written,
        # and then the test would pass without having tested anything.
        deadline = time.monotonic() + 30
        while f"c{cyc}_i0\n" not in (ack_file.read_text(encoding="utf-8") if ack_file.exists() else ""):
            if proc.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"Power-cut worker {cyc} never wrote anything")
            time.sleep(0.005)
        time.sleep(0.05 + (cyc % 3) * 0.06)
        proc.kill()  # hard OS TerminateProcess / SIGKILL simulation
        proc.wait(timeout=5)

        store = OperationalStore(db_file, auto_migrate=False)
        ok_int, msg_int = store.check_integrity()
        db_keys = {
            r[0]
            for r in store.conn.execute("SELECT idempotency_key FROM khata_entries WHERE idempotency_key IS NOT NULL").fetchall()
        }
        entry_count = store.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0]
        audit_count = store.conn.execute("SELECT COUNT(*) FROM khata_audit_log WHERE op = 'INSERT'").fetchone()[0]
        store.close()

        acked = {line.strip() for line in ack_file.read_text(encoding="utf-8").splitlines() if line.strip()} if ack_file.exists() else set()
        missing = sorted(acked - db_keys)
        cycle_reports.append({
            "cycle": cyc + 1,
            "integrity_ok": ok_int,
            "integrity_msg": msg_int,
            "acked_commits": len(acked),
            "db_entries": int(entry_count),
            "db_audits": int(audit_count),
            "missing_acked": len(missing),
            "half_entries": int(entry_count) != int(audit_count),
        })

    all_passed = all(
        c["integrity_ok"] and c["missing_acked"] == 0 and not c["half_entries"]
        for c in cycle_reports
    )
    out = {
        "cycles": cycles,
        "journal_mode": "WAL",
        "synchronous": "FULL",
        "all_passed": all_passed,
        "final_acked": cycle_reports[-1]["acked_commits"] if cycle_reports else 0,
        "final_db_entries": cycle_reports[-1]["db_entries"] if cycle_reports else 0,
        "cycles_detail": cycle_reports,
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "powercut_test.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    res = run_powercut_test(cycles=8)
    print(json.dumps(res, indent=2))
    if not res["all_passed"]:
        sys.exit(1)
