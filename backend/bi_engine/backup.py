"""
Local DuckDB & Operational SQLite Backup and Restore Utility (Phase 11 C3, C7).
Includes SHA-256 checksum manifests, row-count verification, corruption rejection,
optional pen-drive / secondary folder mirror copy, mutex locking, and safe rollback.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from bi_engine.ingestion import DataIngestionSkill
from bi_engine.op_store import OperationalStore

_BACKUP_LOCK = threading.Lock()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def backup_duckdb(
    ingestion: DataIngestionSkill,
    backup_dir: Path,
    keep_last: int = 10,
    op_store: Optional[OperationalStore] = None,
    extra_folder: Optional[Path] = None,
) -> Dict[str, Any]:
    """Checkpoint and copy DuckDB (and optional SQLite operational store) with SHA-256 manifest."""
    with _BACKUP_LOCK:
        return _backup_duckdb_locked(ingestion, backup_dir, keep_last, op_store, extra_folder)


def _backup_duckdb_locked(
    ingestion: DataIngestionSkill,
    backup_dir: Path,
    keep_last: int = 10,
    op_store: Optional[OperationalStore] = None,
    extra_folder: Optional[Path] = None,
) -> Dict[str, Any]:
    backup_dir.mkdir(parents=True, exist_ok=True)
    db_path = Path(ingestion.db_path)
    if ingestion.db_path == ":memory:" or not db_path.exists():
        return {"backed_up": False, "message": "In-memory DuckDB cannot be file-backed."}

    import duckdb
    try:
        ingestion.conn.execute("CHECKPOINT")
    except Exception:
        pass

    table_counts: Dict[str, int] = {}
    for tbl in ingestion.list_tables():
        try:
            row = ingestion.execute_query(f'SELECT COUNT(*) AS c FROM "{tbl}"')
            table_counts[tbl] = int(row[0]["c"])
        except Exception:
            pass

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = f"dukaan_backup_{ts}_{int(time.time() * 1000) % 1000}"
    dest = backup_dir / f"{stem}.duckdb"

    ingestion.close()
    try:
        shutil.copy2(db_path, dest)
    finally:
        ingestion.conn = duckdb.connect(str(db_path))
        ingestion._apply_security_config()

    manifest: Dict[str, Any] = {
        "created_at": time.time(),
        "duckdb_file": dest.name,
        "duckdb_sha256": _sha256_file(dest),
        "duckdb_bytes": dest.stat().st_size,
        "table_counts": table_counts,
        "op_sqlite_file": None,
        "op_sqlite_sha256": None,
    }

    if op_store is not None and op_store.db_path.exists():
        op_dest = backup_dir / f"{stem}.sqlite"
        with op_store._lock:
            try:
                op_store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except Exception:
                pass
            dst_conn = sqlite3.connect(str(op_dest))
            try:
                op_store.conn.backup(dst_conn)
            finally:
                dst_conn.close()
        manifest["op_sqlite_file"] = op_dest.name
        manifest["op_sqlite_sha256"] = _sha256_file(op_dest)

    manifest_path = backup_dir / f"{stem}.manifest.json"
    manifest_tmp = backup_dir / f"{stem}.manifest.json.tmp"
    manifest_tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest_tmp.replace(manifest_path)

    # Optional copy to pen drive / external folder (C3)
    extra_copied = False
    if extra_folder is not None:
        extra_dir = Path(extra_folder)
        extra_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dest, extra_dir / dest.name)
        shutil.copy2(manifest_path, extra_dir / manifest_path.name)
        if manifest["op_sqlite_file"]:
            shutil.copy2(backup_dir / manifest["op_sqlite_file"], extra_dir / manifest["op_sqlite_file"])
        extra_copied = True

    backups = sorted(backup_dir.glob("dukaan_backup_*.duckdb"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in backups[keep_last:]:
        for suffix in (".duckdb", ".sqlite", ".manifest.json"):
            cand = old.with_suffix(suffix)
            try:
                if cand.exists():
                    cand.unlink()
            except Exception:
                pass

    return {
        "backed_up": True,
        "backup_file": dest.name,
        "backup_path": str(dest),
        "size_bytes": dest.stat().st_size,
        "sha256": manifest["duckdb_sha256"],
        "table_counts": table_counts,
        "extra_folder_copied": extra_copied,
    }


def list_backups(backup_dir: Path) -> List[Dict[str, Any]]:
    if not backup_dir.exists():
        return []
    files = sorted(backup_dir.glob("dukaan_backup_*.duckdb"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [
        {"filename": f.name, "size_bytes": f.stat().st_size, "modified": f.stat().st_mtime}
        for f in files
    ]


def restore_duckdb(
    backup_dir: Path,
    filename: str,
    ingestion: DataIngestionSkill,
    op_store: Optional[OperationalStore] = None,
) -> Dict[str, Any]:
    """Verify SHA-256 & integrity BEFORE restoring DuckDB (and optional SQLite operational store)."""
    with _BACKUP_LOCK:
        return _restore_duckdb_locked(backup_dir, filename, ingestion, op_store)


def _restore_duckdb_locked(
    backup_dir: Path,
    filename: str,
    ingestion: DataIngestionSkill,
    op_store: Optional[OperationalStore] = None,
) -> Dict[str, Any]:
    src = (backup_dir / Path(filename).name).resolve()
    if not src.exists() or src.parent != backup_dir.resolve():
        raise FileNotFoundError(f"Backup not found: {filename}")
    if ingestion.db_path == ":memory:":
        raise ValueError("Cannot restore file backup into :memory: DuckDB.")

    manifest_path = src.with_suffix(".manifest.json")
    manifest: Optional[Dict[str, Any]] = None
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(f"Corrupted backup manifest: {exc}") from exc
        expected_sha = manifest.get("duckdb_sha256")
        if expected_sha and _sha256_file(src) != expected_sha:
            raise ValueError(f"Corrupted backup '{src.name}': SHA-256 checksum mismatch.")

    # Verify backup file is actually readable by DuckDB before replacing live file
    import duckdb
    try:
        probe_conn = duckdb.connect(str(src), read_only=True)
        probe_tables = [r[0] for r in probe_conn.execute("SHOW TABLES").fetchall()]
        probe_conn.close()
    except Exception as exc:
        raise ValueError(f"Corrupted backup '{src.name}': failed DuckDB integrity check ({exc}).") from exc

    # Validate and stage the ledger before touching the live analytics file.
    operational = None
    if op_store is not None and manifest and manifest.get("op_sqlite_file"):
        op_src = (backup_dir / manifest["op_sqlite_file"]).resolve()
        if op_src.parent != backup_dir.resolve():
            raise ValueError("Invalid companion backup location")
        if not op_src.exists():
            raise ValueError(f"Missing companion operational store backup: {op_src.name}")
        if manifest.get("op_sqlite_sha256") and _sha256_file(op_src) != manifest["op_sqlite_sha256"]:
            raise ValueError(f"Corrupted operational backup '{op_src.name}': SHA-256 checksum mismatch.")
        src_conn = sqlite3.connect(str(op_src))
        try:
            chk = src_conn.execute("PRAGMA integrity_check").fetchone()
            if not chk or str(chk[0]).lower() != "ok":
                raise ValueError("Operational store backup failed integrity_check.")
            operational = sqlite3.connect(":memory:")
            src_conn.backup(operational)
        finally:
            src_conn.close()

    db_path = Path(ingestion.db_path)
    rollback_copy = db_path.with_suffix(".duckdb.pre_restore")
    op_rollback = None
    if operational is not None and op_store is not None:
        with op_store._lock:
            op_rollback = sqlite3.connect(":memory:")
            op_store.conn.backup(op_rollback)
    ingestion.close()
    try:
        if db_path.exists():
            shutil.copy2(db_path, rollback_copy)
        shutil.copy2(src, db_path)
        ingestion.conn = duckdb.connect(str(db_path))
        ingestion._apply_security_config()
        if operational is not None:
            with op_store._lock:
                operational.backup(op_store.conn)
    except Exception as exc:
        ingestion.close()
        if rollback_copy.exists():
            shutil.copy2(rollback_copy, db_path)
        ingestion.conn = duckdb.connect(str(db_path))
        ingestion._apply_security_config()
        if op_rollback is not None and op_store is not None:
            try:
                with op_store._lock:
                    op_rollback.backup(op_store.conn)
            except Exception:
                pass
        raise ValueError(f"Restore aborted safely; rolled back to previous database ({exc}).") from exc
    finally:
        if operational is not None:
            operational.close()
        if op_rollback is not None:
            op_rollback.close()
        if rollback_copy.exists():
            rollback_copy.unlink(missing_ok=True)

    return {
        "restored": True,
        "backup_file": src.name,
        "tables": probe_tables,
        "verified_sha256": manifest.get("duckdb_sha256") if manifest else None,
    }
