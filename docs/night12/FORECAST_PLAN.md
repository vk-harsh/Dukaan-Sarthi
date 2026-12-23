# Forecast test: plan, written before the unseen series were run

**What is predicted.** Net sales of one calendar day of this computer's local time: bills of that day, less returns and cancellations
recorded on that day. A day that is still open is never learned from. A day without a bill inside the shop's history is a real zero. A
closure of 14 days or more is cut out by the weekday method only. Days before the first bill are not history. Sales lost to an empty shelf
cannot be seen in daily totals, so they stay in as low days.

**What people see.** Two numbers: tomorrow, and the total of the seven days from tomorrow. Both come from one seven-day path. So the primary
score is the error of those two numbers, not the error of a separate one-day model.

- Primary score: for each series, the geometric mean of (a) first-day absolute error and (b) absolute error of the seven-day total, each
  divided by the same error of the current app. Then the geometric mean over series, each series counting once.
- Origins: every day of the last ten weeks. They overlap, so the interval comes from resampling whole series, never single days. Separate
  weeks (no shared days) are reported next to it.

**Series.** `backend/scripts/benchmark_night12.py`: 13 patterns and the seeded demo shop. Development: 3 per pattern and shop seeds 42 and 7.
Unseen: 4 per pattern and shop seeds 1201, 1202, 1203, all with other random draws. All synthetic; no real shop data was available here.
The author of the series also wrote the candidate.

**Current app:** the single method with the lowest past error over seven days (simple method kept unless another is 2% better).

**Candidate, chosen on development data:** plain average of the three methods with the lowest past error over seven days. A weekday without
a sale in its last four turns stays at zero.

**Ship the candidate only if, on the unseen series, all of these hold:**

1. primary score at most 0.98, and the upper end of its 90% interval below 1.00
2. primary score on separate weeks below 1.00
3. tomorrow alone, and the mean of the seven daily errors, each at most 1.01
4. no pattern worse than 1.10 on the primary score
5. range coverage not more than 3 points below the current app
6. a changed future changes no earlier prediction

Otherwise the current method stays, and only wording, dates and totals change.

Development results that led here (41 series, 2,469 origins): primary 0.960 (0.940–0.979), separate weeks 0.961, tomorrow 0.983, daily 0.995.
Choosing over one day instead of seven did not make tomorrow better (1.002), so a separate one-day forecast is not justified.
