"""
Step 4: Interactive Human Grading Tool for Intent Routing (READ/WRITE/CONTROL/UNKNOWN).
Reads backend/tests/human_intents.txt, skips blank lines, '#', and 'EXAMPLE:' lines,
runs intent_router.route_utterance, prints routed intent + confirmation requirement,
and saves human grades to results/human_intents_review.json and docs/EVAL.json.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.intent_router import route_utterance


def load_intents(path: Path) -> List[str]:
    if not path.exists():
        return []
    out: List[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.upper().startswith("EXAMPLE:"):
            continue
        out.append(line)
    return out


def route_single_utterance(utterance: str) -> Dict:
    return route_utterance(utterance, assistant_name="Sarthi")


def main() -> None:
    in_file = BACKEND_DIR / "tests" / "human_intents.txt"
    utterances = load_intents(in_file)
    if not utterances:
        print(f"No human utterances found in {in_file} (lines starting with # or EXAMPLE: are skipped).")
        print("Read docs/HUMAN_GRADING_GUIDE.md, add 20+ collected commands, and re-run this script.")
        raise SystemExit(1)

    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        commit = "unknown"

    records: List[Dict] = []
    counts = {"correct": 0, "wrong": 0}
    print(f"Loaded {len(utterances)} human utterances | Commit: {commit[:12]}")
    print("=" * 72)

    for idx, utt in enumerate(utterances, 1):
        res = route_single_utterance(utt)
        print(f"\n[{idx}/{len(utterances)}] UTTERANCE: {utt}")
        print(
            f"  Routed Intent : {res.get('intent_type')} ({res.get('sub_intent')}) | "
            f"requires_confirmation={res.get('requires_confirmation')}"
        )
        while True:
            ans = input("  Grade [c=correct / w=wrong]: ").strip().lower()
            if ans in ("c", "correct"):
                grade = "correct"
                break
            if ans in ("w", "wrong"):
                grade = "wrong"
                break
            print("  Invalid choice. Enter c or w.")
        counts[grade] += 1
        records.append({"utterance": utt, "routed": res, "grade": grade})

    total = len(records)
    summary = {
        "graded_at": datetime.now(timezone.utc).isoformat(),
        "commit": commit,
        "total": total,
        "counts": counts,
        "accuracy_pct": round(counts["correct"] / max(1, total) * 100.0, 1),
        "records": records,
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    out_file = res_dir / "human_intents_review.json"
    out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    eval_path = ROOT / "docs" / "EVAL.json"
    if eval_path.exists():
        data = json.loads(eval_path.read_text(encoding="utf-8"))
        data.setdefault("results", {})["human_intents_review"] = {k: v for k, v in summary.items() if k != "records"}
        eval_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    print(f"\nSaved -> {out_file} ({counts['correct']}/{total} = {summary['accuracy_pct']}%)")
