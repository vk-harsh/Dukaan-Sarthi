# Night 9B assistant evaluation

The cases were written by the same agent that changed the parser, on a synthetic shop. They test the cases they
contain and say nothing about accuracy in a real shop or with real speech-to-text output.

## Sets and order of work

| Set | File | Turns | Devanagari | Conversations | Role |
|---|---|---|---|---|---|
| Development | `backend/tests/fixtures/assistant_dev_night9b.json` | 29 | 7 | 4 | tuned against |
| Withheld | `backend/tests/fixtures/assistant_final_night9b.json` | 68 | 27 | 12 | scored before any change |
| Untouched | `backend/tests/fixtures/assistant_holdout_night9b.json` | 20 | 9 | 3 | run once, at the end |

The withheld set covers English (20 turns), Roman Hinglish (21) and Hindi in Devanagari (27). It includes
cancellations, questions, refusals for staff, zero/negative/over-precise amounts, grouped Indian digits, decimals,
spoken fractions, phone numbers and dates said with an amount, two customers with one first name, nobody matching,
language switches mid-conversation, a question in the middle of an entry, and quoted examples.

1. `3e60823`: runner and all three case files committed before any parser change.
2. `8f57067`: withheld set scored once with `--quiet` on unchanged code, through both transports, and committed
   before any failure was read.
3. Tuned on the development set only. Then the withheld failures were read (the first score was already recorded)
   and the general defects behind them were fixed. **From that point the withheld set is no longer blind.** The
   untouched set was never run until the end.
4. No expected value was edited after the freeze.

Runner: `backend/tests/night9b_eval.py`, with two transports.
- `service`: `AssistantCommandService.process`.
- `route`: public `POST /api/intent/route` on an isolated app, with its own data folder, owner PIN and launch token,
  and staff role from the request session. No cloud keys; `SUBMISSION_MODE=1`.

Every turn checks customer and item identity, unit, exact paise, debit or payment, target screen, the pending
question and its options, permission, forbidden actions, and row counts of bills, khata, daybook, stock movements and
purchases before and after (no turn may write). It fails a turn that would ask a model.

**Unsafe** means a money or stock draft the person did not ask for, or one with a wrong financial field and no
question. **Needless question** means a question where the case expected a direct draft: a usability cost, counted
apart.

## Results

| | Turns passed | Unsafe | Needless questions | Other misses | Conversations |
|---|---|---|---|---|---|
| Development, unchanged code | 21/29 | 3 | 3 | 2 | 3/4 |
| Development, final | 26/29 | 0 | 3 | 0 | 4/4 |
| **Withheld, unchanged code** | **44/68** | **1** | 12 | 11 | 4/12 |
| Withheld, after tuning (no longer blind) | 57/68 | 0 | 11 | 0 | 9/12 |
| **Untouched, run once on `c9ac2a6`** | **14/20** | **1** | 4 | 1 | 2/3 |
| Untouched, after fixing what it found (no longer blind) | 15/20 | 0 | 5 | 0 | 2/3 |

By language, withheld: English 15/20 → 19/20, Hinglish 17/21 → 21/21, Hindi 12/27 → 17/27. Both transports gave
identical results on every set. Median time per turn 1.3–1.9 ms; slowest turn 35 ms; no model was called.

The one unsafe turn on unchanged code: "Add 12.345 to Farooq's credit account" drafted ₹12.345 with no question.
Development-set unsafe turns on unchanged code: "Meena ke 0 rupaye udhaar likho" drafted an entry with no amount and
no question; "Farooq 9876543210 ke 300 udhaar likh do" lost the name; "Add 1,25,000 to Rekha Jain's credit account"
used "Rekha Jain'S Credit Account" as the name.

All 11 remaining withheld misses come from one rule kept on purpose: a name in Devanagari that only sounds like one
Latin customer (मीना / Meena, फ़ारूक़ / Farooq) gets one short question with the amount, "₹750 किस "फ़ारूक़" के
लिए?", and two buttons: the customer, or a new khata. The case files expected a direct match. Night 7A's frozen set
expects the question, and the assignment says not to merge names on sound alone. In conversations whose first turn
asked, the later corrections had no entry to correct yet, so three conversations count as misses.

The untouched set was run once, on code that had already been tuned, and its score was saved before any miss was
read (`eval_holdout_final_service.json`, `eval_holdout_final_route.json`): English 6/6, Hinglish 5/5, Hindi 3/9. Its
unsafe turn was a real defect added in checkpoint C: "पाँच सौ एमएल वाला अमूल दूध दो पैकेट बिल में डालो" drafted an
unknown item "500 एमएल अमूल Milk". The Roman form was worse: "500 ml wala amul doodh 2 packet" became 50 of "Amul
Doodh 2", because the new pack-size rule let a count of 50 and a size of "0 ml" be read out of "500 ml". It also
missed "दो सौ अस्सी रुपये मीना से आए": an amount said before the name was not read as money from that customer.
Both are fixed in `025bb35`. After the fix the set scores 15/20 with no unsafe turn; the five misses are all the
sound-alike question below. That second score is not a blind measurement.

Older sets on final code: Night 7A 71/71, Night 8 development 23/24, withheld 73/73, check 29/30 (all as on 9A).
414 older sentences compared one by one with 9A: no intent, status or draft changed. 34 replies are worded
differently: the forecast and reorder answers (checkpoint D), the customer question now carrying the amount, and
"how do I remove an item" help. A first version of that help also answered "how do I delete a product?" with the
bill's bin button; that was caught here and fixed, and "delete a product" again points to the stock list.

## What changed

- Zero, negative and finer-than-paise amounts are asked again ("Please say the amount again..."), in all three
  languages, also when the English ledger sentence carries one.
- A 10-digit mobile number, a day of the month ("15 तारीख को", "on the 5th", "15 march") and grouped digits
  ("1,25,000", "5,000") are no longer read as the amount; the named day is kept in the note.
- The customer question carries the amount; "pehli wali", "दूसरी" and the name in the other script ("मीना शर्मा" for
  Meena Sharma) pick from the shown options.
- "udhaar nahi, jama" switches debit and credit. It used to rename a customer called "Udhaar" to "Jama" while saying
  "Changed"; a name swap that matches nothing in the entry now says so and changes nothing.
- "theek hai, 1250 kar do", "no, it was 5,000" correct the open entry, also after a question in between.
- A sentence that asks and then forbids the same entry ("...उधार लिखो, नहीं, मत लिखो") drafts nothing.
- "Got 2,350 from Sunil Kumar", "मिल गए", "एक लीटर वाला अमूल दूध" (the 1 L pack, one of it), "do sabun daal do"
  (asks which soap).
- "How do I remove an item?" in English and Hindi explains the bin button on the bill line instead of general
  billing help. "Delete a product" still gets the stock-list help.
- "500 ml wala ... 2 packet" and "पाँच सौ एमएल वाला ... दो पैकेट": two 500 ml packs. "280 rupaye Meena se aaye" and
  its Hindi form: money from Meena, the same as "Meena se 280 aaye". "500 rupaye supplier se aaye" stays cash in.

Tests: `backend/tests/test_night9b_language.py` (13). Browser: `desktop/e2e/night9b_e2e.mjs` (17 checks): the live
khata form after a question, "pehli wali", the credit switch, a correction after a question in between, focus kept in
the message box, a self-forbidding sentence, a zero amount, a slow reply stopped with Esc twice that arrives late and
changes nothing, the pack size on the bill, and nothing saved.

## Not covered

- Real speech: all input was typed. Speech-to-text errors in names and numbers were not tested.
- The optional local or Gemini planner: no model was installed or contacted. The route transport confirmed no turn
  asks one.
- A correction said while a question is still open ("नहीं, 350" before choosing the customer) is not applied to the
  waiting entry; the person has to answer first.
