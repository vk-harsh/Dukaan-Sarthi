"""
Backup and restore of one shop: the DuckDB file (imported tables, charts) and the SQLite ledger, always as a pair.

A backup set is three files with one stem: `.duckdb`, `.sqlite` and `.manifest.json`. The manifest is written last, so a
set without one was never finished and is not offered.

A restore must leave either the old pair or the new pair, even if the computer switches off in the middle:
  1. the chosen set is checked, and a normal backup set of the present shop is made and checked;
  2. the new pair is copied to `restore_work/` beside the live files, upgraded to today's tables and checked there;
  3. `state.json` is written. From here the restore will be finished, so nothing before it touches the live files;
  4. both live files are replaced and `restore_work/` is removed.
`recover_interrupted_restore` runs before the databases are opened and finishes step 4, or goes back to the backup of step 1.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import duckdb

from bi_engine.ingestion import DataIngestionSkill
from bi_engine.op_store import OperationalStore

PREFIX = "dukaan_backup_"
WORK_DIR = "restore_work"
BEFORE_RESTORE = "before_restore"
SHOP_ID_KEY = "shop_id"
EPOCH_KEY = "data_epoch"
# These belong to this computer and its owner, not to the shop's records. An old backup must not bring back an old PIN,
# or turn cloud AI on again after the owner chose to stay offline.
THIS_COMPUTER_KEYS = (
    "owner_auth", "owner_switches", "setup_state", "ai_provider", "ollama_model", "strict_offline",
    "preferred_copilot_mode", "last_seen_epoch", "trial_started_epoch",
)
LEDGER_TABLES = {"app_meta", "khata_entries", "schema_migrations"}

_BACKUP_LOCK = threading.Lock()


class BackupError(ValueError):
    """`code` lets the screen explain the problem in the owner's language."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


class RestoreRecoveryError(RuntimeError):
    """An interrupted restore could not be finished or undone, so the shop must not be opened."""


def _step(name: str) -> None:
    """Named moments of a restore. Does nothing; tests stop the program here."""


# ── Files ──────────────────────────────────────────────────────────────


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _flush(path: Path) -> None:
    with path.open("r+b") as f:
        os.fsync(f.fileno())


def _copy_whole(src: Path, dst: Path, sha256: Optional[str] = None) -> None:
    """`dst` is either untouched or a complete, checked copy of `src`."""
    tmp = dst.with_name(dst.name + ".partial")
    try:
        shutil.copy2(src, tmp)
        _flush(tmp)
        if sha256 and _sha256_file(tmp) != sha256:
            raise BackupError("DAMAGED", f"Corrupted backup: the copy of '{src.name}' does not match its checksum.")
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def _write_json(path: Path, doc: Dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _set_files(manifest_path: Path) -> Dict[str, Path]:
    stem = manifest_path.name[: -len(".manifest.json")]
    return {
        "manifest": manifest_path,
        "duckdb": manifest_path.with_name(f"{stem}.duckdb"),
        "sqlite": manifest_path.with_name(f"{stem}.sqlite"),
    }


def _open_read_only(path: Path) -> sqlite3.Connection:
    """`immutable` keeps SQLite from writing side files next to a backup, for example on a write-protected pen drive."""
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)


# ── What is inside a ledger ────────────────────────────────────────────


def _meta(conn: sqlite3.Connection, key: str) -> Optional[str]:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else None


def _ensure_meta(op_store: OperationalStore, key: str) -> str:
    with op_store._lock:
        value = _meta(op_store.conn, key)
        if value is None:
            value = uuid.uuid4().hex
            op_store.conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?)", (key, value))
        return value


def _live_epoch(conn: sqlite3.Connection) -> Optional[str]:
    try:
        return _meta(conn, EPOCH_KEY)
    except sqlite3.DatabaseError:
        return None


def shop_scope(op_store: OperationalStore) -> str:
    """Names the records that are open now. It changes with every restore, so work started before one can be refused."""
    return f"{_ensure_meta(op_store, SHOP_ID_KEY)[:12]}-{_ensure_meta(op_store, EPOCH_KEY)[:12]}"


def describe_ledger(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Identity and counts read from the records themselves, never from a file name."""
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not LEDGER_TABLES <= tables:
        raise BackupError("DAMAGED", "Corrupted backup: the shop records are not complete.")

    def count(table: str, where: str = "1 = 1") -> int:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]) if table in tables else 0

    profile = json.loads(_meta(conn, "shop_profile") or "{}")
    last_bill = conn.execute("SELECT MAX(business_date) FROM bills").fetchone()[0] if "bills" in tables else None
    return {
        "shop_id": _meta(conn, SHOP_ID_KEY),
        "shop_name": str(profile.get("shop_name") or "").strip() or None,
        "schema_version": int(conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]),
        "last_bill_date": last_bill,
        "counts": {
            "bills": count("bills"),
            "products": count("products", "is_active = 1"),
            "customers": count("customers", "is_deleted = 0"),
            "khata_entries": count("khata_entries", "is_undone = 0"),
        },
    }


# ── Checking a set ─────────────────────────────────────────────────────


def _read_set(manifest_path: Path) -> Tuple[Dict[str, Any], Dict[str, Path]]:
    """Quick check that a set is whole. Raises BackupError. Checksums are left to `inspect_backup`."""
    files = _set_files(manifest_path)
    name = files["duckdb"].name
    missing = [p.name for p in files.values() if not p.is_file()]
    if missing:
        raise BackupError("INCOMPLETE", f"Incomplete backup '{name}': missing {', '.join(missing)}.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        named = (manifest["duckdb_file"], manifest["op_sqlite_file"])
        sums = (manifest["duckdb_sha256"], manifest["op_sqlite_sha256"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BackupError("DAMAGED", f"Corrupted backup manifest '{manifest_path.name}'.") from exc
    if named != (name, files["sqlite"].name) or not all(isinstance(s, str) and len(s) == 64 for s in sums):
        raise BackupError("DAMAGED", f"Corrupted backup '{name}': the manifest does not belong to these files.")
    return manifest, files


def _check_pair(duck: Path, ledger: Path, sums: Dict[str, str]) -> Dict[str, Any]:
    for path, key in ((duck, "duckdb"), (ledger, "sqlite")):
        if not path.is_file() or _sha256_file(path) != sums[key]:
            raise BackupError("DAMAGED", f"Corrupted backup '{path.name}': checksum mismatch.")
    try:
        with duckdb.connect(str(duck), read_only=True) as probe:
            tables = [r[0] for r in probe.execute("SHOW TABLES").fetchall()]
    except Exception as exc:
        raise BackupError("DAMAGED", f"Corrupted backup '{duck.name}': it cannot be opened.") from exc
    try:
        conn = _open_read_only(ledger)
        try:
            if str(conn.execute("PRAGMA integrity_check").fetchone()[0]).lower() != "ok":
                raise BackupError("DAMAGED", f"Corrupted backup '{ledger.name}': integrity check failed.")
            return {**describe_ledger(conn), "tables": tables}
        finally:
            conn.close()
    except (sqlite3.DatabaseError, ValueError) as exc:
        if isinstance(exc, BackupError):
            raise
        raise BackupError("DAMAGED", f"Corrupted backup '{ledger.name}': it cannot be read.") from exc


def _sums(manifest: Dict[str, Any]) -> Dict[str, str]:
    return {"duckdb": manifest["duckdb_sha256"], "sqlite": manifest["op_sqlite_sha256"]}


def _set_id(manifest: Dict[str, Any]) -> str:
    return hashlib.sha256("".join(_sums(manifest).values()).encode()).hexdigest()[:32]


def _find_manifest(backup_dir: Path, filename: str) -> Path:
    """`filename` is only ever a name from the list, so anything that looks like a path is refused."""
    name = str(filename or "")
    if name != Path(name).name or not (name.startswith(PREFIX) and name.endswith(".duckdb")):
        raise BackupError("NOT_FOUND", "Backup not found.")
    if not (backup_dir / name).is_file():
        raise BackupError("NOT_FOUND", f"Backup not found: {name}")
    return backup_dir / f"{name[: -len('.duckdb')]}.manifest.json"


def inspect_backup(backup_dir: Path, filename: str) -> Dict[str, Any]:
    """Read-only full check of one set: checksums, both databases, and whether this app is new enough for it."""
    manifest, files = _read_set(_find_manifest(backup_dir, filename))
    found = _check_pair(files["duckdb"], files["sqlite"], _sums(manifest))
    if found["schema_version"] > OperationalStore.LATEST_VERSION:
        raise BackupError("NEWER_APP", "This backup was made by a newer version of the app. Update the app first.")
    return {
        "filename": files["duckdb"].name,
        "set_id": _set_id(manifest),
        "created_at": float(manifest.get("created_at") or files["duckdb"].stat().st_mtime),
        "kind": manifest.get("kind") or "manual",
        "size_bytes": files["duckdb"].stat().st_size + files["sqlite"].stat().st_size,
        **found,
    }


def scan_backups(backup_dir: Path) -> Dict[str, List[Dict[str, Any]]]:
    """Sets that can be offered, newest first, and the ones that cannot, with the reason."""
    ready: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    stems = {p.name[: -len(end)] for end in (".duckdb", ".manifest.json", ".sqlite") for p in backup_dir.glob(f"{PREFIX}*{end}")}
    for stem in stems:
        try:
            manifest, files = _read_set(backup_dir / f"{stem}.manifest.json")
            conn = _open_read_only(files["sqlite"])
            try:
                found = describe_ledger(conn)
            finally:
                conn.close()
            if manifest.get("duckdb_bytes") not in (None, files["duckdb"].stat().st_size):
                raise BackupError("DAMAGED", f"Corrupted backup '{stem}': wrong size.")
            created = float(manifest.get("created_at") or files["duckdb"].stat().st_mtime)
        except (BackupError, sqlite3.DatabaseError, OSError, ValueError) as exc:
            skipped.append({"filename": f"{stem}.duckdb", "reason": getattr(exc, "code", "DAMAGED")})
            continue
        ready.append({
            "filename": files["duckdb"].name,
            "size_bytes": files["duckdb"].stat().st_size + files["sqlite"].stat().st_size,
            "modified": created,
            "kind": manifest.get("kind") or "manual",
            "shop_name": found["shop_name"],
            "last_bill_date": found["last_bill_date"],
            "counts": found["counts"],
        })
    ready.sort(key=lambda b: b["modified"], reverse=True)
    return {"backups": ready, "skipped": sorted(skipped, key=lambda s: s["filename"])}


def list_backups(backup_dir: Path) -> List[Dict[str, Any]]:
    return scan_backups(backup_dir)["backups"]


# ── Backup ─────────────────────────────────────────────────────────────


def _reopen(ingestion: DataIngestionSkill) -> None:
    ingestion.conn = duckdb.connect(str(ingestion.db_path))
    ingestion._apply_security_config()


def backup_duckdb(
    ingestion: DataIngestionSkill,
    backup_dir: Path,
    op_store: OperationalStore,
    keep_last: int = 10,
    extra_folder: Optional[Path] = None,
) -> Dict[str, Any]:
    """Save both databases as they are at one moment. No sale can be written between the two copies."""
    with _BACKUP_LOCK, op_store._lock:
        return _backup_locked(ingestion, backup_dir, op_store, keep_last=keep_last, extra_folder=extra_folder)


def _backup_locked(
    ingestion: DataIngestionSkill,
    backup_dir: Path,
    op_store: OperationalStore,
    keep_last: int = 10,
    extra_folder: Optional[Path] = None,
    kind: str = "manual",
    protect: Iterable[str] = (),
) -> Dict[str, Any]:
    db_path = Path(ingestion.db_path)
    if ingestion.db_path == ":memory:" or not db_path.exists():
        return {"backed_up": False, "message": "In-memory DuckDB cannot be file-backed."}
    backup_dir.mkdir(parents=True, exist_ok=True)
    shop_id = _ensure_meta(op_store, SHOP_ID_KEY)

    table_counts = {
        t: int(ingestion.conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]) for t in ingestion.list_tables()
    }
    now = time.time()
    stem = f"{PREFIX}{datetime.fromtimestamp(now):%Y%m%d_%H%M%S}_{int(now * 1000) % 1000:03d}"
    files = _set_files(backup_dir / f"{stem}.manifest.json")
    try:
        ingestion.conn.execute("CHECKPOINT")
        ingestion.close()
        try:
            _copy_whole(db_path, files["duckdb"])
        finally:
            _reopen(ingestion)

        copy = sqlite3.connect(str(files["sqlite"]))
        try:
            op_store.conn.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")  # one self-contained file, easy to carry on a pen drive
        finally:
            copy.close()
        _flush(files["sqlite"])

        sums = {"duckdb": _sha256_file(files["duckdb"]), "sqlite": _sha256_file(files["sqlite"])}
        found = _check_pair(files["duckdb"], files["sqlite"], sums)
        manifest = {
            "format": 2,
            "kind": kind,
            "created_at": now,
            "shop_id": shop_id,
            "shop_name": found["shop_name"],
            "counts": found["counts"],
            "duckdb_file": files["duckdb"].name,
            "duckdb_sha256": sums["duckdb"],
            "duckdb_bytes": files["duckdb"].stat().st_size,
            "table_counts": table_counts,
            "op_sqlite_file": files["sqlite"].name,
            "op_sqlite_sha256": sums["sqlite"],
        }
        _write_json(files["manifest"], manifest)
    except BaseException:
        for path in files.values():
            path.unlink(missing_ok=True)
        raise

    if extra_folder is not None:
        extra = Path(extra_folder)
        extra.mkdir(parents=True, exist_ok=True)
        _copy_whole(files["duckdb"], extra / files["duckdb"].name, sums["duckdb"])
        _copy_whole(files["sqlite"], extra / files["sqlite"].name, sums["sqlite"])
        _copy_whole(files["manifest"], extra / files["manifest"].name)

    _remove_old(backup_dir, shop_id, keep_last, {stem, *protect})
    return {
        "backed_up": True,
        "backup_file": files["duckdb"].name,
        "backup_path": str(files["duckdb"]),
        "size_bytes": files["duckdb"].stat().st_size,
        "sha256": sums["duckdb"],
        "table_counts": table_counts,
        "extra_folder_copied": extra_folder is not None,
    }


def _remove_old(backup_dir: Path, shop_id: str, keep_last: int, protect: set[str]) -> None:
    """Only this shop's own sets are cleaned up. A set the owner copied here from another computer stays."""
    own: List[Tuple[float, Path]] = []
    for path in backup_dir.glob(f"{PREFIX}*.manifest.json"):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if doc.get("shop_id") == shop_id:
                own.append((float(doc["created_at"]), path))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    for _, path in sorted(own, key=lambda x: x[0], reverse=True)[keep_last:]:
        files = _set_files(path)
        if files["duckdb"].stem in protect:
            continue
        for part in files.values():  # the manifest goes first, so a half-deleted set is never offered
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass


# ── Restore ────────────────────────────────────────────────────────────


def _finish(work: Path) -> None:
    """The journal goes first and must really go: if it stayed, the next start would restore again over newer sales."""
    try:
        (work / "state.json").unlink(missing_ok=True)
    except OSError as exc:
        raise RestoreRecoveryError(
            "The restore finished, but its working file could not be removed. Close the app and open it again before billing."
        ) from exc
    shutil.rmtree(work, ignore_errors=True)


def _replace_pair(new_duck: Path, new_ledger: Path, live_duck: Path, live_ledger: sqlite3.Connection) -> None:
    """Can be repeated from the start after an interruption, because it only reads the new pair."""
    live_duck.with_name(live_duck.name + ".wal").unlink(missing_ok=True)  # belongs to the file being replaced
    _copy_whole(new_duck, live_duck)
    _step("between_databases")
    src = _open_read_only(new_ledger)
    try:
        src.backup(live_ledger)  # one SQLite transaction
    finally:
        src.close()
    _step("after_databases")


def _prepare_new_pair(work: Path, files: Dict[str, Path], sums: Dict[str, str], live: sqlite3.Connection, epoch: str,
                      upgrade: Optional[Callable[[OperationalStore], Any]]) -> Dict[str, str]:
    duck, ledger = work / "new.duckdb", work / "new.sqlite"
    _copy_whole(files["duckdb"], duck, sums["duckdb"])
    _copy_whole(files["sqlite"], ledger, sums["sqlite"])
    store = OperationalStore(ledger)  # an older backup gets today's tables here, not on the live file
    try:
        if upgrade:
            upgrade(store)
        with store.transaction() as conn:
            for key in THIS_COMPUTER_KEYS:
                value = _meta(live, key)
                conn.execute("DELETE FROM app_meta WHERE key = ?", (key,))
                if value is not None:
                    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?)", (key, value))
            conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)", (EPOCH_KEY, epoch))
        store.conn.execute("PRAGMA journal_mode=DELETE")
    finally:
        store.close()
    _flush(ledger)
    new_sums = {"duckdb": sums["duckdb"], "sqlite": _sha256_file(ledger)}
    _check_pair(duck, ledger, new_sums)
    return new_sums


def restore_duckdb(
    backup_dir: Path,
    filename: str,
    ingestion: DataIngestionSkill,
    op_store: OperationalStore,
    set_id: Optional[str] = None,
    upgrade: Optional[Callable[[OperationalStore], Any]] = None,
) -> Dict[str, Any]:
    """Replace the whole shop with a checked set. `set_id` from the preview makes sure it is still the same set."""
    if ingestion.db_path == ":memory:":
        raise ValueError("Cannot restore file backup into :memory: DuckDB.")
    with _BACKUP_LOCK, op_store._lock:
        manifest, files = _read_set(_find_manifest(backup_dir, filename))
        chosen = inspect_backup(backup_dir, filename)
        if set_id is not None and set_id != chosen["set_id"]:
            raise BackupError("CHANGED", "The backup files changed after the preview. Open the preview again.")

        live_duck = Path(ingestion.db_path)
        need = 3 * (chosen["size_bytes"] + live_duck.stat().st_size + op_store.db_path.stat().st_size)
        if shutil.disk_usage(live_duck.parent).free < need:
            raise BackupError("NO_SPACE", "Not enough free disk space to restore safely. Nothing was changed.")

        safety_name = _backup_locked(
            ingestion, backup_dir, op_store, kind=BEFORE_RESTORE, protect={files["duckdb"].stem}
        )["backup_file"]
        safety_manifest, safety = _read_set(_find_manifest(backup_dir, safety_name))
        _step("safety_backup")

        work = live_duck.parent / WORK_DIR
        shutil.rmtree(work, ignore_errors=True)
        epoch = uuid.uuid4().hex
        try:
            work.mkdir()
            new_sums = _prepare_new_pair(work, files, _sums(manifest), op_store.conn, epoch, upgrade)
            _step("prepared")
            state = {
                "state": "commit",
                "backup_file": chosen["filename"],
                "new": new_sums,
                "new_epoch": epoch,
                "safety_manifest": str(safety["manifest"].resolve()),
                "safety": _sums(safety_manifest),
            }
            _write_json(work / "state.json", state)
        except BaseException:
            shutil.rmtree(work, ignore_errors=True)
            raise
        _step("committed")

        ingestion.close()
        try:
            _replace_pair(work / "new.duckdb", work / "new.sqlite", live_duck, op_store.conn)
            _reopen(ingestion)
            if op_store.check_integrity()[0] is not True:
                raise RuntimeError("the restored records failed their check")
        except Exception as exc:
            ingestion.close()
            try:
                _write_json(work / "state.json", {**state, "state": "rollback"})
                _replace_pair(safety["duckdb"], safety["sqlite"], live_duck, op_store.conn)
                _reopen(ingestion)
            except Exception as again:
                raise RestoreRecoveryError(_instructions(state)) from again
            _finish(work)
            raise BackupError("ROLLED_BACK", f"Restore stopped and rolled back to the shop as it was ({exc}).") from exc
        _finish(work)

    return {
        "restored": True,
        "backup_file": chosen["filename"],
        "safety_backup_file": safety_name,
        "tables": chosen["tables"],
        "shop_name": chosen["shop_name"],
        "counts": chosen["counts"],
        "verified_sha256": manifest["duckdb_sha256"],
    }


def _instructions(state: Dict[str, Any]) -> str:
    safety = Path(str(state.get("safety_manifest") or "")).name.replace(".manifest.json", "")
    return (
        "A restore was interrupted and could not be finished, so the shop is closed to protect its records. "
        "Do not delete anything. Free some disk space and open the app again. If this message stays, keep the "
        f"'backups' folder safe and ask for help. The shop as it was before the restore is in the backup set '{safety}'."
    )


def recover_interrupted_restore(duck_path: Path, ledger_path: Path) -> Optional[str]:
    """
    Run before the databases are opened. Returns None, "discarded" (the live files were never touched), "completed" or
    "rolled_back". Safe to run again if it is itself interrupted.
    """
    work = Path(duck_path).parent / WORK_DIR
    if not work.exists():
        return None
    state_file = work / "state.json"
    if not state_file.exists():
        shutil.rmtree(work, ignore_errors=True)
        return "discarded"
    state: Dict[str, Any] = {}
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
        safety = _set_files(Path(state["safety_manifest"]))
        choices = [("rolled_back", safety["duckdb"], safety["sqlite"], state["safety"])]
        if state["state"] == "commit":
            choices.insert(0, ("completed", work / "new.duckdb", work / "new.sqlite", state["new"]))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RestoreRecoveryError(_instructions(state)) from exc

    problem: Optional[Exception] = None
    for outcome, duck, ledger, sums in choices:
        try:
            _check_pair(duck, ledger, sums)
            live = sqlite3.connect(str(ledger_path), timeout=5.0)
            try:
                live.execute("PRAGMA synchronous=FULL")
                # The ledger is replaced last, so a ledger that is already the new one means both files are.
                if outcome == "completed" and _live_epoch(live) == state.get("new_epoch"):
                    _finish(work)
                    return outcome
                _replace_pair(duck, ledger, Path(duck_path), live)
            finally:
                live.close()
        except RestoreRecoveryError:
            raise
        except Exception as exc:
            problem = exc
            continue
        _finish(work)
        return outcome
    raise RestoreRecoveryError(_instructions(state)) from problem
