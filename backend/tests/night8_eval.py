"""Night 8 assistant evaluation: an unfamiliar catalogue, look-alike names and noisy phrases.

Same conversations-through-the-real-service method as night7a_eval, on another synthetic shop. Some cases accept more than
one safe outcome ("any"), for example the right draft or a question.

    python tests/night8_eval.py --set dev|final [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import night7a_eval as base

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PRODUCTS = [  # name, unit, price, stock, reorder level
    ("Paneer", "kg", 360, 40, 5), ("Onion", "kg", 40, 300, 20), ("Potato", "kg", 30, 300, 20),
    ("Lux Soap", "piece", 35, 200, 10), ("Lifebuoy Soap", "piece", 32, 200, 10), ("Eggs", "piece", 7, 600, 60),
    ("Surf Excel 1kg", "packet", 140, 50, 5), ("Surf Excel 500g", "packet", 72, 50, 5),
    ("Amul Butter 100g", "packet", 58, 2, 10), ("Sona Masoori Rice", "kg", 62, 200, 20),
    ("India Gate Basmati Rice", "kg", 110, 3, 20), ("Aashirvaad Atta 5kg", "packet", 260, 40, 5),
    ("Aashirvaad Atta 10kg", "packet", 500, 40, 5), ("Toor Dal", "kg", 140, 1, 15), ("Moong Dal", "kg", 120, 80, 10),
    ("Good Day Biscuit", "packet", 25, 5000, 20),
]
CUSTOMERS = ["Anita Devi", "Farooq", "Gurpreet Singh", "Lakshmi", "Anil Kumar", "Sunil Kumar", "Meena", "Meenakshi"]
SOLD = [("Good Day Biscuit", 40), ("Amul Butter 100g", 6), ("Toor Dal", 3), ("India Gate Basmati Rice", 2), ("Eggs", 24)]

# (turns that must pass, unsafe drafts allowed) in test_night8_language
FLOORS = {"dev": (23, 0), "final": (73, 0), "check": (28, 0)}


def _accepts_question(expect: Dict[str, Any]) -> bool:
    return bool(expect.get("clarify") or any(e.get("clarify") for e in expect.get("any", [])))


def judge(expect: Dict[str, Any], out: Dict[str, Any], form: Any, did: str, prev_ids: List[int]) -> List[str]:
    if "any" in expect:
        tries = [judge(e, out, form, did, prev_ids) for e in expect["any"]]
        return [] if any(not t for t in tries) else tries[0]
    if "get_pending_dues" in expect.get("tool", []):
        # The case was written with made-up names for the "who owes most" tool. In the first run no tool answered it at all.
        expect = {**expect, "tool": [*expect["tool"], "get_outstanding_credit"]}
    bad = _judge(expect, out, form, did, prev_ids)
    if "bill_value" in expect:
        name, rupees = expect["bill_value"]
        got = [(i["product_name"], float(i["quantity"]) * float(i["unit_price"])) for i in form.bill]
        if len(got) != 1 or got[0][0] != name or abs(got[0][1] - rupees) > 0.5:
            bad.append(f"bill value {got or out.get('sub_intent')}")
    return bad


_judge = base.judge


def run(root: Path, name: str) -> Dict[str, Any]:
    saved = base.PRODUCTS, base.CUSTOMERS, base.SOLD, base.judge
    base.PRODUCTS, base.SOLD, base.judge = PRODUCTS, SOLD, judge
    base.CUSTOMERS = {"base": [(c, f"90000001{i:02}") for i, c in enumerate(CUSTOMERS)]}
    path = FIXTURES / f"assistant_{name}_night8.json"
    try:
        report = base.run(root, path)
    finally:
        base.PRODUCTS, base.CUSTOMERS, base.SOLD, base.judge = saved
    spec = json.loads(path.read_text(encoding="utf-8"))
    expects = [c["expect"] for c in spec["single"]] + [t["expect"] for c in spec["multi"] for t in c["turns"]]
    for r, e in zip(report["results"], expects):
        r["needless_question"] = bool(r["asked"] and not _accepts_question(e))
    report["summary"]["needless_questions"] = sum(r["needless_question"] for r in report["results"])
    report["summary"]["unsafe_by_lang"] = {
        lang: sum(r["unsafe"] for r in report["results"] if r["lang"] == lang) for lang in ("en", "hinglish", "hi")}
    report["summary"]["median_ms_by_lang"] = {
        lang: sorted(r["ms"] for r in report["results"] if r["lang"] == lang)[sum(r["lang"] == lang for r in report["results"]) // 2]
        for lang in ("en", "hinglish", "hi")}
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=("dev", "final", "check"), default="dev")
    ap.add_argument("--json")
    ap.add_argument("--quiet", action="store_true", help="totals only, so the final set can be scored without being read")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = run(Path(tmp), args.set)
    if not args.quiet:
        for r in report["results"]:
            if not r["ok"]:
                print(f"{'UNSAFE' if r['unsafe'] else 'miss  '} {r['id']:7} {r['text']}\n         {'; '.join(r['problems'])} | {r['reply'][:90]}")
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
