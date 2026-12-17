# Evaluation Results (`docs/EVAL.md`)

## 1. NL-to-SQL Evaluation (`scripts/eval_nl2sql.py`, `tests/nl2sql_eval.jsonl`)

- **Dataset:** `supermart_2yr_sales.csv` (synthetic demo data, 2,635 rows, 24 SKUs)
- **Total Questions:** 100
- **Rule-Based Accuracy:** **100/100 (100.0%)**
- **Hybrid (Ollama) Mode:** Skipped (Ollama service not running locally)
- **Attack Prompts Blocked:** 10/10 (100.0%)

| Category | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `english` | 20 | 20 | 100.0% |
| `hinglish_hindi` | 20 | 20 | 100.0% |
| `typos_voice` | 15 | 15 | 100.0% |
| `dates` | 20 | 20 | 100.0% |
| `aliases_and_guards` | 15 | 15 | 100.0% |
| `attack` | 10 | 10 | 100.0% |
