# Evaluation Results (`docs/EVAL.md`)

## 1. NL-to-SQL Evaluation (`scripts/eval_nl2sql.py`, `tests/nl2sql_eval.jsonl`)

- **Dataset:** `supermart_2yr_sales.csv` (synthetic demo data, 2,635 rows, 24 SKUs)
- **Total Questions:** 100
- **Rule-Based Accuracy:** **100/100 (100.0%)**
- **Hybrid (Ollama) Mode:** Skipped (Ollama service not running locally)
- **Attack Prompts Blocked:** 10/10 (100.0%)

| Category | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `english` | 20 | 20 | 100.0% |
| `hinglish_hindi` | 20 | 20 | 100.0% |
| `typos_voice` | 15 | 15 | 100.0% |
| `dates` | 20 | 20 | 100.0% |
| `aliases_and_guards` | 15 | 15 | 100.0% |
| `attack` | 10 | 10 | 100.0% |

## 2. Statistical Forecast Backtest (`scripts/eval_forecast.py`)

- **Dataset:** `supermart_2yr_sales.csv` (synthetic demo data, 2,635 rows, 24 SKUs)
- **Holdout Months (Zero Future Leakage):** 2026-10, 2026-11, 2026-12
- **Best Overall Method:** `seasonal_naive`

| Method | Overall WAPE (%) | Total Abs Error (units) |
|---|---:|---:|
| `seasonal_naive` | 71.04% | 1894.0 |
| `moving_avg_3m` | 121.89% | 3249.7 |
| `blended_seasonal` | 80.63% | 2149.6 |

## 3. Measured Endpoint Latency (`scripts/bench_latency.py`, 30 runs on `supermart_2yr_sales`, 2,635 rows)

| Endpoint | Median (ms) | p95 (ms) | Min (ms) | Max (ms) |
|---|---:|---:|---:|---:|
| `POST /api/nl2sql (top selling)` | 8.80 | 10.16 | 7.44 | 10.57 |
| `POST /api/nl2sql (pichle mahine)` | 12.50 | 15.70 | 10.66 | 15.86 |
| `POST /api/ml/forecast` | 214.36 | 244.76 | 187.41 | 315.62 |
| `GET /api/ml/alerts` | 50.86 | 62.19 | 48.78 | 85.56 |
| `GET /api/ml/pricing` | 81.41 | 95.17 | 76.06 | 96.63 |
