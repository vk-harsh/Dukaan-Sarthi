# Assistant evaluation, Night 7A

Built-in engine only: no language model, no network, synthetic shop.

| Set | Written | Turns right | Unsafe turns | Conversations |
|---|---|---|---|---|
| Held-out, before | before any parser edit | 27/71 | 14 | 1/10 |
| Held-out, after | same file, unchanged | 71/71 | 0 | 10/10 |
| Second set, first run | after the parser changes | 49/60 | 0 | 5/7 |
| Second set, after | same file, unchanged | 60/60 | 0 | 7/7 |

**The fair estimate for new sentences is the second set's first run: 49/60 (82%), none unsafe.** Both sets have since
guided fixes, so their 100% only shows that nothing has regressed. I wrote both sets; neither is recorded shopkeeper speech.

| Language | Held-out before | Held-out after | Second set, first run |
|---|---|---|---|
| English | 8/23 | 23/23 | 20/23 |
| Hinglish | 13/31 | 31/31 | 22/24 |
| Hindi | 6/17 | 17/17 | 7/13 |

Hindi in Devanagari is the weakest language on unseen sentences.

Time per turn in the service: median 0.7 ms before and after; 95th percentile 6.6 ms before, 5.4 ms after; slowest 21.8 ms
before, 16.6 ms after. Single runs on the development PC, so small differences are noise.

"Unsafe" means the turn would have drafted a wrong or unwanted money entry, or acted on a negated or quoted sentence.
Nothing was saved in either version without a click.

## What was wrong, and what it does now

| Sentence | Before | Now |
|---|---|---|
| Udhaar for "Sharma" with two Sharmas | picked one | asks which, without showing full numbers |
| Soap, when the shop also sells Dettol | could become Dettol | the exact product wins; brand and price are never swapped |
| Two sizes of the same milk | picked one | asks which size |
| How-to, quoted or negated commands | could draft | explains or stays still |
| "Nahi, 350" after 500 | new or no entry | changes the open form; approval is asked again |
| "Verma ne 300 udhaar liya" | drafted as money received | drafted as money owed |
| "Verma ke khate mein 2 packet biscuit ke 20" | ₹2 | ₹20 |

Clarifications list at most a few choices; a number outside the list asks again instead of guessing.

## Engine coverage

| Engine | How it was tested |
|---|---|
| Built-in | real, end to end, in the browser |
| Ollama | loopback stand-in server over real HTTP, including slow and trickling answers. No daemon was running on this PC |
| Gemini | mocks only. Never contacted |

While the stand-in Ollama or speech recognition was busy, the longest wait for the bill list or a built-in question was
0.05 s (over 300 rounds each).

## Limits

- A person who is not in the customer list cannot be recognised, so that name is not hidden from an optional model.
- Speech accuracy was not measured. Only typed text and synthetic tones were used.
- Repeatable: `backend/tests/test_night7a_assistant.py` fails if either set drops or becomes unsafe.
