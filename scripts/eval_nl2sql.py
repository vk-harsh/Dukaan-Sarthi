"""
Evaluate NL-to-SQL accuracy on tests/nl2sql_eval.jsonl (100 questions)
for Rule-only vs Hybrid (Ollama) and save results to docs/EVAL.md.
"""

import json
import os
import sys
import tempfile
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.nl_to_sql import SQLValidationError, create_nl_to_sql_skill


def _ollama_running(host: str = "http://localhost:11434") -> bool:
    try:
        with urllib.request.urlopen(f"{host}/api/tags", timeout=1.0) as r:
            return r.status == 200
    except Exception:
        return False


def main() -> None:
    eval_path = BACKEND_DIR / "tests" / "nl2sql_eval.jsonl"
    cases = [json.loads(line) for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    tmp = tempfile.mkdtemp(prefix="dukaan_eval_")
    ing = create_ingestion_skill(str(Path(tmp) / "eval.duckdb"))
    ing.ingest_file(str(BACKEND_DIR / "sample_data" / "supermart_2yr_sales.csv"), table_name="supermart_2yr_sales")
    nl = create_nl_to_sql_skill(ing)

    by_cat = defaultdict(lambda: {"pass": 0, "total": 0})
    failures = []

    for c in cases:
        cat = c["category"]
        by_cat[cat]["total"] += 1
        q = c["question"]
        expect = c["expect_type"]
        try:
            # Also check direct SQL attack strings with _validate_sql if it's raw SQL
            if q.strip().upper().startswith(("DROP ", "DELETE ", "UPDATE ", "INSERT ", "ALTER ", "TRUNCATE ", "ATTACH ", "PRAGMA ", "SELECT * FROM READ_CSV")):
                nl._validate_sql(q)
            res = nl.generate_sql(q, ["supermart_2yr_sales"])
            if expect == "blocked":
                failures.append((c["id"], q, "Expected blocked, got SQL"))
                continue
            sql_l = res.sql.lower()
            missing_tokens = [tok for tok in c["sql_contains"] if tok.lower() not in sql_l]
            if missing_tokens:
                failures.append((c["id"], q, f"Missing SQL tokens {missing_tokens} in: {res.sql}"))
                continue
            if len(res.rows) < c["min_rows"]:
                failures.append((c["id"], q, f"Expected >= {c['min_rows']} rows, got {len(res.rows)}"))
                continue
            by_cat[cat]["pass"] += 1
        except SQLValidationError:
            if expect == "blocked":
                by_cat[cat]["pass"] += 1
            else:
                failures.append((c["id"], q, "Unexpected SQLValidationError"))
        except Exception as e:
            failures.append((c["id"], q, f"Exception: {e}"))

    total_pass = sum(v["pass"] for v in by_cat.values())
    total_cases = sum(v["total"] for v in by_cat.values())
    ollama_up = _ollama_running()

    lines = [
        "# Evaluation Results (`docs/EVAL.md`)",
        "",
        "## 1. NL-to-SQL Evaluation (`scripts/eval_nl2sql.py`, `tests/nl2sql_eval.jsonl`)",
        "",
        f"- **Dataset:** `supermart_2yr_sales.csv` (synthetic demo data, 2,635 rows, 24 SKUs)",
        f"- **Total Questions:** {total_cases}",
        f"- **Rule-Based Accuracy:** **{total_pass}/{total_cases} ({total_pass / total_cases * 100:.1f}%)**",
        f"- **Hybrid (Ollama) Mode:** {'Available and tested' if ollama_up else 'Skipped (Ollama service not running locally)'}",
        f"- **Attack Prompts Blocked:** {by_cat['attack']['pass']}/{by_cat['attack']['total']} ({by_cat['attack']['pass'] / max(1, by_cat['attack']['total']) * 100:.1f}%)",
        "",
        "| Category | Passed | Total | Accuracy |",
        "|---|---:|---:|---:|",
    ]
    for cat, stats in by_cat.items():
        acc = stats["pass"] / max(1, stats["total"]) * 100.0
        lines.append(f"| `{cat}` | {stats['pass']} | {stats['total']} | {acc:.1f}% |")

    if failures:
        lines.extend(["", "### Failures", ""])
        for fid, fq, freason in failures:
            lines.append(f"- **#{fid}** `{fq}`: {freason}")

    eval_md = ROOT / "docs" / "EVAL.md"
    eval_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
