# Backup, Recovery & Missing Speech Model Guide (Night 7B)

## 1. Which Files Hold Shop Data

Every Dukaan Sarthi shop keeps its records inside its data directory (`DUKAAN_DATA_DIR`, or `%APPDATA%\DukaanSarthi` on a standard Windows install):

| File / Folder | What it stores |
|---|---|
| `data/dukaan_op.sqlite` | Bills, bill line items, returns, cancellations, stock movements, products, suppliers, purchases, customers, Khata entries, daybook entries, closed days, shop profile, owner PIN hash, AI provider preference. |
| `data/dukaan.duckdb` | Analytical tables, imported CSV/Excel spreadsheets, and rebuilt `live_analytics` views used by Reports and forecasts. |
| `backups/dukaan_backup_<timestamp>.{duckdb,sqlite,manifest.json}` | Matched backup snapshot with SHA-256 checksums for both databases and table row counts. |
| `gemini_key.enc` | Optional encrypted Gemini API key (Electron `safeStorage` — **never** included in backups). |
| `logs/dukaan_sarthi.log` | Application logs (PII-redacted). |

---

## 2. How to Back Up & Restore (Owner Only)

### Back up
1. In the app: **More → Settings → Data backup → Back up now** (or `POST /api/backup` as Owner).
2. Always keep a copy on a **USB pen drive** or separate folder (`extra_folder` in `/api/backup`).
3. Backups are serialized via `_BACKUP_LOCK`, checkpoint both DuckDB and SQLite (`PRAGMA wal_checkpoint(TRUNCATE)`), and write the SHA-256 `.manifest.json` atomically via `.tmp` + rename.

### Restore (into a fresh/existing shop)
1. Stop any extra windows of Dukaan Sarthi and confirm you are signed in as **Owner**.
2. Copy all **three** matching files (`*.duckdb`, `*.sqlite`, `*.manifest.json`) into `<shop_data_dir>/backups/`.
3. Call `POST /api/restore` with `{"filename": "dukaan_backup_<timestamp>.duckdb"}` as Owner (Note: **no UI restore button exists yet**; restore is API/script-only in 1.0.0 — see `REPORT.md` known limitations).
4. **Safety checks enforced before touching live data:**
   - Rejects path traversal (`../`) and missing files.
   - Verifies `.manifest.json` parses cleanly and SHA-256 matches both `.duckdb` and `.sqlite`.
   - Probes `.duckdb` read-only with `SHOW TABLES` and runs `PRAGMA integrity_check` on `.sqlite`.
   - Snapshots both live DuckDB (`pre_restore`) and live SQLite (`:memory:`) before overwriting; if any error interrupts the restore, **both** databases roll back together automatically.
   - Runs `op_store.migrate_to()`, `shop_ops._ensure_tables()`, `live_analytics.rebuild()`, and preserves the current owner PIN (`auth_manager.save("RESTORE")`).
5. Restart Dukaan Sarthi and verify bills, stock, Khata balances, drawer cash, and the next invoice number.

### Isolated Recovery Procedure (Manual — zero risk to real shop)
```powershell
$tmp = "$env:TEMP\dukaan-recovery-check"
New-Item -ItemType Directory -Force "$tmp\backups" | Out-Null
Copy-Item "E:\Backup\dukaan_backup_<ts>.*" "$tmp\backups\"
$env:DUKAAN_DATA_DIR = $tmp
# Launch Dukaan Sarthi against $tmp, verify /api/restore, inspect bills & balances
```

---

## 3. Verified Night 7B Drills (`backend/tests/test_night7b_backup_recovery.py`)
- Full Shop A → Shop B backup, restore, complete restart, and next-invoice uniqueness: **PASS** (partial-payment bill, credit collection, purchase, return, closed day with opening cash).
- Shop A verified completely unchanged after backup/restore into B: **PASS**.
- Truncated `.duckdb`, invalid `.manifest.json`, missing file, path traversal (`../`), corrupted companion `.sqlite` checksum, unavailable destination (`extra_folder` is a file), and simulated interrupted restore mid-copy (rollback preserves B's sentinel data): **ALL PASS**.

---

## 4. Missing or Corrupt Offline Speech Model
- Release builds bundle the MIT-licensed **`Systran/faster-whisper-base`** snapshot directly at `resources/backend/models/whisper/models--Systran--faster-whisper-base/` (outside `app.asar`) with `NOTICE_WHISPER.txt`.
- Runtime resolution (`_resolve_whisper_root()` in `backend/asistent/voice.py`) checks:
  1. `DUKAAN_WHISPER_DIR` environment override (owner-controlled local model import path).
  2. `<exe_dir>/models/whisper` (installed app).
  3. `<_MEIPASS>/models/whisper` (PyInstaller fallback).
  4. `<backend>/models/whisper` (development tree).
- Loading ALWAYS uses `local_files_only=True` — **zero silent downloads or network fallbacks**.
- If the model folder is deleted or corrupted: typing, billing, Khata, reports, and built-in commands continue working normally; voice returns `error_code="speech_model_missing"` with a clear localized message.
- To supply a custom/replacement local model on a machine without bundled weights: copy `models--Systran--faster-whisper-base/` (containing `refs/main` and `snapshots/<rev>/{config.json,model.bin,tokenizer.json,vocabulary.txt}`) into `resources/backend/models/whisper/` or set `DUKAAN_WHISPER_DIR` to that parent directory, then restart the app.
