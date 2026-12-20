# Dukaan Sarthi + Assistant — Complete Project Reference (`PROJECT.md`)

[Wave 3 verification](docs/WAVE3.md) covers 296 backend tests and the browser and desktop checks.
See [Home](docs/screenshots/home_1024.png), [Khata](docs/screenshots/khata_1024.png),
[Maal](docs/screenshots/maal_stock_1024.png) and [Hisaab](docs/screenshots/hisaab_1024.png).


> **Branch:** `v2` (`SUBMISSION_MODE=1` enabled by default)  
> **Evaluated Snapshot:** [`docs/EVAL.json`](docs/EVAL.json) (commit `c448f6d2690e`, timestamp `2026-12-17T19:10:50Z`, Python `3.10.11`, DuckDB `1.5.6`, Node `v26.13.0`, Electron `45.8.1`)  
> **Note:** [`PROJECT_BLUEPRINT.md`](PROJECT_BLUEPRINT.md) was the initial Phase 0 build prompt; this `PROJECT.md` documents the **actual implemented, verified system** across backend, desktop shell, data stores, security, evaluations, packaging, and scope gates.

---

## 1. Project Identity, Problem Statement & Design Philosophy

**Dukaan Sarthi + Assistant** is an offline-first Windows desktop application combining **Business Intelligence (BI)**, **keyboard-first shop accounting & GST billing**, and a **safety-gated Hinglish/English voice & guide assistant** built specifically for Indian *kirana* and neighbourhood retail counters.

### Problems Solved
1. **Unstable Internet & Customer Privacy:** Small shops suffer frequent Wi-Fi drops and do not want customer phone numbers, *udhaar* (credit) ledgers, or profit margins stored on external cloud servers. By default every active workflow runs **offline on the PC**. The only exception is the optional Gemini AI mode (Owner opt-in, own API key), described in section 5.1.
2. **Language & BI Jargon Barrier:** Shopkeepers naturally ask questions in Hinglish (*"pichle mahine sabse zyada kya bika"*, *"jinka stock kam hai unki list dikhao"*) rather than writing SQL or interpreting raw ERP tables.
3. **Low-End Hardware & Power Cuts:** Counter PCs frequently run 4–8 GB RAM with mechanical drives and experience abrupt AC power cuts. The system separates crash-safe `SQLite WAL (synchronous=FULL)` transactional writes from read-only `DuckDB` analytics and includes a local PC Speed Check (`Dhimi / Theek / Tez`).
4. **LLM / AI Hallucination & SQL Risks:** Sending shop tables to unguarded prompts risks destructive SQL (`DROP TABLE`, DuckDB file reads) or invented rationales. Dukaan Sarthi enforces a strict **SQLGlot AST read-only firewall** and builds every explanation deterministically from code and AST nodes.
5. **Owner vs. Counter Staff Confidentiality:** Owners let staff bill customers and log cash entries while blocking staff access to wholesale `cost_price`, margin percentages, net profit, bill cancellations, and daybook closures.

---

## 2. Prototype v1.0 (`SUBMISSION_MODE=1`) vs. Next Version / Future Scope

On the `submission` branch, `SUBMISSION_MODE=1` is enabled by default in [`backend/main.py`](backend/main.py) (`is_submission_mode()`) and mirrored in the React frontend. **No source code was deleted**; instead, features not yet validated on physical shop hardware are hidden in the UI and return **`HTTP 404`** from FastAPI (`backend/tests/test_submission_mode.py`).

| Domain | Prototype v1.0 (`SUBMISSION_MODE=1` Active) | Next Version / Future Scope (`HTTP 404` & Hidden in UI) |
| :--- | :--- | :--- |
| **BI & NL-to-SQL** | Offline rule Hinglish/English NL-to-SQL, SQLGlot AST guard, **Samjhao** AST breakdown, `"did you mean"`, CSV/Excel/Tally ingest + health report | Optional **Ollama / hybrid SQL fallback** (`NOT VERIFIED` — no live Ollama daemon evaluated); `/api/privacy/local-mode`, `/api/ollama/status`, `/api/nl2sql/hybrid` return `404` |
| **Voice & Copilot** | **Local PC-microphone** (`Faster-Whisper`, push-to-talk), **Guide**, **Approve** & **in-app Auto** modes (Auto needs an explicit UI confirmation and runs only safe in-app navigation; writes still ask for approval), opt-in `"Sarthi"` wake word, optional **Gemini AI (BYOK)** for commands the offline rules do not understand, RMS silence gate, hallucination filter, Hinglish/Hindi/English normalization | **Phone-mic LAN gateway** (`/api/phone-mic/*`) & **external desktop automation (UIA / Vision)** (`/uia`, `/vision`, `/takeover/*`, `/action-log`) — *designed and unit-tested, not validated on real hardware* |
| **Forecasting & Analytics** | Statistical demand forecasting (rolling-origin WAPE + `approximate range (not a guarantee)`), stock/reorder/overdue alerts with `Kyun?`, ABC-XYZ segments, Market Basket pairs, GST slab summary, Udhaar heuristic risk & `wa.me` drafts | **Pricing optimizer, Festival planner & Clearance combos** (`/api/ml/pricing/*`, `/api/pricing/adjust`, `/api/ml/festivals/*`, `/api/ml/clearance/*`) — *designed and unit-tested, not validated on real hardware* |
| **Billing, Khata & Daybook** | Sequential financial-year **A4 (`210mm`)** GST bills, Print Preview, Save PDF, immutable audit/cancel/`DUPLICATE` reprint, Customers + spoken Indian mobile parser, Khata Debit/Credit + single-step Undo, Daybook + day close variance | **Thermal `58 mm` & `80 mm` direct-print options** (`layout=58mm`/`80mm` return `404`) — *designed and unit-tested, not validated on real hardware* |
| **Setup, Profiles & Security** | **Setup Assistant PC Speed Check (`Dhimi / Theek / Tez`, labeled `"Recommendation only"`)**, offline Support Report `.zip` (zero customer PII), Owner/Staff salted `scrypt` RBAC, automatic backups & clock sanity | **Ed25519 Offline Licence Activation & Commercial `Lite/Plus/Pro` Plan Selling** (`/api/license/activate` returns `404`) — *designed and unit-tested, not validated on real hardware* |

---

## 3. System Architecture & Technology Stack

### High-Level Architecture
1. **Desktop Presentation Layer ([`desktop/`](desktop/)):** Electron `45.8.1` (`contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, strict CSP) wrapping a React 18 + TypeScript + Tailwind CSS SPA bundled 100% offline with Apache ECharts and `NotoSansDevanagari-Regular.ttf` (`SIL OFL 1.1`). All UI-to-backend calls target `http://127.0.0.1:<port>` exclusively with an ephemeral random `X-Dukaan-Token` and verified `Origin`/`Host`.
2. **Application & Routing Layer ([`backend/main.py`](backend/main.py)):** FastAPI + Uvicorn hosting the REST API, WebSocket `/ws`, 10 modular agent skills ([`backend/skills/__init__.py`](backend/skills/__init__.py)), unified F0 command router (`READ` / `WRITE` / `CONTROL` / `UNKNOWN`), and Owner/Staff session enforcement.
3. **Analytical Engine ([`backend/bi_engine/`](backend/bi_engine/)):** DuckDB `1.5.6` executing strictly validated read-only `SELECT` aggregations over ingested CSV/Excel/Tally tables inside a locked session (`enable_external_access=false`, `allow_unsigned_extensions=false`, `lock_configuration=true`, interruptible timeout).
4. **Operational Accounting Engine (`op_store.py`, `khata.py`, `shop_ops.py`):** Python stdlib `sqlite3` configured with `PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;`, storing all money amounts as **integer *paise*** (`Rs. 1 = 100 paise`) to prevent floating-point rounding drift.
5. **Local Speech & Hardware Capability Layer (`asistent/voice.py`, `capabilities/`):** Lazy-loaded `Faster-Whisper` (`int8` CPU, `local_files_only=True`), Windows hardware prober (`probe.py`), and `ResourceGovernor` (`governor.py`).

### Repository Structure

```text
dukaan-sarthi/
├── backend/
│   ├── main.py                       # FastAPI server, SUBMISSION_MODE=1 gates, RBAC, REST & /ws
│   ├── requirements.txt / .lock.txt  # Pinned runtime & audit dependencies (incl. cryptography)
│   ├── asistent/                     # Voice STT (Faster-Whisper), Safety, Privacy Router & gated UIA/Vision
│   │   ├── voice.py                  # RMS silence gate, hallucination filter, Hinglish/Hindi fast-paths
│   │   ├── router.py / safety.py     # Guide/Approve/in-app Auto gate (+ external-app allowlist for Next Version)
│   │   ├── gemini_planner.py         # Optional BYOK Gemini intent planner (off by default)
│   │   └── privacy_router.py / uia_driver.py / vision_driver.py
│   ├── bi_engine/
│   │   ├── ingestion.py              # CSV/XLSX/Tally cleaner, import health report, restricted DuckDB exec
│   │   ├── nl_to_sql.py              # Rule-based Hinglish/English NL-to-SQL + SQLGlot AST guard + Samjhao
│   │   ├── insights.py               # KPI summary, charts, Indian INR formatting, PDF/Excel/CSV export
│   │   ├── ml_engine.py              # Forecasting, split-conformal intervals, alerts/Kyun?, ABC-XYZ, basket, GST, udhaar (+ gated pricing/festivals/clearance)
│   │   ├── intent_router.py          # Unified F0 READ/WRITE/CONTROL/UNKNOWN router & Hinglish number parser
│   │   ├── money.py                  # Exact integer-paise Decimal arithmetic & GST inclusive/exclusive math
│   │   ├── op_store.py / khata.py    # SQLite WAL engine, idempotent Khata debit/credit, latest-only Undo
│   │   ├── shop_ops.py               # Customers, Daybook & closures, sequential FY bills, A4 print/PDF
│   │   ├── security.py               # SessionAuthManager (salted scrypt PIN, lockout), Staff redaction, PII log filter
│   │   └── backup.py                 # SHA-256 verified backups, pen-drive export & corruption-safe restore
│   ├── capabilities/                 # probe.py, profiles.py, governor.py, licensing.py, ed25519_pure.py
│   ├── config/                       # hardware_profiles.json, plans.json, product_aliases.json, lead_times.json, perf_budget.json
│   ├── sample_data/                  # Synthetic fixtures: supermart_2yr_sales.csv (2,635 rows, 24 SKUs), supermart_large_sales.csv, general_store_sales.csv, tally_export.csv, sales_data.csv, inventory.xlsx
│   ├── voice_gateway/                # Phase 15 LAN phone-mic service (HTTP 404 when SUBMISSION_MODE=1)
│   └── tests/                        # 34 pytest files (296 tests) + JSONL eval & attack corpora
├── desktop/
│   ├── electron/                     # main.ts, preload.ts, input-hooks.ts
│   ├── e2e/keyboard_e2e.mjs          # Playwright keyboard-only E2E + SUBMISSION_MODE=1 hidden-DOM checks
│   └── src/
│       ├── App.tsx                   # Glassmorphism shell (Light default / Dark), Role toggle, Guide/Approve host
│       ├── components/
│       ├── screens/khata/KhataScreen.tsx   # Customers, balances, repayments and daybook
│       │   ├── Dashboard/Dashboard.tsx     # Analytics, Alerts + Kyun?, Samjhao, Forecast, Segments, Basket, GST, Udhaar
│       │   ├── BillingPOS.tsx              # Counter and locally saved bill draft
│       │   ├── SetupAssistant.tsx          # PC Speed Check (recommendation only), language/voice & Support Report
│       │   ├── AsistentPanel/AsistentPanel.tsx # Docked Copilot, Guide/Approve/Auto tabs, Voice Mic Orb
│       │   └── SkydiveOverlay/SkydiveOverlay.tsx # Transparent SVG spotlight & approval bar overlay
│       ├── hooks/                    # useApi.ts, useOverlay.ts
│       ├── i18n/strings.ts           # Hinglish & Devanagari Hindi UI strings + friendly error sanitizer
│       ├── registry/semanticIds.ts   # Typed `data-agent-id` registry for in-app Guide spotlights
│       └── utils/formatters.ts       # `en-IN` INR formatting (`Rs 1,23,456.78`) & safe helpers
├── packaging/                        # build.ps1, pyinstaller.spec (--onedir), electron-builder.yml
├── scripts/                          # 35 evaluation, security scan, benchmark, grading, figure & PDF/PPTX scripts
├── tools/licensing/                  # Offline Ed25519 keygen & make_license utilities (Next Version)
└── docs/                             # ADR 0001-0004, EVAL.json/.md, VIVA_QA.md, CLAIMS_TABLE.md, SECURITY.md, HUMAN_TODO.md, etc.
```

---

## 4. Dual-Store Data Model & Schemas

### A. Analytical Store (`DuckDB`, Read-Only for Queries)
Uploaded `.csv` / `.xlsx` / Tally spreadsheets (or bundled synthetic demo fixtures like `supermart_2yr_sales.csv` with `2,635` rows across `24` SKUs) are cleaned by [`ingestion.py`](backend/bi_engine/ingestion.py) (handling UTF-8 BOM, `cp1252`, ragged header rows, currency symbols, Indian thousands separators, Excel serial dates, and `DD/MM/YYYY` parsing) and surfaced alongside a non-fatal **Import Health Report** (duplicate invoices, negative stock, missing prices, invalid dates).

### B. Operational Store (`SQLite WAL`, `synchronous=FULL`, Integer Paise)
| File | Table | Responsibility & Invariants |
| :--- | :--- | :--- |
| `op_store.py` | `khata_entries` | Customer debit/credit entries; integer `amount_paise`; `UNIQUE idempotency_key` preventing double-clicks; unit normalization (`kg/g/dozen/pkt`); `is_undone` flag |
| `op_store.py` | `khata_audit_log` | Append-only audit trail (`COMMIT`, `UNDO`, `CLOCK_WARNING`, `MIGRATE`) |
| `op_store.py` | `app_meta` | Persistent `last_seen_epoch` (clock rollback detection), `owner_switches`, `setup_state` |
| `op_store.py` | `schema_migrations` | Versioned migration tracking (`v0 -> v2` pre-migration auto-backup & tested rollback) |
| `shop_ops.py` | `customers` | Customer master (`name`, validated 10-digit `6-9` mobile, `credit_limit_paise`, fuzzy dedup, soft delete) |
| `shop_ops.py` | `daybook_entries` | Cash/UPI/Bank inflows & expenses (`direction`, `amount_paise`, `mode`, `category`), written atomically with khata udhaar payments |
| `shop_ops.py` | `daybook_closures` | Opening + In - Out == Closing cash reconciliation; reopening requires audited reason |
| `shop_ops.py` | `bill_sequences` | Concurrency-safe `BEGIN IMMEDIATE` sequential financial-year invoice counter (`DS-YYZZ-NNNNN`) |
| `shop_ops.py` | `bills` | Immutable confirmed GST invoices (Tax Invoice vs. Bill of Supply assumption, `taxable_paise`, `cgst_paise`, `sgst_paise`, `is_cancelled`, `print_count` -> `DUPLICATE`) |

---

### C. Connected Core (branch `v2`)
One bill or purchase updates stock, khata, daybook and supplier dues in a single SQLite transaction (`shop_ops.py`,
`inventory.py`, `purchases.py`). Real bills are mirrored into DuckDB as `shop_sales` and `shop_stock` (`live_analytics.py`),
so charts and questions work without importing a file. Field names and rules: [`docs/CONTRACT.md`](docs/CONTRACT.md).

## 5. Core Feature Modules (Active in Prototype v1.0)

### 5.1 Unified Command & Voice Pipeline (`F0`)
- All typed queries (`Quick Command` / Copilot chat) and PC-microphone voice clips (`Faster-Whisper` lazy-loaded on press, or after the opt-in `"Sarthi"` wake word) route through [`intent_router.py`](backend/bi_engine/intent_router.py) into `READ`, `WRITE`, `CONTROL`, or `UNKNOWN`.
- Any `WRITE` intent (*"Sharma ji ko 2 kilo chini udhaar likh do"*, *"500 rupaye chai kharch"*) constructs an **expiring confirmation draft** (`120s` TTL) requiring explicit click/Enter confirmation before SQLite commit.
- Voice protection in [`voice.py`](backend/asistent/voice.py) applies an acoustic RMS silence gate, YouTube/low-speech Whisper hallucination filtering, Hinglish phonetic normalization, and Indian spoken-number parsing (*"nau aath saat ... double nine"* -> 10-digit mobile).

- **Optional Gemini AI (BYOK, off by default):** only when the Owner turns it on and the offline router returns `UNKNOWN`, [`gemini_planner.py`](backend/asistent/gemini_planner.py) sends the command text plus table and column names (never row values) to Google Gemini. The command text itself can contain a customer name or amount. Replies are checked against a screen-target allowlist and the user's role, writes always need confirmation, and any network, key or JSON error falls back to the offline reply. Tests fake the HTTP layer; a live Gemini call is `NOT VERIFIED`.

### 5.2 Hinglish NL-to-SQL, SQLGlot Firewall & `Samjhao`
- [`nl_to_sql.py`](backend/bi_engine/nl_to_sql.py) uses rule templates, user-editable [`product_aliases.json`](backend/config/product_aliases.json), and fuzzy matching, returning `"did you mean"` annotations when interpreting fuzzy terms.
- **SQLGlot AST Firewall + Restricted DuckDB:** Rejects multiple statements, CTE writes, comments hiding mutations, `PRAGMA`/`ATTACH`/`COPY`/`EXPORT`/`INSTALL`/`LOAD`, and DuckDB file/network readers (`read_csv`, `read_text`, `glob`, quoted paths in `FROM`). Queries run under `enable_external_access=false`, `lock_configuration=true`, catalog allowlists, row `LIMIT` clamping, and interruptible timeouts.
- **`Samjhao` Explainability (`POST /api/explain`):** Traverses the validated SQLGlot AST node-by-node (`FROM`, `WHERE`, `GROUP BY`, `ORDER BY`, `LIMIT`) to output deterministic Hinglish and English explanations—zero generative prose.

### 5.3 Statistical BI, Forecasting & `Kyun?` Alerts (`ml_engine.py`)
- **Forecasting & Intervals:** Evaluates `seasonal_naive`, `moving_avg_3m`, `blended_seasonal`, and `croston_sba` via leak-free rolling-origin validation. Because simple **`seasonal_naive` (`67.93%` WAPE)** beat nested `auto_select` (`76.4%`), `seasonal_naive` stays default. Series `<12` months display `low_confidence`, and split-conformal ABC-tier intervals display **`approximate range (not a guarantee)`**.
- **Proactive Alerts & `Kyun?`:** Flags out-of-stock/low-stock SKUs with lead-time + safety-stock reorder quantities, overdue *udhaar* buckets (`0-15`, `15-30`, `30+` days) + 30-day cash-in estimate + polite non-threatening `wa.me` links (manual click only, never auto-sent). Each card carries an exact numeric `Kyun?` sentence.
- **Analytics Suite:** ABC-XYZ inventory segmentation, Market Basket association pairs, GST slab tax breakdown, and Indian numbering (`Rs 1,23,456.78`, Lakhs/Crores).

### 5.4 Keyboard-First POS Operations & UI Experience
- Shortcuts (`Ctrl+K` quick command, `Alt+1` Billing, `Alt+2` Customers, `Alt+3` Daybook, `Tab`/`Enter` traversal) operate every core flow without a mouse.
- UI ships with a **Light Glassmorphism** theme by default (plus Dark Glass toggle), **Devanagari UI toggle (`हिंदी`)**, global **Text Size (`A` / `A+`)**, visible **`Demo Data (Synthetic Sample)`** badge, `Reset Demo`, and 4-step **Quick Tour**.

---

## 6. FastAPI Endpoint Inventory ([`backend/main.py`](backend/main.py))

### Prototype v1.0 Active Endpoints (`SUBMISSION_MODE=1`)
- **System & Capabilities:** `GET /health`, `GET /api/skills`, `GET /api/privacy/status`, `GET /api/system/capabilities` (`recommendation_only: true`), `POST /api/system/setup` (*Owner*), `GET /api/system/support-report` (PII-free zip), `GET /api/system/clock-check`, `POST /api/backup` / `GET /api/backups` / `POST /api/restore` (*Owner*), `POST /api/auth/role`, `GET /api/auth/role`.
- **Ingest & BI Queries:** `POST /api/ingest`, `POST /api/ingest/upload`, `GET /api/sample-datasets`, `POST /api/sample-datasets/load`, `POST /api/sample-datasets/reset-demo`, `GET /api/tables`, `GET /api/tables/{table_name}/schema`, `POST /api/nl2sql`, `POST /api/query`, `POST /api/explain`, `POST /api/insights`, `GET /api/exports/{filename}`.
- **Statistical Modules:** `GET /api/ml/alerts/{table_name}`, `POST /api/ml/forecast`, `GET /api/ml/segments/{table_name}`, `GET /api/ml/basket/{table_name}`, `GET /api/ml/gst/{table_name}`, `GET /api/ml/udhaar/{table_name}`.
- **Dashboard & AI Switch:** `GET /api/dashboard/summary`, `GET/POST /api/ai/config` (*Owner* to change), `GET /api/intent/commands`.
- **Shop Operations:** `POST /api/intent/route`, `GET/POST /api/shop/profile`, `POST /api/khata/parse|commit|undo`, `GET /api/khata/entries`, `POST/GET/DELETE /api/customers*`, `POST/GET /api/daybook/*`, `GET /api/bills`, `GET /api/bills/catalog`, `POST /api/bills/draft|commit`, `POST /api/bills/{invoice_no}/cancel` (*Owner*), `GET /api/bills/{invoice_no}/print` (`A4` active; `58mm`/`80mm` -> `404`), `POST /api/bill/preview-html`.
- **Copilot & PC Voice:** `WS /ws`, `POST /api/asistent/chat`, `POST /api/asistent/guide`, `POST /api/asistent/voice` (PC mic), `GET/POST /api/asistent/mode` (`guide`/`approve`/`handsfree`; `auto` is an alias of `handsfree`, which returns `403` unless confirmed from the UI), `POST /api/asistent/wake|wake-spot` (opt-in), `POST/GET /api/asistent/approval*`.

### Gated Endpoints (`HTTP 404` under `SUBMISSION_MODE=1`, Next Version Only)
- `GET/POST /api/phone-mic/*` (`status`, `start`, `disconnect`, `stop`)
- `POST /api/asistent/uia`, `GET /api/asistent/uia/windows`, `POST /api/asistent/vision`, `GET /api/asistent/action-log`, `GET/POST /api/asistent/takeover/*`
- `POST /api/privacy/local-mode`, `GET /api/ollama/status`, `POST /api/nl2sql/hybrid`
- `GET /api/bills/{invoice_no}/print?layout=58mm|80mm`
- `GET /api/ml/pricing/{table_name}`, `POST /api/pricing/adjust`, `GET /api/ml/festivals/{table_name}`, `GET /api/ml/clearance/{table_name}`
- `POST /api/license/activate`

---

## 7. Security, Privacy & Integrity Guarantees

| Control Layer | Implementation & Verification |
| :--- | :--- |
| **Localhost & Browser Isolation** | API binds to `127.0.0.1` only; validates constant-time `X-Dukaan-Token` & `Origin`/`Host` (`test_b3`). Electron `45.8.1` enforces `contextIsolation=true`, `nodeIntegration=false`, `sandbox=true`, strict CSP, `window.open` denied, `openExternal` restricted to `https://wa.me` (`check_electron_security.py`: `8/8`). |
| **SQL & DuckDB Hardening** | SQLGlot AST guard + DuckDB `enable_external_access=false`, `lock_configuration=true` + schema allowlist (`0/70` false negatives across 60-case `attack_corpus.jsonl` + 10 Step 1 mutation attacks). Prompts send schema metadata only—never row values (`test_b5`). |
| **RBAC & PIN Security** | `SessionAuthManager` hashes PINs with salted `hashlib.scrypt` (`5`-try lockout). Staff sessions get `403` on cost/profit queries, bill cancel, day close/reopen, backups, and setup; `redact_sensitive_fields()` + Dashboard filters strip cost/profit fields (`test_b4`, E2E verified). |
| **XSS, PII & Network Isolation** | HTML bills/reports escape strings via `html.escape(..., quote=True)` (`test_b8`). `PIIRedactingFilter` masks phones/amounts/PINs (`test_b7`). `test_no_outbound_network.py` fails on any external IP dial in the default `Local Offline` mode (`test_d1`); `scan_urls.py` finds `0` external CDNs/fonts; `scan_secrets.py` reports `clean: true` (`232` tracked files). |
| **Guard Mutation Self-Tests** | `test_guard_mutations_step1.py` verifies scanners fail on planted API keys, PKCS#8 PEMs, external URLs, `8.8.8.8` socket attempts, and 10 SQL attacks ([`docs/GUARD_REVIEW.md`](docs/GUARD_REVIEW.md)). |
| **Dependency Audit Posture** | Locked via `requirements.lock.txt` & `package-lock.json`. `npm audit --omit=dev` shows `1` moderate (`echarts < 6.1.0`; `28` total incl. devDependencies). `pip-audit` shows `3` packages (`filelock 4.1.0` & `pillow 12.3.0` remediation releases require `Python >= 3.11`; `setuptools` is `81.0.0`, documented in [`docs/SECURITY.md`](docs/SECURITY.md)). |

---

## 8. Verified Quantitative Results ([`docs/EVAL.json`](docs/EVAL.json))

| Evaluation Suite | Measured Outcome | Honest Context & Source |
| :--- | :--- | :--- |
| **NL-to-SQL Held-Out (`A1`)** | **`48.4%` (`15/31`) unseen; `96.8%` (`30/31`) post-fix** | Frozen parser (`789abde`) vs. independent oracle; post-fix re-run on same 31 questions is **NOT a fair test** (`nl2sql_heldout.json`). |
| **NL-to-SQL Perturbations (`A2`)** | **`89.5%` (`537/600`) identical outputs** | Seed `42` perturbations across self-written 100 dev queries (`nl2sql_perturbation.json`). |
| **Intent Router (`F0`) & Voice (`H2/H3`)** | Intent `64/64` (`100.0%`); Chatter `6/6`; Dictation `100%` | **Self-written test sets, not independent**; real 30-clip shop audio (`H1`) & 20 human prompts remain `BLOCKED-ON-HUMAN`. |
| **Forecast Backtest (`A4`, Synthetic 24 SKUs)** | `seasonal_naive 67.93%` vs `auto_select 76.4%` WAPE | Rolling 3 folds; simple baseline won so `seasonal_naive` stays default (`forecast_backtest.json`). |
| **Public Retail Check (`A5`, UCI #352)** | `blended_seasonal 41.03%` vs `seasonal_naive 45.54%` WAPE | `58,849` cleaned top-50 SKU rows (`CC BY 4.0`, `real_retail_backtest.json`). |
| **Split-Conformal Coverage (Synthetic / UCI)** | 50/80/90%: Synthetic `66.7%` / `84.4%` / `95.8%`; UCI 80%: `69.0%` | Labeled **`approximate range (not a guarantee)`** due to >10pt variance across tiers (`test_forecast_backtest.py`). |
| **Scale Latency (`A8`, 10k / 100k / 500k)** | Median SQL: `6.16` / `9.28` / `12.25 ms` (p95 `34.08 ms` @ 500k) | `500k` cold ingest `3016.1 ms`, alerts `1049.2 ms`, peak RSS `643.7 MiB` (`perf_scale.json`). |
| **Full-App Memory & Startup (`bench_full_app`)** | Electron 45 + BE idle **`459.0 MiB`** (`478.0 MiB` @ 100k forecast) | Uvicorn `2507.1 ms` / `146.7 MiB`; fresh Edge `--app` + BE `938.8 MiB`; backend Lite import overhead **`54.5 ms / 17.9 MiB` [backend only]**. |
| **Low-End Simulation (`lowend_sim.ps1`)** | 2-yr ingest `172.9 ms`; NL2SQL median `6.97 ms` | Simulated `2` cores / `BelowNormal` / `1.5 GB` cap; real 4 GB/HDD PC is `BLOCKED-ON-HUMAN`. |
| **Power-Cut Simulation (`powercut_test.py`)** | **`6/6` SIGKILL cycles pass (`750` acked / `756` DB, `0` missing)** | SQLite `WAL` (`FULL`), `PRAGMA integrity_check = ok`, `0` half entries. |
| **Automated Tests & Keyboard E2E** | **`296 passed` (`pytest`) + `18/18` Playwright keyboard steps** | Proves `SUBMISSION_MODE=1` returns `404` on hidden routes & `count() === 0` in UI DOM (`test_submission_mode.py`, `e2e_keyboard_report.json`). |

---

## 9. Build, Packaging, Scripts & Documentation Map

- **Packaging ([`packaging/`](packaging/)):** [`pyinstaller.spec`](packaging/pyinstaller.spec) compiles `--onedir` `dukaan-backend.exe` (bundling `cryptography`, excluding temp unpack overhead on HDDs); [`electron-builder.yml`](packaging/electron-builder.yml) & [`build.ps1`](packaging/build.ps1) package Windows builds storing runtime state cleanly under `%APPDATA%` with single-instance lock, free-port binding, and crash restart prompts.
- **ADRs ([`docs/adr/`](docs/adr/)):**
  - `0001-operational-store-sqlite.md`: Why SQLite WAL handles writes while DuckDB handles analytical reads.
  - `0002-shell-selection.md`: Electron vs. Edge `--app` trade-offs (`258 MB` disk vs. silent print & fresh-profile RAM).
  - `0003-phone-mic.md`: Next-Version LAN P-256 TLS phone-mic spike & threat model.
  - `0004-licence-crypto.md`: Adopting `cryptography` OpenSSL Ed25519 + canonical-`S` fallback cleanly bundled in PyInstaller.
- **Human Verification & Operations Guides:** [`docs/HUMAN_TODO.md`](docs/HUMAN_TODO.md), [`docs/MANUAL_TEST_CHECKLIST.md`](docs/MANUAL_TEST_CHECKLIST.md), [`docs/HUMAN_GRADING_GUIDE.md`](docs/HUMAN_GRADING_GUIDE.md), [`docs/VOICE_RECORDING_GUIDE.md`](docs/VOICE_RECORDING_GUIDE.md), [`docs/SELLER_GUIDE.md`](docs/SELLER_GUIDE.md), [`docs/WHEN_HARSH_RETURNS.md`](docs/WHEN_HARSH_RETURNS.md), and [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

---

## 10. Known Limitations & `BLOCKED-ON-HUMAN` Items

1. **Synthetic Primary Datasets:** No real kirana POS ledger is bundled; real-shop evaluation requires [`scripts/human_review.py`](scripts/human_review.py), [`scripts/human_review_intents.py`](scripts/human_review_intents.py), and 30 real voice clips in [`scripts/eval_voice.py`](scripts/eval_voice.py).
2. **Real Counter Hardware (`BLOCKED-ON-HUMAN`):** Testing on an actual `4 GB RAM / HDD` Windows PC, physical AC power loss, CMOS clock rollback, physical thermal printers, and live Android/iOS phone-mic TLS pairing await human execution.
3. **Commercial, Legal & Code Signing (`BLOCKED-ON-HUMAN`):** Setting commercial plan prices/EULA, obtaining Chartered Accountant sign-off on GST invoices, and EV/OV Authenticode code signing (to eliminate Windows SmartScreen warnings) remain human responsibilities.
4. **Python 3.10 Dependency Ceiling:** Updating `filelock` (`>=4.2.1`) and `pillow` (`>=13.0.0`) past `pip-audit` advisories requires migrating the Python runtime from `3.10.11` to `3.11+`.
