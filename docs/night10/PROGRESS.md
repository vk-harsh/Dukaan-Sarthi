# Night 10 progress

Branch `codex/night10-opus-final`, worktree `.claude/worktrees/night10`, base `1e555d8` (Night 9C). Local only.
Synthetic shops only. Tests run in disposable detached worktrees, because some rewrite `results/`.

| Checkpoint | State | Tested commit | Notes |
|---|---|---|---|
| A. Baseline | done | `1e555d8` | 9C code diff, all money code, save hooks, routes and earlier reports read |
| B. Financial reconciliation | in progress | | |
| C. Saves, recovery, backups | | | |
| D. Assistant | | | |
| E. Forecast | | | |
| F. Cashier walkthrough, release | | | |
| G. Full verification | | | |
| H. Reports | | | |

## Where the real paths are

- Bill: `POST /api/bills/commit` → `ShopOperationsService.commit_bill` (stock, khata, daybook in one SQLite transaction)
- Udhaar taken: `POST /api/khata/commit` → `KhataSkill.commit_entry`. Money received: `POST /api/daybook/entry` →
  `add_daybook_entry` (cash and khata together)
- Return: `POST /api/bills/{no}/returns` → `ReturnService.commit`. Cancel: `POST /api/bills/{no}/cancel`
- Reports: `home_summary.py` (`/api/home`, `/api/hisaab`), `live_analytics.py` (DuckDB copy). Forecast: `forecast_data.py`
- Assistant: `/api/intent/route` → `AssistantCommandService.process`; one-use approval in `_authorize_assistant_commit`
- Restore: `bi_engine/backup.py`, `maintenance.py`, `after_restore` in `main.py`

## Log
