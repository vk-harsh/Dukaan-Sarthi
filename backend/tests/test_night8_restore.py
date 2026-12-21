"""
Night 8: a restore leaves the old shop or the new shop, never half of each.

The "power cut" tests really end a child process at a named step and then open the shop again in another process.
Synthetic shops in temporary folders only.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bi_engine import backup as bk
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.op_store import OperationalStore
from backup_helpers import PIN, restore_as_owner

BACKEND = Path(__file__).resolve().parent.parent
CUT = 9  # exit code of a child that was stopped on purpose


class Shop:
    """Both databases carry the same word, so a mixed pair is easy to see."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.duck, self.ledger, self.backups = self.folder / "s.duckdb", self.folder / "s.sqlite", self.folder / "backups"
        self.ing = create_ingestion_skill(str(self.duck))
        self.store = OperationalStore(self.ledger)

    def write(self, word: str) -> None:
        self.ing.conn.execute(f"CREATE OR REPLACE TABLE word AS SELECT '{word}' AS w")
        with self.store.transaction() as conn:
            conn.execute("INSERT OR REPLACE INTO app_meta VALUES ('word', ?)", (word,))
            conn.execute(
                "INSERT INTO khata_entries (created_at, customer, item, quantity, unit, action, amount_paise) VALUES (?, ?, 'x', 1, 'unit', 'udhaar_debit', 100)",
                (time.time(), word),
            )

    def read(self):
        return (
            self.ing.conn.execute("SELECT w FROM word").fetchone()[0],
            self.store.conn.execute("SELECT value FROM app_meta WHERE key = 'word'").fetchone()[0],
        )

    def backup(self, **kw) -> str:
        return bk.backup_duckdb(self.ing, self.backups, self.store, **kw)["backup_file"]

    def restore(self, name: str, **kw):
        return bk.restore_duckdb(self.backups, name, self.ing, self.store, **kw)

    def close(self) -> None:
        self.ing.close()
        self.store.close()


@pytest.fixture()
def shop(tmp_path):
    s = Shop(tmp_path / "shop")
    s.write("OLD")
    yield s
    s.close()


CHILD = f"""
import os, sys
from test_night8_restore import Shop, bk
folder, name, stop, action = sys.argv[1:]
def cut(step):
    if step == stop: os.kill(os.getpid(), {CUT})  # on Windows this ends the process at once, like a power cut
bk._step = cut
from pathlib import Path
if action == "restore":
    Shop(Path(folder)).restore(name)
else:
    print(bk.recover_interrupted_restore(Path(folder) / "s.duckdb", Path(folder) / "s.sqlite"))
"""


def _child(shop_dir: Path, name: str, stop: str, action: str = "restore") -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(BACKEND), str(BACKEND / "tests")]), "DUKAAN_DISABLE_OS_HOOKS": "1"}
    return subprocess.run([sys.executable, "-c", CHILD, str(shop_dir), name, stop, action],
                          cwd=str(shop_dir), env=env, capture_output=True, text=True, timeout=60)


# ── Power cut ──


@pytest.mark.parametrize("stop, outcome, words", [
    ("safety_backup", None, "OLD"),
    ("prepared", "discarded", "OLD"),
    ("committed", "completed", "BACKUP"),
    ("between_databases", "completed", "BACKUP"),
    ("after_databases", "completed", "BACKUP"),
])
def test_power_cut_at_every_step_leaves_one_whole_shop(tmp_path, stop, outcome, words):
    s = Shop(tmp_path / "shop")
    s.write("BACKUP")
    name = s.backup()
    s.write("OLD")
    s.close()

    cut = _child(s.folder, name, stop)
    assert cut.returncode == CUT, cut.stderr

    assert bk.recover_interrupted_restore(s.duck, s.ledger) == outcome
    assert bk.recover_interrupted_restore(s.duck, s.ledger) is None  # nothing is done twice
    s = Shop(s.folder)
    try:
        assert s.read() == (words, words)
        assert s.store.check_integrity() == (True, "ok")
        s.write("NEXT")  # and it can be written again
        assert s.read() == ("NEXT", "NEXT")
    finally:
        s.close()


def test_power_cut_during_the_recovery_itself(tmp_path):
    s = Shop(tmp_path / "shop")
    s.write("BACKUP")
    name = s.backup()
    s.write("OLD")
    s.close()
    assert _child(s.folder, name, "between_databases").returncode == CUT
    assert _child(s.folder, name, "between_databases", "recover").returncode == CUT
    again = _child(s.folder, name, "never", "recover")
    assert again.stdout.strip() == "completed", again.stderr
    s = Shop(s.folder)
    assert s.read() == ("BACKUP", "BACKUP")
    s.close()


def test_a_left_over_journal_never_undoes_newer_sales(tmp_path):
    """The computer stops after both files are replaced; the journal survives, and by then the shop has sold more."""
    s = Shop(tmp_path / "shop")
    s.write("BACKUP")
    name = s.backup()
    s.write("OLD")
    s.close()
    assert _child(s.folder, name, "after_databases").returncode == CUT
    s = Shop(s.folder)
    s.write("NEWER SALE")
    s.close()
    assert bk.recover_interrupted_restore(s.duck, s.ledger) == "completed"
    s = Shop(s.folder)
    assert s.read() == ("NEWER SALE", "NEWER SALE")
    s.close()


def test_damaged_working_copy_goes_back_to_the_safety_backup(tmp_path):
    s = Shop(tmp_path / "shop")
    s.write("BACKUP")
    name = s.backup()
    s.write("OLD")
    s.close()
    assert _child(s.folder, name, "between_databases").returncode == CUT
    (s.folder / bk.WORK_DIR / "new.sqlite").write_bytes(b"damaged")
    assert bk.recover_interrupted_restore(s.duck, s.ledger) == "rolled_back"
    s = Shop(s.folder)
    assert s.read() == ("OLD", "OLD")
    s.close()


def test_when_nothing_can_be_trusted_the_shop_stays_closed(tmp_path):
    s = Shop(tmp_path / "shop")
    s.write("BACKUP")
    name = s.backup()
    s.write("OLD")
    s.close()
    assert _child(s.folder, name, "between_databases").returncode == CUT
    (s.folder / bk.WORK_DIR / "new.sqlite").write_bytes(b"damaged")
    state = json.loads((s.folder / bk.WORK_DIR / "state.json").read_text(encoding="utf-8"))
    Path(state["safety_manifest"].replace(".manifest.json", ".sqlite")).write_bytes(b"damaged")
    with pytest.raises(bk.RestoreRecoveryError, match="Do not delete anything"):
        bk.recover_interrupted_restore(s.duck, s.ledger)
    assert (s.folder / bk.WORK_DIR / "state.json").exists(), "the evidence must stay for the next try"


# ── An error that Python can catch ──


@pytest.mark.parametrize("step", ["between_databases", "after_databases"])
def test_caught_error_rolls_both_databases_back(shop, monkeypatch, step):
    name = shop.backup()
    shop.write("NOW")
    errors = iter([OSError("disk problem")])

    def fail_once(at):
        error = next(errors, None) if at == step else None
        if error:
            raise error

    monkeypatch.setattr(bk, "_step", fail_once)
    with pytest.raises(bk.BackupError, match="rolled back") as e:
        shop.restore(name)
    assert e.value.code == "ROLLED_BACK"
    assert shop.read() == ("NOW", "NOW")
    assert not (shop.folder / bk.WORK_DIR).exists()


def test_failed_rollback_is_reported_not_hidden(shop, monkeypatch):
    name = shop.backup()
    shop.write("NOW")

    def always_fail(at):
        if at == "between_databases":
            raise OSError("disk gone")

    monkeypatch.setattr(bk, "_step", always_fail)
    with pytest.raises(bk.RestoreRecoveryError):
        shop.restore(name)
    monkeypatch.undo()
    shop.close()
    assert bk.recover_interrupted_restore(shop.duck, shop.ledger) == "rolled_back"
    shop.__init__(shop.folder)
    assert shop.read() == ("NOW", "NOW")


# ── What may be restored ──


def _part(shop: Shop, name: str, end: str) -> Path:
    return shop.backups / name.replace(".duckdb", end)


def _break(shop, name, how):
    manifest = _part(shop, name, ".manifest.json")
    if how == "no manifest":
        manifest.unlink()
    elif how == "no ledger":
        _part(shop, name, ".sqlite").unlink()
    elif how == "broken manifest":
        manifest.write_text("{", encoding="utf-8")
    elif how == "manifest of another set":
        doc = json.loads(manifest.read_text(encoding="utf-8"))
        manifest.write_text(json.dumps({**doc, "op_sqlite_file": "dukaan_backup_other.sqlite"}), encoding="utf-8")
    elif how == "no ledger checksum":
        doc = json.loads(manifest.read_text(encoding="utf-8"))
        manifest.write_text(json.dumps({**doc, "op_sqlite_sha256": None}), encoding="utf-8")
    else:
        path = _part(shop, name, ".sqlite" if how == "changed ledger" else ".duckdb")
        data = bytearray(path.read_bytes())
        data[len(data) // 2] ^= 0xFF
        path.write_bytes(bytes(data))


@pytest.mark.parametrize("how, code, listed", [
    ("no manifest", "INCOMPLETE", False),
    ("no ledger", "INCOMPLETE", False),
    ("broken manifest", "DAMAGED", False),
    ("manifest of another set", "DAMAGED", False),
    ("no ledger checksum", "DAMAGED", False),
    ("changed ledger", "DAMAGED", None),  # the list does not read whole files; preview and restore do
    ("changed analytics", "DAMAGED", None),
])
def test_unsafe_sets_are_refused_before_anything_is_touched(shop, how, code, listed):
    name = shop.backup()
    shop.write("NOW")
    _break(shop, name, how)
    scan = bk.scan_backups(shop.backups)
    if listed is not None:
        assert ([b["filename"] for b in scan["backups"]] == [name]) is listed
        assert scan["skipped"] == [{"filename": name, "reason": code}]
    for call in (lambda: bk.inspect_backup(shop.backups, name), lambda: shop.restore(name)):
        with pytest.raises(bk.BackupError) as e:
            call()
        assert e.value.code == code
    assert shop.read() == ("NOW", "NOW")
    assert len([b for b in bk.list_backups(shop.backups) if b["kind"] == bk.BEFORE_RESTORE]) == 0


@pytest.mark.parametrize("name", ["../s.duckdb", "s.duckdb", "..\\s.duckdb", "C:\\x\\dukaan_backup_1.duckdb", "dukaan_backup_none.duckdb", ""])
def test_only_names_from_the_backup_folder_are_accepted(shop, name):
    with pytest.raises(bk.BackupError) as e:
        shop.restore(name)
    assert e.value.code == "NOT_FOUND"


def test_backup_from_a_newer_app_is_refused(shop):
    with shop.store.transaction() as conn:
        conn.execute("INSERT INTO schema_migrations VALUES (999, 'future', 0)")
    name = shop.backup()
    with pytest.raises(bk.BackupError) as e:
        shop.restore(name)
    assert e.value.code == "NEWER_APP"


def test_set_changed_after_the_preview_is_refused(shop):
    first = shop.backup()
    seen = bk.inspect_backup(shop.backups, first)["set_id"]
    shop.write("NOW")
    time.sleep(0.005)
    other = shop.backup()
    for end in (".duckdb", ".sqlite"):
        shutil.copy2(_part(shop, other, end), _part(shop, first, end))
    doc = json.loads(_part(shop, other, ".manifest.json").read_text(encoding="utf-8"))
    doc.update(duckdb_file=first, op_sqlite_file=_part(shop, first, ".sqlite").name)
    _part(shop, first, ".manifest.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(bk.BackupError) as e:
        shop.restore(first, set_id=seen)
    assert e.value.code == "CHANGED"
    assert shop.read() == ("NOW", "NOW")


def test_too_little_disk_space_changes_nothing(shop, monkeypatch):
    name = shop.backup()
    shop.write("NOW")
    monkeypatch.setattr(bk.shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(10, 10, 0))
    with pytest.raises(bk.BackupError) as e:
        shop.restore(name)
    assert e.value.code == "NO_SPACE"
    assert shop.read() == ("NOW", "NOW")


def test_no_right_to_write_changes_nothing(shop, monkeypatch):
    name = shop.backup()
    shop.write("NOW")
    real = Path.mkdir

    def refuse(self, *a, **kw):
        if self.name == bk.WORK_DIR:
            raise PermissionError("read-only folder")
        return real(self, *a, **kw)

    monkeypatch.setattr(Path, "mkdir", refuse)
    with pytest.raises(PermissionError):
        shop.restore(name)
    assert shop.read() == ("NOW", "NOW")


# ── Backup ──


def test_backup_is_one_moment_of_both_databases(shop, monkeypatch):
    """A sale written by another thread while the first file is being copied must be in neither copy, or in both."""
    real, late = shutil.copy2, []

    def slow_copy(src, dst, *a, **kw):
        done = real(src, dst, *a, **kw)
        if not late:
            late.append(threading.Thread(target=_ledger_word, args=(shop, "LATER")))
            late[0].start()
            late[0].join(0.3)
        return done

    monkeypatch.setattr(bk.shutil, "copy2", slow_copy)
    name = shop.backup()
    late[0].join(5)
    conn = sqlite3.connect(_part(shop, name, ".sqlite"))
    assert conn.execute("SELECT value FROM app_meta WHERE key = 'word'").fetchone()[0] == "OLD"
    conn.close()
    assert shop.store.conn.execute("SELECT value FROM app_meta WHERE key = 'word'").fetchone()[0] == "LATER"


def _ledger_word(shop, word):
    with shop.store.transaction() as conn:
        conn.execute("INSERT OR REPLACE INTO app_meta VALUES ('word', ?)", (word,))


def test_failed_backup_leaves_no_half_set(shop, monkeypatch):
    monkeypatch.setattr(bk, "_check_pair", lambda *a: (_ for _ in ()).throw(bk.BackupError("DAMAGED", "bad copy")))
    with pytest.raises(bk.BackupError):
        shop.backup()
    assert list(shop.backups.iterdir()) == []
    assert shop.read() == ("OLD", "OLD")


def test_cleanup_keeps_the_newest_and_never_a_set_from_another_shop(shop, tmp_path):
    other = Shop(tmp_path / "other")
    other.write("OTHER")
    foreign = other.backup()
    other.close()
    shop.backups.mkdir()
    for end in (".duckdb", ".sqlite", ".manifest.json"):
        shutil.copy2(other.backups / foreign.replace(".duckdb", end), shop.backups)
    for _ in range(4):
        time.sleep(0.005)
        newest = shop.backup(keep_last=2)
    names = [b["filename"] for b in bk.list_backups(shop.backups)]
    assert foreign in names and newest in names and len(names) == 3


def test_restoring_the_oldest_set_does_not_delete_it(shop):
    oldest = shop.backup()
    for _ in range(10):
        time.sleep(0.005)
        shop.backup(keep_last=20)
    shop.restore(oldest)
    assert oldest in [b["filename"] for b in bk.list_backups(shop.backups)]


# ── Through the app ──


@pytest.fixture()
def app(tmp_path, monkeypatch):
    import main

    for key, value in {"DUKAAN_DATA_DIR": tmp_path, "DUKAAN_DB_PATH": tmp_path / "data" / "d.duckdb",
                       "DUKAAN_OP_DB_PATH": tmp_path / "data" / "d.sqlite", "DUKAAN_DISABLE_OS_HOOKS": 1}.items():
        monkeypatch.setenv(key, str(value))
    monkeypatch.delenv("DUKAAN_OWNER_PIN", raising=False)
    monkeypatch.setattr(main, "RUNTIME_DIR", tmp_path)
    (tmp_path / "data").mkdir()
    return main


def _client(main):
    return TestClient(main.app, headers={"X-Dukaan-Token": main.LAUNCH_TOKEN})


def _sell(c, product, qty=1, **extra):
    return c.post("/api/bills/commit", json={
        "customer_name": "Asha", "confirmed": True, "payment_mode": "cash",
        "items": [{"product_id": product["id"], "product_name": product["product_name"], "quantity": qty, "unit_price": 50}], **extra,
    }, headers=extra.pop("headers", None) or {})


def _numbers(c):
    """What the owner would check by hand. Read from SQLite directly as well as through the app."""
    import main

    q = main.op_store.conn.execute
    return {
        "bills": [(b["invoice_no"], b["total"]) for b in c.get("/api/bills").json()["bills"]],
        "stock": {p["product_name"]: p["stock"] for p in c.get("/api/products").json()["products"]},
        "stock_ledger": q("SELECT SUM(delta_milli) FROM stock_movements").fetchone()[0],
        "due": c.get("/api/khata/account?customer=Asha").json()["balance"],
        "due_ledger": q("SELECT SUM(CASE action WHEN 'udhaar_debit' THEN amount_paise ELSE -amount_paise END) FROM khata_entries WHERE is_undone = 0").fetchone()[0],
        "next_invoice": [tuple(r) for r in q("SELECT fy_label, next_seq FROM bill_sequences").fetchall()],
        "drawer": c.get("/api/daybook/summary").json()["expected_cash"],
    }


def test_owner_restore_brings_back_every_number_and_survives_a_restart(app):
    with _client(app) as c:
        product = c.post("/api/products", json={"product_name": "Tea", "opening_stock": 20, "unit_price": 50}).json()["product"]
        c.post("/api/shop/profile", json={"shop_name": "Test Kirana"})
        assert _sell(c, product, 2, payment_mode="udhaar", amount_paid=30).status_code == 200
        before = _numbers(c)
        name = c.post("/api/backup").json()["backup_file"]
        assert _sell(c, product, 5).status_code == 200
        c.post("/api/khata/commit", json={"customer": "Asha", "item": "x", "quantity": 1, "amount": 700, "confirmed": True})
        changed = _numbers(c)
        assert changed != before

        assert c.post("/api/auth/pin", json={"pin": PIN}).status_code == 200
        preview = c.get("/api/backups/preview", params={"filename": name}).json()
        assert (preview["counts"]["bills"], preview["current"]["counts"]["bills"]) == (1, 2)
        assert preview["same_shop"] is True
        assert _numbers(c) == changed, "a preview must not change anything"

        done = restore_as_owner(c, name)
        assert done.status_code == 200, done.text
        assert _numbers(c) == before
        safety = done.json()["safety_backup_file"]
    with _client(app) as c:
        assert _numbers(c) == before
        assert c.get("/api/auth/role").json()["pin_is_set"] is True
        new = _sell(c, product).json()["invoice_no"]
        assert new == changed["bills"][0][0], "the next number after the backup, not a gap or a repeat"
        assert new not in [no for no, _ in before["bills"]]
        assert restore_as_owner(c, safety).status_code == 200, "the shop from before the restore can be brought back"
        assert _numbers(c) == changed


def test_who_may_restore(app):
    with _client(app) as c:
        name = c.post("/api/backup").json()["backup_file"]
        ask = {"filename": name, "set_id": c.get("/api/backups/preview", params={"filename": name}).json()["set_id"], "pin": PIN, "confirmed": True}
        assert "PIN_NEEDED" in c.post("/api/restore", json=ask).json()["detail"]
        c.post("/api/auth/pin", json={"pin": PIN})
        scope = c.get("/health").json()["shop_scope"]
        assert c.post("/api/restore", json={**ask, "confirmed": False}).status_code == 400
        assert c.post("/api/restore", json={k: v for k, v in ask.items() if k != "pin"}).status_code == 422
        assert c.post("/api/restore", json={**ask, "assistant_approval": {"input_source": "manual"}}).status_code == 422
        wrong = c.post("/api/restore", json={**ask, "pin": "9999"})
        assert wrong.status_code == 403 and "9999" not in wrong.text
        staff = {"X-Dukaan-Session": c.post("/api/auth/role", json={"role": "staff"}).json()["session_id"]}
        assert c.post("/api/restore", json=ask, headers=staff).status_code == 403
        assert c.get("/api/backups/preview", params={"filename": name}, headers=staff).status_code == 403
        assert c.get("/health").json()["shop_scope"] == scope, "none of these restored anything"
        assert not [b for b in bk.list_backups(app.RUNTIME_DIR / "backups") if b["kind"] == bk.BEFORE_RESTORE]


def test_five_wrong_pins_lock_the_restore_too(app):
    with _client(app) as c:
        name = c.post("/api/backup").json()["backup_file"]
        c.post("/api/auth/pin", json={"pin": PIN})
        for _ in range(5):
            assert c.post("/api/restore", json={"filename": name, "set_id": "x", "pin": "1111", "confirmed": True}).status_code == 403
        assert "locked" in restore_as_owner(c, name).json()["detail"]


@pytest.mark.parametrize("text", ["backup restore karo", "restore the last backup", "पुराना बैकअप वापस लाओ", "restore my data now", "backup wapas daal do"])
def test_sarthi_cannot_restore(app, text):
    from asistent.tool_registry import DEFAULT_TOOL_REGISTRY

    with _client(app) as c:
        name = c.post("/api/backup").json()["backup_file"]
        c.post("/api/auth/pin", json={"pin": PIN})
        scope = c.get("/health").json()["shop_scope"]
        reply = c.post("/api/intent/route", json={"text": text, "session_id": "s", "ui_lang": "en"})
        assert reply.status_code == 200
        said = json.dumps(reply.json())
        assert "/api/restore" not in said and "settings.restore" not in said and name not in said
        assert c.get("/health").json()["shop_scope"] == scope
        assert not [t for t in DEFAULT_TOOL_REGISTRY.list_tools("owner") if "restore" in json.dumps(t).lower() and "backup" in json.dumps(t).lower()]


def test_nothing_from_before_the_restore_can_be_used_after_it(app):
    with _client(app) as c:
        product = c.post("/api/products", json={"product_name": "Tea", "opening_stock": 9, "unit_price": 50}).json()["product"]
        name = c.post("/api/backup").json()["backup_file"]
        scope = c.get("/health").json()["shop_scope"]
        old_window = {"X-Dukaan-Shop": scope}
        body = {"kind": "billing", "session_id": "w1", "draft_id": "bill-1", "client_seq": 1, "data": {"amount": 50}}
        assert c.post("/api/assistant/draft", json=body, headers=old_window).json()["accepted"]
        key = "bill-lost-1"
        assert _sell(c, product, idempotency_key=key).status_code == 200
        ask = {"kind": "bill", "key": key, "role": "owner", "scope": scope}
        assert c.get("/api/saves/lookup", params=ask).json()["found"] is True

        assert restore_as_owner(c, name).status_code == 200
        stale = c.post("/api/bills/commit", json={"customer_name": "X", "confirmed": True, "items": [
            {"product_id": product["id"], "product_name": "Tea", "quantity": 1, "unit_price": 50}]}, headers=old_window)
        assert stale.status_code == 409 and "SHOP_CHANGED" in stale.text
        assert c.get("/api/bills").json()["bills"] == []
        assert c.get("/api/saves/lookup", params=ask).status_code == 409, "'not found' here would invite a second save"
        assert app.DEFAULT_COMMAND_SERVICE.context.drop_draft("w1", "owner", "bill-1", shop_id=app._assistant_shop_id()) is False
        new_window = {"X-Dukaan-Shop": c.get("/health").json()["shop_scope"]}
        added = c.post("/api/customers", json={"name": "Ravi", "mobile": "9000000012", "confirmed": True}, headers=new_window)
        assert added.status_code == 200, added.text


def test_requests_during_backup_and_restore(app, monkeypatch):
    """A backup makes a sale wait. A restore refuses it. Neither leaves half a sale."""
    with _client(app) as c:
        product = c.post("/api/products", json={"product_name": "Tea", "opening_stock": 50, "unit_price": 50}).json()["product"]
        name = c.post("/api/backup").json()["backup_file"]
        c.post("/api/auth/pin", json={"pin": PIN})
        inside, go_on = threading.Event(), threading.Event()
        real = shutil.copy2

        def hold(src, dst, *a, **kw):
            inside.set()
            assert go_on.wait(20)
            return real(src, dst, *a, **kw)

        monkeypatch.setattr(bk.shutil, "copy2", hold)
        with ThreadPoolExecutor(4) as pool:
            backup = pool.submit(c.post, "/api/backup")
            assert inside.wait(10)
            sale = pool.submit(_sell, c, product)
            assert c.get("/health").status_code == 200  # the server still answers
            assert not sale.done()
            go_on.set()
            assert backup.result(20).status_code == 200, backup.result().text
            assert sale.result(20).status_code == 200, sale.result().text

            inside.clear()
            go_on.clear()
            restore = pool.submit(restore_as_owner, c, name)
            assert inside.wait(10)
            refused = _sell(c, product)
            assert refused.status_code == 423 and "Nothing was saved" in refused.text
            twice = c.post("/api/restore", json={"filename": name, "set_id": "x", "pin": PIN, "confirmed": True})
            assert twice.status_code == 423
            go_on.set()
            assert restore.result(20).status_code == 200
        assert c.get("/api/bills").json()["bills"] == []


def test_closed_shop_explains_itself_and_refuses_everything(app):
    work = app.RUNTIME_DIR / "data" / bk.WORK_DIR
    work.mkdir()
    (work / "state.json").write_text("{not json", encoding="utf-8")
    with _client(app) as c:
        health = c.get("/health").json()
        assert health["status"] == "closed" and "Do not delete anything" in health["detail"]
        for call in (c.get("/api/bills"), c.post("/api/customers", json={"name": "X"}), c.post("/api/backup")):
            assert call.status_code == 423
        assert not (app.RUNTIME_DIR / "data" / "d.sqlite").exists(), "no new empty shop may appear in its place"
    shutil.rmtree(work)
    with _client(app) as c:
        assert c.get("/health").json()["status"] == "healthy"


# ── Finding out what happened to a save ──


def test_lookup_answers_only_for_the_same_role_kind_and_key(app):
    with _client(app) as c:
        product = c.post("/api/products", json={"product_name": "Tea", "opening_stock": 9, "unit_price": 50}).json()["product"]
        scope = c.get("/health").json()["shop_scope"]
        same = "shared-key-1"
        c.post("/api/khata/commit", json={"customer": "Asha", "item": "x", "quantity": 1, "amount": 250, "confirmed": True, "idempotency_key": same})
        invoice = _sell(c, product, idempotency_key="bill-key-1").json()["invoice_no"]

        def ask(kind, key, role="owner", **kw):
            return c.get("/api/saves/lookup", params={"kind": kind, "key": key, "role": role, "scope": scope}, **kw)

        found = ask("khata", same).json()
        assert (found["found"], found["customer"], found["amount"], found["cancelled"]) == (True, "Asha", 250, False)
        assert found["business_date"] == time.strftime("%Y-%m-%d")
        assert ask("payment", same).json()["found"] is False
        assert ask("bill", same).json()["found"] is False
        assert ask("bill", "bill-key-2").json()["found"] is False
        assert ask("bill", "bill-key-1", role="staff").status_code == 403
        c.post(f"/api/bills/{invoice}/cancel", json={"reason": "test"})
        assert ask("bill", "bill-key-1").json()["cancelled"] is True
        c.post("/api/khata/undo")
        assert ask("khata", same).json()["cancelled"] is True


@pytest.mark.parametrize("path, body, table", [
    ("/api/bills/commit", {"customer_name": "Asha", "payment_mode": "udhaar", "amount_paid": 10,
                           "items": [{"product_name": "Tea", "quantity": 1, "unit_price": 50}]}, "bills"),
    ("/api/khata/commit", {"customer": "Asha", "item": "x", "quantity": 1, "amount": 90}, "khata_entries"),
    ("/api/daybook/entry", {"party_name": "Asha", "category": "udhaar_received", "direction": "in", "amount": 40, "mode": "cash"}, "daybook_entries"),
])
def test_retry_after_a_restart_writes_nothing_twice(app, path, body, table):
    body = {**body, "confirmed": True, "idempotency_key": "retry-after-restart"}

    def rows():
        q = app.op_store.conn.execute
        return [q(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in (table, "khata_entries", "daybook_entries", "stock_movements")]

    with _client(app) as c:
        c.post("/api/products", json={"product_name": "Tea", "opening_stock": 9, "unit_price": 50})
        assert c.post(path, json=body).json()["idempotent_replay"] is False
        once = rows()
    with _client(app) as c:
        again = c.post(path, json=body).json()
        assert again["idempotent_replay"] is True
        assert rows() == once
