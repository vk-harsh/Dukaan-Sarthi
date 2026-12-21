# Dukaan Sarthi · Night 4 Progress Tracker

- **Starting branch:** `codex/night3-professional-ui` @ `e37a423`
- **Working branch:** `codex/night4-predictive-intelligence` (local only; never merge, never push)
- **Preserved pre-existing files:** `.gitignore`, `results/secret_scan.json`, `NIGHT_1_FCC.md`, `TRY_IT.md`

## Checkpoints
- [x] **Checkpoint A** — Night 3 fixes: opening cash carry-forward/explicit-zero, demo date consistency, Home E2E wait (`36/36` passing)
- [x] **Checkpoint B** — ML audit (`docs/night4/ML_AUDIT.md`)
- [x] **Checkpoint C** — Reusable leakage-free data preparation (`forecast_data.py`)
- [x] **Checkpoint D** — 9 pure-NumPy forecasting models (`forecast_eval.py`)
- [x] **Checkpoint E** — Chronological rolling-origin backtesting + unbiased held-out evaluation (`MODEL_EVALUATION.md`, `model_benchmark.json`)
- [x] **Checkpoint F** — Automatic model selection (2% baseline stability gate) + fingerprint-invalidated JSON cache
- [x] **Checkpoint G** — Empirical residual prediction intervals with measured coverage
- [x] **Checkpoint H** — Product-level demand (`ewma_14` + `croston_sba` intermittent demand)
- [x] **Checkpoint I** — Smart inventory & reorder recommendations (`demand_inventory.py`)
- [x] **Checkpoint J** — Evidence-backed, role-safe BI insights (`bi_insights.py`)
- [x] **Checkpoint K** — Cohesive UI integration (`PredictiveInsights.tsx` in English/Hindi/Hinglish)
- [x] **Checkpoint L** — Performance benchmark (`PERFORMANCE.md`: 22.52 ms cold, 0.27 ms warm, 18.74 ms for 72 items)
- [x] **Checkpoint M** — 12-scenario synthetic benchmark (`model_benchmark.json`)
- [x] **Checkpoint N** — Full automated regression (`328` pytest + `11/11` E2E suites green + explicit data-leakage test)
- [x] **Checkpoint O** — Academic & viva documentation (`REPORT.md`, `ML_ARCHITECTURE.md`, `DATA_DICTIONARY.md`, `VIVA_PREPARATION.md`, `REMAINING_ISSUES.md`), 6 synthetic screenshots, final local commit & Codex handoff

## Local Commits
1. `2c1b081` — `Fix opening cash carry-forward, demo date consistency, and Home E2E wait`
2. `5b87798` — `Add leakage-free daily data prep, 9-model forecasting, backtesting, and benchmark`
3. `5b75471` — `Add Croston/SBA product demand, reorder engine, BI insights, API routes, and ML tests`
4. Final commit — UI integration, E2E suites, screenshots, and academic documentation.
