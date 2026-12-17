# Dukaan Sarthi + Assistant — Project Dossier

> Offline Windows Desktop Retail BI, Accounting, Billing & Safety-Gated Assistant for Indian Kirana Stores

- **Generated From:** `docs/EVAL.json` (Commit `97fe64f778ce`, Seed `42`)
- **Dataset Notice:** All analytical benchmarks use seeded/synthetic demo data (`supermart_2yr_sales.csv`, 2,635 rows, 24 SKUs) and synthetic stress tables (10k–500k rows). Real kirana shop validation is listed in `docs/HUMAN_TODO.md`.

## 1. Architecture & Key Modules

| Layer | Purpose | Key Files |
|---|---|---|
| Analytical Engine | CSV/Excel/Tally ingestion & isolated DuckDB queries | `backend/bi_engine/ingestion.py`, `backend/bi_engine/nl_to_sql.py` |
| Statistical Forecasting & BI | Rolling-origin backtest, alerts, MRP-capped pricing, udhaar heuristic | `backend/bi_engine/ml_engine.py`, `backend/bi_engine/money.py` |
| ACID Operational Store | SQLite WAL (`synchronous=FULL`) for khata, billing, customers, daybook | `backend/bi_engine/op_store.py`, `backend/bi_engine/khata.py`, `backend/bi_engine/shop_ops.py` |
| Unified Intent & Security | READ/WRITE/CONTROL/UNKNOWN router, scrypt RBAC, PII log redaction | `backend/bi_engine/intent_router.py`, `backend/bi_engine/security.py` |
| Hardware Profiles & Licence | Probe `S`/`M`/`L` (`Dhimi`/`Theek`/`Tez`), pure `effective_features`, Ed25519 | `backend/capabilities/probe.py`, `backend/capabilities/profiles.py`, `backend/capabilities/licensing.py` |
| Isolated Phone Mic Gateway | RFC1918 HTTPS QR pairing, 1-device lock, `1 MiB`/`15s` fuzz-safe cap | `backend/voice_gateway/gateway.py`, `backend/voice_gateway/tls_cert.py`, `backend/voice_gateway/qr_svg.py` |
| Desktop Shell | Shared React 18 UI (`Lite` browser `--app` or `Pro` Electron 31 sandbox, Devanagari OFL font) | `desktop/src/App.tsx`, `desktop/src/components/ShopOperations.tsx`, `desktop/electron/main.ts` |

## 2. Product Plans & Hardware Profiles

| Tier / Profile | Hardware Thresholds (Available RAM) | Recommended Plan | Shell & Voice Model |
|---|---|---|---|
| `S` (`Dhimi`) | `<=4 GB` RAM or `<2.5 GB` free or `<=2` cores or `HDD` | **Lite** | Browser `--app`, NO voice models loaded (`0 MB` extra) |
| `M` (`Theek`) | `>=6 GB` RAM and `>=2.5 GB` available, `4+` cores | **Plus** | Browser `--app`, lazy Whisper `tiny` (`643.7 MiB` RSS) |
| `L` (`Tez`) | `>=14 GB` RAM and `>=4.5 GB` available, `SSD` | **Pro** | Electron 31, optional Whisper `small` (`1142.3 MiB` RSS) |

## 3. Measured Evaluation Results (From `docs/EVAL.json`)

| Evaluation Item | Measured Result | Scope & Honest Notes |
|---|---|---|
| Held-Out NL-to-SQL (`A1`, frozen) | `15/31 (48.4%)` | Independent pandas oracle before parser edits; post-fix `30/31 (96.8%)` (no longer held-out) |
| Perturbation Robustness (`A2`) | `532/600 (88.7%)` | 600 seeded casing/spacing/filler/typo/roman perturbations |
| Ollama Hybrid SQL (`A3`) | `NOT VERIFIED` | Ollama service absent locally; rule-based offline parser active |
| Statistical Forecast (`A4`, 3-fold) | `seasonal_naive 67.93%` vs `auto_select 76.4%` | `blended 75.0%`, `croston_sba 118.04%`, `ma3 126.27%`; default set to `seasonal_naive` |
| Public Real Retail (`A5`, UCI #352) | `blended_seasonal 41.03%` vs `auto_select 42.36%` | `58,849` cleaned top-50 SKU rows (CC BY 4.0); `seasonal_naive 45.54%` (UK online transactions, not kirana POS) |
| Voice Silence/Chatter & Dictation (`H1-H3`) | `H1 BLOCKED-ON-HUMAN`; `H2` 6/6 chatter rejected | Silence RMS gate + spoken Hinglish number/mobile dictation `100%` across 8 test cases; awaits 30 human clips |
| Unified Intent Router (`F0`) | `64/64 (100.0%)` | `0` READ/WRITE confusions across 64 Hinglish/English cases |
| Security Attack Corpus (`B2`) | `0` false negatives | 66 SQL/NL injection probes + 45 legitimate analytical queries |
| Power-Cut Recovery (`C4`) | `696` acked, `6` kills, `0` lost | `PRAGMA integrity_check = ok`, `0` half entries in SQLite WAL |
| 10k / 100k / 500k Scale (`A8`) | NL2SQL `6.16` / `9.28` / `12.25 ms` | Peak RSS `168.6` / `258.2` / `643.7 MiB`; alerts `1049.2 ms` @ 500k |
| Offline Whisper (`A8`, 5s WAV) | `tiny 6484.4 ms` / `small 30103.3 ms` | CPU `int8` `local_files_only=True`; `base` not cached locally |
| Lite Resource Governor (`E6`) | Startup `62.1 ms`, Idle CPU `0.0%` | `17.9 MiB` RSS, `0` heavy speech/torch imports in fresh Lite process |

## 4. Explicit Limitations & Safety Boundaries

- **Synthetic Data:** No real-shop transaction dataset is bundled; forecast WAPE (`67.93%`) and empirical `38.2%` 80%-interval coverage reflect synthetic noise structure.
- **Statistical Forecasting (Not Deep ML):** Predictions use `seasonal_naive`, `moving_avg_3m`, `blended_seasonal`, and `croston_sba` heuristic selectors; series under 12 months carry an explicit low-confidence tag.
- **Read-Only NL-to-SQL & Confirmation Gates:** Natural-language analytics are restricted by SQLGlot + DuckDB `enable_external_access=false`. Writes (khata, customers, daybook, bills) require typed confirmation APIs and log append-only audit trails.
- **Auto Mode & Phone Mic Limits:** Experimental Auto mode is OFF by default (`403` via voice alone) and capped to allowlisted window/process pairs. Real hardware mic/printer/Android/iPhone/4GB-HDD field tests remain `BLOCKED-ON-HUMAN` (`docs/HUMAN_TODO.md`).
