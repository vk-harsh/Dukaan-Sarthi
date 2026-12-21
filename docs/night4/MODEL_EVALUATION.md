# Dukaan Sarthi · Night 4 Model Evaluation (Synthetic Benchmark)

> [!IMPORTANT]
> **All results below were measured strictly on synthetic datasets.** They demonstrate algorithm behavior, leakage-free backtesting, and relative baseline performance — they must **not** be presented as validated real-world shop accuracy.

Machine-readable output: [`model_benchmark.json`](model_benchmark.json) (reproducible via `python backend/scripts/benchmark_forecasts.py`).

## Evaluation Methodology
- **Strict chronological rolling-origin backtesting** (zero random splitting).
- At every origin `t`, each model receives only `sales[:t]` and predicts `horizon = 7` days ahead.
- When `len(sales) >= 42` days, the final `min(14, max(7, n // 5))` days are held out completely untouched from model selection and reported separately as `evaluation_set = "held_out"`.
- **Stability selection rule:** A non-baseline challenger (`wma_7`, `ses`, `holt_damped`, `ridge_lags`) is selected only if its rolling-origin MAE beats the best baseline by **≥ 2%**. Otherwise the simpler baseline is retained.
- Metrics: `MAE`, `RMSE`, `WAPE` (`null` if sum of actuals = 0), `Bias` (`mean(pred − actual)`), `MASE` (scaled against in-sample lag-7 naive error). We never display `100 - WAPE`.

## 90-Day Synthetic Demo Shop Comparison (`Sarthi General Store (Demo)`, 953 Bills)

Selection split: 6 rolling origins (`38` observations); Held-out tail: `14` days (`evaluation_set = "held_out"`).

| Model | Baseline? | Selection MAE (₹) | RMSE (₹) | WAPE (%) | Bias (₹) | MASE | Runtime (ms) | Outcome |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `last_value` | Yes | 1,380.87 | 1,659.06 | 37.77% | −614.71 | 0.612 | 0.06 | Rejected |
| `historical_mean` | Yes | 900.71 | 1,100.72 | 24.63% | +588.14 | 0.399 | 0.08 | Rejected |
| **`ma_7`** | **Yes** | **808.87** | **986.46** | **22.12%** | **+65.70** | **0.359** | **0.08** | **Selected (baseline rule)** |
| `seasonal_naive_7` | Yes | 1,060.21 | 1,315.90 | 29.00% | +113.21 | 0.470 | 0.07 | Rejected |
| `level_weekday_existing` | Yes | 872.97 | 1,043.63 | 23.88% | +328.47 | 0.387 | 0.98 | Rejected |
| `wma_7` | No | 811.93 | 1,012.05 | 22.21% | −119.15 | 0.360 | 0.09 | Rejected |
| `ses` | No | 796.32 | 986.33 | 21.78% | −105.50 | 0.353 | 0.39 | Rejected (only 1.55% better than `ma_7`, below 2% gate!) |
| `holt_damped` | No | 1,123.89 | 1,397.08 | 30.74% | −465.48 | 0.498 | 1.75 | Rejected |
| `ridge_lags` | No | 954.25 | 1,169.92 | 26.10% | +306.99 | 0.423 | 16.71 | Rejected |

**Unbiased 14-day held-out evaluation of selected `ma_7`:**
- `MAE = ₹989.47`, `RMSE = ₹1,321.32`, `WAPE = 24.46%`, `Bias = −₹609.43`, `MASE = 0.623`
- **Measured interval coverage:** `78.6%` (nominal ~`80%` residual quantile interval!)

> Notice how honestly the 2% stability gate works: `ses` scored `₹796.32` vs `ma_7`'s `₹808.87` (`1.55%` gain), so the selector retained the simpler, more interpretable baseline `ma_7`.

## Multi-Scenario Synthetic Benchmark (Unbiased Held-Out Tail)

| Scenario | Days | Selected Model | Held-Out MAE (₹) | Held-Out WAPE (%) | Held-Out Coverage (%) | Runtime (ms) |
|---|---:|---|---:|---:|---:|---:|
| `stable_daily` | 90 | `historical_mean` | 274.51 | 8.04% | 78.6% | 22.07 |
| `growing_demand` | 90 | `holt_damped` | 407.00 | 10.46% | 57.1% | 21.77 |
| `declining_demand` | 90 | `holt_damped` | 227.58 | 5.88% | 85.7% | 22.70 |
| `weekend_heavy` | 90 | `ridge_lags` | 311.74 | 9.02% | 92.9% | 25.55 |
| `weekly_seasonality` | 90 | `ridge_lags` | 235.97 | 5.50% | 92.9% | 26.18 |
| `intermittent_demand` | 90 | `wma_7` | 946.47 | 87.70% | 57.1% | 20.83 |

*(Full 12-scenario output including `sudden_spike`, `temporary_closure`, `stockout_period`, `new_shop_short`, `high_returns`, and `seasonal_180_365` is stored in [`model_benchmark.json`](model_benchmark.json).)*

## Algorithms Considered & Rejected
- **TensorFlow / PyTorch / LSTM / Transformers:** Rejected — excessive RAM/disk footprint, GPU unnecessary, poor data efficiency for 14–90 day single-shop series, and harder to explain in a shopkeeper UI or viva.
- **Random Forest / Gradient Boosting (`scikit-learn`):** Rejected as external dependency — requires adding `scikit-learn`/`scipy` to the offline Windows installer and performs poorly at extrapolating linear trends compared to `holt_damped` and `ridge_lags`.
