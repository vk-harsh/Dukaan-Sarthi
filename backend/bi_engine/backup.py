"""
Local DuckDB Backup and Restore utility for Dukaan Sarthi.
"""

import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from bi_engine.ingestion import DataIngestionSkill


def backup_duckdb(ingestion: DataIngestionSkill, backup_dir: Path, keep_last: int = 10) -> Dict[str, Any]:
    """Checkpoint and copy the local DuckDB file to backup_dir."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    db_path = Path(ingestion.db_path)
    if ingestion.db_path == ":memory:" or not db_path.exists():
        return {"backed_up": False, "message": "In-memory DuckDB cannot be file-backed."}

    import duckdb
    try:
        ingestion.conn.execute("CHECKPOINT")
    except Exception:
        pass

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"dukaan_backup_{ts}_{int(time.time() * 1000) % 1000}.duckdb"
    # On Windows, DuckDB holds an exclusive file lock while open; close -> copy -> reopen safely.
    ingestion.close()
    try:
        shutil.copy2(db_path, dest)
    finally:
        ingestion.conn = duckdb.connect(str(db_path))

    backups = sorted(backup_dir.glob("dukaan_backup_*.duckdb"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in backups[keep_last:]:
        try:
            old.unlink()
        except Exception:
            pass

    return {
        "backed_up": True,
        "backup_file": dest.name,
        "backup_path": str(dest),
        "size_bytes": dest.stat().st_size,
    }


def list_backups(backup_dir: Path) -> List[Dict[str, Any]]:
    if not backup_dir.exists():
        return []
    files = sorted(backup_dir.glob("dukaan_backup_*.duckdb"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [
        {"filename": f.name, "size_bytes": f.stat().st_size, "modified": f.stat().st_mtime}
        for f in files
    ]


def restore_duckdb(backup_dir: Path, filename: str, ingestion: DataIngestionSkill) -> Dict[str, Any]:
    """Restore DuckDB from a named backup file in backup_dir."""
    src = (backup_dir / Path(filename).name).resolve()
    if not src.exists() or src.parent != backup_dir.resolve():
        raise FileNotFoundError(f"Backup not found: {filename}")
    if ingestion.db_path == ":memory:":
        raise ValueError("Cannot restore file backup into :memory: DuckDB.")

    db_path = Path(ingestion.db_path)
    ingestion.close()
    shutil.copy2(src, db_path)
    import duckdb
    ingestion.conn = duckdb.connect(str(db_path))
    return {"restored": True, "backup_file": src.name, "tables": ingestion.list_tables()}
