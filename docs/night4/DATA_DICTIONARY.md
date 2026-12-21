# Dukaan Sarthi · Night 4 Data Dictionary

## Daily Sales Series (`forecast_data.prepare_daily_sales`)
| Field | Type | Definition |
|---|---|---|
| `business_date` | `YYYY-MM-DD` | Local Indian business date |
| `weekday` | `int (0–6)` | `0 = Monday`, `6 = Sunday` |
| `is_weekend` | `bool` | `True` for Saturday/Sunday |
| `bills` | `int` | Non-cancelled completed bill count |
| `gross_sales` | `float (₹)` | `SUM(total_paise) / 100` |
| `returns_total` | `float (₹)` | `SUM(returned_paise) / 100` |
| `net_sales` | `float (₹)` | `SUM(total_paise - returned_paise) / 100` (negative values preserved) |
| `avg_bill` | `float (₹)` | `net_sales / bills` (`0.0` if `bills == 0`) |
| `is_zero_sales` | `bool` | `bills == 0` |
| `is_closed_day` | `bool` | Marked closed in `daybook_closures` |
| `is_partial_today` | `bool` | Current unclosed day (excluded from training by default) |
| `in_shutdown` | `bool` | Part of a `>= 14`-day contiguous zero-sales stretch |

## Forecast Evaluation Response (`GET /api/forecast/evaluate`)
| Field | Definition |
|---|---|
| `selected_model` | Identifier of chosen model (`ma_7`, `ridge_lags`, `holt_damped`, etc.) |
| `selection_reason` | Plain explanation of why model/baseline was chosen |
| `evaluation` | Unbiased held-out metrics (`mae`, `rmse`, `wape`, `bias`, `mase`, `n_obs`, `n_windows`) |
| `interval_coverage_pct` | Empirical % of held-out actuals inside the residual interval |
| `baseline_comparison` | Best simple baseline name, MAE, and WAPE |
| `tomorrow` / `days[]` | `{business_date, expected, low, high}` in ₹ |
| `candidates[]` | Full comparison table across all evaluated candidates |

## Product Demand Item (`GET /api/demand/products`)
| Field | Definition |
|---|---|
| `demand_pattern` | `regular` (`ADI < 1.32`), `intermittent` (`ADI >= 1.32`), `insufficient`, `none` |
| `method` | `ewma_14`, `croston_sba`, `simple_mean_fallback`, or `none` |
| `estimated_daily_demand` | Expected units/day (float, milli precision preserved) |
| `safety_stock` | `1.28 * sigma_daily * sqrt(lead_time_days)` |
| `reorder_point` | `max(ceil(daily_demand * lead_time + safety_stock), configured_reorder_level)` |
| `suggested_order_qty` | Units to reach `lead_time + cover_days` (rounded to `0.5` for kg/ltr, `1` for discrete units) |
| `expected_depletion_date` | Approximate ISO date stock reaches zero at current demand rate |
| `is_slow_moving` / `is_dead_stock_candidate` | Tracked positive stock idle `30–59` / `60+` days |
