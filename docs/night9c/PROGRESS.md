# Night 9C Progress Log — Windows Release Candidate (`1.0.1`)

- **Branch:** `codex/night9c-release` (branched locally from `codex/night9b-intelligence` @ `2360c3f`)
- **App commits:** `7d24253`, `3a97748`
- **Status:** **COMPLETE** (docs commit follows)

## Checklist
- [x] Checkpoint A — Branch, safety, disk/tool checks, baseline inspection
- [x] Checkpoint B1 — Refund-date difference explanation (EN/HI/Hinglish) + `undated_cancellations` surfaced in backend APIs, assistant tools, `HisaabScreen`, `PredictiveInsights`
- [x] Checkpoint B2 — Safe amount corrections during open khata customer clarification (EN/HI/Hinglish), invalid corrections clear stale amount, ordinal vs amount separation, `मीना` vs `Meena` non-merging, stale approval invalidation, cancel & new topic escape
- [x] Checkpoint C — Screenshots inspected; fixed stale-language flash in `PredictiveInsights.tsx`; independent full-cycle reconciliation test passing (`19/19` in `test_night9c.py`); fresh-shop (`16/16`) & 90-day (`17/17`) `night9c_e2e.mjs` passing
- [x] Checkpoint D — PyInstaller windowless backend + Electron `1.0.1` unsigned NSIS installer built in `release/night9c/` (`365.82 MB`, SHA-256 recorded, Whisper `base` + notice verified, zero secrets/DBs/logs, older releases untouched)
- [x] Checkpoint E — Packaged backend restart & recovery gates (`24/24` passed across 3 real PID lifecycles) + packaged Electron launch & clean shutdown (`0` remaining processes)
- [x] Checkpoint F — Detached-worktree `pytest` (`682` passed), `night9b_eval.py` (`57/68`, `0` unsafe), `benchmark_night9b.py` (`24` synthetic scenarios, median coverage `76.8%`), `24/24` Playwright E2E configs passed, `docs/night9c/{REPORT,RELEASE_CHECKLIST,DEMO}.md` written
