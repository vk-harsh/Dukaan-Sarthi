# Night 8 report

Branch `codex/night8-opus-final`, from `codex/night7b-release` at `f63e3ef`. Last code commit `24dd086`. Local only:
nothing pushed, merged, published or installed. All data was synthetic.

## Verdicts

| Use | Verdict | Why |
|---|---|---|
| Offline viva | **Ready** | The three-minute demo passes with every outside address blocked. Rehearse once on the viva computer, with other programs closed |
| Real shop | **Not yet** | Not tried: real microphone and shop noise, printers, a 4 GB computer, a clean Windows install, a real shopkeeper. Installer is unsigned |

## What was wrong and is fixed

Money and records first.

| Found in Night 7B | Now |
|---|---|
| A stop in the middle of a restore could leave bills from one day and stock from another | A restore works on a checked copy and keeps a record. The next start finishes it or undoes it |
| A backup without its checksum file was accepted | Refused, and the reason is shown |
| A bill saved during a backup could be in one half of it only | Entries wait while the backup is copied |
| After an unsure save, the next bill could be thrown away with the old one | The new bill stays. Checking the records clears only the entry that was unsure |
| Another window could save old work into a restored shop | Refused, with a Reload button |
| No screen for restore | Settings → Restore a backup, owner and PIN only. See [RECOVERY.md](RECOVERY.md) |
| Hindi amounts such as sava do sau were cut to 200 | Read whole. See [ASSISTANT_EVAL.md](ASSISTANT_EVAL.md) |
| A sentence could open a second khata for a customer spelled another way | It asks who is meant |

Found late, by running everything:

- **My own regression.** `top 5 products batao` was taken as "the top five of the list just shown". The backend tests did
  not notice; the keyboard suite did. Fixed with a test. I then ran 414 sentences from the older tests through Night 7B
  and this code: one differs, on purpose (`Ramesh se do hazaar mile` now asks which Ramesh).
- With under 2.5 GB of memory free, Settings named "Ollama" in the offline-only build, and did not say that only
  hands-free listening is off. Reworded.

## Sarthi on new sentences

First run on sentences never looked at: **64 of 73, 5 wrong drafts** (before: 25 and 15). A third set, first run:
**25 of 30, 2 wrong drafts** (before those fixes: 21 and 4). Small sets, written by the person who wrote the parser.
A draft is never saved without a click.

## Tests

| Check | Result |
|---|---|
| Backend, final code, separate worktree | **618 passed, 1 failed** of 619. See the note on timing |
| Browser: 18 Night 7B configurations | 17 pass on the final commit. `home_modes / flows` passes some runs and fails others; so does Night 7B. See below |
| Browser: 4 new suites | restore 29, saves 19, language 14, demo 13: all pass on the final commit |
| Types, lint, translations, `git diff --check`, web and Electron builds | pass |

The save test was also run on the unchanged Night 7B build, where it fails as it should.

First-run failures, all kept:

| Suite | First run | After |
|---|---|---|
| keyboard | the "Ollama" wording, then `top 5 products` | both real, both fixed, passes |
| english / flows | page took over 8 s to open | passes unchanged |
| home_modes / flows | over the runner's 90 s limit; alone, 35 of 36 with one report read cut off | not caused by Night 8. Side by side, three runs each: Night 7B failed this check twice, this code once, and passed 36 of 36 twice. The test opens another page while Home is still reading its reports, so the browser cancels the read. Nothing is saved by that read |
| backend: 11 commands in 50 ms | 135 ms | passes 2 of 3 alone. Night 7B code took 33 to 85 ms in the same conditions |

A game was using most of the processor during these runs. That explains the slow ones; it did not explain the two
keyboard failures, which is why each was followed to its cause.

All 22 browser runs and the whole backend were repeated on the final commit.

Night 7B reported 502 of 502. On its own code I got 501: one test only passed on 21 December. Fixed.

## Package

| | |
|---|---|
| File | `release/night8/Dukaan Sarthi Setup 1.0.0.exe` |
| Size | 383,575,227 bytes (366 MB) |
| SHA-256 | `ab912d2c76d0952bb3cb9678b6210bf34d852ab908b946c0648750ae4f873ebb` |
| Built from | `24dd086` |
| Signed | No |
| Fallback | Night 7B installer in `release/n7b`, same checksum as before (`c782a7d6…28bd0`) |

Checked on this computer, on temporary shops, without installing:

- The packaged app opens a new shop in 12.5 s on a busy computer, and its server stops with it.
- The packaged backend, with no route to the internet: bills and credit, a backup, more entries, a refused wrong PIN, a
  restore, a forced stop and a restart. Bills, dues and stock matched the figures at the backup exactly, and the next
  invoice number followed.
- Speech: four English sentences from a Windows computer voice were heard correctly and understood, in 2 to 4 seconds
  each. This is more than loading the model on a tone, as Night 7B did. **It is not a person, not Hindi and not a
  microphone.** There is no licensed recording of real speech in the project.
- No shop data, keys, logs or licence files are inside. The only certificate file is the public list used for web
  security. The speech model and its licence notice are present.

The setup program itself was not run.

## Still open

1. Try the installer on a clean Windows computer. It is unsigned, so Windows will warn.
2. Try a real microphone, in Hindi and Hinglish, with shop noise.
3. Print one bill on the real printer.
4. Try a computer with 4 GB of memory.
5. Backups are not encrypted. Keep the USB drive safe.
6. On new sentences expect about one in eight to need rephrasing.

## What you should check (15 minutes)

1. Install on a spare computer with Wi-Fi off, and make a test shop.
2. Follow [DEMO.md](DEMO.md) once, with a clock.
3. Follow [RECOVERY.md](RECOVERY.md) once, with a USB drive.
4. Press the microphone and say five of your own sentences. Write down what it got wrong.

## Main files

- Backup and restore: `backend/bi_engine/backup.py`, `maintenance.py`, `backend/routes/backups.py`
- Restore screen and saves: `RestoreBackup.tsx`, `RestoredNotice.tsx`, `PendingSavesBanner.tsx`, `shopDrafts.ts`, `usePendingSaves.ts`
- Language: `backend/bi_engine/spoken.py`, `hinglish_lexicon.py`, `backend/asistent/phrasing.py`, `drafting.py`, `entity_resolution.py`
- Tests: `test_night8_restore.py`, `test_night8_language.py`, `night8_eval.py`, `desktop/e2e/night8_*.mjs`
