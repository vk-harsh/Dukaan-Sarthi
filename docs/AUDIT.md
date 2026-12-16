# Dukaan Sarthi + Assistant — System Audit (Step 0)

**Baseline Test Suite:** `.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short`
- **Result:** `43 passed, 1 warning in 80.62s` (`test_api_and_skills.py`: 4, `test_bi_engine.py`: 31, `test_ml_engine.py`: 8).

---

## 1. Feature-to-File Map

| Feature | Backend | Frontend | Tests |
|---|---|---|---|
| Data Ingestion (CSV/XLSX/Tally -> DuckDB) | `backend/bi_engine/ingestion.py`, `backend/main.py` | `desktop/src/hooks/useApi.ts`, `Dashboard.tsx` | `test_bi_engine.py`, `test_api_and_skills.py` |
| NL-to-SQL + SQLGlot Read-Only Guard | `backend/bi_engine/nl_to_sql.py`, `backend/main.py` | `desktop/src/App.tsx`, `Dashboard.tsx` | `test_bi_engine.py`, `test_ml_engine.py` |
| Insights, ECharts & Exports (CSV/XLSX/PDF) | `backend/bi_engine/insights.py`, `backend/main.py` | `desktop/src/components/Dashboard/Dashboard.tsx` | `test_bi_engine.py`, `test_api_and_skills.py` |
| Seasonal Forecasting, Alerts, Pricing, Festivals, Clearance, ABC-XYZ, Basket, GST | `backend/bi_engine/ml_engine.py`, `backend/main.py` | `desktop/src/hooks/useApi.ts`, `App.tsx`, `Dashboard.tsx` | `test_ml_engine.py` |
| Voice STT (Faster-Whisper) + Fast-Path Intents | `backend/asistent/voice.py`, `backend/main.py` | `desktop/src/components/AsistentPanel/AsistentPanel.tsx`, `App.tsx` | `test_bi_engine.py` |
| Copilot Routing, Privacy Router, Approval Gate, Human Takeover | `backend/asistent/router.py`, `privacy_router.py`, `safety.py`, `uia_driver.py`, `vision_driver.py` | `desktop/electron/main.ts`, `input-hooks.ts`, `SkydiveOverlay.tsx` | `test_bi_engine.py`, `test_api_and_skills.py` |

---

## 2. Claims in `.md` Files Without Code Evidence (or Unmeasured)

1. **`5 ms` query latency claim** (`Dukaan_Sarthi_Project_Dossier.md`, `main.py` hardcoded `"execution_ms": 5` / `4` for ML routes):
   - *Reality:* `main.py` hardcodes `"execution_ms": 5` or `4` on ML routes instead of measuring actual wall-clock time; no benchmark script exists under `scripts/` yet.
2. **`60M+ Indian MSMEs/kiranas` market claim** (`Dukaan_Sarthi_Project_Dossier.md`):
   - *Reality:* Uncited market figure. Must be cited with an authoritative source or removed.
3. **`ML forecasting` / `On-Device ML Engine` wording** (`Dukaan_Sarthi_Project_Dossier.md`, `ml_engine.py`):
   - *Reality:* `forecast_monthly_demand` is a deterministic statistical heuristic (blending prior-year seasonal average, recent 3-month average, and slope), not a trained ML model, and has zero backtesting / WAPE evaluation yet.
4. **Tier-1 `<200ms` / Tier-2 `<400ms` / `99% reliable` claims** (`PROJECT_BLUEPRINT.md`):
   - *Reality:* Aspirational targets from the build blueprint, not measured benchmarks.
5. **Naming inconsistency (`Asistent` vs `Assistant`)**:
   - *Reality:* Codebase directories (`backend/asistent/`, `AsistentPanel.tsx`), docs (`README.md`, `BUILD_PROGRESS.md`, `PROJECT_BLUEPRINT.md`), and UI text use `"Asistent"`.
6. **Sample datasets labeled without `"Demo data"` caveat**:
   - *Reality:* `supermart_2yr_sales.csv` (2,635 rows, 24 SKUs) and other `sample_data/` CSVs/XLSX are synthetic demo datasets, not clearly labeled `"Demo data"` in the UI/docs.
7. **Voice Khata billing, supplier bill OCR, CA GSTR-1 export**:
   - *Reality:* Listed under Vision/Roadmap in the dossier; not yet implemented (Voice Khata is planned for Phase 6).

---

## 3. Risks & Gaps Identified

1. **MRP & Cost-Price Safety Gap (`ml_engine.py` `suggest_pricing`):**
   - `suggest_pricing` does not check an `mrp` column (could suggest a price above legal MRP in India) and does not use `cost_price` / enforce a minimum margin floor when recommending discounts.
2. **Import Data Health Check Missing (`ingestion.py`):**
   - `DataIngestionSkill` cleans currency and dates but does not report duplicate rows, negative stock, missing prices, or unparseable dates to the user.
3. **Explainability Gap (`nl_to_sql.py`, `ml_engine.py`):**
   - `_describe_sql_intent` uses regex on SQL strings rather than SQLGlot AST traversal; no `Samjhao` endpoint or `"Kyun?"` breakdown on every alert/forecast/pricing suggestion.
4. **NL-to-SQL Accuracy Unknown:**
   - No 100-question evaluation dataset (`tests/nl2sql_eval.jsonl`) or `scripts/eval_nl2sql.py`; no user-editable product alias file (`cheeni`/`chini`/`sugar`).
5. **Forecast Accuracy & Reorder Formula Unverified:**
   - No train/test time split backtest, no WAPE comparison against seasonal naive / 3-month moving average baselines, no prediction interval (quantiles), and no configurable lead-time + safety-stock reorder formula.
6. **Auto Mode & DuckDB Reliability Gaps:**
   - No target-app allowlist or max-steps cap in `Auto` (`handsfree`) mode; no automated DuckDB backup/restore; no staff PIN hiding cost/profit.
7. **Unknowns:**
   - Exact Windows `pywinauto` / `pynput` behavior in live packaged `.exe` without `DUKAAN_DISABLE_OS_HOOKS=1` is **unknown** in headless test runs.
   - Local Ollama model availability on the target evaluation machine is **unknown** at audit time (offline fallback is active when Ollama is not running).
