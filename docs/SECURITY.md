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

## Phone-as-Microphone Gateway Isolation (Phase 15 G2)
- **Default OFF & Separate Process/Service:** `backend/voice_gateway/gateway.py` is disabled until the Owner enables it in Setup/Settings. It exposes **only** `/`, `/api/phone/status`, `/api/phone/pair`, `/api/phone/audio`, `/api/phone/disconnect`, and opt-in `/api/phone/text` (`403` by default). None of `/api/nl2sql`, `/api/khata`, `/api/bill`, or `/api/system` routes exist on the gateway.
- **RFC1918 Private IPv4 Bind Only:** Refuses `0.0.0.0`, `::`, link-local (`169.254.x.x`), or public IPv4 addresses. Binds only to a single private LAN interface chosen by the Owner (e.g., Windows Mobile Hotspot `192.168.137.1` or Phone Hotspot `192.168.43.x`; `127.0.0.1` permitted only in explicit automated test mode).
- **Pairing & Replay Defense:** Pairing URLs carry a high-entropy one-time token (`pair_ttl_s=180s`). Replay or expired tokens return HTTP `401`. Only **one** paired device is permitted (`409 Conflict` for any second device until revoked with *"Phone hatao"* or idle auto-off after `300s`). Failed auth attempts are rate-limited (`429` after 5 failures/minute).
- **Media & Privacy Caps:** Audio uploads are capped at `1 MiB` (`413`) and `15s` (`400`), validated on container header before parsing, rate-limited at `20 req/min`, never written to disk unless `debug_store_audio=True`, and WRITE intents routed from phone voice never auto-commit without PC confirmation (`requires_pc_confirm=True`).
- **Windows Firewall & Hotspot:** Private-network firewall rule only (never Public). Supports routerless Phone Hotspot or Windows Mobile Hotspot offline setups (documented in `docs/adr/0003-phone-mic.md`).

## Dependency Vulnerability Audit & Release Classification (Step 5)
Measured via `pip-audit`, `npm audit --omit=dev`, and full `npm audit` (`results/dependency_audit.json`):

### Electron Shell Upgrade (`31.0.2` -> `45.8.1`)
- Upgraded `desktop` Electron from `31.0.2` to **`45.8.1`**, resolving two historical high-severity advisories (ASAR integrity bypass / IPC spoofing) and reducing idle Electron 4-process RSS from `447.4 MiB` to `312.3 MiB`. Verified with `npm run lint`, `type-check`, `build:web`, `build:electron`, `scripts/check_electron_security.py` (8/8), and live launch smoke (`scripts/bench_full_app.py`).

### Python Backend (`pip-audit`)
- Installed `cryptography 51.0.1` (`Apache-2.0 OR BSD-3-Clause`, ADR `0004-licence-crypto.md`) and upgraded `setuptools` to `81.0.0`.
- Remaining `pip-audit` items on Python 3.10.11 (`results/dependency_audit.json`): `filelock 4.1.0` (shipped transitive dep of `huggingface_hub` — fix `4.2.1+` requires Python `>=3.11`) and `pillow 12.3.0` (fix `13.0.0` requires Python `>=3.11`). Both are tracked for a Python 3.11/3.12 runtime upgrade on a supported interpreter.

### Node / Electron (`npm audit --omit=dev` vs Full `npm audit`)
- **Ships in App (`npm audit --omit=dev`):** **`1` moderate** advisory (`echarts < 6.1.0` DOM/tooltip XSS when rendering untrusted strings, mitigated offline by numeric datasets & strict React JSX escaping; breaking major `6.x` deferred to keep `echarts-for-react` peer compatibility).
- **Dev-Only (`npm audit` devDependencies, never shipped in installers):** **`27` advisories** (`vite@5` / `esbuild` local dev server, `electron-builder@24` / `tar` / `glob` packaging tools, `eslint@8` / `@typescript-eslint@7` linters). None execute inside customer builds.
