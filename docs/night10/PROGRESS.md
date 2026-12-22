# Night 10 progress

Branch `codex/night10-opus-final`, worktree `.claude/worktrees/night10`, base `1e555d8` (Night 9C). Local only.
Synthetic shops only. Tests run in disposable detached worktrees, because some rewrite `results/`.

| Checkpoint | State | Tested commit | Notes |
|---|---|---|---|
| A. Baseline | done | `1e555d8` | 9C code diff, all money code, save hooks, routes and earlier reports read |
| B. Financial reconciliation | done | `e6b232a` | 30 ledger tests against a separate hand-written ledger, 8 seeded random fortnights |
| C. Saves, recovery, backups | done | `f0aae10` | Failure at every statement of 7 writes, ten presses at once, restore, damaged sets |
| D. Assistant | done | `b7bfc7d` | 45 new requests frozen in `08cfaba` before any change; staff privacy |
| E. Forecast | done | `2bcc892` | Second scorer written from scratch; future values swapped 324 times |
| F. Cashier walkthrough, release | done | `fbbcc5b` | Four looks reviewed as pictures; 1.0.2 built and rehearsed; installer itself not run |
| G. Full verification | done | `fbbcc5b` | 772 backend tests in one run, 29 browser runs, 39 packaged checks |
| H. Reports | done | | `REPORT.md`, `DEMO_AND_RELEASE.md` |

## Where the real paths are

- Bill: `POST /api/bills/commit` → `ShopOperationsService.commit_bill` (stock, khata, daybook in one SQLite transaction)
- Udhaar taken: `POST /api/khata/commit` → `KhataSkill.commit_entry`. Money received: `POST /api/daybook/entry` →
  `add_daybook_entry` (cash and khata together)
- Return: `POST /api/bills/{no}/returns` → `ReturnService.commit`. Cancel: `POST /api/bills/{no}/cancel`
- Reports: `home_summary.py` (`/api/home`, `/api/hisaab`), `live_analytics.py` (DuckDB copy). Forecast: `forecast_data.py`
- Assistant: `/api/intent/route` → `AssistantCommandService.process`; one-use approval in `_authorize_assistant_commit`
- Restore: `bi_engine/backup.py`, `maintenance.py`, `after_restore` in `main.py`

## Log

First failures are kept here as they happened. Findings are numbered as in `REPORT.md`.

- **B.** Ledger tests first failed on a day closed with no count (1) and on a changed supplier payment answered as
  "saved" (2). Fixed in `e6b232a`.
- **C.** `night10_saves_e2e.mjs` on the 9C window: 9 passed, 4 failed (3, 4, 6). The copy made before an upgrade failed
  its integrity check: "database disk image is malformed" (5). After: 24 of 24. My own broken-restore test first raised its
  fault during the rollback too; the test was wrong, not the app.
- **D.** Fresh set, first run: 46 of 69 turns, 26 of 45 whole requests. After: 55 of 69. Then staff could still read the
  owner's profit answer in the chat (10); browser test failed before, 13 of 13 after.
- **E.** The 9C numbers were reproduced exactly on the twelve series. No code changed.
- **F.** `night10_looks_e2e.mjs`: 55 passed, 8 failed (11). After: 63 of 63. The demo rehearsal then found that "2 parle"
  billed one packet and that an early scan was lost (12, 13): 7 passed, 4 failed; after: 11 of 11. Installer rebuilt.
- **G.** All suites run on `9b4f9eb`, then all again on `fbbcc5b` after finding 12.
- `test_release_phase18` rewrote `results/secret_scan.json` in this worktree once. It was put back, and the suite has run
  only in the disposable worktree since. The owner's own copy was not touched.

Left for others: see "Remaining risks" in `REPORT.md`.
