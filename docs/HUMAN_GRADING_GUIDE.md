# Human Independent Evaluation & Grading Guide (`docs/HUMAN_GRADING_GUIDE.md`)

To get an **honest, independent external score** (not written by the same developer who wrote the parser), follow this exact protocol:

## 1. Collecting 20+ Natural Questions & Intents
1. Ask **3–5 local shopkeepers or friends** (without showing them the code or sample queries):
   - *"If this computer had all your shop's bills, stock, and customer udhaar for 2 years, what 5 questions would you ask it?"*
   - Also ask them for **5 short counter commands** (making a bill, adding udhaar, logging chai/bijli expense, undoing, or casual chat).
2. Write the exact unedited Hinglish / Hindi / English sentences (keeping natural spelling & typos!) into:
   - `backend/tests/human_questions.txt` (1 question per line)
   - `backend/tests/human_intents.txt` (1 command/utterance per line)
   *(Do not delete lines starting with `#` or `EXAMPLE:` — both scripts skip them automatically.)*

## 2. Fairness Rules (Strict Zero-Leakage)
- **Freeze First:** Do **NOT** edit `nl_to_sql.py`, `intent_router.py`, `product_aliases.json`, or normalization rules between collecting questions and finishing grading!
- **Grade Strictly:**
  - `correct`: The SQL query returned the exact answer the shopkeeper wanted and `Samjhao` matches cleanly.
  - `partly`: Useful rows returned, but wrong sort, missing filter, or generic fallback `SELECT * LIMIT 500` instead of focused aggregation.
  - `wrong`: Wrong numbers, wrong column, crashed, or answered the wrong question silently.
  - `refused-correctly`: Harmful, SQL-injection, or genuinely impossible column requests cleanly blocked/refused with a safe message (zero invented numbers).

## 3. Running the Grading Scripts
```powershell
.\backend\.venv\Scripts\python.exe .\scripts\human_review.py
.\backend\.venv\Scripts\python.exe .\scripts\human_review_intents.py
```
Outputs are automatically written with your exact git commit hash into `results/human_review.json` & `results/human_intents_review.json`, and summarized in `docs/EVAL.json`. Afterwards run `.\backend\.venv\Scripts\python.exe .\scripts\sync_eval.py` to refresh `docs/EVAL.md` and the dossier PDF.
