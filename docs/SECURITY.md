# Security Architecture & Hardening (`docs/SECURITY.md`)

## B1. DuckDB Isolation & Trade-Offs
- **Connection Locking:** At startup (`bi_engine/ingestion.py::DataIngestionSkill`), DuckDB sets:
  - `SET memory_limit='512MB'` (configurable per hardware tier)
  - `SET threads=2`
  - `SET enable_external_access=false`
  - `SET allow_unsigned_extensions=false`
  - `SET lock_configuration=true`
- **Trade-Off:** DuckDB file locks do not allow opening a second read-write handle to the same `.duckdb` file simultaneously from Python. Because ingestion loads CSV/Excel in Python via Pandas and registers in-memory DataFrames (never calling SQL `read_csv`/`httpfs`), permanently locking `enable_external_access=false` + `lock_configuration=true` prevents any SQL query from reading local files or remote URLs while keeping ingestion working.
- **Query Execution:** `execute_restricted_query()` creates an isolated DuckDB cursor protected by a `threading.Timer` invoking `cursor.interrupt()` on statement timeout.

## B2. SQLGlot Read-Only Guard Hardening
- Normalizes Unicode via NFKC before parsing, blocks invisible zero-width chars, Cyrillic/Greek mixed-script homoglyphs outside quotes, and inline SQL comments (`--`, `/*`).
- Requires a single top-level `SELECT` (or `UNION`/`INTERSECT`/`EXCEPT` of `SELECT`s) with bounded `LIMIT`.
- AST walk forbids `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `ATTACH`, `DETACH`, `PRAGMA`, `COPY`, `CREATE`, `TRUNCATE`, `SET`, `LOAD`, `INSTALL`, `EXPORT`, `IMPORT`, `MERGE`, `CALL`, `EXECUTE`, `PREPARE` — including inside CTEs (`WITH ...`).
- Rejects table functions (`read_csv`, `read_parquet`, `read_text`, `read_json`, `glob`, `sqlite_scan`, `duckdb_secrets`, `getenv`, `query`, `query_table`) and quoted path/URL sources (`C:\...`, `/etc/...`, `https://...`).
- Schema allowlist validates referenced tables and columns against loaded DuckDB metadata.
- **Evidence:** `backend/tests/security/attack_corpus.jsonl` (66 attacks, 45 legit queries -> **0 false negatives**).

## B3. Local API & Electron Isolation
- FastAPI binds strictly to `127.0.0.1`.
- Every HTTP request and WebSocket connection validates `Host` (`127.0.0.1`/`localhost`), `Origin` (allowlisted loopback / `file://` / `app://`), and `X-Dukaan-Token` (constant-time compare against per-launch `DUKAAN_LAUNCH_TOKEN`).
- Electron (`desktop/electron/main.ts` + `preload.ts`) enables `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, sets a restrictive CSP (`object-src 'none'`), blocks `setWindowOpenHandler`, prevents external `will-navigate`, and restricts `shell.openExternal` exclusively to explicit user-clicked `https://wa.me/` links.

## B4 & B5. Authentication, Staff RBAC & Prompt Injection
- **PIN:** Salted `hashlib.scrypt` (`n=16384, r=8, p=1`), `hmac.compare_digest`, 5-attempt lockout with exponential backoff; zero plaintext PIN storage.
- **Roles:** Server-side session token tracks `owner` vs `staff` (`X-Dukaan-Session`). Client headers/body cannot elevate to `owner` without valid PIN. Staff requests block direct `SELECT` of `cost*`/`profit*`/`margin*` (`403`) and recursively redact cost/profit keys across API responses.
- **LLM Prompt Isolation (B5):** Schema context contains table names and column types ONLY — never table row values.

## B6, B7 & B8. Automation, Logging & XSS
- **Auto Mode (B6):** OFF by default; enabling via voice alone is rejected (`403`); external UIA checks both `process_name` and `window_title` allowlists and caps steps at 10 per run. Double-Esc and mouse-move release held keys.
- **Logs (B7):** `RotatingFileHandler` (`2 MB x 3`) with `PIIRedactingFilter` redacting 10-digit Indian phone numbers, `₹` amounts, and PINs unless `DUKAAN_DEBUG_PII=1`.
- **HTML/PDF Escaping (B8):** `render_bill_html` and `insights._generate_report_html` HTML-escape all user fields as untrusted data.
