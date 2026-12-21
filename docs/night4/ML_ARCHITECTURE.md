# Dukaan Sarthi · Night 4 ML Architecture

```mermaid
flowchart LR
    SQLite[(SQLite Operational Store<br/>bills, bill_items, returns, closures)] --> Prep[forecast_data.py<br/>Net sales, exclusions, shutdown flags]
    Prep --> FP[Data Fingerprint<br/>bill/return/close signature]
    Prep --> Eval[forecast_eval.py<br/>9 pure-NumPy models<br/>Rolling-origin backtest]
    Eval --> Select[Unbiased Model Selector<br/>Holdout split + 2% baseline gate]
    Select --> Cache[ForecastCache<br/>Thread-safe RAM + JSON metadata]
    FP --> Cache
    Prep --> Demand[demand_inventory.py<br/>EWMA vs Croston/SBA<br/>Safety stock & ROP]
    Prep --> BI[bi_insights.py<br/>Trends, MAD anomalies,<br/>owner-only margins]
    Cache --> API[FastAPI /api/forecast/evaluate]
    Demand --> API2[FastAPI /api/demand/products]
    BI --> API3[FastAPI /api/insights/business]
    API --> UI[PredictiveInsights.tsx<br/>en / hi / hinglish]
    API2 --> UI
    API3 --> UI
```

## Core Design Principles
1. **Strict causality:** Every model at origin `t` sees only `sales[:t]`. Ridge lag features are standardized using training-prefix mean/std only (zero future leakage).
2. **Baseline-first selection:** 5 simple baselines compete fairly against 4 challengers (`wma_7`, `ses`, `holt_damped`, `ridge_lags`). Challengers must improve rolling-origin MAE by ≥ 2% to replace a simpler baseline.
3. **Unbiased evaluation:** When ≥ 42 days exist, the final tail (`7–14` days) is held out completely untouched from model selection.
4. **Honest uncertainty:** Residual intervals use empirical quantiles (`TAIL = 0.09`, nominal ~80%) from out-of-sample backtest errors, with measured coverage reported.
5. **Intermittent demand:** Products with Average Demand Interval `ADI >= 1.32` switch automatically from EWMA to Syntetos-Boylan Approximation (`croston_sba`).
6. **Role safety:** Owner-only profit/margin insights are gated server-side (`include_profit = role == "owner"`). `/api/demand/products` never returns `cost_price` or `profit`.
7. **Safe persistence:** Only plain JSON evaluation metadata is persisted (`cache/forecast_meta.json`). No `pickle` or untrusted binary artifacts.
