"""
Phase 14 F0: Unified Intent Router Evaluation Script.
Runs all 64+ utterances in backend/tests/intent_eval.jsonl against route_utterance(),
computes accuracy and the 4x4 confusion matrix (READ, WRITE, CONTROL, UNKNOWN).
Writes results/intent_eval.json.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.intent_router import route_utterance


def main() -> None:
    path = BACKEND_DIR / "tests" / "intent_eval.jsonl"
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    labels = ["READ", "WRITE", "CONTROL", "UNKNOWN"]
    matrix = {exp: {pred: 0 for pred in labels} for exp in labels}
    failures = []

    passed = 0
    for c in cases:
        res = route_utterance(c["text"], assistant_name="Raju")
        pred = res["intent_type"]
        exp = c["expected_intent"]
        matrix[exp][pred] += 1
        sub_ok = True
        if c.get("expected_sub") and res.get("sub_intent") != c["expected_sub"]:
            sub_ok = False
        if pred == exp and sub_ok:
            passed += 1
        else:
            failures.append({"id": c["id"], "text": c["text"], "expected": exp, "pred": pred, "sub": res.get("sub_intent")})

    out = {
        "total": len(cases),
        "passed": passed,
        "accuracy_pct": round(passed / max(1, len(cases)) * 100.0, 1),
        "confusion_matrix": matrix,
        "failures": failures,
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "intent_eval.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"INTENT ROUTER ACCURACY: {passed}/{len(cases)} ({out['accuracy_pct']}%)")
    print("CONFUSION MATRIX:", json.dumps(matrix, indent=2))


if __name__ == "__main__":
    main()
