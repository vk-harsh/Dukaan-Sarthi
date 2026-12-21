# Dukaan Sarthi · Night 4 ML & Analytics Audit

## Existing Modules Audited

| Module | Purpose | Current Algorithm | Min History | Horizon | Limitations Identified |
|---|---|---|---|---|---|
| `backend/bi_engine/sales_forecast.py` | Daily shop-wide sales forecast (`GET /api/forecast/sales`) | Exponentially weighted weekday pattern × damped level (`LEVEL_HALF_LIFE=10`, `WEEKDAY_HALF_LIFE=28`, spike cap `3×` median, shutdown dropping) | `7` non-zero days (`<14` flagged low-confidence) | `7` days (API supports `days`) | Single fixed model (no comparison against baselines or automatic selection per shop); no persisted evaluation metadata (`MAE`, `RMSE`, `WAPE`, `bias`); no horizon-specific residual intervals; no `1/7/14/30`-day structured summary. |
| `backend/bi_engine/inventory.py` | Stock status & reorder qty (`GET /api/stock/status`) | Trailing 30-day average daily sales divided by active on-shelf days (excludes stockout gaps via `_empty_shelf_gaps`), `REORDER_COVER_DAYS=21`, `LOW_STOCK_DAYS=7` | `7` days (`<14` low-confidence) | `21` days cover | Uses flat mean velocity regardless of trend or intermittency (no Croston/SBA for lumpy/sporadic items); no safety stock from demand variability; no configurable lead time assumption; no expected depletion date. |
| `backend/bi_engine/ml_engine.py` | DuckDB analytical ML (legacy imported CSV tables) | Monthly seasonality, dynamic pricing heuristics, ABC-XYZ segmentation, overdue flags | Multi-month CSV | Monthly | Operates on imported DuckDB tables rather than live SQLite shop transactions; no rolling-origin backtesting or leakage guarantees. |
| `backend/bi_engine/home_summary.py` | Home & Hisaab totals (`GET /api/home`, `GET /api/hisaab`) | Exact SQLite integer-paise aggregations + DuckDB `shop_sales` view | `0+` days | `1..366` days | Previously omitted stored/carried-forward opening cash in `daybook_summary()` (**fixed in Checkpoint A**). |
| `backend/bi_engine/today.py` | "Today's Tasks" recommendation rules | Heuristic priority list (`restock`, `collect`, `count_stock`, `slow_stock`, `add_cost`, `close_day`, `backup`, `setup`) | `0+` days | Today | Useful operational reminders, but lacks statistical trend/anomaly/margin/weekday-peak business insights. |

## Installed Offline Compute Environment
- Python `3.10.11` (64-bit Windows)
- `numpy 2.2.6`, `pandas 2.3.3`
- `scikit-learn`, `scipy`, `statsmodels`: **not installed** (intentionally not added — all candidate models, Ridge regression, Holt trend smoothing, Croston/SBA, and residual quantiles run deterministically in pure `numpy` with zero extra footprint and sub-millisecond CPU inference).

## What Needs Building in Night 4
1. **Reliable daily data preparation pipeline** (`forecast_data.py`): net sales, gross sales, bill count, average bill value, returns, zero-sales/closure flags, partial current day exclusion, fractional product quantities, stockout awareness.
2. **Candidate sales forecasting suite + rolling-origin backtester** (`forecast_eval.py`): 5 mandatory baselines + WMA, SES, Holt damped trend, and L2-regularized Ridge regression (closed-form `np.linalg.solve` with strict lag-only features!).
3. **Unbiased chronological evaluation & automatic model selection**: separate selection window vs held-out test window where history permits; prefer simpler baseline unless challenger beats it meaningfully; safe JSON metadata cache invalidated on transaction changes.
4. **Horizon-aware empirical residual intervals** with measured coverage tracking.
5. **Product-level demand & smart inventory/reorder engine** (`demand_inventory.py`): regular vs Croston/SBA intermittent demand, lead-time-aware reorder point, variability-based safety stock, depletion date estimate, slow-moving / dead-stock candidates, demand trend flags.
6. **Evidence-backed Business Intelligence insights** (`bi_insights.py`): role-safe, non-judgmental, deduplicated insights with exact evidence, date range, action links, and honest limitations.
7. **Minimal, cohesive UI integration** in Detailed Home, Reports, and Inventory (`How was this calculated?` + expandable Technical Details in English, Hindi, Hinglish).
