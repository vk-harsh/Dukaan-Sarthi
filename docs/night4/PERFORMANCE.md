# Dukaan Sarthi · Night 4 Performance Benchmark

All timings were measured offline on CPU only (no GPU) with `numpy 2.2.6` and `pandas 2.3.3` inside the repository venv.

## Measured Hardware
- **OS:** `Windows-10-10.0.26300-SP0` (64-bit)
- **CPU:** `Intel64 Family 6 Model 165 Stepping 2, GenuineIntel` (`8` logical cores)
- **Python:** `3.10.11`

## Measured Runtime (`Sarthi General Store (Demo)`, 953 Bills, 72 Products, 90 Days)

| Operation | Measured Time | Notes |
|---|---:|---|
| 90-day SQLite demo seed (`seed_demo_shop.py`) | `2,589.1 ms` | Full transactional writes + DuckDB rebuild |
| Daily sales data preparation (`prepare_daily_sales`) | `2.24 ms` | SQLite aggregation -> 89 completed days |
| **Cold** 9-model evaluation + selection + holdout (`GET /api/forecast/evaluate`) | **`22.52 ms`** | Includes Ridge regression + rolling backtest |
| **Warm** fingerprint-cached forecast response | **`0.27 ms`** | **83× speedup**, invalidated on any bill/return/cancel/close |
| Product demand + Croston/SBA + reorder across **72 items** | **`18.74 ms`** | Vectorized pure NumPy/Python, zero per-product ML fits |

## Scaling by History Length (`seasonal_180_365` scenario)
- `90` days: `~22–26 ms`
- `365` days (all 9 models incl. `ridge_lags`): `237.48 ms` cold (`<0.3 ms` warm cached)

## Offline & Low-End PC Safeguards
- Zero GPU requirement; zero external API calls for forecasting.
- FastAPI prediction routes use synchronous `def` handlers so FastAPI runs them in a worker thread without blocking billing writes.
- Thread-safe `ForecastCache` prevents duplicate concurrent training jobs and writes only pure JSON metadata (never `pickle`).
- Not tested on a physical 4 GB RAM machine; low-end compatibility is inferred from minimal memory footprint and sub-250 ms CPU execution.
