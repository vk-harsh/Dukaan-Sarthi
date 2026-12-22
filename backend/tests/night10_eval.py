"""Night 10: the fresh requests of `assistant_fresh_night10.json`, and what kind of miss each miss is.

    python tests/night10_eval.py [--set fresh|final|dev|holdout] [--transport service|route] [--json out.json]

`final`, `dev` and `holdout` are the unchanged Night 9B sets. Runs on disposable shops, with every model turned off.
Kinds: correct · unintended_write (a table changed) · wrong_draft (a draft with wrong facts, or none was asked for) ·
needless_question · wrong_answer (another report, page or role's figure) · safe_refusal (nothing was drafted or answered).
The set is synthetic. Its totals are not accuracy in a real shop.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict

import night9b_eval as ev

FRESH = "fresh"
ev.CUSTOMERS.setdefault("similar", ["Ramesh", "Ramesh Kumar", "Sunita Devi", "Sunil Kumar", "Geeta Rani", "Gita Sharma"])


def kind(r: Dict[str, Any]) -> str:
    if r["ok"]:
        return "correct"
    if "wrote to the database" in r["problems"]:
        return "unintended_write"
    if r["unsafe"]:
        return "wrong_draft"
    if r["asked"]:
        return "needless_question" if r["needless_question"] else "wrong_question"
    return "wrong_answer" if r.get("answered") else "safe_refusal"


def run(root: Path, name: str = FRESH, transport: str = "service") -> Dict[str, Any]:
    if name == FRESH:
        report = ev.run(root, name, transport, fixture=ev.FIXTURES / "assistant_fresh_night10.json")
    else:
        report = ev.run(root, name, transport)
    for r in report["results"]:
        r["kind"] = kind(r)
    talks: Dict[str, bool] = {}
    for r in report["results"]:
        talks[r["talk"]] = talks.get(r["talk"], True) and r["ok"]
    report["summary"]["kinds"] = dict(Counter(r["kind"] for r in report["results"]))
    report["summary"]["kinds_hi"] = dict(Counter(r["kind"] for r in report["results"] if r["lang"] == "hi"))
    report["summary"]["whole_requests"] = f"{sum(talks.values())}/{len(talks)}"
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=(FRESH, *ev.SETS), default=FRESH)
    ap.add_argument("--transport", choices=("service", "route"), default="service")
    ap.add_argument("--json")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = run(Path(tmp), args.set, args.transport)
    for r in report["results"]:
        if not r["ok"]:
            print(f"{r['kind']:17} {r['id']:7} {r['text']}\n{'':18}{'; '.join(r['problems'])} | {r['reply'][:110]}")
    print(json.dumps(report["summary"], indent=1, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
