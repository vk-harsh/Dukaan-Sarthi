# Sarthi on unfamiliar sentences

All results are typed text on a synthetic shop, with no model, no internet and no microphone. The sets are small and
written by the same person who changed the parser, so they show direction. They do not show how accurate Sarthi will
be with a real shopkeeper.

## Results

"Wrong draft" means the open form held something the person did not ask for, with no question. Nothing is ever saved
by a sentence; a wrong draft still needs someone to miss it and click Save.

| Set | When | Correct | English | Hinglish | Hindi | Wrong drafts | Needless questions |
|---|---|---|---|---|---|---|---|
| Final, 73 turns | before any change | 25 | 7/17 | 6/18 | 12/38 | 15 | 2 |
| **Final, 73 turns** | **first run after the changes, never looked at before** | **64** | 16/17 | 15/18 | 33/38 | **5** | 1 |
| Final, 73 turns | after fixing what that run showed | 73 | 17/17 | 18/18 | 38/38 | 0 | 1 |
| Check, 30 turns | before those fixes | 21 | 4/8 | 8/9 | 9/13 | 4 | 0 |
| **Check, 30 turns** | **first run after those fixes** | **25** | 5/8 | 8/9 | 12/13 | **2** | 0 |
| Check, 30 turns | after fixing what that run showed | 29 | 7/8 | 9/9 | 13/13 | 0 | 0 |
| Development, 24 turns | before / now | 8 / 23 | 4/7 → 7/7 | 1/8 → 7/8 | 3/9 → 9/9 | 6 / 0 | 2 / 2 |
| Night 7A sets, 71 + 60 turns | before / now | 131 / 131 | | | | 0 / 0 | |

**The two bold rows are the honest ones: 64 of 73 and 25 of 30.** The rows at 73 and 29 only say that the
sentences I had already seen now work. On new sentences, expect roughly one in eight to need rephrasing.

Whole conversations correct on the final set: 2 of 11 before, 10 of 11 on the first run after.

Typical time to understand a sentence: 3 to 7 ms in every language; the slowest was 57 to 90 ms.

## Wrong money, separately

Of the 15 wrong drafts before the changes:

| Kind | Count | Example |
|---|---|---|
| Wrong rupees, could be saved | 5 | `Meenakshi ke khaate mein sava do sau likh lo udhaar` drafted ₹200, should be ₹225 |
| Right rupees under a second spelling of the same customer | 1 | `farukh` instead of Farooq |
| A line with no price, which Billing refuses to save | 8 | `दो किलो सोना मसूरी चावल` did not find Sona Masoori Rice |
| Knock-on from the sentence before | 1 | |

The first runs after the changes still had these, now fixed:

- `Sunil Kumar paid back two hundred and fifty rupees` drafted **₹50**. This was mine, and worse than before.
- `गुरप्रीत सिंह` and `farukh` would each have started a second khata for an existing customer.
- `Anil Kumar se saadhe nau sau mile` went to the daybook as plain cash, leaving his dues unchanged.
- `200 ka toor dal de do bill mein` added a line without a price.

My own probing outside the sets found two more, also fixed: `Farooq ne 500 nahi diye` ("did not pay") and
`kya Farooq ne 500 diye` ("did he pay?") both drafted a payment.

## What changed

- One number grammar: sava, paune, saadhe, dedh, dhai, paav, tens, dozens, and English amounts. A number word on its
  own is left alone, because "do" is also "give".
- A product said in Hindi letters matches one in English letters by sound. Goods match by everyday words (pyaaz,
  kanda, onion). These are kinds of goods, never brands. Two possible products are always asked.
- Another spelling of an existing customer asks first, instead of opening a second khata.
- "Make the second one 6", "pyaaz hata do", "rakam 300 kar do" change that line only. If the line is not certain,
  nothing changes. Without an open form, nothing starts.
- "Only the first two of those" keeps part of the list just shown. Sales can be asked for one earlier date.
- "Where do I…" gets help. "Did not pay" and "did they pay?" write nothing.

## Still not understood

- `sarf exel 1 kg do packet` asks "did you mean Surf Excel 1kg?". Kept: a near miss in the same letters is asked, not assumed.
- `Did Anil Kumar pay 200?` gets "I did not understand", not an answer.
- `aaj ki kamai` is answered with sales, and says so. Some people mean profit by it.
- `Farooq gave me 500 yesterday` drafts for today; the form does not take a past date from speech.

## Repeat it

```bash
cd backend
.venv/Scripts/python.exe tests/night8_eval.py --set final     # or dev, check
.venv/Scripts/python.exe -m pytest -q tests/test_night8_language.py
```

The sentences are in `backend/tests/fixtures/assistant_{dev,final,check}_night8.json`, the raw runs in
`docs/night8/eval_*.json`. The final set was committed in `36f5281`, before the parser changed in `26e918f`. One of
its cases named a tool that does not exist; the runner accepts the real name, and the first run had not answered it
either way.
