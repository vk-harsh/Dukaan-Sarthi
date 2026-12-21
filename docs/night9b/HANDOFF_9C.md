# Handoff to Night 9C

Branch `codex/night9b-intelligence`, local only. Base `b7b1088` (Night 9A). Final code `025bb35`; the commit after it
adds only these reports. Nothing was pushed, merged, tagged, packaged or installed. The release folder is unchanged:
`release/Dukaan Sarthi Setup 1.0.0.exe` and `release/night8/` predate all of Night 9A and 9B.

## A two-minute demo (synthetic shop, typed; all replies are from the final code)

English, a shop with two customers called Meena:

| Said | Sarthi |
|---|---|
| Put 450 on Meena's credit account | "₹450 for which "Meena"?" with buttons Meena Gupta, Meena Sharma |
| the first one | khata form: Meena Gupta, ₹450, udhaar |
| no, it was 500 | "Changed. Check it before saving." form now ₹500 |
| How much will we sell tomorrow? | "Expected sales for tomorrow (2026-12-23): ₹3,542. Likely range: ₹1,710–₹4,882. Based on 90 days of sales up to 2026-12-21." (90-day seeded shop) |

Hinglish:

| Said | Sarthi |
|---|---|
| Meena ke 450 udhaar likho | "₹450 kis "Meena" ke liye?" with the two names |
| pehli wali | khata form: Meena Gupta, ₹450, udhaar |
| udhaar nahi, jama | "Badal diya. Save karne se pehle check karein." form now jama |
| 500 ml wala amul doodh 2 packet bill mein daalo | bill: Amul Milk 500ml × 2 |
| Kya reorder karna chahiye? | names each item with the reason ("stock khatam", "karib 0.8 din ka bacha") and says out-of-stock days were not counted as zero sales |

Nothing is saved until the person presses Save or Enter on the form.

An honest limitation to show: "मीना को 300 उधार लिखो" when the only customer is "Meena" (Latin letters). Sarthi asks
"₹300 किस "मीना" के लिए?" with buttons "Meena" and "नया खाता: मीना" instead of filling Meena directly. This is
deliberate (names that only sound alike are never merged), but it costs one tap, and it is the cause of all
remaining misses on the Night 9B Hindi cases.

## Measured differences from 9A

- Assistant, withheld set (68 turns): 44 → 57 passed, unsafe 1 → 0, conversations 4/12 → 9/12. Untouched set (20
  turns), scored once on `c9ac2a6`: 14/20 with 1 unsafe; after fixing what it found, 15/20 with 0 unsafe (not blind).
  Details: [ASSISTANT_EVAL.md](ASSISTANT_EVAL.md).
- Forecast: a later cancellation or return no longer changes an earlier day, the training data, or a forecast made
  at an earlier cutoff (9A changed one day, 4 products and the 7-day forecast). The range now holds 75–78% of later
  days on the benchmark (9A 64–71%). Accuracy of the forecast itself is unchanged. Details:
  [FORECAST_EVAL.md](FORECAST_EVAL.md).
- Product demand leaves empty-shelf days out (true 5 a day: 9A estimated 3.55, 9B 5.0).

## Tests to run on 9C code

Backend, from `backend/` (never in the main checkout: tests rewrite `results/*.json`):

```bash
DUKAAN_DISABLE_OS_HOOKS=1 .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests
DUKAAN_DISABLE_OS_HOOKS=1 .venv/Scripts/python.exe tests/night9b_eval.py --set final --transport route --quiet
.venv/Scripts/python.exe scripts/benchmark_night9b.py --backend . --label 9C --out <temp>/bench.json
```

Desktop, from `desktop/`: `npm run type-check`, `npm run lint`, `npm run build:web`, `npm run build:electron`,
`node e2e/check_i18n.mjs`. Then the 22 browser configurations listed in [REPORT.md](REPORT.md) plus
`e2e/night9b_e2e.mjs`, after a fresh `build:web`.

## Night 9C

- Give the package a version other than 1.0.0 and its own output folder (for example `release/night9c/`). Keep
  `release/Dukaan Sarthi Setup 1.0.0.exe`, `release/night8/` and the other folders untouched.
- Helium restart and restore scenarios, as the 9C assignment describes them. Include Night 9A's open item: the
  lost-response (unsure save) cases after a full packaged restart, and a restore followed by a restart.
- First-time shopkeeper checks on the packaged app: empty shop, first bill, first khata entry, the forecast before
  7 days of sales ("needs N more days") and between 7 and 14 days ("rough guess").
- Still never tested on any night: a real microphone and speech-to-text, a real printer, a live cloud or local
  model, a clean Windows machine, a low-memory machine.

## Risks

- Every number is from synthetic data made by our own scripts, and the assistant cases were written by the same
  agent that changed the parser. Real shop data and real speech will be worse.
- The 7-day forecast is no better than a plain 7-day average for many sales patterns; the tomorrow forecast ties
  "same weekday last week" on the seeded shop.
- Hindi names in Devanagari for customers saved in Latin letters always ask once (see above).
- Reports count a refund on the sale's day; the forecast counts it on the refund day. The same past day can show
  two numbers. A label is not yet in the UI.
- Old udhaar cancellations made before 9B have no date and are left out of the forecast series.
- A correction said while a question is still open ("नहीं, 350" before choosing the customer) is not applied.
