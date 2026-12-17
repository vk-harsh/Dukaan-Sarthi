"""
Phase 18 Release Engineering Tests (J1, J4, J5, J7).
"""

import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.op_store import OperationalStore


def test_j1_deterministic_seeded_demo_generator(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    from generate_demo_data import generate_demo_csv
    p1 = tmp_path / "d1.csv"
    p2 = tmp_path / "d2.csv"
    h1 = generate_demo_csv(p1, seed=42, rows=120)
    h2 = generate_demo_csv(p2, seed=42, rows=120)
    assert h1 == h2


def test_j4_packaging_appdata_single_instance_free_port_and_onedir():
    electron_ts = (ROOT / "desktop" / "electron" / "main.ts").read_text(encoding="utf-8")
    pyi_spec = (ROOT / "packaging" / "pyinstaller.spec").read_text(encoding="utf-8")
    eb_yml = (ROOT / "packaging" / "electron-builder.yml").read_text(encoding="utf-8")
    build_ps1 = (ROOT / "packaging" / "build.ps1").read_text(encoding="utf-8")

    assert "requestSingleInstanceLock" in electron_ts
    assert "findFreePort" in electron_ts
    assert "app.getPath('appData')" in electron_ts
    assert "backend:crashed" in electron_ts
    assert "COLLECT(" in pyi_spec and "exclude_binaries=True" in pyi_spec
    assert "deleteAppDataOnUninstall: false" in eb_yml
    assert "lite" in build_ps1 and "plus" in build_ps1 and "pro" in build_ps1


def test_j5_secret_scan_and_zero_dev_paths():
    sys.path.insert(0, str(ROOT / "scripts"))
    from scan_secrets import scan_repo
    res = scan_repo()
    assert res["secret_hits"] == [], res["secret_hits"]
    assert res["hardcoded_dev_path_hits"] == [], res["hardcoded_dev_path_hits"]
    assert res["large_binaries_over_5mb"] == [], res["large_binaries_over_5mb"]


def test_j7_upgrade_path_preserves_data_with_backup(tmp_path):
    """Create a v1 fixture database with legacy khata rows, upgrade to LATEST_VERSION, and verify data + backup."""
    db_file = tmp_path / "legacy_op.sqlite"
    s1 = OperationalStore(db_file, auto_migrate=False)
    s1.migrate_to(1)
    assert s1.current_version() == 1
    s1.conn.execute("BEGIN IMMEDIATE")
    s1.conn.execute(
        "INSERT INTO khata_entries (created_at, customer, item, quantity, unit, action, amount_paise, is_undone) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
        (time.time(), "Mohan Legacy", "Chini", 3.0, "kg", "udhaar_debit", 13500),
    )
    s1.conn.execute("COMMIT")
    s1.close()

    # Simulate installing newer app version opening existing fixture DB
    s2 = OperationalStore(db_file, auto_migrate=True)
    assert s2.current_version() == s2.LATEST_VERSION
    rows = s2.conn.execute("SELECT customer, amount_paise, base_unit FROM khata_entries").fetchall()
    assert len(rows) == 1
    assert rows[0]["customer"] == "Mohan Legacy"
    assert int(rows[0]["amount_paise"]) == 13500
    backups_dir = tmp_path / "migration_backups"
    assert backups_dir.exists() and len(list(backups_dir.glob("*.sqlite"))) >= 1
    s2.close()


def test_step6_playwright_dev_dependency_only_never_ships():
    import json as _json
    pkg = _json.loads((ROOT / "desktop" / "package.json").read_text(encoding="utf-8"))
    deps = pkg.get("dependencies", {})
    dev_deps = pkg.get("devDependencies", {})
    assert "@playwright/test" in dev_deps
    assert "@playwright/test" not in deps and "playwright" not in deps
    assert not (ROOT / "desktop" / "dist" / "playwright").exists()
