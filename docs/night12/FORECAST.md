# Sales forecast: what changed and what the test says

Plan and rule: `FORECAST_PLAN.md`, committed in `afe31e4` before the unseen series were run once.
Raw summary: `results/forecast_unseen.json`. Command, from `backend/`: `python scripts/benchmark_night12.py unseen <out.json>`.
All series are synthetic. **Nothing here is accuracy in a real shop.**

## The two old numbers

₹4,402 and ₹3,184 for the same tomorrow were two different models. A seven-day question chose its method on seven-day errors, a one-day
question on one-day errors. ₹30,815 was seven times the unrounded first number; adding the rounded days gave ₹30,814. Reports also counted
its "next 7 days" from today, Sarthi from tomorrow.

## The contract now

- One path per shop and day. Methods are chosen on seven-day error; every horizon is a part of that same path.
- **Tomorrow** is the next calendar day on this computer's clock. **Week** is the seven days from tomorrow, with both dates shown.
  Total and daily average are worked out before rounding. Home, Reports, Sarthi and the API read the same fields (`tomorrow`, `week`).
- Today's own estimate is never below what is already sold today.
- With too little history for a range, no range is shown. Before, it read "₹2,800 to ₹2,800".
- The stored answer is dropped after a bill, a return, a cancellation, a day close, a restore, a new date or another shop.

## Unseen series (55 series, 3,326 origins; 520 in separate weeks)

| | Night 11 app | Now | Limit in the plan |
|---|---|---|---|
| Error of tomorrow and week total together, against Night 11 | 1 | **0.976** (90% interval 0.956–0.994) | at most 0.98, upper end below 1 |
| The same, separate weeks only | 1 | 0.968 (0.937–0.999) | below 1 |
| Tomorrow alone | 1 | 0.989 | at most 1.01 |
| Mean of the seven daily errors | 1 | 0.990 | at most 1.01 |
| Week total alone | 1 | 0.963 | |
| Worst pattern | | 1.054 (steady sales) | at most 1.10 |
| Pooled WAPE | 23.97% | 23.90% | |
| Bias per day | −₹55 | −₹41 | |
| Mean MASE | 0.834 | 0.822 | |
| Days inside the range (aim 90%) | 87.5% | 87.8% | not over 3 points lower |
| Series better / worse | | 33 / 22 | |

So the gain is real but small, about 2.5% on the two numbers shown, and 22 of 55 series got worse. It is largest for shops with irregular
sales and little history, and slightly negative for very steady shops.

Against simple rules, on the same error (1 = Night 11 app, higher is worse): last day 1.73, same weekday last week 1.20, all-time mean 1.17,
7-day mean 1.13, 28-day mean 1.10, median of the last four same weekdays 1.06.

Night 10's own scorer, unchanged except for the call that predicts: seven-day wins against the best simple rule *known afterwards* went
from 1/12 and 4/12 to 5/12 and 7/12. 324 swaps of the future changed no earlier prediction.

## The same series on the final code

Run again on the final forecast code: 0.976 (0.957–0.994), pooled WAPE 23.84%, 33 better and 22 worse. 53 of the 55 series are identical. The other
two come from the seeded demo shop, whose last day depends on the hour it is made.

## Limits

- 14 and 30-day answers follow the same path. On development series their total is about 4% better than before and single days about 2% worse.
- The range is too narrow a little too often (87.8% instead of 90%).
- A sale missed because the shelf was empty cannot be seen in daily totals. One such week does not become a falling forecast, but it still
  counts as a low week.
- There is no range for the week total.
