"""
Operational Transactional Store on stdlib SQLite (WAL + synchronous=FULL)
for Phase 11 (C1, C5, C6, C7, C8).

Stores ACID ledger/operational state (khata_entries, khata_audit_log, app_meta,
schema_migrations) cleanly separated from DuckDB analytics.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple


class StorageIntegrityError(RuntimeError):
    """Friendly error raised on disk full, read-only folder, locked DB, or corruption."""


MIGRATIONS: List[Tuple[int, str, str, str]] = [
    (
        1,
        "init_khata_audit_meta",
        """
        CREATE TABLE IF NOT EXISTS khata_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at REAL NOT NULL,
            customer TEXT NOT NULL,
            item TEXT NOT NULL,
            quantity REAL NOT NULL,
            unit TEXT NOT NULL,
            action TEXT NOT NULL,
            amount_paise INTEGER NOT NULL DEFAULT 0,
            idempotency_key TEXT UNIQUE,
            is_undone INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS khata_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at REAL NOT NULL,
            op TEXT NOT NULL,
            entry_id INTEGER,
            details TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """,
        """
        DROP TABLE IF EXISTS khata_entries;
        DROP TABLE IF EXISTS khata_audit_log;
        DROP TABLE IF EXISTS app_meta;
        """,
    ),
    (
        2,
        "add_unit_conversion_and_clock_audit",
        """
        ALTER TABLE khata_entries ADD COLUMN base_quantity REAL NOT NULL DEFAULT 0;
        ALTER TABLE khata_entries ADD COLUMN base_unit TEXT NOT NULL DEFAULT '';
        """,
        """
        CREATE TABLE khata_entries_v1 AS
            SELECT id, created_at, customer, item, quantity, unit, action, amount_paise, idempotency_key, is_undone
            FROM khata_entries;
        DROP TABLE khata_entries;
        ALTER TABLE khata_entries_v1 RENAME TO khata_entries;
        """,
    ),
    (
        3,
        "connected_core_products_stock_purchases",
        # Quantities are integer thousandths (*_milli), money is integer paise.
        # products.stock_milli is a cache: it always equals SUM(stock_movements.delta_milli).
        """
        CREATE TABLE products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            sku TEXT NOT NULL DEFAULT '',
            barcode TEXT,
            category TEXT NOT NULL DEFAULT '',
            unit TEXT NOT NULL DEFAULT 'pcs',
            hsn TEXT NOT NULL DEFAULT '',
            gst_rate REAL NOT NULL DEFAULT 0,
            sale_price_paise INTEGER NOT NULL DEFAULT 0,
            cost_price_paise INTEGER,
            mrp_paise INTEGER,
            reorder_level_milli INTEGER NOT NULL DEFAULT 0,
            stock_milli INTEGER NOT NULL DEFAULT 0,
            track_stock INTEGER NOT NULL DEFAULT 1,
            attributes_json TEXT NOT NULL DEFAULT '{}',
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE UNIQUE INDEX idx_products_name ON products(name COLLATE NOCASE) WHERE is_active = 1;
        CREATE UNIQUE INDEX idx_products_barcode ON products(barcode) WHERE is_active = 1 AND barcode IS NOT NULL;
        CREATE TABLE stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id),
            delta_milli INTEGER NOT NULL,
            reason TEXT NOT NULL,
            source_ref TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL
        );
        CREATE INDEX idx_stock_movements_product ON stock_movements(product_id, id);
        CREATE INDEX idx_stock_movements_ref ON stock_movements(source_ref);
        CREATE TABLE suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            mobile TEXT NOT NULL DEFAULT '',
            gstin TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL
        );
        CREATE UNIQUE INDEX idx_suppliers_name ON suppliers(name COLLATE NOCASE);
        CREATE TABLE purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
            bill_no TEXT NOT NULL DEFAULT '',
            business_date TEXT NOT NULL,
            taxable_paise INTEGER NOT NULL,
            gst_paise INTEGER NOT NULL,
            total_paise INTEGER NOT NULL,
            paid_paise INTEGER NOT NULL DEFAULT 0,
            is_cancelled INTEGER NOT NULL DEFAULT 0,
            cancel_reason TEXT,
            idempotency_key TEXT UNIQUE,
            created_at REAL NOT NULL
        );
        CREATE UNIQUE INDEX idx_purchases_bill ON purchases(supplier_id, bill_no COLLATE NOCASE)
            WHERE is_cancelled = 0 AND bill_no <> '';
        CREATE TABLE purchase_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            purchase_id INTEGER NOT NULL REFERENCES purchases(id),
            product_id INTEGER NOT NULL REFERENCES products(id),
            product_name TEXT NOT NULL,
            quantity_milli INTEGER NOT NULL,
            unit_cost_paise INTEGER NOT NULL,
            gst_rate REAL NOT NULL DEFAULT 0,
            total_paise INTEGER NOT NULL
        );
        CREATE TABLE supplier_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
            kind TEXT NOT NULL,
            amount_paise INTEGER NOT NULL,
            source_ref TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL
        );
        CREATE INDEX idx_supplier_ledger ON supplier_ledger(supplier_id, id);
        CREATE TABLE bill_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_no TEXT NOT NULL,
            line_no INTEGER NOT NULL,
            product_id INTEGER REFERENCES products(id),
            product_name TEXT NOT NULL,
            quantity_milli INTEGER NOT NULL,
            unit_price_paise INTEGER NOT NULL,
            gst_rate REAL NOT NULL DEFAULT 0,
            taxable_paise INTEGER NOT NULL,
            total_paise INTEGER NOT NULL,
            cost_paise INTEGER,
            UNIQUE (invoice_no, line_no)
        );
        CREATE INDEX idx_bill_items_product ON bill_items(product_id);
        ALTER TABLE khata_entries ADD COLUMN source_type TEXT NOT NULL DEFAULT '';
        ALTER TABLE khata_entries ADD COLUMN source_ref TEXT NOT NULL DEFAULT '';
        """,
        """
        DROP TABLE bill_items;
        DROP TABLE supplier_ledger;
        DROP TABLE purchase_items;
        DROP TABLE purchases;
        DROP TABLE suppliers;
        DROP TABLE stock_movements;
        DROP TABLE products;
        ALTER TABLE khata_entries DROP COLUMN source_ref;
        ALTER TABLE khata_entries DROP COLUMN source_type;
        """,
    ),
    (
        4,
        "bill_returns",
        """
        CREATE TABLE bill_returns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            return_no TEXT NOT NULL UNIQUE,
            invoice_no TEXT NOT NULL,
            business_date TEXT NOT NULL,
            total_paise INTEGER NOT NULL,
            khata_paise INTEGER NOT NULL,
            refund_mode TEXT NOT NULL,
            reason TEXT NOT NULL,
            items_json TEXT NOT NULL,
            idempotency_key TEXT UNIQUE,
            created_at REAL NOT NULL
        );
        CREATE INDEX idx_bill_returns_invoice ON bill_returns(invoice_no);
        ALTER TABLE bill_items ADD COLUMN returned_milli INTEGER NOT NULL DEFAULT 0;
        """,
        """
        ALTER TABLE bill_items DROP COLUMN returned_milli;
        DROP TABLE bill_returns;
        """,
    ),
]


def _translate_os_db_error(exc: Exception, db_path: Path) -> StorageIntegrityError:
    if isinstance(exc, sqlite3.OperationalError):
        msg = str(exc).lower()
        if "readonly" in msg or "read-only" in msg:
            return StorageIntegrityError(f"Data folder is read-only ({db_path.parent}). Move Dukaan data to a writable folder.")
        if "locked" in msg or "busy" in msg:
            return StorageIntegrityError("Database file is currently locked by another process. Please retry.")
        if "full" in msg or "space" in msg or "disk i/o" in msg:
            return StorageIntegrityError("Disk is full or storage I/O failed. Free disk space before saving.")
    if isinstance(exc, PermissionError):
        return StorageIntegrityError(f"Permission denied accessing {db_path.parent}. Check folder write permissions.")
    if isinstance(exc, OSError):
        if exc.errno == errno.ENOSPC:
            return StorageIntegrityError("Disk is full (ENOSPC). Free space before writing.")
        if exc.errno == errno.EROFS:
            return StorageIntegrityError("Storage medium is read-only (EROFS).")
    return StorageIntegrityError(f"Storage error: {exc}")


class OperationalStore:
    """Thread-safe SQLite WAL operational database with migrations, clock sanity, and backups."""

    LATEST_VERSION = MIGRATIONS[-1][0]

    def __init__(self, db_path: str | Path, auto_migrate: bool = True):
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            probe = self.db_path.parent / ".write_probe"
            if not self.db_path.exists():
                probe.write_text("ok", encoding="utf-8")
                probe.unlink(missing_ok=True)
            self.conn = sqlite3.connect(
                str(self.db_path),
                timeout=5.0,
                check_same_thread=False,
                isolation_level=None,  # explicit BEGIN IMMEDIATE transactions
            )
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA journal_mode=WAL;")
            self.conn.execute("PRAGMA synchronous=FULL;")
            self.conn.execute("PRAGMA foreign_keys=ON;")
            self.conn.execute("PRAGMA busy_timeout=5000;")
        except Exception as exc:
            raise _translate_os_db_error(exc, self.db_path) from exc

        if auto_migrate:
            self.migrate_to(self.LATEST_VERSION)

    def close(self) -> None:
        with self._lock:
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except Exception:
                pass
            try:
                self.conn.close()
            except Exception:
                pass

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """All-or-nothing write. Any exception rolls everything back; nested use joins the outer transaction."""
        with self._lock:
            if self.conn.in_transaction:
                yield self.conn
                return
            try:
                self.conn.execute("BEGIN IMMEDIATE")
                yield self.conn
                self.conn.execute("COMMIT")
            except BaseException as exc:
                if self.conn.in_transaction:
                    self.conn.execute("ROLLBACK")
                if isinstance(exc, sqlite3.OperationalError):
                    raise _translate_os_db_error(exc, self.db_path) from exc
                raise

    def audit(self, op: str, details: Dict[str, Any], entry_id: Optional[int] = None) -> None:
        self.conn.execute(
            "INSERT INTO khata_audit_log (created_at, op, entry_id, details) VALUES (?, ?, ?, ?)",
            (time.time(), op, entry_id, json.dumps(details, ensure_ascii=False)),
        )

    def _ensure_migrations_table(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at REAL NOT NULL
            )
            """
        )

    def current_version(self) -> int:
        with self._lock:
            self._ensure_migrations_table()
            row = self.conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations").fetchone()
            return int(row["v"])

    def _pre_migration_backup(self, tag: str) -> Optional[Path]:
        if not self.db_path.exists() or self.db_path.stat().st_size == 0:
            return None
        bdir = self.db_path.parent / "migration_backups"
        bdir.mkdir(parents=True, exist_ok=True)
        dest = bdir / f"{self.db_path.stem}_{tag}_{int(time.time() * 1000)}.sqlite"
        # Not a file copy: rows can still be in the write-ahead log, and a copy without them may not even open.
        copy = sqlite3.connect(str(dest))
        try:
            self.conn.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")
        finally:
            copy.close()
        return dest

    def migrate_to(self, target_version: Optional[int] = None) -> Dict[str, Any]:
        tgt = target_version if target_version is not None else self.LATEST_VERSION
        with self._lock:
            self._ensure_migrations_table()
            cur = self.current_version()
            if cur == tgt:
                return {"from": cur, "to": tgt, "applied": [], "backup": None}

            backup_path = self._pre_migration_backup(f"v{cur}_to_v{tgt}")
            applied: List[int] = []
            try:
                if cur < tgt:
                    for ver, name, up_sql, _ in MIGRATIONS:
                        if cur < ver <= tgt:
                            self.conn.execute("BEGIN IMMEDIATE")
                            for stmt in [s.strip() for s in up_sql.split(";") if s.strip()]:
                                self.conn.execute(stmt)
                            self.conn.execute(
                                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                                (ver, name, time.time()),
                            )
                            self.conn.execute("COMMIT")
                            applied.append(ver)
                else:
                    for ver, name, _, down_sql in reversed(MIGRATIONS):
                        if tgt < ver <= cur:
                            self.conn.execute("BEGIN IMMEDIATE")
                            for stmt in [s.strip() for s in down_sql.split(";") if s.strip()]:
                                self.conn.execute(stmt)
                            self.conn.execute("DELETE FROM schema_migrations WHERE version = ?", (ver,))
                            self.conn.execute("COMMIT")
                            applied.append(ver)
            except Exception as exc:
                try:
                    self.conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise _translate_os_db_error(exc, self.db_path) from exc
            return {
                "from": cur,
                "to": tgt,
                "applied": applied,
                "backup": str(backup_path) if backup_path else None,
            }

    def check_integrity(self) -> Tuple[bool, str]:
        with self._lock:
            row = self.conn.execute("PRAGMA integrity_check").fetchone()
            status = str(row[0]) if row else "unknown"
            return (status.lower() == "ok"), status

    def check_free_disk_mb(self, min_free_mb: float = 20.0) -> Tuple[bool, float]:
        usage = shutil.disk_usage(self.db_path.parent)
        free_mb = usage.free / (1024 * 1024)
        return (free_mb >= min_free_mb), round(free_mb, 1)

    def check_clock_sanity(self, now_epoch: Optional[float] = None, auto_update: bool = True) -> Dict[str, Any]:
        """
        Detect system clock rollback (>5 min behind last run) or implausible year (<2024 or >2035) (Phase 11 C5).
        Never silently back-dates bills; records warnings in khata_audit_log.
        """
        now = float(now_epoch if now_epoch is not None else time.time())
        dt = datetime.fromtimestamp(now, tz=timezone.utc)
        now_iso = dt.isoformat()
        with self._lock:
            row = self.conn.execute("SELECT value FROM app_meta WHERE key = 'last_seen_epoch'").fetchone()
            last_epoch = float(row["value"]) if row else None

            warnings: List[str] = []
            if dt.year < 2024 or dt.year > 2035:
                warnings.append(f"System date {dt.date().isoformat()} looks wrong (outside 2024-2035). Verify PC clock before billing.")
            if last_epoch is not None and (now + 300.0) < last_epoch:
                last_iso = datetime.fromtimestamp(last_epoch, tz=timezone.utc).isoformat()
                warnings.append(
                    f"Clock jumped backwards ({now_iso} < last run {last_iso}). Bills will not be silently back-dated."
                )

            if warnings:
                self.conn.execute("BEGIN IMMEDIATE")
                self.conn.execute(
                    "INSERT INTO khata_audit_log (created_at, op, entry_id, details) VALUES (?, 'CLOCK_WARNING', NULL, ?)",
                    (now, json.dumps({"warnings": warnings, "observed_iso": now_iso, "last_epoch": last_epoch})),
                )
                self.conn.execute("COMMIT")
            elif auto_update and (last_epoch is None or now > last_epoch):
                self.conn.execute("BEGIN IMMEDIATE")
                self.conn.execute(
                    "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('last_seen_epoch', ?)",
                    (str(now),),
                )
                self.conn.execute("COMMIT")

            return {
                "clock_sane": len(warnings) == 0,
                "warnings": warnings,
                "observed_iso": now_iso,
                "last_seen_epoch": last_epoch,
            }
