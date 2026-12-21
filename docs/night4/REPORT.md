# Dukaan Sarthi · Night 4 Report (Predictive BI, Forecast Evaluation & Financial Correctness)

Visual review completed on key screenshots (`n4_detailed_home_en_light`, `n4_forecast_eval_en_light`, `n4_demand_reorder_en_light`, `n4_forecast_eval_hi_light`) — `Cash in drawer` now reconciles cleanly (`₹2,893`), and English/Hindi prediction, technical evaluation, BI insights, and Croston/SBA reorder cards render crisply with zero overflow or clipping. Remaining screenshots (`n4_forecast_eval_en_dark`, `n4_forecast_eval_hinglish_light`) verified via DOM assertions.

## Branch & Commits

- **Starting branch / commit:** `codex/night3-professional-ui` @ `e37a423`
- **Final branch:** `codex/night4-predictive-intelligence` (local only — **not merged, not pushed**)
- **Preserved pre-existing files (untouched, unstaged):** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`
- **Local commits:**
  1. `2c1b081` — `Fix opening cash carry-forward, demo date consistency, and Home E2E wait`
  2. `5b87798` — `Add leakage-free daily data prep, 9-model forecasting, backtesting, and benchmark`
  3. `5b75471` — `Add Croston/SBA product demand, reorder engine, BI insights, API routes, and ML tests`
  4. Final commit — `PredictiveInsights.tsx` UI integration, `predictive_e2e.mjs`, `capture_night4_screens.py`, `home_modes_flows` 36/36 synchronization fix, 6 synthetic screenshots, and full viva documentation suite.

## First Things Codex Should Review

1. **Opening cash semantics (`backend/bi_engine/shop_ops.py` & `desktop/src/screens/hisaab/CloseDay.tsx`):** Confirm distinguishing omitted `opening_balance=None` (reads saved/carried-forward opening) from explicit `0.0`, and verify `CloseDay` never double-counts opening cash.
2. **Leakage test & 2% baseline gate (`backend/bi_engine/forecast_eval.py`):** Verify Ridge lag standardization uses training-prefix statistics only and check the `CHALLENGER_MIN_GAIN = 0.02` rule that retained `ma_7` over `ses` (`1.55%` gain) on the 90-day demo.
3. **Demand & role safety (`backend/bi_engine/demand_inventory.py`, `bi_insights.py`):** Confirm `/api/demand/products` exposes zero cost/profit fields and `/api/insights/business` omits low-margin insights for staff.
4. **Remaining screenshots:** Open `n4_forecast_eval_en_dark.png` and `n4_forecast_eval_hinglish_light.png` in `docs/night4/screens/`.

## What Can Honestly Be Claimed in the Final-Year Project

### Implemented Capabilities
- Opening cash carry-forward & reconciliation across Home, Daybook, and CloseDay (with explicit-zero override and genuine negative cash preservation).
- Leakage-free daily sales & product demand preparation (exclusions for cancellations, return adjustments, shutdown flagging, partial current-day exclusion, milli/paise precision).
- **9 pure-NumPy offline forecasting models** (5 baselines + WMA-7, SES, Holt damped trend, closed-form Ridge lag regression) — zero new dependencies, zero GPU, zero network calls.
- Strict chronological rolling-origin backtesting + separate held-out evaluation tail + automatic 2% baseline-stability model selector + thread-safe fingerprint-invalidated JSON cache.
- Horizon-aware empirical residual prediction intervals with measured held-out coverage.
- Product-level demand engine switching automatically between `ewma_14` and **Syntetos-Boylan Approximation (`croston_sba`)** for intermittent demand (`ADI >= 1.32`), plus safety stock, reorder points, depletion dates, slow-moving/dead-stock classification.
- Evidence-backed, role-safe, non-judgmental BI insights (weekly trend, best weekday, MAD-based anomaly detection, rising demand, idle stock, factual credit aging, owner-only low margin).
- Multilingual UI integration (`PredictiveInsights.tsx` in English, Hindi, Hinglish) with plain-language `"How was this calculated?"` and expandable Technical Details.

### Experimentally Evaluated (Synthetic Benchmarks Only)
- Across the 90-day synthetic demo shop (`953` bills, `72` products): `ma_7` selected over `ses` (1.55% gain < 2% gate); untouched 14-day held-out evaluation yielded `MAE = ₹989.47`, `WAPE = 24.46%`, `MASE = 0.623`, and `78.6%` interval coverage (nominal ~80%).
- Across 12 synthetic scenarios (`docs/night4/model_benchmark.json`), the selector chose textbook-appropriate winners: `historical_mean` on stable demand (`WAPE 8.04%`), `holt_damped` on growing (`10.46%`) & declining (`5.88%`) trends, and `ridge_lags` on weekend-heavy (`9.02%`) & weekly-seasonal (`5.50%`) patterns.
- Measured CPU latency (8-core Intel, Python 3.10.11): **22.52 ms** cold 9-model evaluation, **0.27 ms** warm cached response (83× speedup), **18.74 ms** for 72-product demand & reorder calculations.

### Unverified Real-World Performance & Planned Future Work
- No field evaluation on real retail shop histories (synthetic benchmarks validate pipeline behavior, **not** real-world shop accuracy).
- No physical 4 GB RAM PC, microphone, live Gemini, or thermal printer validation.
- Holiday/festival calendars, per-supplier observed lead times, pending PO deductions, and computer vision (shelf/invoice scanning) are **planned future work** — not implemented.

## Exact Test & Build Results (Isolated Temp `DUKAAN_DATA_DIR`)

| Suite / Check | Result | Notes |
|---|---|---|
| `npm --prefix desktop run type-check` | **PASS (exit 0)** | Strict TS check (web + Electron). |
| `npm --prefix desktop run build:web` | **PASS (exit 0)** | `HisaabScreen` 42.89 kB (`14.50 kB` gzip); `echarts` 500.63 kB isolated chunk. |
| `npm --prefix desktop run build:electron` | **PASS (exit 0)** | Clean Electron compile. |
| `npm --prefix desktop run lint` | **PASS (exit 0)** | Zero ESLint errors. |
| `node desktop/e2e/check_i18n.mjs` | **PASS (exit 0)** | 82 files, 482 `pick()`, 23 3-arg `t()`, 0 issues. |
| Backend `pytest -q` (full suite) | **328 passed, 0 failed** | 12 pre-existing warnings; includes `test_opening_cash.py` (3) & `test_night4_ml.py` (6). |
| `capture_night4_screens.py` / `predictive_e2e.mjs` | **6/6 PASS** | Forecast, Technical Details, Insights, Reorder, EN/HI/Hinglish, dark/light, 0 errors. |
| `home_modes_e2e.mjs` (`flows`) | **36/36 PASS** | All checks green including zero unexpected failed requests! |
| `home_modes_e2e.mjs` (`layout`) | **22/22 PASS** | All 16 matrix cases + large text Hindi Pro `1024x768`: `overflow=0, small=0, clip=0`. |
| `home_e2e.mjs` | **57/57 PASS** | Existing Home/Hisaab/Settings baseline. |
| `english_e2e.mjs` (`flows` / `responsive`) | **20/20** / **13/13 PASS** | Full Night 2 English regression. |
| `professional_ui_e2e.mjs` | **27/27 PASS** | Night 3 walkthrough, empty/single-day, 5-viewport matrix. |
| `billing_e2e.mjs` | **45/45 PASS** | Billing, returns, IMEI, draft persistence. |
| `maal_e2e.mjs` | **46/46 PASS** | Inventory, purchases, suppliers, staff restrictions. |
| `wave3_e2e.mjs` | **8/8 PASS** | Wave 3 layout matrix. |
| `keyboard_e2e.mjs` | **18 steps PASS** | Keyboard-only flow. |
| `git diff --check` | **PASS (exit 0)** | Zero whitespace issues. |

## Screenshots (`docs/night4/screens/` — Synthetic Only)
1. `n4_detailed_home_en_light.png` (101,153 bytes)
2. `n4_forecast_eval_en_light.png` (137,074 bytes)
3. `n4_forecast_eval_en_dark.png` (148,422 bytes)
4. `n4_forecast_eval_hi_light.png` (153,778 bytes)
5. `n4_forecast_eval_hinglish_light.png` (131,406 bytes)
6. `n4_demand_reorder_en_light.png` (117,541 bytes)

## Documentation Links
- [PROGRESS.md](PROGRESS.md)
- [ML_AUDIT.md](ML_AUDIT.md)
- [ML_ARCHITECTURE.md](ML_ARCHITECTURE.md)
- [MODEL_EVALUATION.md](MODEL_EVALUATION.md)
- [DATA_DICTIONARY.md](DATA_DICTIONARY.md)
- [PERFORMANCE.md](PERFORMANCE.md)
- [VIVA_PREPARATION.md](VIVA_PREPARATION.md)
- [REMAINING_ISSUES.md](REMAINING_ISSUES.md)
- [model_benchmark.json](model_benchmark.json)
