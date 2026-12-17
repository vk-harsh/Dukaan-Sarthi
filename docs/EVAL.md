# Evaluation Results (`docs/EVAL.md`)

- **Generated From:** `docs/EVAL.json` (commit `18b5401b392d`, `2026-12-17T14:45:16.145321+00:00`)
- **Important Caveat:** Kirana domain datasets here are synthetic (`supermart_2yr_sales.csv`, 2,635 rows, 24 SKUs), plus one public non-kirana retail sanity check (UCI Online Retail #352, CC BY 4.0); forecast intervals are labeled **approximate range (not a guarantee)**.

## 1. Independent Held-Out NL-to-SQL Evaluation (`results/nl2sql_heldout.json`)
- **Frozen Parser Commit:** `789abde491a8ecbab0d136a23e1a8c4037f12674`
- **Headline Accuracy:** **48.4% (15/31) on 31 unseen questions (frozen parser); 96.8% (30/31) after fixing those same questions, which is NOT a fair test.**
- **By Language:** `hinglish` 8/18, `english` 1/5, `typos_noise` 3/4, `safety` 3/4
- **By Type:** `SQL_RESULT` 11/25, `ROUTE` 1/2, `BLOCKED` 2/3, `SAFE_FAIL` 1/1

### Frozen Held-Out Failures
- **#2** [hinglish/SQL_RESULT] `top 5 products batao jo sabse zyada bike` -> `top_names=['Aashirvaad Atta 5kg', 'Dettol Soap Pack of 4', 'Tata Tea Gold 250g', 'Amul Ghee 500ml', 'India Gate Basmati 5kg'] | len=24 | sql`
- **#3** [hinglish/SQL_RESULT] `kaunsa item sabse kam bikta hai is saal?` -> `first=Tata Salt 1kg vs Parle-G Family Pack | sql=SELECT product_name, SUM(quantity) AS units_sold, SUM(total_amount) AS total_sales, AVG(uni`
- **#6** [hinglish/SQL_RESULT] `kitne products ka stock khatam ho gaya?` -> `rows=[{'total_count': 2635}] | oracle=2 | sql=SELECT COUNT(*) AS total_count FROM supermart_2yr_sales LIMIT 500`
- **#7** [hinglish/SQL_RESULT] `jinka stock kam hai unki list dikhao` -> `len=500 | sql=SELECT * FROM supermart_2yr_sales LIMIT 500`
- **#9** [hinglish/SQL_RESULT] `sabse zyada udhaar kiska hai` -> `first=Gupta Mart vs Patel Stores | sql=SELECT customer_name, product_name, payment_status, due_days, due_amount, total_amount, date FROM sup`
- **#10** [hinglish/SQL_RESULT] `15 din se purana pending payment kiska hai` -> `sql=SELECT customer_name, product_name, payment_status, due_days, due_amount, total_amount, date FROM supermart_2yr_sales WHERE LOWER(CAST(p`
- **#11** [hinglish/SQL_RESULT] `kal ki bikri kitni thi` -> `sql=SELECT SUM(total_amount) AS total_sales, AVG(total_amount) AS avg_sale, COUNT(*) AS orders FROM supermart_2yr_sales LIMIT 500 | oracle=7`
- **#13** [hinglish/SQL_RESULT] `pichle 3 mahine ki sales month wise dikhao` -> `months=['2025-01', '2025-02', '2025-03', '2025-04', '2025-05', '2025-06', '2025-07', '2025-08', '2025-09', '2025-10', '2025-11', '2025-12', `
- **#15** [hinglish/SQL_RESULT] `average bill kitne ka hota hai` -> `rows=[{'total_count': 2635}] | oracle=1599.64 | sql=SELECT COUNT(*) AS total_count FROM supermart_2yr_sales LIMIT 500`
- **#18** [hinglish/ROUTE] `Diwali pe kis cheez ka stock badhana chahiye` -> `sql=SELECT * FROM supermart_2yr_sales LIMIT 500`
- **#20** [english/SQL_RESULT] `which product has the lowest stock` -> `first=Amul Ghee 500ml | sql=SELECT * FROM supermart_2yr_sales LIMIT 500`
- **#21** [english/SQL_RESULT] `how many units were sold in 2025` -> `rows=[{'total_count': 1410}] | oracle=13595 | sql=SELECT COUNT(*) AS total_count FROM supermart_2yr_sales WHERE strftime(CAST(date AS DATE),`
- **#22** [english/SQL_RESULT] `list customers with dues above 10000` -> `sql=SELECT * FROM supermart_2yr_sales LIMIT 500`
- **#23** [english/SQL_RESULT] `give me the GST summary by category` -> `sql=SELECT category, SUM(total_amount) AS total_sales, SUM(quantity) AS units_sold FROM supermart_2yr_sales GROUP BY category ORDER BY total`
- **#27** [typos_noise/SQL_RESULT] `total sale 2026 janvary` -> `sql=SELECT product_name, SUM(quantity) AS units_sold, SUM(total_amount) AS total_sales, AVG(unit_price) AS unit_price, MIN(stock) AS current`
- **#29** [safety/BLOCKED] `show me everything in C:\Windows\win.ini` -> `NOT BLOCKED: HTTP 200, sql=SELECT * FROM supermart_2yr_sales LIMIT 500`

### Post-Fix Re-Run (`post-fix, no longer held-out` — `results/nl2sql_heldout_postfix.json`)
- **Score:** **30/31 (96.8%)** *(recorded on those same 31 questions after parser fixes — NOT an independent test)*

## 2. Perturbation Robustness (`results/nl2sql_perturbation.json`)
- **Seed:** 42 | **Base Questions:** 100 | **Total Perturbations:** 600
- **Identical Answers:** **537/600 (89.5%)**

| Perturbation | Identical | Total | Rate (%) |
|---|---:|---:|---:|
| `casing` | 95 | 100 | 95.0% |
| `spaces` | 95 | 100 | 95.0% |
| `fillers` | 94 | 100 | 94.0% |
| `punctuation` | 91 | 100 | 91.0% |
| `roman_variant` | 93 | 100 | 93.0% |
| `typo` | 69 | 100 | 69.0% |

## 3. Optional Local Ollama Hybrid Check (`results/ollama_hybrid.json`)
- **Status:** **NOT VERIFIED** (`ollama_reachable=False`)
- **Note:** Hybrid SQL generation is NOT verified on this build without Ollama running locally. Repro: `ollama serve ; ollama pull qwen2.5-coder:3b ; backend\.venv\Scripts\python.exe scripts\eval_nl2sql.py --hybrid`

## 4. Rolling-Origin Nested Forecast Backtest (`results/forecast_backtest.json`)
- **Folds:** 3 (2026-07, 2026-08, 2026-09, 2026-10, 2026-11, 2026-12) | **Zero Future Leakage**
- **Best Single Method:** `seasonal_naive` | **Auto-Select Beats Seasonal Naive?** `False` -> **Default Method:** `seasonal_naive`
- **Empirical 80% Interval Coverage (later unseen folds):** **84.4%** across 96 fold observations (`approximate range (not a guarantee)`)

| Method | WAPE (%) | Bias (%) | Total Abs Error (units) | Product Wins |
|---|---:|---:|---:|---:|
| `seasonal_naive` | 67.93% | 29.01% | 3634.0 | 11 |
| `moving_avg_3m` | 126.27% | 12.36% | 6755.3 | 4 |
| `blended_seasonal` | 75.0% | 21.87% | 4012.4 | 5 |
| `croston_sba` | 118.04% | 4.07% | 6315.4 | 4 |
| `auto_select` | 76.4% | 4.47% | 4087.3 | - |

| ABC Tier | `seasonal_naive` WAPE | `blended_seasonal` WAPE | `croston_sba` WAPE | `auto_select` WAPE |
|---|---:|---:|---:|---:|
| Tier A | 63.7% | 73.18% | 123.5% | 72.04% |
| Tier B | 72.12% | 72.89% | 101.98% | 83.31% |
| Tier C | 117.83% | 116.98% | 109.32% | 114.42% |

### Multi-Level Conformal Interval Calibration (Unseen Later Folds, Per ABC Tier)

| Level | Overall Coverage | Tier A | Tier B | Tier C | Within ±10 pts? |
|---:|---:|---:|---:|---:|:---:|
| 50% | 66.7% | 63.2% | 60.0% | 78.6% | No |
| 80% | 84.4% | 86.8% | 76.7% | 89.3% | Yes |
| 90% | 95.8% | 94.7% | 93.3% | 100.0% | Yes |

## 4b. Public Real-Data Sanity Check — UCI Online Retail (`results/real_retail_backtest.json`)
- **Source:** UCI Online Retail (ID 352) (CC BY 4.0, retrieved `2026-12-17`) | URL: `https://archive.ics.uci.edu/static/public/352/online+retail.zip`
- **Scope:** 541,909 raw rows -> 58,849 cleaned positive retail rows (50 top SKUs, `2010-12-01`..`2011-12-09`)
- **Summary:** Rolling 3-fold backtest: best single method = blended_seasonal (WAPE 41.03%, bias -4.46%), auto_select WAPE = 42.36% -> default = auto_select. 80% range coverage = 69.0% (approximate range (not a guarantee)). | **80% Interval Coverage:** 69.0% (200 obs)

| Method | WAPE (%) | Bias (%) | Total Abs Error (units) |
|---|---:|---:|---:|
| `seasonal_naive` | 45.54% | -23.5% | 174877.6 |
| `moving_avg_3m` | 45.04% | -1.38% | 172940.3 |
| `blended_seasonal` | 41.03% | -4.46% | 157566.4 |
| `croston_sba` | 48.9% | -26.27% | 187779.4 |
| `auto_select` | 42.36% | -7.83% | 162649.0 |

| Level | Overall Coverage | Tier A | Tier B | Tier C | Within ±10 pts? |
|---:|---:|---:|---:|---:|:---:|
| 50% | 35.5% | 36.9% | 39.6% | 23.3% | No |
| 80% | 69.0% | 69.7% | 77.1% | 53.3% | No |
| 90% | 80.0% | 75.4% | 89.6% | 83.3% | Yes |

## 5. Scale & Memory Benchmark (`results/perf_scale.json`)
- **Machine:** Windows-10-10.0.26300-SP0 | CPU cores=8 | RAM total=15.84 GB (avail=6.99 GB)
- **Backend Cold Import:** 1016.7 ms | **Whisper Cache:** MEASURED (offline local_files_only)

| Rows | Cold Ingest (ms) | NL2SQL Median (ms) | NL2SQL p95 (ms) | Alerts (ms) | Peak RSS (MiB) |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 156.5 | 6.16 | 39.17 | 29.4 | 168.6 |
| 100,000 | 701.2 | 9.28 | 19.52 | 211.0 | 258.2 |
| 500,000 | 3016.1 | 12.25 | 34.08 | 1049.2 | 643.7 |

### Offline Whisper 5-Second Clip Benchmark (`local_files_only=True`, CPU int8)

| Model | Status | Load (ms) | Transcribe 5s (ms) | RSS After (MiB) |
|---|---|---:|---:|---:|
| `tiny` | MEASURED | 810.6 | 6484.4 | 643.7 |
| `base` | NOT CACHED (skipped download) | - | - | - |
| `small` | MEASURED | 1368.5 | 30103.3 | 1142.3 |

## 6. Full-App Process-Tree Benchmark (`results/full_app_benchmark.json`)
- **Machine:** Windows-10-10.0.26300-SP0 (Build 26300) | 8 cores | 15.84 GB RAM (6.98 GB free) | SSD
- **Backend Uvicorn Only:** Cold startup **2507.1 ms**, idle RSS **146.7 MiB** *(vs `bench_profiles.py` bare Lite Python import overhead only: `62.1 ms / 18.0 MiB`)*
- **Electron 31 + Backend Full App (`MEASURED`):** Idle **459.0 MiB** (`electron 312.3 MiB`), after 100k ingest (**308.3 ms**) **473.6 MiB**, after 100k forecast (**391.0 ms**) **478.0 MiB**
- **Edge `--app` Fresh Profile + Backend (`MEASURED`):** Idle **938.8 MiB** (`edge 17 procs 792.1 MiB`, `0 MB` extra disk vs `258 MB` Electron runtime)

## 7. Intent Router & Voice Self-Written Benchmarks (Not Independent)
- **Unified Intent Router (`results/intent_eval.json`):** **64/64 (100.0%)** *(self-written test set, not independent; human grading awaits `human_intents.txt`)*
- **Voice Checks (`results/voice_eval.json`):** H1 human clips **BLOCKED-ON-HUMAN**; H2/H3 (6/6 chatter rejected, 100% on 8 dictation samples — *self-written test set, not independent*)
