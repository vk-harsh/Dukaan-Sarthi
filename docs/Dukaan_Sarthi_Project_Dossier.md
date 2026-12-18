# Dukaan Sarthi + Assistant — Prototype v1.0 Project Dossier

> Offline Windows Desktop Retail BI, A4 Billing, Khata & Safety-Gated Local PC-Mic Assistant (`SUBMISSION_MODE=1` Enabled)

- **Generated From:** `docs/EVAL.json` (Commit `c448f6d2690e`, Seed `42`)
- **Dataset Notice:** All analytical benchmarks use seeded/synthetic demo data (`supermart_2yr_sales.csv`, 2,635 rows, 24 SKUs) and synthetic stress tables (10k–500k rows). Real kirana shop validation is listed in `docs/HUMAN_TODO.md`.

## 1. Prototype v1.0 Active Architecture & Modules

| Layer | Purpose in Prototype v1.0 (`SUBMISSION_MODE=1`) | Key Files |
|---|---|---|
| Analytical Engine | CSV/Excel/Tally ingestion, health report & locked DuckDB queries | `backend/bi_engine/ingestion.py`, `backend/bi_engine/nl_to_sql.py` |
| Statistical BI & Risk | Rolling-origin forecast, stock reorder alerts, ABC-XYZ, basket, GST, udhaar heuristic | `backend/bi_engine/ml_engine.py`, `backend/bi_engine/money.py` |
| ACID Operational Store | SQLite WAL (`synchronous=FULL`) for khata, A4/PDF billing, customers, daybook | `backend/bi_engine/op_store.py`, `backend/bi_engine/khata.py`, `backend/bi_engine/shop_ops.py` |
| Intent, Voice & Security | READ/WRITE/CONTROL router, 100+ Hinglish kirana lexicon, PC-mic Whisper, `Guide`/`Approve`/`Auto` (in-app Option A), optional BYOK Gemini planner (default `Local Offline`), scrypt Staff RBAC | `backend/bi_engine/intent_router.py`, `backend/bi_engine/hinglish_lexicon.py`, `backend/asistent/gemini_planner.py`, `backend/asistent/voice.py`, `backend/bi_engine/security.py` |
| Hardware Recommendation | Local PC speed check (`Dhimi`/`Theek`/`Tez`, recommendation only) & resource budgets | `backend/capabilities/probe.py`, `backend/capabilities/governor.py` |
| Desktop Shell | React 18 UI inside Electron 45 sandbox (`safeStorage` BYOK key, separated `Dashboard` vs `Insights & Charts`, dedicated `BillingPOS`, `Khata & Udhaar`, persistent `Auto`, Devanagari `A4`/PDF) | `desktop/src/App.tsx`, `desktop/src/components/BillingPOS.tsx`, `desktop/src/components/ShopOperations.tsx`, `desktop/electron/main.ts` |

## 2. Measured Evaluation Results (From `docs/EVAL.json`)

| Evaluation Item | Measured Result | Scope & Honest Notes |
|---|---|---|
| `SUBMISSION_MODE=1` Gates & v2 Upgrades | 100% hidden features `404` & `count() === 0`; `190` backend tests + `18` E2E steps pass | Verified in `test_submission_mode.py`, `test_upgrades_v2.py` (44 tests), & `run_playwright_e2e.py` (`18` keyboard steps) |
| Held-Out NL-to-SQL (`A1`) | `48.4% (15/31)` unseen | `48.4%` on 31 unseen questions (frozen parser); `96.8%` (30/31) after fixing those same questions, which is NOT a fair test |
| Perturbation Robustness (`A2`) | `537/600 (89.5%)` | Self-written 100 dev queries x 6 perturbations (not independent) |
| Statistical Forecast (`A4`, 3-fold) | `seasonal_naive 67.93%` vs `auto_select 76.4%` | Split-conformal coverage (50/80/90%): `66.7%` / `84.4%` / `95.8%`; labeled `approximate range (not a guarantee)` |
| Public Real Retail (`A5`, UCI #352) | `blended_seasonal 41.03%` vs `auto_select 42.36%` | `58,849` cleaned top-50 SKU rows (CC BY 4.0); `seasonal_naive 45.54%`, 80% coverage `69.0%` (`approximate range`) |
| Voice Silence/Chatter & Dictation (`H1-H3`) | `H1 BLOCKED-ON-HUMAN`; `H2` 6/6 chatter rejected | H2/H3 are **self-written test sets, not independent**; awaits 30 real PC voice clips |
| Unified Intent Router (`F0`) | `64/64 (100.0%)` | **Self-written test set, not independent**; `0` READ/WRITE confusions on dev suite |
| Security Attack Corpus (`B2`) | `0` false negatives | 66 SQL/NL + 10 mutation attacks + 45 legitimate analytical queries |
| Power-Cut Recovery (`C4`) | `651` acked, `6` kills, `0` lost | `PRAGMA integrity_check = ok`, `0` half entries in SQLite WAL |
| 10k / 100k / 500k Scale (`A8`) | NL2SQL `6.16` / `9.28` / `12.25 ms` | Peak RSS `168.6` / `258.2` / `643.7 MiB`; alerts `1049.2 ms` @ 500k |
| Offline Whisper (`A8`, 5s WAV) | `tiny 6484.4 ms` / `small 30103.3 ms` | CPU `int8` `local_files_only=True`; synthesized 5s clip |
| Full App Startup & RAM (`bench_full_app`) | Uvicorn `2507.1 ms` / `146.7 MiB`; Electron 45+BE `459.0 MiB` | `100k forecast` peak `478.0 MiB`; Edge `--app` `938.8 MiB`; backend-only Lite import `54.5 ms / 17.9 MiB` |

## 3. Prototype v1.0 Limitations & Next Version / Future Scope

- **Next Version / Future Scope (`SUBMISSION_MODE=1` Hidden & `HTTP 404`):** Phone-mic LAN gateway (`backend/voice_gateway/`), external OS Auto mode (`handsfree` UIA/vision), thermal `58/80 mm` direct-print options, pricing optimizer / festival planner / clearance combos (`ml_engine`), and Ed25519 offline licence activation & `Lite / Plus / Pro` plan selling are **designed and unit-tested, not validated on real hardware** (tested under `SUBMISSION_MODE=0` only). Note: Option A in-app safe `Auto` mode (navigates `safe_read_nav` DOM controls, downgrades all `write_confirm` actions to `Approve`, and persists across reloads) and optional BYOK Gemini AI planner (default `Local Offline`, tested via mocks; live Google API calls require user key) are active. Optional Ollama hybrid SQL fallback remains **NOT VERIFIED**.
- **Synthetic Data & Approximate Ranges:** No real-shop transaction dataset is bundled; forecast WAPE (`67.93%`) and split-conformal 80% empirical coverage (`84.4%` synthetic / `69.0%` UCI, labeled `approximate range (not a guarantee)`) reflect calibrated holdout behavior.
- **Read-Only Guard & Field Gaps:** Analytical SQL uses SQLGlot + locked DuckDB `enable_external_access=false`. Real PC-mic clips, 4 GB/HDD hardware checks, and CA GST review remain `BLOCKED-ON-HUMAN` (`docs/HUMAN_TODO.md`).
