# Night 10: final engineering review

Branch `codex/night10-opus-final`, from `1e555d8` (Night 9C). Code tested and packaged: `fbbcc5b`. Later commits are
documents and the demo test script only. Nothing was pushed, merged or published. All data was synthetic.

## Verdicts

| Use | Verdict | Why |
|---|---|---|
| University demo, offline | **Ready** | The written demo was rehearsed from start to finish in the built 1.0.2 app, on a fresh 90-day shop |
| Clean Windows installation | **Unverified** | The installer is built but was not run. This computer has no Windows Sandbox or spare virtual machine. It is unsigned, so Windows will warn |
| Daily use in a real shop | **Blocked** | Not tried: a real printer, a real microphone in a noisy shop, a 4 GB computer, a clean installation, or a week of real use |

## Defects found and fixed

Each was reproduced by a failing test first, and the same test passes now.

| # | Severity | What happened | Test |
|---|---|---|---|
| 1 | Medium | A day could be closed with no cash count, or a negative one | `test_night10_ledger.py` |
| 2 | High, money | A supplier payment or purchase that was changed and sent again was answered "saved", though the change was not | `test_night10_ledger.py`, `night10_saves_e2e.mjs` |
| 3 | High, money | After a lost reply, saving a daybook entry made the credit form forget its key; saving again wrote the debt twice | `night10_saves_e2e.mjs` |
| 4 | Medium | A raw `SAVE_CONFLICT:` code was shown to the shopkeeper | same |
| 5 | Medium | The safety copy made before an upgrade could be damaged or miss the latest rows | `test_night10_recovery.py` |
| 6 | Medium | Refunds, cancellations, purchases and daybook entries showed "Network Error" when the save might have worked | `night10_saves_e2e.mjs` |
| 7 | Medium | "delhi se 3 dabbe mangwane hain" opened a ₹3 cash entry. My own mistake from Night 9B | `test_night10_language.py` |
| 8 | High, money | "मीना नंबर 2" (the second Meena) turned ₹450 into ₹2 in the draft | same |
| 9 | Medium | "Received 500 from Meena in cash" offered a new customer called "Meena in cash"; UPI payments opened as cash | same |
| 10 | High, privacy | The owner's profit answer stayed in the chat after switching to staff | `night10_assistant_e2e.mjs` |
| 11 | Medium | Reports in large text at 1024 px: figures split over two lines ("₹1,15,9 / 99") and the page ran off the side | `night10_looks_e2e.mjs` |
| 12 | High, money | "2 parle" in the bill search billed **one** packet, because "Parle-G Gold 250g" also has a 2 in it | `night10_counter_e2e.mjs` |
| 13 | Medium | A scan made before the product list had opened was dropped without a word | same |

After 12, a number in front of a name is always how many: "10 atta" is ten bags, and the tile shows "10 ×" before it is
added. Sizes ("5 kg atta") and names ("7 up", "5 star") still mean one.

The 9C demo script had two errors: it starts `scripts\run_demo.ps1`, which does not exist, and it expects three customers
called Meena, where the seeded shop has one. It also set only the data folder, so the app would have used the owner's own
window settings. `DEMO_AND_RELEASE.md` replaces it.

## Test results

| | Before (9C) | Now |
|---|---|---|
| Backend tests, one run | 682 (9C's report) | **772 passed, 0 failed** (4 min 31 s) |
| Browser runs | 24, and one with a short history (9C's report) | **29 of 29** |
| Packaged app and backend | 24 (9C's report) | **39 of 39**, and the older desktop check |
| Types, lint, both builds, translations, whitespace | | all clean |

The riskiest suites were also run three separate times: 4 browser suites and 69 backend recovery tests, no failures.

**Money.** A separate ledger, worked out by hand rules and not by the app, agrees to the paisa with drawer, credit,
supplier dues, stock, Home and Reports. This includes 8 random fortnights of sales, returns, cancellations and payments.
Purchases and supplier payments have fixed tests but are not in the random fortnights.

**Killed while saving.** The packaged backend was killed twice in the middle of 60 bills. Every bill the cashier had been
told about was there. Sending all 60 again made no second copy, and stock agreed.

**Assistant.** On 45 new requests, written and frozen before any change, 46 of 69 turns were right at first and 55 after.
This set has now been used for fixing, so it is no longer an unseen test. Of the 14 misses, 4 are refusals, 4 are needless
questions and 6 opened a form with something missing. None had a wrong amount and none saved anything. Night 9B's set is
unchanged at 57 of 68; Hindi is the weakest at 17 of 27, mostly because Sarthi always asks before matching a Hindi
spelling to an English one.

**Forecast** (synthetic data; says nothing about accuracy in a real shop). Coverage is how often the actual day fell
inside the range. It is not accuracy.

| | Next day | Next 7 days |
|---|---|---|
| Series, days scored | 12, 623 | 12, 623 |
| Better than the best simple rule | 8 | 1 |
| On 12 new series: better than the best simple rule | 6 | 4 |
| On 12 new series: better than a plain 7-day average | 7 | 6 |
| Median coverage (the range aims at 90%) | 75.0% | 80.4% |

A second scorer, written from scratch, agrees closely on the published series (7 and 1 of 12; it scores every other day). It
also scored the 12 new ones (312 days, 623 days). On the 90-day shop, tomorrow's average error was 23.7% of sales, against 24.0%
for a plain 7-day average.

9C's 9 of 24 and 76.8% are reproduced exactly; 76.8% is the median over both columns. The next-day forecast has a small
advantage. The 7-day forecast has none that can be claimed. The ranges are too narrow for the 90% they aim at. Replacing the
future values 324 times changed no selection and no range.

**Screens.** I looked at the pictures of Home, Bill, an unknown save, the A4 receipt, Credit, the approval card and Reports,
in Hindi large text at 1024×768 and English at 1366×768, dark and light, and Reports after switching to Hinglish. Overflow,
split figures, buttons in view and left-over Hindi were checked by script.

## Remaining risks

**High**
- The installer has never been run on a clean computer. It is unsigned.
- Real speech, a real printer, a 4 GB computer and a live online provider are untested. Speech was tried with one clear
  computer-made English sentence only.

**Medium**
- Purchases, supplier payments and refunds do not appear in the "could not confirm save" banner. The message is correct,
  but after closing the supplier payment form the only guard against paying twice is the refreshed amount due.
- If a day is never closed, the next day's opening cash ignores it. The app does say that days are unclosed.
- Forecast ranges are too narrow (above).
- A purchase sent again with only a changed selling price or MRP is answered as already saved.

**Low**
- `/api/bills/commit` reads a missing quantity as 1, and an empty daybook amount gives a server error. The screens prevent both.
- F9 pressed in the instant before the product list opens does not save; the item then shows on the bill, clearly unsaved.
- "aaj ka hisaab" and "कल का हिसाब" are refused; "aaj ka munafa" answers for 30 days and says so.
- An invoice number uses the clock's financial year, so one night at the end of March can differ from the business date.
- The payment report puts a refund under the way the bill was paid.

## Run it again

From `backend`, in a disposable worktree, because some tests rewrite `results/`. Set `DUKAAN_DATA_DIR` to a new folder first.

```bash
python -m pytest tests -q -p no:cacheprovider
python scripts/check_forecast_night10.py . out.json
python scripts/benchmark_night9b.py --backend . --label 10 --out bench.json
```

From the root, after `npm run build:web` in `desktop`. Set `E2E_OUT` to a new folder for each run.

```bash
python scripts/run_playwright_e2e.py night10_saves_e2e.mjs       # also night10_assistant, night10_counter
E2E_SEED_DAYS=90 python scripts/run_playwright_e2e.py night10_looks_e2e.mjs
python scripts/check_packaged_night10.py "<win-unpacked>/resources/backend/dukaan-backend.exe" 1.0.2
node desktop/e2e/night10_demo_packaged.mjs "<win-unpacked>/Dukaan Sarthi.exe" <seeded shop> <picture folder>
```

With no seed: billing, maal, wave3, professional_ui, home, keyboard, assistant_ui, uncertain_saves, shopkeeper_demo, night7a,
night8_saves, night8_restore, night8_language, night9b, night9c. With `E2E_SEED_DAYS=90`: conversation, assistant_foundation,
predictive, night8_demo. Also night9c with 5 days, local_provider with `SUBMISSION_MODE=0`, home_modes with
`NIGHT1_GROUP=flows` and `layout`, english with `NIGHT2_GROUP=flows` and `responsive`.

Recovery alone: `pytest tests/test_night10_recovery.py tests/test_night8_restore.py tests/test_night7b_backup_recovery.py tests/test_night9a_recovery.py`.

## For Codex to review

- `desktop/src/screens/bill/search.ts:41`: when a leading number is a quantity
- `desktop/src/screens/bill/ProductSearch.tsx:29`: scans kept until the list opens
- `backend/bi_engine/purchases.py:89` and `:231`: which changes make a retry a different save
- `desktop/src/screens/khata/KhataScreen.tsx:71`: one retry key per form
- `backend/bi_engine/op_store.py:323`: the copy made before an upgrade
- `backend/bi_engine/shop_ops.py:754`: closing a day needs a count
- `backend/asistent/context.py:63`: a number as a choice or as an amount
- `backend/asistent/entity_resolution.py:101`: asking when a longer form of a name exists
- `backend/bi_engine/intent_router.py:537`: what counts as cash received
- `desktop/src/components/AsistentPanel/useSarthi.ts:138`: the chat is cleared when the role changes
