# Night 12 progress

Base `65e401f471769b3df914048699b89d9001c95c6a` (codex/night11-consolidated). Branch `codex/night12-release`, worktree `.claude/worktrees/night12`.
Tools: Python 3.10.11 (`backend/.venv` of the main checkout), Node 26.13, npm 11.12, git 2.53, 105 GB free at the start (2026-12-23).
Nothing is pushed, merged, tagged, published or installed. Raw run output stays in a private scratch folder and is not committed.

| Step | State | Evidence |
|---|---|---|
| A. Safe start | done | clean worktree at the base; hashes of the owner's four files, refs, worktrees, release folder and old media kit saved |
| B. Language test frozen | done | `backend/tests/night12_eval.py`, `fixtures/assistant_{dev,blind}_night12.jsonl`, `fixtures/night12_language.sha256` |
| C. L1–L13 | done | 7603949, fd10c66, 8e23eed, 4411cd7, 79a87cd |
| D. Assistant safety | done | 5e0f8a2 |
| E. Forecast | done | afe31e4, d2d71d4 |
| F. Full checks | passed on `e14d848` | `results/checks.json`, `LIMITS.md` |
| G. Installer | built from `e14d848`, not signed, **not installed anywhere** | `results/checks.json` |
| H. Media kit | done, outside git | section H, `results/media_kit.json` |
| I. Handoff | done | the closing message of the session |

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
| Unseen talks, last of four sets, first sentence right | 29/75 | 61/75 |
| Unseen talks, last of four sets, right at the end | 31/75 | 55/75 |

All four sets, with their first results: `LANGUAGE.md`.

DE11 is the one miss: its fixture names no bill for "1 cooking oil" then "2", so a correct bill counts as wrong. The fixture is locked and stays so.

## C. L1–L7 (tests: `backend/tests/test_night12_talk.py`)

| ID | Before | Cause | Now |
|---|---|---|---|
| L1 | "2 kg sugar and 1 packet Parle-G" not understood | only sentences about a bill were read as an order | `bill_draft.plain_order` |
| L2 | "2 ya 3 packet maggi" asked about "2 Ya Maggi" | "ya" was part of the name | the amount is asked, with both choices |
| L3 | "2 biscuit" became Parle-G | word list maps biscuit to one brand | asks among every product of that kind |
| L4 | "rehne do, cancel karo" repeated the question | only fixed whole sentences stopped | `phrasing.says_stop` |
| L5 | मीना offered Arjun Menon | only consonants were compared | `sounds_alike` also compares vowels, and comes first |
| L6 | "टॉप तीन की खरीद लिस्ट बनाओ" listed unrelated products | टॉप, खरीद not in the word list | keeps the first three just shown |
| L7 | "Transfer 5000…" showed a sales table | "UPI" was read as a question | says it cannot send money |

Changed test: "maggi 2 ya 3" in `test_order_reading.py` expected a question about an unknown word. It now expects "2 or 3?" for Maggi, as L2 asks.

## C (L8–L13) and D

Commits: `8e23eed` (raw orders), `4411cd7` (L8–L10), `79a87cd` (L11–L13), and the commit that adds this section.

| Id | What changed | Test |
|---|---|---|
| L8 | Money has at most two decimals everywhere, in tables, charts and exports | `check_money.mjs`, `night12_screens_e2e.mjs` |
| L9 | Inventory, Reports, Sarthi, alerts and the forecast report read one order quantity (`stock_status`) | `test_night12_stock.py`, `night12_screens_e2e.mjs` |
| L10 | "Not sold for N days" counts calendar days since the last real sale | `test_night12_stock.py` |
| L11 | Credit names wrap in full, no word cut, by keyboard and touch, both themes, zoom 1.25 | `night12_screens_e2e.mjs` |
| L12 | The menu name follows the saved name; a refused or blank name changes nothing | `night12_screens_e2e.mjs` |
| L13 | The shop makes room for the open assistant at every width; hit testing at four sizes | `night12_screens_e2e.mjs` |

The same browser checks on the clean base (`65e401f`) fail for L8, L9 and L13, as they should.

The "Return or cancel" note from the media kit: the Cancel button on a saved bill opens a reviewed dialog that needs a reason. Only the
old diagram was unclear.

Extra faults found while testing, all fixed:

1. Two corrections typed quickly: the first was dropped without a word, so "credit kar do" could be lost and the entry stay a credit sale
   on the review. Sentences now wait their turn. One that has to be skipped after 1.5 s is named in the chat.
2. Stop, or a newer sentence, while Sarthi was still working: its question or review could still be stored and catch the next "2".
3. "I paid the supplier" opened Inventory but not its Suppliers part. The approval button said "save" for steps that only open a page.
4. Found in my own L13 change by the older scripts, before release: the second Escape of "Esc twice" also closed the panel.

Checks at this commit: backend 1,226 passed in five parallel parts (`bash pt.sh`); browser matrix 34 runs, 31 passed at first. The other
three: `keyboard` and `night9b` were faults 1 and 4 above and pass after the fix, `local_provider` needed `SUBMISSION_MODE=0`.

One early check of mine read the books before a save had answered and failed once; it now waits for the save itself and passed 3 of 3.

Next: E, forecasts.

## E

`afe31e4` froze the plan and the candidate; the unseen run followed once. All six conditions hold, so the averaged forecast ships.
Details: `FORECAST.md`. Tests: `backend/tests/test_night12_forecast.py`, and `forecast` in `night12_screens_e2e.mjs`.

## F. Final checks

**Tested production commit: `e14d848c98b9e5b08d14e055db6b5fde8d2c25d5`.** Later commits on this branch change only `docs/night12/`.

| Check on `e14d848` | Result |
|---|---|
| All backend tests, one run | 1,370 passed, 0 failed, 0 skipped, 13 warnings, 279 s |
| Browser suites (`scripts/run_e2e_matrix.py`) | 34 of 34 at the first try, 732 counted checks |
| Eight riskiest suites, three times each on new data | 24 of 24 |
| Type check, lint, both builds, translations, money format, `git diff --check` | clean |
| Last language set again (it is no longer unseen, so this only looks for damage) | 67/75 and 66/75, 0 unsafe, 0 writes |
| Forecast series again | 0.976, as before |

Failures on the way, before the final commit:
- `79a87cd`: three browser suites failed at first. Two were real faults and were fixed; one needed its documented setting.
- before `4e1adf1`: `night12_talk` failed 1 of 4 runs at the suppliers page. A slow page lost the choice of its tab. Reproduced, fixed.
- `b331869`: everything passed, but the pictures showed a false reason. "Never more than sold" stood beside 22 bottles of water when 6 had
  been sold: the amount filled the shop's own low-stock level. The amount was right, the sentence was not. Fixed in `e14d848`; all checks,
  the build and all pictures were done again.

More faults found and fixed after D: More analysis showed rupee profit as a percentage, added GST rates as if they were rupees, and counted
bill lines as bills (`127d577`); staff could still see the owner's open purchase list; new answers appeared above that list, out of view
(`4e1adf1`); the simple forecast was scored on other days than the chosen one (`b331869`).

Two more notes on the language sets. Two openers of the second set repeat earlier ones (XL22, XL27). The sets and the parser have one author.

## G. Installer

`release/final-1.0.5/Dukaan Sarthi Setup 1.0.5.exe` in the main checkout, outside git. 383,657,221 bytes, SHA-256
`E0617B68AD6C157FECDE3B91C9E0AA03E344BAAC156801E6187BB753B4B33736`, not signed. Three kinds of proof, kept apart:

1. **Unpacked app opened:** 28 checks and a 17-check demo on throwaway shops. The order that 1.0.4 answered with "Nothing added" is read, reviewed
   and saved. The backend program was killed twice in 60 saves and lost no confirmed bill. Speech ran offline on one synthetic recording.
2. **Installer unpacked and compared:** 3,198 files, all the same as the tested app. No secrets, databases or logs.
3. **Installed on Windows: not done.** No spare computer or sandbox was available.

By hand, on a spare computer: a clean install with the unsigned warning; an update over 1.0.4 that keeps the shop's bills; the desktop shortcut
opening the app; uninstall; a real microphone, printer and scanner.

## H. Media kit

`Documents/Dukaan-Sarthi-Media-2026-12-23-e14d848-Night12`, beside the old kit, which is unchanged. It is not in git.

- 239 pictures, all taken again from the packaged `e14d848` app; none is reused. 211 keep their old ID, 28 are new.
- The folder and both ZIPs, each extracted to its own folder, pass the audit: links, IDs, sizes, claims, duplicates, private data, offline gallery.
- The directions in its RECAPTURE.md were followed from an empty folder: new shop, then all 15 numbered scripts and the packaged one. All passed.
  This found one missing command, which was added.
- The two-minute demo ran as written, by script, in 12 seconds.

The demo shop is not fully repeatable: `seed_demo_shop.py` ranks old dues by the exact time, so seeding two hours later gives 3 of 28
past repayments to other customers (dues 37,603.72 instead of 38,593.94). Bills, stock, drawer and forecast are the same. Left as it is, because
changing it would change every benchmark that uses this shop. The kit says so.
