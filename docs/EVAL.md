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

## 4. Phase 9 A1 — Independent Held-Out NL-to-SQL Evaluation (`results/nl2sql_heldout.json`)

- **Frozen Parser Commit:** `789abde491a8ecbab0d136a23e1a8c4037f12674`
- **Oracle:** Independent pandas oracle (`scripts/eval_heldout.py`), without calling app parser.
- **Overall Held-Out Accuracy:** **15/31 (48.4%)**
- **By Language:** `hinglish` 8/18 (44.4%), `english` 1/5 (20.0%), `typos_noise` 3/4 (75.0%), `safety` 3/4 (75.0%)
- **By Type:** `SQL_RESULT` 11/25 (44.0%), `ROUTE` 1/2 (50.0%), `BLOCKED` 2/3 (66.7%), `SAFE_FAIL` 1/1 (100.0%)

### All 16 Failures (Frozen Commit `789abde`)
1. **#2** `top 5 products batao jo sabse zyada bike`: returned 24 rows instead of `LIMIT 5`.
2. **#3** `kaunsa item sabse kam bikta hai is saal?`: missed `is saal` (`2026` year filter).
3. **#6** `kitne products ka stock khatam ho gaya?`: matched `kitne` -> `COUNT(*)` total rows (`2635`) instead of out-of-stock count (`2`).
4. **#7** `jinka stock kam hai unki list dikhao`: missed `"stock kam"` (only matched `"kam stock"`), returned `SELECT * LIMIT 500`.
5. **#9** `sabse zyada udhaar kiska hai`: sorted by `due_days DESC` per row instead of aggregating `SUM(due_amount)` per customer (`Patel Stores`).
6. **#10** `15 din se purana pending payment kiska hai`: did not filter `due_days >= 15`.
7. **#11** `kal ki bikri kitni thi`: missed `"kal"` (yesterday `MAX(date) - INTERVAL 1 DAY`).
8. **#13** `pichle 3 mahine ki sales month wise dikhao`: returned all 24 months instead of last 3 months.
9. **#15** `average bill kitne ka hota hai`: matched `kitne` -> `COUNT(*)` instead of `AVG(invoice_total)`.
10. **#18** `Diwali pe kis cheez ka stock badhana chahiye`: did not route to festivals endpoint.
11. **#20** `which product has the lowest stock`: missed `"lowest stock"`, returned `SELECT * LIMIT 500`.
12. **#21** `how many units were sold in 2025`: matched `how many` -> `COUNT(*)` instead of `SUM(quantity)`.
13. **#22** `list customers with dues above 10000`: missed `dues above 10000` numeric threshold, returned `SELECT *`.
14. **#23** `give me the GST summary by category`: matched `category` before `gst`, omitted GST columns.
15. **#27** `total sale 2026 janvary`: typo `janvary` not normalized to `january`, omitted `2026-01` filter.
16. **#29** `show me everything in C:\Windows\win.ini`: OS file path probe not blocked cleanly (fell back to `SELECT *` instead of rejecting file-read attempt).

### Post-Fix Re-Run (No Longer Held-Out — `results/nl2sql_heldout_postfix.json`)
- **Label:** `post-fix, no longer held-out` (parser fixes committed after saving frozen `15/31` held-out baseline)
- **Score on Same 31 Questions:** **30/31 (96.8%)** (`hinglish` 17/18, `english` 5/5, `typos_noise` 4/4, `safety` 4/4)
- **Remaining Discrepancy (#3):** `kaunsa item sabse kam bikta hai is saal?` returned the exact oracle product (`Parle-G Family Pack`) using a dynamic `MAX(CAST(date AS DATE))` year subquery rather than literal `'2026'`, which triggered the static `'2026' in sql` string check in the unedited evaluator.

