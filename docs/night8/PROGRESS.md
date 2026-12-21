# Night 8 progress

Branch `codex/night8-opus-final`, started from `codex/night7b-release` at `f63e3ef`. Nothing is pushed or merged.

| Checkpoint | State |
|---|---|
| Baseline at `f63e3ef` | 501 passed, 1 failed (the Night 7B report says 502). `test_demo_seed` compared a shop that ends on 21 Dec with today's report, so it only passed on 21 Dec |
| A. Uncertain saves, backup, restore | done |
| B. Owner Restore screen | done |
| C. Unfamiliar language | next: freeze the evaluation before touching the parser |
| D. Full test run, builds, demo | pending |

## Resume

```bash
git switch codex/night8-opus-final && git log --oneline -5
# Backend, in a separate worktree because some tests rewrite results/*.json:
git worktree add --detach ../ds-check HEAD
cd ../ds-check/backend && DUKAAN_DISABLE_OS_HOOKS=1 <main checkout>/backend/.venv/Scripts/python.exe -m pytest -q
# One browser suite, from the main checkout:
cd desktop && npm run build:web && cd ..
E2E_OUT=<temp folder> backend/.venv/Scripts/python.exe scripts/run_playwright_e2e.py night8_restore_e2e.mjs
```
