# Night 7A progress

- Branch `codex/night7a-opus-audit`, base `2cc62b5cad97bbd5f273ab5a97ffe0760b201ca7` (contains 0843132, 4e0e7ef, aefeaea).
- Baseline backend suite, isolated worktree: 392 passed, 1 failed. The failure is already in the base:
  `test_release_phase18.py::test_j5_secret_scan_and_zero_dev_paths` (mock key literal in `test_night6_ollama.py`).
- The suite rewrites tracked `results/*.json`. Run it in a separate worktree, never in the main checkout, where
  `results/secret_scan.json` holds a user edit.
- No Ollama daemon was listening on 11434.

## Checkpoints

1. Held-out assistant evaluation written before any parser edit: 27/71 turns, 14 unsafe (`eval_before.json`).

## Resume

Run from `backend/` with a temporary `DUKAAN_DATA_DIR` and `DUKAAN_DISABLE_OS_HOOKS=1`:
`.venv/Scripts/python.exe tests/night7a_eval.py`

## Checkpoint 2 — money correctness (`1923a95`)
Lost-reply retries no longer save twice, undo no longer splits khata from daybook, day close is atomic and cannot be silently rewritten. Tests: `backend/tests/test_night7a_money.py`.

## Checkpoint 3 — assistant understanding (backend)
Held-out set 27/71 → 71/71, unsafe 14 → 0. A second set written after the changes scored 49/60 on its first run (0 unsafe, `eval_fresh_first_run.json`) and 60/60 after general fixes. Tests: `backend/tests/test_night7a_assistant.py`.
Next: desktop form handling (append to cart, corrections, stay on the bill for questions, review card), then providers, browser matrix, reports.
