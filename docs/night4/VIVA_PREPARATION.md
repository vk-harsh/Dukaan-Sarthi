# Dukaan Sarthi · University Viva Preparation (30 Q&As)

1. **Why does a small retail shop need demand forecasting?**
   To reduce stockouts on fast-moving items, avoid tying up cash in slow-moving stock, and plan daily purchases using historical bills instead of guesswork.
2. **Why did you choose pure NumPy statistical & Ridge models instead of deep learning?**
   Small shops typically have 14–180 days of daily totals. Deep learning (LSTMs/Transformers) overfits small tabular series, requires large dependencies/GPUs, and is hard to explain to shopkeepers. Our 9 pure-NumPy models run in ~22 ms on CPU, 100% offline.
3. **Why not add `scikit-learn` or `statsmodels`?**
   Keeping only `numpy` and `pandas` keeps the Windows installer lightweight and eliminates heavy native dependencies. Closed-form Ridge regression (`np.linalg.solve`), Holt damped smoothing, and Croston/SBA each require ~25 lines of auditable code.
4. **What is time-series forecasting?**
   Predicting future values of a chronologically ordered sequence (here daily net sales) using only past observations available at the time of prediction.
5. **What is data leakage?**
   Accidentally allowing future information (future sales, full-series mean/std, or incomplete future closures) to influence training or evaluation.
6. **How do you prevent data leakage in Dukaan Sarthi?**
   Rolling-origin backtests pass only `sales[:t]` to every model; Ridge standardization computes mean/std strictly on the training prefix; partial unclosed today is excluded by default; and an automated leakage test mutates `sales[origin:]` by `+999,999` and asserts bit-for-bit identical predictions.
7. **Why use chronological rolling-origin evaluation instead of random train/test split?**
   Random splitting leaks future trends and weekly patterns into training, giving falsely optimistic errors. Rolling-origin expanding windows mirror real deployment.
8. **How is model selection kept unbiased?**
   When ≥ 42 days exist, the final 7–14 days are reserved as a held-out tail untouched during candidate comparison. Models are ranked strictly on the earlier selection split, then the winner is evaluated once on the held-out tail.
9. **What is MAE?**
   Mean Absolute Error: `mean(|pred − actual|)`. Measured in rupees — directly interpretable as average daily miss.
10. **What is RMSE?**
    Root Mean Squared Error: `sqrt(mean((pred − actual)^2))`. Penalizes large misses more heavily than MAE.
11. **What is WAPE and why prefer it over MAPE?**
    Weighted Absolute Percentage Error: `sum(|pred − actual|) / sum(|actual|) × 100%`. Unlike MAPE, it does not blow up when a single day has zero sales; returns `null` if total actuals are zero.
12. **Why don't you display `100% − WAPE` as "accuracy"?**
    Because WAPE is unbounded above 100% on intermittent/volatile series; subtracting it from 100 produces misleading "accuracy" claims. We report MAE and WAPE directly.
13. **What is forecast bias?**
    `mean(pred − actual)`. Positive means systematic over-forecasting; negative means under-forecasting.
14. **What is MASE?**
    Mean Absolute Scaled Error: model MAE divided by the in-sample seasonal naive baseline MAE. Values `< 1.0` beat the seasonal naive benchmark.
15. **What is your 2% baseline stability gate?**
    A complex challenger (`wma_7`, `ses`, `holt_damped`, `ridge_lags`) is selected only if it beats the best simple baseline by ≥ 2% MAE on selection folds. On our 90-day demo shop, `ses` beat `ma_7` by only 1.55%, so `ma_7` was retained for simplicity.
16. **What happens for a brand-new shop (cold start)?**
    Under 7 non-zero sale days, forecasting returns `enough_data = false` with an exact countdown (`"4 more days of sales needed"`). Between 7–13 days, predictions are clearly flagged preliminary (`low_confidence = true`).
17. **How do you handle weekly seasonality?**
    Through `seasonal_naive_7`, `level_weekday_existing`, and cyclical weekday encodings (`sin/cos` + `is_weekend`) inside `ridge_lags`.
18. **How do you handle shop closures vs zero-sales days?**
    `prepare_daily_sales` flags contiguous zero stretches ≥ 14 days as `in_shutdown = True` so shutdowns do not distort normal trading averages.
19. **How do you compute prediction uncertainty?**
    Empirical quantiles (`9th` and `91st` percentiles, nominal ~80%) of out-of-sample backtest residuals (`actual − pred`). We also measure actual coverage on the held-out tail (78.6% on the 90-day demo shop!).
20. **What is intermittent demand and how do you handle it?**
    Products that sell sporadically with many zero days (`ADI >= 1.32`). We use the **Syntetos-Boylan Approximation (SBA)** (`croston_sba`), a bias-corrected Croston method that smooths demand size and inter-demand interval separately.
21. **What is `safety_stock` and the reorder point formula?**
    `safety_stock = 1.28 × σ_daily × sqrt(lead_time_days)`, and `ROP = max(ceil(daily_demand × lead_time + safety_stock), configured_reorder_level)`. Default 3-day lead time is explicitly labeled as an assumption.
22. **Why exclude stockout periods from demand estimation?**
    Zero sales during an empty shelf does not mean zero customer demand. `inventory.py` excludes empty-shelf intervals via `_empty_shelf_gaps`.
23. **How do you prevent negative net sales or cancellations from corrupting forecasts?**
    Cancelled bills are excluded in SQL; partial/full returns are subtracted using integer paise (`total_paise - returned_paise`). Genuine negative net sales are preserved, never silently clamped to zero in data prep.
24. **How do you guarantee opening cash balance correctness?**
    `daybook_summary()` distinguishes omitted `opening_balance=None` (uses saved opening or carried-forward closing cash) from explicit `0.0`. `CloseDay.tsx` subtracts `book.opening` before adding edited opening cash to avoid double counting.
25. **How does the system stay fast and offline?**
    All models run locally in CPU NumPy (~22 ms cold, ~0.27 ms warm via fingerprint-invalidated cache). No GPU, no internet, no external forecasting APIs.
26. **How is cache invalidation handled safely?**
    `compute_data_fingerprint()` hashes SQLite bill/return/cancel/closure counts and sums. Any new transaction changes the fingerprint and triggers recomputation automatically. Only plain JSON metadata is persisted (no `pickle`).
27. **How are staff permissions enforced in ML endpoints?**
    Owner-only margin insights are filtered server-side (`include_profit = role == "owner"`). `/api/demand/products` never returns `cost_price` or `profit`.
28. **How do you avoid unfair or biased customer credit insights?**
    Credit insights report strictly factual ledger totals and payment age (e.g., `"₹35,006 pending across 30 accounts"`). No personal credit scoring, no protected attributes, and no judgmental labels.
29. **What are the limitations of synthetic benchmark data?**
    Synthetic series lack real-world festivals, sudden competitor openings, inflation shifts, and supply disruptions. Benchmark metrics validate algorithm behavior and pipeline correctness — real-world accuracy must be measured on genuine shop histories over time.
30. **How could computer vision be added as a future enhancement (not implemented)?**
    As a planned post-project enhancement, lightweight offline object detection/OCR could scan supplier invoices for auto-entry or count packaged shelf items via a webcam, feeding verified counts (with owner confirmation) into the existing inventory ledger.
