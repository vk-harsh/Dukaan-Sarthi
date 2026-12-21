"""
Phase 7 Safety & Reliability Hardening Tests:
- Auto mode target-app allowlist, max steps per run, and visible action log
- Esc-twice and mouse-move stop automation and release any held keys
- Local DuckDB backup and restore roundtrip
- Optional owner/staff PIN hiding cost and profit from staff
"""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

from backup_helpers import restore_as_owner

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from asistent.privacy_router import create_privacy_router
from asistent.router import create_speed_router
from asistent.safety import create_approval_gate, create_human_takeover
from asistent.uia_driver import create_uia_driver
from asistent.vision_driver import create_vision_driver
from asistent.voice import create_voice_skill


def test_auto_mode_allowlist_max_steps_and_key_release():
    takeover = create_human_takeover(double_esc_window=0.5, mouse_move_threshold=6)
    router = create_speed_router(
        uia_driver=create_uia_driver(mock_mode=True),
        vision_driver=create_vision_driver(),
        voice_skill=create_voice_skill(),
        approval_gate=create_approval_gate(),
        human_takeover=takeover,
        privacy_router=create_privacy_router(True),
    )
    router.set_mode("handsfree")

    # 1. Unauthorized app blocked by allowlist
    blocked = router.route_external_action("PowerShell Admin", "click", "Run")
    assert blocked.success is False
    assert "allowlist" in (blocked.error or "").lower()

    # 2. Allowed app respects max steps (10)
    for i in range(10):
        ok = router.route_external_action("Microsoft Excel", "click", f"Cell{i}")
        assert ok.success is True
    capped = router.route_external_action("Microsoft Excel", "click", "Cell11")
    assert capped.success is False
    assert "maximum" in (capped.error or "").lower()
    assert len(router.action_log) >= 12

    # 3. Esc-twice releases held keys and halts
    takeover.set_automating(True, initial_pos=(100, 100))
    takeover.register_held_key("ctrl")
    assert takeover.handle_esc_press(1.0) is False
    assert takeover.handle_esc_press(1.2) is True
    assert takeover.is_triggered() is True
    assert len(takeover.held_keys) == 0
    assert takeover.keys_released_count >= 1

    # 4. Mouse-move releases held keys and halts
    takeover.reset()
    takeover.set_automating(True, initial_pos=(100, 100))
    takeover.register_held_key("shift")
    assert takeover.handle_mouse_move(120, 100) is True
    assert len(takeover.held_keys) == 0
    assert takeover.keys_released_count >= 2


def test_duckdb_backup_restore_and_staff_pin(tmp_path, monkeypatch):
    monkeypatch.setenv("SUBMISSION_MODE", "0")
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "safe.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "4321")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        t = c.post("/api/sample-datasets/load", json={"filename": "general_store_sales.csv"}).json()["table_name"]

        # Backup
        bk = c.post("/api/backup")
        assert bk.status_code == 200
        fname = bk.json()["backup_file"]
        assert len(c.get("/api/backups").json()["backups"]) >= 1

        # Restore
        rs = restore_as_owner(c, fname, pin="4321")
        assert rs.status_code == 200
        assert rs.json()["restored"] is True
        assert t in rs.json()["tables"]

        # Staff role hides cost & margin
        assert c.post("/api/auth/role", json={"role": "staff"}).status_code == 200
        pr = c.get(f"/api/ml/pricing/{t}").json()
        for s in pr["suggestions"]:
            assert s["cost_price"] is None
            assert s["projected_profit_per_unit"] is None

        # Switching back to owner requires PIN
        assert c.post("/api/auth/role", json={"role": "owner", "pin": "0000"}).status_code == 403
        assert c.post("/api/auth/role", json={"role": "owner", "pin": "4321"}).status_code == 200
