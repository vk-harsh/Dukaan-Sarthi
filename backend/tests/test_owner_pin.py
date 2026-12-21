"""Staff must not be able to become owner: not with a known PIN, not by restarting the app, not by guessing."""

import pytest
from fastapi.testclient import TestClient

from backup_helpers import restore_as_owner
from bi_engine.security import SessionAuthManager


class Disk:
    state = None

    def save(self, state, event):
        self.state = state


def start(disk, **kw):
    return SessionAuthManager(saved=disk.state, on_change=disk.save, **kw)


def test_staff_role_needs_a_pin_first_and_there_is_no_built_in_pin():
    disk = Disk()
    auth = start(disk)
    with pytest.raises(ValueError, match="PIN first"):
        auth.switch_role("staff")
    for easy in ("1234", "0000", "123", "1234567", "12a4", "٤٥٦٧"):
        with pytest.raises(ValueError):
            auth.set_pin(easy)
    auth.set_pin("4071")
    sid, _ = auth.switch_role("staff")
    with pytest.raises(PermissionError):
        auth.switch_role("owner", "1234", sid)
    assert auth.switch_role("owner", "4071", sid)[1] == "owner"


def test_restart_keeps_the_pin_and_the_staff_role():
    disk = Disk()
    auth = start(disk)
    auth.set_pin("4071")
    auth.switch_role("staff")
    assert "4071" not in str(disk.state)
    again = start(disk)
    assert again.get_role() == "staff" and again.pin_is_set
    with pytest.raises(PermissionError):
        again.switch_role("owner", "")
    again.switch_role("owner", "4071")
    assert start(disk).get_role() == "owner"


def test_changing_the_pin_needs_the_old_one():
    auth = start(Disk(), initial_pin="5555")
    with pytest.raises(PermissionError):
        auth.set_pin("8062", "9999")
    auth.set_pin("8062", "5555")
    with pytest.raises(PermissionError):
        auth.switch_role("owner", "5555")


def test_recovery_code_works_once_and_guesses_lock_it():
    auth = start(Disk())
    code = auth.set_pin("4071")
    sid, _ = auth.switch_role("staff")
    _, new_code = auth.reset_pin(code.replace("-", " "), "8062", sid)
    assert auth.get_role(sid) == "owner" and new_code != code
    for _ in range(5):
        with pytest.raises(PermissionError, match="recovery"):
            auth.reset_pin(code, "9173")
    with pytest.raises(PermissionError, match="locked"):
        auth.reset_pin(new_code, "9173")
    with pytest.raises(PermissionError, match="locked"):
        auth.switch_role("owner", "8062")


def test_api_restart_and_restore(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path / "rt"))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "a.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.delenv("DUKAAN_OWNER_PIN", raising=False)
    import main

    monkeypatch.setattr(main, "RUNTIME_DIR", tmp_path / "rt")
    head = {"X-Dukaan-Token": main.LAUNCH_TOKEN}
    with TestClient(main.app, headers=head) as c:
        assert c.get("/api/auth/role").json() == {"role": "owner", "pin_is_set": False}
        assert c.post("/api/auth/role", json={"role": "staff"}).status_code == 400
        old = c.post("/api/backup").json()["backup_file"]
        assert c.post("/api/auth/pin", json={"pin": "4071"}).json()["recovery_code"]
        assert restore_as_owner(c, old, pin="4071").status_code == 200
        assert c.post("/api/auth/role", json={"role": "staff"}).status_code == 200
        assert c.post("/api/auth/pin", json={"pin": "8062", "current_pin": "4071"}).status_code == 403
    with TestClient(main.app, headers=head) as c:
        assert c.get("/api/auth/role").json() == {"role": "staff", "pin_is_set": True}
        assert c.get("/api/backups").status_code == 403
        assert c.post("/api/auth/role", json={"role": "owner", "pin": "1234"}).status_code == 403
        assert c.post("/api/auth/role", json={"role": "owner", "pin": "4071"}).status_code == 200
