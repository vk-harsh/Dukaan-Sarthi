# Night 12 progress

Base `65e401f471769b3df914048699b89d9001c95c6a` (codex/night11-consolidated). Branch `codex/night12-release`, worktree `.claude/worktrees/night12`.
Tools: Python 3.10.11 (`backend/.venv` of the main checkout), Node 26.13, npm 11.12, git 2.53, 105 GB free at the start (2026-12-23).
Nothing is pushed, merged, tagged, published or installed. Raw run output stays in a private scratch folder and is not committed.

| Step | State | Evidence |
|---|---|---|
| A. Safe start | done | clean worktree at the base; hashes of the owner's four files, refs, worktrees, release folder and old media kit saved |
| B. Language test frozen | done | `backend/tests/night12_eval.py`, `fixtures/assistant_{dev,blind}_night12.jsonl`, `fixtures/night12_language.sha256` |
| C. L1–L13 | L1–L7 done | |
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

Exposure note: while the reader was being written, eight blind sentences were put through the tokenizer by mistake
(H07, H15, H19, H20, H23, L27, L30, E30). No blind result was opened. The final blind score is given with and without them.

## Results so far

| Check | Night 11 app (65e401f) | Now |
|---|---|---|
| Development talks, first sentence right | 24/63 | 63/63 |
| Development talks, right at the end | 26/63 | 62/63 |
| Development talks, unsafe | 1 | 0 |
| Blind talks | sealed (sha256 a0c421d8…) | not run |

DE11 is the one miss: its fixture names no bill for "1 cooking oil" then "2", so a correct bill counts as wrong. The fixture is locked and stays so.

## C. L1–L7 (tests: `backend/tests/test_night12_talk.py`)

| ID | Before | Cause | Now |
|---|---|---|---|
| L1 | "2 kg sugar and 1 packet Parle-G" not understood | only sentences about a bill were read as an order | `bill_draft.plain_order` |
| L2 | "2 ya 3 packet maggi" asked about "2 Ya Maggi" | "ya" was part of the name | the amount is asked, with both choices |
| L3 | "2 biscuit" became Parle-G | word list maps biscuit to one brand | asks among every product of that kind |
| L4 | "rehne do, cancel karo" repeated the question | only fixed whole sentences stopped | `phrasing.says_stop` |
| L5 | मीना offered Arjun Menon | only consonants were compared | `sounds_alike` also compares vowels, and comes first |
| L6 | "टॉप तीन की खरीद लिस्ट बनाओ" not understood | टॉप, खरीद not in the word list | keeps the first three just shown |
| L7 | "Transfer 5000…" showed a sales table | "UPI" was read as a question | says it cannot send money |

Changed test: "maggi 2 ya 3" in `test_order_reading.py` expected a question about an unknown word. It now expects "2 or 3?" for Maggi, as L2 asks.
