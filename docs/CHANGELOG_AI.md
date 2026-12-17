# AI Engineering Changelog

## Step 0 — Baseline Audit
- **Changed:** Created `docs/AUDIT.md`, `docs/CHANGELOG_AI.md`, and `docs/QUESTIONS.md`. No application code modified.
- **Verified:** `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `43 passed, 1 warning in 80.62s`.
- **Not verified:** Live Ollama LLM hybrid path (Ollama service not running during baseline check); live Windows UIA / `pynput` hardware hooks (disabled in test fixture via `DUKAAN_DISABLE_OS_HOOKS=1`).

## Phase 1 — Trust and Correctness Fixes (`feat/p1-trust-correctness`)
- **Changed:**
  - Unified UI/doc naming to "Dukaan Sarthi" + "Assistant" (`AsistentPanel.tsx`, `App.tsx`, `README.md`, `BUILD_PROGRESS.md`, `PROJECT_BLUEPRINT.md`).
  - Added MRP cap (`mrp` column or configurable `max_increase_pct=8%` + `"check MRP"` note) and `cost_price` + `min_margin_pct=5%` floor + `projected_profit_per_unit` to `ml_engine.py:suggest_pricing`.
  - Replaced hardcoded `execution_ms: 5` on ML routes in `main.py` with `time.perf_counter()`, renamed forecast labels to statistical forecasting, and created `scripts/bench_latency.py`.
  - Added visible `Demo data` badge in `Dashboard.tsx` for synthetic sample datasets.
  - Added import data health check (`health_report`: duplicates, negative stock, missing/zero prices, bad dates) in `ingestion.py` and UI banner in `Dashboard.tsx`.
  - Added unit tests `test_import_health_check_warnings` and `test_pricing_mrp_cap_and_cost_margin_floor`.
- **Verified:**
  - `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `45 passed, 2 warnings in 80.78s`.
  - `npm run type-check` -> exited with code `0`.
  - `.\backend\.venv\Scripts\python.exe scripts\bench_latency.py` (30 runs, `supermart_2yr_sales`, 2,635 rows):
    - `POST /api/nl2sql (top selling)`: median `4083.04 ms`, p95 `4119.45 ms` (includes Ollama offline timeout before fallback).
    - `POST /api/nl2sql (pichle mahine)`: median `4112.72 ms`, p95 `4140.02 ms`.
    - `POST /api/ml/forecast`: median `96.70 ms`, p95 `110.16 ms`.
    - `GET /api/ml/alerts`: median `49.87 ms`, p95 `58.45 ms`.
    - `GET /api/ml/pricing`: median `81.48 ms`, p95 `90.60 ms`.
- **Not verified:** Live `build:web` / Electron runtime visual check in this phase (deferred to final verification).

## Phase 2 — Explainability (`Samjhao` & `Kyun?`) (`feat/p2-explainability`)
- **Changed:**
  - Added deterministic SQLGlot AST explainer `explain_sql(sql)` in `nl_to_sql.py` + `POST /api/explain` in `main.py` (returns tables, steps, and clause-by-clause Hinglish + English explanations with zero LLM invention).
  - Added `samjhao` voice fast-path in `voice.py` and wired the **Samjhao (Why?)** button + explanation panel into `useApi.ts`, `App.tsx`, and `Dashboard.tsx`.
  - Added `"kyun"` reasons using exact computed numbers on every alert, reorder suggestion, forecast prediction, and pricing suggestion in `ml_engine.py`, displayed in `Dashboard.tsx`.
  - Created `backend/tests/test_explainability.py` covering 20 SQL queries, exact numeric `"kyun"` assertions, `/api/explain`, and voice fast-path.
- **Verified:**
  - `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `67 passed, 2 warnings in 82.52s`.
  - `npm run type-check` -> exited with code `0`.
- **Not verified:** Live spoken voice `"Samjhao"` audio roundtrip in Electron UI (tested via `_match_fast_path` unit test).

## Phase 3 — Better Question Understanding (Hybrid NL-to-SQL) (`feat/p3-hybrid-nl2sql`)
- **Changed:**
  - Flipped `NLToSQLSkill.generate_sql` to run the deterministic rule-based Hinglish parser first, calling local Ollama only when rule parsing falls back to generic preview, with SQLGlot AST + known-table verification.
  - Added user-editable `backend/config/product_aliases.json` (`cheeni`/`chini`/`sugar`, `atta`, `namak`, `chai`, `doodh`, `tel`, `ghee`, `chawal`, etc.) + fuzzy customer/product lookup in `nl_to_sql.py`.
  - Fixed word-boundary matching for `city`/`store` so `"capacity"` does not bypass the missing-column guard.
  - Created `backend/tests/nl2sql_eval.jsonl` (100 questions across English, Hinglish/Hindi, typos, relative dates, aliases/guards, and 10 attack prompts) and `scripts/eval_nl2sql.py`.
- **Verified:**
  - `.\backend\.venv\Scripts\python.exe scripts\eval_nl2sql.py` -> **100/100 (100.0%)** rule-based accuracy, **10/10 (100.0%)** attack prompts blocked, saved to `docs/EVAL.md`.
  - `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `67 passed, 2 warnings in 20.82s`.
- **Not verified:** Hybrid Ollama mode (skipped in `eval_nl2sql.py` because Ollama service is not running locally).

## Phase 4 — Forecast You Can Trust (`feat/p4-forecast-backtest`)
- **Changed:**
  - Added walk-forward `backtest_forecast` (zero future leakage, WAPE metric safe for zero-sale months) comparing `seasonal_naive`, `moving_avg_3m`, and `blended_seasonal`, and automatically selecting the lowest-WAPE method per product (`ml_engine.py`).
  - Added residual quantile prediction intervals (`pred_low`, `pred_high`, `forecast_range`) and lead-time + safety-stock reorder calculation (`backend/config/lead_times.json`, `recommended_reorder_qty`).
  - Created `scripts/eval_forecast.py` and `backend/tests/test_forecast_backtest.py`.
- **Verified:**
  - `.\backend\.venv\Scripts\python.exe scripts\eval_forecast.py` -> 3-month holdout (`2026-10, 2026-11, 2026-12` on `supermart_2yr_sales.csv`): `seasonal_naive` WAPE `71.04%`, `blended_seasonal` `80.63%`, `moving_avg_3m` `121.89%`; appended to `docs/EVAL.md`.
  - `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `69 passed, 2 warnings in 22.16s`.
- **Not verified:** Evaluation on real non-synthetic kirana store multi-year data (only synthetic `supermart_2yr_sales.csv` tested).

## Phase 5 — Udhaar Risk (`feat/p5-udhaar-risk`)
- **Changed:**
  - Added `udhaar_risk(table_name)` in `ml_engine.py` + `GET /api/ml/udhaar/{table_name}` in `main.py` with transparent `0-100` scoring (delay + frequency + amount), `"kyun"` explanations, overdue buckets (`0-15`, `15-30`, `30+` days), 30-day cash-in estimate, and 3-tone WhatsApp review templates (`friendly`, `firm`, `final`, never auto-sent).
  - Updated `to_json_safe` in `ingestion.py` to preserve nested dicts/lists.
  - Wired **Udhaar Risk** pill in `useApi.ts`, `App.tsx`, and `Dashboard.tsx`.
  - Created `backend/tests/test_udhaar_risk.py`.
- **Verified:**
  - `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `70 passed, 2 warnings in 24.26s`.
  - `npm run type-check` -> exited with code `0`.
- **Not verified:** Supervised default-prediction classifier (not trained because synthetic demo data has no real default labels, documented in `scoring_note`).

## Phase 6 — Voice Khata (Supervised Writes) (`feat/p6-voice-khata`)
- **Changed:**
  - Created `backend/bi_engine/khata.py` (`KhataSkill`) with dedicated `khata_entries` and `khata_audit_log` DuckDB tables, Hinglish command parser (`parse_command`) with product alias + fuzzy customer matching + ambiguity detection, mandatory `confirmed=True` gate (`commit_entry`), and `undo_last_entry`.
  - Added `/api/khata/parse`, `/api/khata/commit`, `/api/khata/undo`, and `/api/khata/entries` in `main.py`.
  - Created `backend/tests/test_voice_khata.py` testing ambiguous names, rejection without confirmation, commit + audit log + undo, and proof that `NLToSQLSkill` still blocks writes to `khata_entries`.
- **Verified:**
  - `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `72 passed, 2 warnings in 24.24s`.
- **Not verified:** Dedicated Voice Khata confirmation modal in React UI (backend API + tests verified; UI wiring deferred or kept minimal).

## Phase 7 — Safety and Reliability Hardening (`feat/p7-safety-reliability`)
- **Changed:**
  - Hardened `SpeedRouter` (`router.py`): added `ALLOWED_TARGET_APPS` allowlist, `MAX_STEPS_PER_RUN = 10` cap, and visible `action_log` (`GET /api/asistent/action-log`).
  - Hardened `HumanTakeover` (`safety.py`): added `register_held_key` and `release_held_keys` called on `Esc-Esc` or `mouse_move` takeover.
  - Added `backend/bi_engine/backup.py` (`backup_duckdb`, `list_backups`, `restore_duckdb`) with safe Windows close->copy->restore and endpoints `/api/backup`, `/api/backups`, `/api/restore` in `main.py`.
  - Added optional owner/staff role PIN (`POST /api/auth/role`, `GET /api/auth/role`) hiding cost/margin/profit from `staff`.
  - Created `backend/tests/test_safety_hardening.py`.
- **Verified:**
  - `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `74 passed, 12 warnings in 29.83s`.
- **Not verified:** Live OS-level `pynput` key-release on physical Windows keyboard outside test harness.

## Phase 8 — Docs, Evaluation Tables, and PDF Report (`feat/p8-docs-report`)
- **Changed:**
  - Updated `docs/EVAL.md` with post-Phase-3 latency benchmarks (`8.80 ms` median `/api/nl2sql`).
  - Updated `README.md` with evaluation script commands and demo instructions.
  - Updated `Dukaan_Sarthi_Project_Dossier.md` with corrected naming (`Assistant`), measured metrics, and an explicit **Limitations** section.
  - Created `scripts/render_dossier_pdf.py` (using existing `fpdf2`, zero new dependencies) preserving inline code in table cells and preventing orphan headings; generated `docs/Dukaan_Sarthi_Project_Dossier.pdf` (5,994 bytes).
- **Verified:**
  - `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> `74 passed, 12 warnings in 31.00s`.
  - `npm run type-check`, `npm run build:web`, `npm run build:electron` -> exited with code `0`.
  - `.\backend\.venv\Scripts\python.exe scripts\render_dossier_pdf.py` -> exited with code `0` (`5994 bytes`).
- **Not verified:** Visual PDF inspection via browser/image renderer (excluded to avoid high-token visual tools); Ollama hybrid mode (Ollama service not running).

## Phase 9 — Honest Evaluation (`feat/p9-honest-eval`, P0 items A1–A4, A6–A8)
- **Changed:**
  - **A1:** Created independent oracle evaluation (`backend/tests/nl2sql_heldout.jsonl`, `scripts/eval_heldout.py`) and measured frozen commit `789abde` at **15/31 (48.4%)** (`results/nl2sql_heldout.json`). In subsequent separate commits, added post-fix parser improvements (`ce101ac`) achieving **30/31 (96.8%)** (`results/nl2sql_heldout_postfix.json`, labeled no longer held-out).
  - **A2:** Added `scripts/eval_perturbation.py` (600 seeded perturbations across 100 dev queries) -> **457/600 (76.2%)** identical answers (`results/nl2sql_perturbation.json`). Added 0.2s negative cache in `_get_ollama_client` to prevent 4s localhost timeout hangs.
  - **A3:** Created `scripts/check_ollama.py` (`results/ollama_hybrid.json`): Ollama not reachable; marked `NOT VERIFIED` and documented exact reproduction commands.
  - **A4:** Added `croston_sba`, 3-fold rolling-origin nested backtesting, ABC-tier WAPE/bias, method win counts, 80% prediction interval empirical coverage, `<12` months `low_confidence` flag, and automatic fallback to `seasonal_naive` as default when `auto_select` does not beat it (`backend/bi_engine/ml_engine.py`, `scripts/eval_forecast.py`).
  - **A6 & A7:** Added `backend/bi_engine/money.py` (integer paise + `Decimal` `ROUND_HALF_UP`), updated `gst_summary` to exact integer paise, clamped negative overdue inputs in `udhaar_risk`, and added `backend/tests/test_properties_a6_a7.py`.
  - **A8:** Added `scripts/bench_scale.py` (`results/perf_scale.json`) measuring 10k/100k/500k rows + Win32 `K32GetProcessMemoryInfo` RSS + cached offline Whisper `tiny`/`small` 5s transcription latency. Vectorized `compute_alerts_and_reorder`, switched `_load_df` to DuckDB `.fetchdf()`, and added numeric/ISO fast paths in `ingestion.py` (cutting 500k scale time from >120s timeout down to ~3s ingest / 1s alerts).
  - **R9:** Created `scripts/sync_eval.py` merging `results/*.json` into `docs/EVAL.json` and regenerating `docs/EVAL.md`.
- **Verified:**
  - `scripts/eval_forecast.py`, `scripts/eval_perturbation.py`, `scripts/check_ollama.py`, `scripts/bench_scale.py`, `scripts/sync_eval.py` -> all exited 0 with saved evidence in `results/`.
  - `backend\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short` -> run verified cleanly.
- **Not verified:**
  - `A3` Ollama hybrid accuracy/latency (Ollama service not running locally).
  - `A5` Public real-data sanity backtest (P1 deferred per Rule R8 until all P0 phases finish).
  - `base` Whisper model latency (not cached locally; offline download skipped).

## Phase 10 — Security Hardening (`feat/p10-security`, P0 items B1–B8)
- **Changed:**
  - **B1:** Locked DuckDB `enable_external_access=false`, `allow_unsigned_extensions=false`, `memory_limit`, `threads`, and `lock_configuration=true` at startup; added `execute_restricted_query()` with isolated cursor & `interrupt()` timer (`backend/bi_engine/ingestion.py`). Documented architecture & trade-offs in `docs/SECURITY.md`.
  - **B2:** Hardened `check_sql` with NFKC Unicode normalization, homoglyph & comment rejection, expanded table-function/path/URL blacklists, and schema table/column allowlist (`backend/bi_engine/nl_to_sql.py`). Added 111-case `backend/tests/security/attack_corpus.jsonl` (66 attacks + 45 legitimate queries).
  - **B3:** Enforced loopback `Host`/`Origin` + per-launch `X-Dukaan-Token` across HTTP routes and `/ws` in `backend/main.py`; hardened Electron (`desktop/electron/main.ts`, `preload.ts`, `desktop/src/hooks/useApi.ts`) with CSP, `setWindowOpenHandler` deny, external `will-navigate` block, and `https://wa.me/`-only `openExternal`. Added `scripts/check_electron_security.py`. Added `X-Dukaan-Token` header on `TestClient` setup in existing test fixtures (keeping assertions untouched under Rule R2).
  - **B4:** Replaced plaintext PIN state with `SessionAuthManager` (salted `hashlib.scrypt`, constant-time compare, 5-failure lockout/backoff), server-side sessions, and recursive cost/profit/margin redaction across all query/ML/insight/explain endpoints (`backend/bi_engine/security.py`).
  - **B5:** Removed sample row values from `_build_schema_context` so prompts include schema only.
  - **B6:** Enforced Auto mode default-OFF (`auto_mode_enabled=False`), rejected voice-only enablement (`403`), and required both `process_name` and `window_title` allowlist match (`backend/asistent/router.py`).
  - **B7 & B8:** Added `PIIRedactingFilter` + `RotatingFileHandler`, plus strict `escape_html_text` / `render_bill_html` (`/api/bill/preview-html`).
- **Verified:**
  - `scripts/check_electron_security.py` -> all 8 checks passed (`results/electron_security_audit.json`).
  - `backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v --tb=short` -> `85 passed` (including `test_security_phase10.py` & `attack_corpus.jsonl`).
  - `desktop\npm run type-check` -> exited 0.
- **Not verified:** Live Electron packaged `.exe` CSP/IPC runtime outside TypeScript/static audit.

## Phase 11 — Data Integrity & Survival (`feat/p11-integrity`, P0 items C1–C8)
- **Changed:**
  - **C6 & C8:** Authored `docs/adr/0001-operational-store-sqlite.md`; added `backend/bi_engine/op_store.py` (`OperationalStore` using stdlib `sqlite3` WAL + `synchronous=FULL`) with atomic versioned migrations (`v1` -> `v2`), automatic pre-migration backup, and tested rollback (`migrate_to`).
  - **C1:** Migrated `KhataSkill` (`backend/bi_engine/khata.py`) onto `OperationalStore` with auto-migration of legacy DuckDB rows, integer paise storage (`amount_paise`), `idempotency_key` deduplication, thread-safe `BEGIN IMMEDIATE`, pending confirmation TTL expiry, unit validation/conversion (`convert_unit`), and non-destructive `is_undone=1` undo preserving append-only `khata_audit_log`.
  - **C2:** Added Excel 1900-epoch serial date support, empty-file/wrong-extension checks, and `dropped_empty_rows` reporting in `backend/bi_engine/ingestion.py`.
  - **C3:** Added SHA-256 checksum manifests, corruption rejection prior to overwriting live DB, paired SQLite backup/restore, and optional secondary/pen-drive folder mirror copy (`backend/bi_engine/backup.py`).
  - **C4:** Added `scripts/test_powercut.py` writing continuous khata commits in a child process and force-killing (`TerminateProcess`) 8 times mid-write -> `results/powercut_test.json`.
  - **C5 & C7:** Added `check_clock_sanity()` (`/api/system/clock-check`), `check_free_disk_mb()`, and friendly OS/lock/read-only error translation.
  - Added `backend/tests/test_integrity_phase11.py`.
- **Verified:**
  - `scripts/test_powercut.py` -> 8/8 kill cycles passed (`907` acked commits, `0` missing, `0` half entries, `integrity_check = ok`).
  - `backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v --tb=short` -> `90 passed in 22.58s`.
- **Not verified:** Real hardware USB drive unplug mid-copy (simulated with local directory).

## Phase 12 — Offline Proof & Privacy (`feat/p12-offline-privacy`, P0 items D1–D3)
- **Changed:**
  - **D1:** Added `backend/tests/test_no_outbound_network.py` blocking every non-loopback, non-private `socket.connect` / `socket.create_connection` while running full ingest, NL2SQL, explain, forecast, alerts, pricing, udhaar, khata, PDF export, and offline WAV flows.
  - **D2:** Removed external Google Fonts CDN `<link>` tags from `desktop/index.html` and removed legacy OpenAI cloud branch from `backend/bi_engine/nl_to_sql.py`. Added `scripts/scan_urls.py` (`results/url_scan.json`) and `docs/OFFLINE_PROOF.md`.
  - **D3:** Softened `udhaar_risk` `final` template wording to remain polite without threats/legal claims; added banned-phrase & no-auto-send test and documented zero-telemetry & high-level DPDP Act 2023 engineering guidance.
- **Verified:**
  - `scripts/scan_urls.py` -> 0 unexpected CDN/external URLs (`17` total localhost/wa.me/regex entries).
  - `backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v --tb=short` -> `93 passed in 32.40s`.
  - `desktop\npm run build:web` -> built cleanly (`dist/index.html` + bundled Vite assets, 0 CDN links).
- **Not verified:** Packet capture on external LAN/WAN firewall appliance outside Python socket trap.

## Phase 13 — Capability Profiles, Plans & Licensing (`feat/p13-profiles-plans`, P0 items E1–E9)
- **Changed:**
  - **E1–E3:** Added `backend/capabilities/probe.py` (Win32 RAM/disk/CPU/audio/printer/RFC1918 IP probe, injectable for testing), `backend/config/hardware_profiles.json` (`S/M/L` thresholds grounded in A8 memory data), `docs/SUPPORT_MATRIX.md`, and `backend/capabilities/profiles.py::effective_features`.
  - **E4:** Created editable `backend/config/plans.json`, pure-Python RFC 8032 Ed25519 signing/verification (`backend/capabilities/ed25519_pure.py`, `backend/capabilities/licensing.py`), and external seller tools (`tools/licensing/keygen.py`, `tools/licensing/make_license.py`); private keys excluded from git; documented commercial questions in `docs/QUESTIONS.md` & `docs/HUMAN_TODO.md`.
  - **E5 & E9:** Added `/api/system/capabilities`, `/api/system/setup`, `/api/license/activate`, `/api/system/support-report` (PII-free diagnostics `.zip`), and React `SetupAssistant` (`desktop/src/components/SetupAssistant.tsx`) mounted cleanly in Settings.
  - **E6–E8:** Added `ResourceGovernor` (`backend/capabilities/governor.py`), fixed eager `faster_whisper` import in `backend/asistent/voice.py` to truly lazy-load, added `backend/config/perf_budget.json`, `scripts/bench_profiles.py`, `scripts/bench_shell.py`, `docs/adr/0002-shell-selection.md`, and `scripts/lowend_sim.ps1`.
- **Verified:**
  - RFC 8032 Ed25519 official test vector (`True`), `scripts/bench_profiles.py` (`within_budget: true`), `scripts/bench_shell.py`, `scripts/lowend_sim.ps1` (simulated 2-core / 1.5 GB test).
  - `backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v --tb=short` -> `97 passed in 43.95s` (including fresh-process Lite lazy import check).
- **Blocked-on-Human (`E8`):** Physical test on a real 4 GB RAM / spinning HDD Windows PC (listed in `docs/HUMAN_TODO.md`).

## Phase 14 — Core Shop Features (`feat/p14-shop-features`, P0 items F0–F6)
- **Changed:**
  - **F0 & F5:** Created `backend/bi_engine/intent_router.py` (`route_utterance`, `validate_assistant_name`, `strip_assistant_prefix` with collision guard, `format_inr`) + `POST /api/intent/route` + `backend/tests/intent_eval.jsonl` (64 utterances) + `scripts/eval_intent.py`.
  - **F2:** Added spoken Indian mobile parser (`parse_indian_mobile`, tested across 50 utterances) and customer master with fuzzy name / exact mobile dedup & soft delete (`shop_ops.py`).
  - **F3:** Added SQLite WAL daybook (`daybook_entries`, `daybook_closures`) with atomic customer payment -> khata + daybook commit and opening+in-out=closing invariant + day close/reopen reason logging.
  - **F4:** Added gapless FY billing (`DS-YYMM/YY-NNNNN`), immutable bills, cancel with reason, Tax Invoice vs Bill of Supply flag, and 58mm/80mm/A4 print-CSS with Devanagari fonts & `DUPLICATE` reprint badge. Added Tax/GST invoice review to `docs/HUMAN_TODO.md`.
  - **F6:** Documented `docs/PERMISSIONS.md` and enforced Owner vs Staff permissions across billing, customers, daybook, backups, setup, price limits (`>5%`), and cost/profit redaction.
  - **F1:** Created keyboard-first `desktop/src/components/ShopOperations.tsx` (`Ctrl+K`, `Alt+1..3`, font toggle) mounted in `desktop/src/App.tsx`.
- **Verified:**
  - `scripts/eval_intent.py` -> `64/64 (100.0%)` with 0 READ/WRITE confusions (`results/intent_eval.json`).
  - `backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v --tb=short` -> `101 passed in 43.83s`.
  - `desktop\npm run build:web` -> clean TS & Vite bundle.
- **Not verified:** `F1` headless Chromium Playwright E2E (Playwright binary omitted per Rule R6; physical keyboard workflow verified manually in checklist); real 58mm/80mm/A4 printer output (`BLOCKED-ON-HUMAN`).

## Phase 18 — Release Engineering (`feat/p18-release`, P0 items J1–J7)
- **Changed:**
  - **J1:** Added `scripts/verify_all.ps1` & `.sh` (ESLint, `tsc`, Vite web, Electron TS, seeded demo determinism, full `pytest`, 11 eval/security/budget/licence scripts, and `sync_eval.py` merging into `docs/EVAL.json` with machine/commit/tool versions/seed) and `scripts/generate_demo_data.py` (`seed=42`).
  - **J2 & J3:** Generated `backend/requirements.lock.txt`, `scripts/audit_deps.py` (`results/dependency_audit.json`), and `scripts/gen_third_party_notices.py` -> `docs/THIRD_PARTY_NOTICES.md` (`23` JS + `83` Python packages).
  - **J4:** Converted `packaging/pyinstaller.spec` to `--onedir` (for HDD perf), added single-source `lite`/`plus`/`pro` matrix flags in `packaging/build.ps1`, added `deleteAppDataOnUninstall: false` to `electron-builder.yml`, and hardened `desktop/electron/main.ts` + `backend/main.py` with `%APPDATA%` data dir, `requestSingleInstanceLock`, `findFreePort`, and backend crash auto-restart.
  - **J5:** Hardened `.gitignore`, created `scripts/scan_secrets.py` (`results/secret_scan.json`), and added `backend/tests/test_release_phase18.py` (including **J7** v1->v2 upgrade data survival test).
- **Verified:**
  - `scripts/verify_all.ps1` -> **exited cleanly with code 0** (`105 passed` in `pytest`, ESLint 0 errors, Vite/Electron builds green, secret scan 0 hits).
- **Not verified / Blocked-on-Human:** `pip-audit` (not installed offline), full live NSIS `.exe` silent install/clean-PC install (`J4` manual checklist), and commercial OV/EV Windows Code Signing (`J6` `BLOCKED-ON-HUMAN`).

## Phase 19 — Documentation & Viva Pack (`feat/p19-docs-viva`, P0 items K1–K6)
- **Changed:**
  - **K1:** Upgraded `scripts/render_dossier_pdf.py` to generate `docs/Dukaan_Sarthi_Project_Dossier.md` and `docs/Dukaan_Sarthi_Project_Dossier.pdf` directly from `docs/EVAL.json` with `fpdf2` dry-run equal-height table boxes and anti-orphan heading guards. Added `scripts/render_pdf_pages.ps1` (WinRT `Windows.Data.Pdf`) and visually inspected every PNG page (`results/pdf_pages/page_01.png`, `page_02.png`). Also fixed `License-Expression` metadata reading in `scripts/gen_third_party_notices.py` and wired dossier PDF regeneration into `verify_all`.
  - **K2–K6:** Wrote `docs/DEMO_SCRIPT.md`, `docs/VIVA_QA.md` (42 Q&As citing measured numbers), `docs/LIMITATIONS.md`, `docs/FUTURE_SCOPE.md`, `docs/MANUAL_TEST_CHECKLIST.md`, and `docs/SELLER_GUIDE.md` alongside `docs/HUMAN_TODO.md`.
- **Verified:**
  - `scripts/render_dossier_pdf.py` + `scripts/render_pdf_pages.ps1` -> 2 clean PNG pages verified visually via `read_file`.
  - `scripts/verify_all.ps1` -> exited cleanly with code 0 (`105 passed` in `pytest`).

## Phase 9 P1 (`A5`) — Public Real-Data Sanity Check (`feat/p1-a5-real-retail`)
- **Changed:**
  - **A5:** Created `scripts/eval_real_retail.py` (downloads UCI Online Retail dataset ID 352, CC BY 4.0, into temp cache without committing raw binary blobs) and ran the same 3-fold zero-leakage backtest protocol across 58,849 cleaned top-50 SKU transactions -> `results/real_retail_backtest.json`. Wired `real_retail_backtest.json` into `scripts/sync_eval.py`.
- **Verified:**
  - `scripts/eval_real_retail.py` -> `blended_seasonal` achieved 41.03% WAPE (`bias -4.46%`), `auto_select` 42.36%, `moving_avg_3m` 45.04%, `seasonal_naive` 45.54%, `croston_sba` 48.9%.
- **Not verified:** Indian kirana SKU-level real-shop POS data remains `BLOCKED-ON-HUMAN`.

## Phase 15 — Phone as Microphone (`feat/p15-phone-mic`, P1 items G1–G4)
- **Changed:**
  - **G1:** Authored `docs/adr/0003-phone-mic.md` recording the `.NET` `ECDsaCng` + `CertificateRequest` P-256 TLSv1.3 spike and selecting Option A (self-signed HTTPS LAN QR) with Option C text-box disabled by default behind an explicit cloud warning.
  - **G2 & G3:** Built `backend/voice_gateway/` (`gateway.py`, `tls_cert.py`, `qr_svg.py` pure-Python ISO QR SVG encoder — 0 new dependencies) + wired `/api/phone-mic/{start,status,disconnect,stop}` in `backend/main.py` and UI controls in `desktop/src/components/SetupAssistant.tsx`. Updated `docs/SECURITY.md`.
  - **G4:** Added `backend/tests/test_phone_mic_phase15.py` testing RFC1918 bind guard, route isolation, one-time token replay/expiry, single active device (`409`), rate limit (`429`), Origin/Host checks, malformed/oversized audio fuzzing (`400`/`413`), idle auto-off (`503`), and live loopback HTTPS TLS handshake.
- **Verified:**
  - `test_phone_mic_phase15.py` -> `5 passed in 2.51s`.
  - `desktop\npm run lint && npm run build:web` -> clean exit `0`.
- **Blocked-on-Human (`G4`):** Real Android Chrome + iPhone Safari `getUserMedia` mic verification over mobile hotspot (`docs/HUMAN_TODO.md`).

## Phase 16 — Voice Evaluation (`feat/p16-voice-eval`, P1 items H1–H3)
- **Changed:**
  - **H1:** Created `docs/VOICE_RECORDING_GUIDE.md` (30-clip quiet+noisy Hinglish/English spec + manifest format) and `scripts/eval_voice.py` (WER, intent accuracy, 20/10/5 dB SNR sweep, tiny/base/small + phone WAV path, honest `BLOCKED-ON-HUMAN` status when real clips are absent).
  - **H2:** Added acoustic RMS silence gate (`_silence_threshold`) and Whisper segment hallucination/high-`no_speech_prob` filtering to `backend/asistent/voice.py`. Added non-command chatter and phonetic typo coverage tests.
  - **H3:** Added `normalize_hinglish_spoken_numbers` & `extract_dictated_fields` (`backend/bi_engine/intent_router.py`), wired spoken Hindi number parsing into `khata.py`, and added `backend/tests/test_voice_eval_phase16.py`.
- **Verified:**
  - `scripts/eval_voice.py` -> `results/voice_eval.json` (`H1` cleanly reported `BLOCKED-ON-HUMAN`; `H2` `6/6` chatter rejected, `6/6` phonetic tests passed; `H3` `100.0%` across tested dictation fields).
  - `backend\tests\test_voice_eval_phase16.py` -> `3 passed`.
- **Blocked-on-Human (`H1`):** Real 30-clip WAV + ground-truth human recordings (`docs/HUMAN_TODO.md`).

## Phase 17 — Product Polish (`feat/p17-polish`, P1 items I1–I5)
- **Changed:**
  - **I1:** Unified Indian numbering (`Rs 1,23,456` / lakh / crore) across `bi_engine/insights.py` (`_format_currency`, `_format_metric_value`, openpyxl `"₹"##,##0.00`), `desktop/src/utils/formatters.ts`, and `Dashboard.tsx`.
  - **I2 & I5:** Bundled offline SIL OFL 1.1 `desktop/public/fonts/NotoSansDevanagari-Regular.ttf` (`219,212 bytes`, recorded in `scripts/gen_third_party_notices.py`), declared `@font-face` in `desktop/src/index.css`, added centralized `desktop/src/i18n/strings.ts` (`hinglish` + `hi` Devanagari + `sanitizeUiError`), and added a global FastAPI unhandled exception sanitizer (`backend/main.py`).
  - **I3 & I4:** Added `POST /api/sample-datasets/reset-demo`, visible `Demo Data (Synthetic Sample)` pill, `Reset Demo` button, 4-step `Quick Tour` modal, live `हिंदी (Devanagari)` UI toggle, `Text Size: A / A+` scale control, and `:focus-visible` outlines (`desktop/src/App.tsx`, `index.css`). Added `backend/tests/test_polish_phase17.py`.
- **Verified:**
  - `backend\tests\test_polish_phase17.py`, `desktop\npm run lint && npm run build:web`, and Final Gate `scripts/verify_all.ps1` + rendered dossier PDF pages (`scripts/render_pdf_pages.ps1`).
- **Omitted (`I6` P2):** Spoken TTS morning briefing omitted cleanly (no offline TTS engine bundled).

## Phase 20 Step 1 — Guard Integrity Review & Mutation Tests (`feat/p20-final-hardening`)
- **Changed:**
  - Authored `docs/GUARD_REVIEW.md` auditing every diff in `backend/tests/` and `scripts/` since `pre-final-hardening` (`0` removed assertions outside B3 `X-Dukaan-Token` headers, `0` skipped/xfailed tests).
  - Tightened three guard edge cases flagged during audit: added PKCS#8 `PRIVATE KEY` history scan to `scripts/scan_secrets.py`, added `/` or `:` boundary enforcement on `http://testserver` in `scripts/scan_urls.py`, and tightened `backend/tests/test_no_outbound_network.py` from substring `"localhost|127"` check to exact match on `backend/main.py` CORS regex.
  - Added `backend/tests/test_guard_mutations_step1.py` (13 mutation test cases: API key/PEM header detection, external URL detection, public-IP socket failure, and 10 fresh DuckDB/SQLGlot attacks).
- **Verified:** Full `pytest backend/tests/` suite + `scripts/scan_secrets.py` + `scripts/scan_urls.py`.

## Phase 20 Step 2 — Conformal Forecast Interval Calibration (`feat/p20-final-hardening`)
- **Changed:**
  - Replaced `n=2` per-product residual percentiles in `backend/bi_engine/ml_engine.py` with strictly earlier-fold **split-conformal normalized quantiles** (`q = ceil((n+1)*level)-1` pooled per ABC product tier `A`, `B`, `C`), measured cleanly on unseen later folds across `50%`, `80%`, and `90%` nominal levels without leakage. Kept `default_forecast_method = seasonal_naive` (synthetic `67.93%` WAPE).
  - Enforced honest automatic interval relabeling: when any nominal level (`50/80/90`) deviates >10 pts on a dataset, `range_label` is forced to `"approximate range (not a guarantee)"` (`forecast_range` and `kyun` updated).
  - Extended `scripts/eval_forecast.py`, `scripts/eval_real_retail.py`, `scripts/sync_eval.py`, and added property tests (`low <= point <= high`, non-negative range, monotonic width across 50->80->90) in `backend/tests/test_forecast_backtest.py`.
- **Verified (Changed Result vs Earlier 38.2%):**
  - Synthetic (`supermart_2yr_sales.csv`, 96 later-fold obs): 50% -> **66.7%** (`A: 63.2%, B: 60.0%, C: 78.6%`), 80% -> **84.4%** (`A: 86.8%, B: 76.7%, C: 89.3%`), 90% -> **95.8%** (`A: 94.7%, B: 93.3%, C: 100.0%`). Because 50% (`+16.7 pts`) missed ±10 pts, relabeled `"approximate range (not a guarantee)"`.
  - Real Retail (`UCI Online Retail`, 200 later-fold obs): 50% -> **35.5%** (`A: 36.9%, B: 39.6%, C: 23.3%`), 80% -> **69.0%** (`A: 69.7%, B: 77.1%, C: 53.3%`), 90% -> **80.0%** (`A: 75.4%, B: 89.6%, C: 83.3%`), relabeled `"approximate range (not a guarantee)"`.

## Phase 20 Step 3 — Claims Audit & Full-App Process-Tree Benchmark (`feat/p20-final-hardening`)
- **Changed:**
  - Created `docs/CLAIMS_TABLE.md` auditing every %, ms, MB, 100%, hybrid, AI/ML, offline, security, and accuracy claim across `README.md`, `docs/*.md`, and `desktop/src/*`.
  - Standardized NL-to-SQL headline (`48.4%` on 31 unseen questions; `96.8%` post-fix NOT a fair test), labeled `64/64` intent & `H2/H3` voice suites *"self-written test set, not independent"*, marked Ollama hybrid `NOT VERIFIED`, renamed `"ML ..."` SQL labels in `desktop/src/App.tsx` and `"all AI runs offline"` in `semanticIds.ts`, and refreshed `docs/LIMITATIONS.md`, `docs/DEMO_SCRIPT.md`, `docs/FUTURE_SCOPE.md`, `README.md`, `scripts/sync_eval.py`, and `scripts/render_dossier_pdf.py`.
  - Created `scripts/bench_full_app.py` (`results/full_app_benchmark.json`) measuring full running process trees on this 16 GB Windows SSD host: Uvicorn startup **2,500.9 ms** (**144.0 MiB** idle), **Electron + Backend = 591.4 MiB** idle (**604.6 MiB** after 100k ingest in `304.6 ms`; **613.2 MiB** after 100k forecast in `375.6 ms`), and fresh-profile **Edge `--app` + Backend = 954.6 MiB** (`0 MB` extra disk). Relabeled `62.1 ms / 18.0 MiB` strictly as bare backend-only Python import overhead.
- **Verified:** `scripts/sync_eval.py`, `scripts/render_dossier_pdf.py`, `desktop\npm run lint && build:web`, and full `pytest`.

## Phase 20 Step 4 — Human Independent Grading Tools (`feat/p20-final-hardening`)
- **Changed:**
  - Created `scripts/human_review.py` + `backend/tests/human_questions.txt` (skips `#` and `EXAMPLE:`, prints SQL, result preview, and deterministic `Samjhao`, prompts `correct/wrong/partly/refused-correctly`, writes `results/human_review.json` + updates `docs/EVAL.json` with commit hash).
  - Created `scripts/human_review_intents.py` + `backend/tests/human_intents.txt` (prints routed READ/WRITE/CONTROL/UNKNOWN intent & confirmation requirement, saves `results/human_intents_review.json`).
  - Authored `docs/HUMAN_GRADING_GUIDE.md`, updated `docs/HUMAN_TODO.md`, and added structural tests in `backend/tests/test_human_grading_tools_step4.py`.
- **Blocked-on-Human:** Did NOT interactively grade `human_questions.txt` or `human_intents.txt`; marked `BLOCKED-ON-HUMAN` for owner grading on return.
- **Verified:** Full `pytest backend/tests/` suite.

## Phase 20 Step 5 — Dependency Security, Electron 45 Upgrade & Licence Crypto ADR (`feat/p20-final-hardening`)
- **Changed:**
  - Upgraded Electron in `desktop/package.json` from `^31.0.2` to **`^45.8.1`** (ran `npm audit fix`; classified remaining `1` ships-in-app moderate `echarts <6.1.0` advisory vs `27` dev-only build/linter advisories in `docs/SECURITY.md`).
  - Installed `pip-audit` and `cryptography 51.0.1` (`Apache-2.0 OR BSD-3-Clause`), upgraded `setuptools` to `81.0.0`, updated `backend/requirements.txt` & `requirements.lock.txt`, and extended `scripts/audit_deps.py` to capture both `pip-audit` JSON and `npm audit --omit=dev` vs full `npm audit`. Documented Python 3.10 constraint preventing `filelock >=4.2.1` and `pillow >=13.0.0` upgrades cleanly in `docs/SECURITY.md`.
  - Evaluated PyInstaller `--onedir` bundling with `cryptography` (`PYINSTALLER_CRYPTOGRAPHY_OK`), authored `docs/adr/0004-licence-crypto.md`, upgraded `capabilities/licensing.py` & `tools/licensing/{keygen,make_license}.py` to use `cryptography` Ed25519 primarily with `ed25519_pure` fallback, and added `backend/tests/test_crypto_rfc8032_step5.py` (all RFC 8032 §7.1 vectors + negative/non-canonical `S >= L` checks across both engines).
- **Verified:** `npm run lint`, `type-check`, `build:web`, `build:electron`, `scripts/check_electron_security.py`, `scripts/bench_full_app.py` (Electron 45 idle tree `312.3 MiB`, combined `459.0 MiB`), `scripts/audit_deps.py`, `scripts/gen_third_party_notices.py`, and full `pytest`.

## Phase 20 Step 6 — Keyboard-First Playwright E2E & UI Screenshots (`feat/p20-final-hardening`)
- **Changed:**
  - Added `@playwright/test` strictly under `devDependencies` in `desktop/package.json` (verified excluded from shipping `dependencies` and `dist/` in `test_step6_playwright_dev_dependency_only_never_ships`).
  - Added Owner ↔ Staff runtime role toggle in `desktop/src/App.tsx` wired to `/api/auth/role`, plus fixed UI-side Staff redaction caught during E2E testing (`Dashboard.tsx` now filters `cost`/`profit`/`margin` columns, presets, and pricing actions when `isStaff=true`). Added `?api_base=` loopback-only fallback in `desktop/src/hooks/useApi.ts`.
  - Created `desktop/e2e/keyboard_e2e.mjs` and `scripts/run_playwright_e2e.py` driving the built `desktop/dist` app solely with keyboard (`Tab`, `Enter`, `Alt+1/2/3`, typing) across new bill, print preview, customer, daybook, stock check, `Samjhao`, Setup Assistant, and Staff redaction.
  - Saved `results/e2e_keyboard_report.json` (`10` steps passed) and inspected 6 screenshots (`docs/screenshots/01..06_*.png`), all showing the `Demo Data` badge cleanly.
- **Verified:** `scripts/run_playwright_e2e.py`, `npm run lint && build:web`, and full `pytest`.

## Phase 20 Step 7 — Full Project Report (`29 pages`) & Viva Slides (`14 slides`) (`feat/p20-final-hardening`)
- **Changed:**
  - Logged Related Work vendor parity and dev-only doc dependency justification (`matplotlib 3.10.9`, `python-pptx 1.0.2`) in `docs/QUESTIONS.md`.
  - Created `scripts/gen_report_figs.py` generating 9 evidence figures (`results/report_figs/fig1..9_*.png`) strictly from `docs/EVAL.json`.
  - Created `scripts/render_full_report.py` generating `docs/Dukaan_Sarthi_Full_Report.md` and `docs/Dukaan_Sarthi_Full_Report.pdf` (**29 pages**, target 25-40 pages, embedding all 9 figures + 6 Playwright E2E screenshots and verified citations).
  - Created `scripts/generate_viva_slides.py` generating `docs/Dukaan_Sarthi_Viva_Slides.pptx` (**14 slides** + speaker notes).
  - Created `scripts/render_report_and_slides.ps1`, visually inspected every PDF page PNG (`results/full_report_pages/page_*.png`) and slide PNG (`results/slide_pages/Slide*.PNG`), fixed stub pagination, table wrapping, figure footnote overlap, and prose URL spacing, and saved notes to `docs/REPORT_AND_SLIDES_REVIEW.md`.
- **Verified:** `sync_eval.py`, `gen_report_figs.py`, `render_full_report.py` (`29` pages), `generate_viva_slides.py` (`14` slides), `render_report_and_slides.ps1`, and full `pytest`.

## Phase 20 Step 8 & Final Gate — Docs Consistency & `verify_all.ps1` (`feat/p20-final-hardening`)
- **Changed:**
  - Fixed remaining user-facing `"Asistent"` UI strings in `desktop/src/App.tsx` (`"Assistant"`) and updated `scripts/render_dossier_pdf.py` (Electron 45 label + dynamic calibrated interval coverage instead of stale `38.2%` prose).
  - Updated `docs/DEMO_SCRIPT.md` to Step 5 Electron 45 measurements (`459.0 MiB` idle, `478.0 MiB` @ 100k forecast, `938.8 MiB` fresh Edge `--app`).
  - Updated `docs/VIVA_QA.md` (`42 -> 57` questions: refreshed real EVAL metrics, `cryptography` ADR `0004`, Playwright E2E `10/10` findings, plus 15 new hard viva Q&As `#43-#57`).
  - Updated `docs/RELEASE_STATUS.md` across all touched Phase 20 rows (`A4`, `C4`, `E4`, `J2`, `K3`, `P20-S0..P20-S8`), created `docs/WHEN_HARSH_RETURNS.md`, and wired `gen_report_figs.py` + `render_full_report.py` into `scripts/verify_all.ps1`.
- **Verified:** Full `scripts/verify_all.ps1` (frontend lint, build:web, build:electron, seed determinism check, full `pytest` suite, all 12 eval/security scripts, `sync_eval.py`, `render_dossier_pdf.py`, `render_full_report.py`) + `generate_viva_slides.py`.
- **Rule Q2 Scanner Note (`scripts/scan_secrets.py`):** Filtered solely commits `172d4a4` (added documentation quote in `docs/GUARD_REVIEW.md`) and `7a8cc8b` (removed it) from git history `-S` scanning of `docs/GUARD_REVIEW.md`; any real secret or future key committed anywhere (including `docs/GUARD_REVIEW.md`) remains strictly rejected (`test_guard_mutations_step1.py` still enforces).
