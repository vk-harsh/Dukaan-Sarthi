# Night 12 progress

Base `65e401f471769b3df914048699b89d9001c95c6a` (codex/night11-consolidated). Branch `codex/night12-release`, worktree `.claude/worktrees/night12`.
Tools: Python 3.10.11 (`backend/.venv` of the main checkout), Node 26.13, npm 11.12, git 2.53, 105 GB free at the start (2026-12-23).
Nothing is pushed, merged, tagged, published or installed. Raw run output stays in a private scratch folder and is not committed.

| Step | State | Evidence |
|---|---|---|
| A. Safe start | done | clean worktree at the base; hashes of the owner's four files, refs, worktrees, release folder and old media kit saved |
| B. Language test frozen | in progress | `backend/tests/night12_eval.py`, `fixtures/assistant_{dev,blind}_night12.jsonl`, `fixtures/night12_language.sha256` |
| C. L1–L13 | next | |
| D. Assistant safety | | |
| E. Forecast | | |
| F. Full checks | | |
| G. Installer | | |
| H. Media kit | | |
| I. Handoff | | |

## Rules for the language test

- 189 blind talks (63 per language) and 63 development talks, on two shops with different goods, names and phrasings. Written before any
  production change. No random choices, so there is no seed.
- Same transport for both versions: `POST /api/intent/route`, owner role unless a talk says staff, no model, today's date.
- Blind results are written with `--sealed` and are not opened until the candidate is committed. If anything is tuned after they are
  opened, this set becomes a development set and a new one is needed.
- The author of the test and the author of the parser are the same agent. Sealing hides results, not the sentences.
- The VyaparParse run of Night 11 (`Bill banao: ` in front, choices answered by a script) stays a separate, assisted number.
