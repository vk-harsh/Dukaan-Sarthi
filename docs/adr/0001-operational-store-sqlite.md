# ADR 0001: Operational Store Selection (`sqlite3` WAL vs DuckDB)

- **Status:** Accepted (Phase 11 C6)
- **Context:** Dukaan Sarthi handles two distinct workloads:
  1. **Analytical OLAP queries** (`supermart_2yr_sales`, Excel/Tally imports up to 500k rows, aggregations, GST summaries, forecasting) -> served well by DuckDB.
  2. **Transactional OLTP writes** (`khata_entries`, `customers`, `daybook`, `bills`, `settings`, `khata_audit_log`, `app_meta`) -> small, frequent ACID point-writes requiring crash safety, idempotency keys, row-level constraints, concurrency across UI/workers (and future Phase 15 LAN voice gateway), and survival through sudden power cuts on low-end PCs.
- **Comparison:**
  - **Keeping all data in DuckDB:** Holds an exclusive OS file lock on Windows (forcing backup/restore to close the DB connection), adds binary size, and throws single-writer lock conflicts if a second process/worker touches the file.
  - **Python stdlib `sqlite3` (WAL + `synchronous=FULL`):** Zero external dependency or binary size overhead (`0 bytes`), identical support across 32-bit and 64-bit Windows, multi-reader concurrency under WAL mode with `busy_timeout=5000`, ACID atomic commits verified under repeated `TerminateProcess` power-cut simulation (`scripts/test_powercut.py`).
- **Decision:** Keep DuckDB for analytical/imported tables (`dukaan.duckdb`) and store transactional ledger & operational state in stdlib SQLite WAL (`dukaan_op.sqlite`), migrating any legacy DuckDB `khata_entries` automatically on startup after taking a backup.
- **Consequences & Rollback:** Both `.duckdb` and `.sqlite` live cleanly under `RUNTIME_DIR/data` and are backed up/restored atomically together with SHA-256 verification. Versioned SQLite migrations back up the file first and support tested rollback to prior schema versions.
