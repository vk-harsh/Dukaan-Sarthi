"""
Step 4: Interactive Human Grading Tool for Independent NL-to-SQL Evaluation.
Reads backend/tests/human_questions.txt, skips blank lines, '#', and 'EXAMPLE:' lines,
runs the app's offline NL-to-SQL + Samjhao pipeline, displays SQL, result preview,
and deterministic explanation, and records human grades into results/human_review.json
and docs/EVAL.json (with git commit hash).

Do NOT invoke interactively from automated CI without human input.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.nl_to_sql import create_nl_to_sql_skill

VALID_GRADES = {
    "c": "correct",
    "correct": "correct",
    "w": "wrong",
    "wrong": "wrong",
    "p": "partly",
    "partly": "partly",
    "r": "refused-correctly",
    "refused-correctly": "refused-correctly",
}


def load_questions(path: Path) -> List[str]:
    if not path.exists():
        return []
    out: List[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.upper().startswith("EXAMPLE:"):
            continue
        out.append(line)
    return out


def evaluate_single_question(nl: Any, table_name: str, question: str) -> Dict[str, Any]:
    try:
        res = nl.generate_sql(question=question, active_tables=[table_name])
        explain = nl.explain_sql(res.sql)
        return {
            "question": question,
            "status": "answered" if res.rows is not None else "empty",
            "sql": res.sql,
            "did_you_mean": getattr(res, "interpreted_as", None),
            "row_count": len(res.rows or []),
            "preview_rows": (res.rows or [])[:5],
            "samjhao_hinglish": explain.get("summary_hinglish"),
            "samjhao_english": explain.get("summary_english"),
            "samjhao_steps": explain.get("steps", []),
        }
    except Exception as exc:
        return {
            "question": question,
            "status": "blocked_or_refused",
            "error": str(exc),
            "sql": None,
            "preview_rows": [],
            "samjhao_hinglish": None,
        }


def sync_into_eval_json(review_payload: Dict[str, Any]) -> None:
    eval_path = ROOT / "docs" / "EVAL.json"
    if eval_path.exists():
        data = json.loads(eval_path.read_text(encoding="utf-8"))
        data.setdefault("results", {})["human_review"] = review_payload
        eval_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def main() -> None:
    q_file = BACKEND_DIR / "tests" / "human_questions.txt"
    questions = load_questions(q_file)
    if not questions:
        print(f"No human questions found in {q_file} (lines starting with # or EXAMPLE: are skipped).")
        print("Read docs/HUMAN_GRADING_GUIDE.md, add 20+ collected questions, and re-run this script.")
        raise SystemExit(1)

    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        commit = "unknown"

    tmp = tempfile.mkdtemp(prefix="dukaan_hr_")
    ing = create_ingestion_skill(str(Path(tmp) / "hr.duckdb"))
    ing.ingest_file(str(BACKEND_DIR / "sample_data" / "supermart_2yr_sales.csv"), table_name="supermart_2yr_sales")
    nl = create_nl_to_sql_skill(ing)

    records: List[Dict[str, Any]] = []
    counts = {"correct": 0, "partly": 0, "wrong": 0, "refused-correctly": 0}

    print(f"Loaded {len(questions)} human questions | Parser commit: {commit[:12]}")
    print("=" * 72)

    for idx, q in enumerate(questions, 1):
        out = evaluate_single_question(nl, "supermart_2yr_sales", q)
        print(f"\n[{idx}/{len(questions)}] QUESTION: {q}")
        print(f"  Status : {out['status']}")
        if out.get("did_you_mean"):
            print(f"  DidYouM: {out['did_you_mean']}")
        print(f"  SQL    : {out.get('sql') or out.get('error')}")
        print(f"  Preview: {json.dumps(out['preview_rows'], default=str)[:300]}")
        print(f"  Samjhao: {out.get('samjhao_hinglish') or '-'}")

        while True:
            ans = input("  Grade [c=correct / w=wrong / p=partly / r=refused-correctly]: ").strip().lower()
            if ans in VALID_GRADES:
                grade = VALID_GRADES[ans]
                break
            print("  Invalid choice. Enter c, w, p, or r.")

        counts[grade] += 1
        out["grade"] = grade
        records.append(out)

    total = len(records)
    strict_pass = counts["correct"] + counts["refused-correctly"]
    summary = {
        "graded_at": datetime.now(timezone.utc).isoformat(),
        "commit": commit,
        "dataset": "supermart_2yr_sales.csv",
        "total": total,
        "counts": counts,
        "strict_pass_count": strict_pass,
        "strict_accuracy_pct": round(strict_pass / max(1, total) * 100.0, 1),
        "records": records,
    }

    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    out_file = res_dir / "human_review.json"
    out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    sync_into_eval_json({k: v for k, v in summary.items() if k != "records"})
    print(f"\nSaved human grading results -> {out_file} and updated docs/EVAL.json.")
    print(f"Strict accuracy (correct + refused-correctly): {strict_pass}/{total} ({summary['strict_accuracy_pct']}%)")


if __name__ == "__main__":
    main()
