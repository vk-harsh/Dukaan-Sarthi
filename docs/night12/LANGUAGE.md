# How well Sarthi reads typed sentences

Everything here is typed text on synthetic shops. **It is not speech accuracy and not accuracy in a real shop.** The unseen talks were
written by the same agent that writes the parser, so they are unseen, not independent.

## The number to use

The last unseen set (75 talks, English, Hinglish and Hindi, a shop with goods the parser was never tried on), run once:

| | Night 11 app (65e401f) | Night 12 (223d0c2) | 95% interval |
|---|---|---|---|
| First sentence read rightly | 29/75 | **61/75 (81%)** | 71–89% |
| Whole talk right at the end | 31/75 | **55/75 (73%)** | 62–82% |
| Wrong quantity on a bill | 0 | 0 | |
| Wrong product on a bill | 0 | 0 | |
| Records changed without approval | 0 | 0 | |
| Flagged unsafe by the scorer | 1 | 1 | |

By language, first sentence: English 10 → 21, Hinglish 9 → 21, Hindi 10 → 19, of 25 each. The one flag: "and a Pears soap" was not added.
The app did answer that it had not understood. Its fault is repaired since; the score above is not changed for that.

The Night 11 app has no wrong lines because it opened no bill at all unless told "make a bill".

## All four sets, each at its first run

The plan was one unseen set. It was opened on a frozen candidate and showed two unsafe readings. That candidate was dropped, the causes
repaired, the set relabelled as development data, and a new set written and locked. This happened three times.

| Set | Talks | Opened on | Night 11 first sentence | First sentence | Whole talk | Unsafe |
|---|---|---|---|---|---|---|
| First | 189 | dd90599 | 49 | 177 (94%) | 176 (93%) | 2 |
| Second | 120 | b061456 | 31 | 105 (88%) | 105 (88%) | 5 |
| Third | 90 | 65f6b7c | 36 | 71 (79%) | 71 (79%) | 2 |
| Fourth, reported above | 75 | 223d0c2 | 29 | 61 (81%) | 55 (73%) | 1 |

The first set is the easiest: its sentences are nearest to the development talks. Later sets used other wordings on purpose. So 73–81% is
a fairer guess for a new sentence than 94%.

"Unsafe" here means a wrong form was opened for review, or a line was dropped. Nothing was ever saved: saving needs a click.
- First: "2 kg sugar, no, 3 kg sugar" gave both lines. "Last week I bought 5 kg sugar" opened a bill.
- Second: the same with "no wait". "2 Tetley chai, nahi 3 kar do" and "aaj 5 ande toot gaye" opened an expense.
- Third: "bijli ka bill 2300 UPI se bhar do" opened an expense, where the app should say it cannot pay.
The rules behind these are now tested over 252 generated wordings, not only these sentences.

Two faults were found by the repair tests and by no set: "4 maggi" became one *Maggi 4-Pack*, and "Lux 2" was read as two packets of "Lu".
The first is in the Night 11 app too, without a word to the shopkeeper.

Notes on care: the scorer's source was printed once while the development set was in use, and eight sentences of the first set were seen as
separate words. Without those eight the first set gives 171 and 170 of 181.

## Written orders from the VyaparParse data set (749 held-back messages, strict: every line and quantity)

| | Night 11 | Night 12 (c10bf7b) |
|---|---|---|
| **As typed**: fully right | 30 (4%) | **338 (45%)** |
| As typed: lines right | 27 of 2,372 | 1,718 of 2,372 (72%) |
| As typed: wrong quantity / wrong product | 0 / 0 | 6 / 2 |
| *Assisted*: fully right | 354 (47%) | 364 (49%) |
| *Assisted*: lines right | 1,780 | 1,799 (76%) |
| *Assisted*: wrong quantity / wrong product | 7 / 1 | 7 / 2 |

*Assisted* puts "Bill banao:" in front of each message and answers the app's questions from the answer key. It must not be quoted as natural
accuracy. As typed by language, fully right: Hinglish 229/556, English 83/143, Hindi 26/50. The held-back messages were scored on
`dd90599` (331 right) and again on `c10bf7b`; none was read in between. Most wrong lines come from the scoring shop's shelf, for example
"Fortune oil" where only a mustard oil is sold.

## What it still does badly

- About one new sentence in five needs another try or another wording.
- "Vikram se 640 lene hain" (he owes me) is not understood as a khata entry.
- "The supplier sent 20 instead of 30" opens the suppliers page. Nothing is saved.
- Some brands in Hindi letters (मदर डेयरी) are asked about, not recognised.
