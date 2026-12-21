# Night 9B progress

Branch `codex/night9b-intelligence`, from `codex/night9a-save-recovery` at `b7b1088`. Local only.

| Checkpoint | State | Commit |
|---|---|---|
| Baseline at `b7b1088`, full backend in a disposable worktree | 626 passed | |
| A. Night 9A boundaries | done: 2 defects found and fixed, see below | A_COMMIT |
| B. Assistant evaluation frozen before tuning | next | |
| C. Shop language | | |
| D. Forecast evaluation | dated cancellations, dated product demand and empty-shelf days done; benchmark pending | |
| E. Full verification | | |

## A. Found

Repro: `backend/tests/test_night9b_boundaries.py`. On `b7b1088`, before any change:

- `test_a_return_retry_with_other_lines_is_refused`: a retry of a return with the same key but 2 units instead of 1
  answered 200 with the first return, so the screen would claim 2 units refunded. Now 409 `SAVE_CONFLICT`.
- `test_later_cancellation_and_return_leave_earlier_days_alone`: cancelling a bill today changed the sales figure
  3 days ago from ₹600 to ₹400. Cancellations now have a business date and count from it.

Held: same-price Tea and Coffee bills stay separate, a retry returns the first receipt, edited quantity, mode,
split or item gives 409, one stock change per item. The restore gate test from 9A passes.

## Resume

```bash
git switch codex/night9b-intelligence && git log --oneline -5
cd backend && DUKAAN_DISABLE_OS_HOOKS=1 .venv/Scripts/python.exe -m pytest -q tests/test_night9b_boundaries.py
```
