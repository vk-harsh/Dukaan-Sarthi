# Open Questions & Clarifications

*(No blocking questions yet. Any ambiguous requirement or blocked external dependency encountered during Phases 1–8 will be logged here.)*

## Step 0 (Pre-Final-Hardening) — Truncated Prompt & Missing Inputs
1. **Truncated Specification After Phase 15 G3:** The latest specification ended mid-sentence at `G3 UX: the phone page has one big push-to-talk button, a visible mic indicator, a connected/disconnected`. **Phases 16–19** (referenced in Rule R5 `feat/p9-... to feat/p19-...`) and any remaining Phase 15 G3 requirements were cut off.
2. **Missing 31 Held-Out Questions (Phase 9 A1):** Phase 9 A1 instructs: *"Create tests/nl2sql_heldout.jsonl from the 31 questions at the end of this prompt (verbatim; also merge tests/human_questions.txt if it exists)."* Neither the 31 questions at the end of the prompt nor `backend/tests/human_questions.txt` / `backend/tests/human_intents.txt` exist yet.
3. **Human Pricing / Legal / Device Decisions (Phase 13 E4, E8, Phase 14 F4):** Plan prices, EULA, data-after-expiry policy, CA review of GST/tax-invoice vs bill-of-supply format, and real low-end Windows PC / real printer testing require owner input (also to be tracked in `docs/HUMAN_TODO.md`).
