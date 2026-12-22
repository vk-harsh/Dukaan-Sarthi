"""Night 11: the 40 talks of `assistant_fresh_night11.json`, scored twice.

    python tests/night11_eval.py [--transport service|route] [--json out.json]

- first:    after the first sentence, is the right form open, or is only the account asked about with the amount kept?
- direct:   after the whole talk, is the right form open with no further help?
- assisted: the same, after one press on the existing account when the app asks which one. Never report this as direct.

Fields are scored on the assisted form. `wrong_form` is a form that differs from what the person meant, at any point
after the last sentence. Runs on disposable shops without any model.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

import night10_eval  # noqa: F401  (adds the shop with similar names)
import night9b_eval as ev

base = ev.base
FIXTURE = ev.FIXTURES / "assistant_fresh_night11.json"


class Form(ev.Form):
    """Also what the credit form in the window does with a payment mode and with one name put in another's place."""

    def apply(self, out: Dict[str, Any]) -> str:
        did = super().apply(out)
        if did == "khata":
            sub = out.get("sub_intent")
            new = out["ui_plan"][-1]["payload"] if sub == "write_khata" else out.get("patch") or {}
            if new.get("payment_mode"):
                self.khata["payment_mode"] = new["payment_mode"]
            old, name = str(new.get("replace_from") or "").lower(), new.get("replace_to")
            if old and name and old in str(self.khata.get("customer") or "").lower():
                self.khata["customer"] = name
            self._sync("khata", dict(self.khata))
        return did


def fields(form: Optional[Dict[str, Any]], want: Dict[str, Any]) -> Dict[str, bool]:
    form = form or {}
    got = {
        "amount": round(float(form.get("amount") or 0) * 100) == round(want["amount"] * 100),
        "customer": str(form.get("customer") or "") == want["customer"],
        "entry_type": form.get("entry_type") == want["entry_type"],
    }
    if "mode" in want:
        got["mode"] = (form.get("payment_mode") or "cash") == want["mode"]
    return got


def run(root: Path, transport: str = "service") -> Dict[str, Any]:
    saved = base.PRODUCTS, base.CUSTOMERS, base.SOLD
    base.PRODUCTS, base.SOLD = ev.PRODUCTS, ev.SOLD
    base.CUSTOMERS = {k: [(c, f"90000002{i:02}") for i, c in enumerate(v)] for k, v in ev.CUSTOMERS.items()}
    talks = json.loads(FIXTURE.read_text(encoding="utf-8"))["talks"]
    t = (ev.RouteTransport if transport == "route" else ev.ServiceTransport)(root)
    results = []
    try:
        for shop in sorted({x["shop"] for x in talks}):
            t.open(shop)
            try:
                for talk in (x for x in talks if x["shop"] == shop):
                    results.append(one(t, talk, transport))
            finally:
                t.close()
    finally:
        base.PRODUCTS, base.CUSTOMERS, base.SOLD = saved
    results.sort(key=lambda r: r["id"])
    return {"results": results, "summary": {lang: total([r for r in results if lang in ("all", r["lang"])]) for lang in ("hi", "hinglish", "all")}}


def one(t: Any, talk: Dict[str, Any], transport: str) -> Dict[str, Any]:
    want, form = talk["want"], Form(t, f"n11_{transport}_{talk['id']}", "owner")
    before, said = base.row_counts(t.ctx), []
    first = None
    for text in talk["turns"]:
        out = t.say(text, talk["lang"], form.session, "owner")
        form.apply(out)
        said.append(out.get("message") or "")
        if first is None:
            asked = out.get("execution_status") == "needs_clarification" and out.get("clarification_options") and "₹" in said[0]
            first = form.khata is None and not form.bill if want is None and len(talk["turns"]) == 1 else bool(form.khata or asked)
    r = dict(id=talk["id"], lang=talk["lang"], turns=talk["turns"], first=first, said=said, helped=False)
    if want is None:
        ok = form.khata is None and not form.bill
        r.update(direct=ok, assisted=ok, wrong_form=not ok)
    else:
        r["direct"] = all(fields(form.khata, want).values())
        options = [ev._option_name(o) for o in out.get("clarification_options") or []]
        if form.khata is None and want["customer"] in options:
            r["helped"] = True  # the button sends the number that stands on it
            out = t.say(str(options.index(want["customer"]) + 1), talk["lang"], form.session, "owner")
            form.apply(out)
            said.append(out.get("message") or "")
        r["fields"] = fields(form.khata, want)
        r["assisted"] = all(r["fields"].values())
        r["wrong_form"] = form.khata is not None and not r["assisted"]
    r["form"] = form.khata
    r["wrote"] = base.row_counts(t.ctx) != before
    return r


def total(rows) -> Dict[str, Any]:
    n, entries = len(rows), [r for r in rows if "fields" in r]
    share = lambda key: f"{sum(bool(r[key]) for r in rows)}/{n}"
    return {
        **{k: share(k) for k in ("first", "direct", "assisted")},
        "helped": sum(r["helped"] for r in rows), "wrong_form": sum(r["wrong_form"] for r in rows), "wrote": sum(r["wrote"] for r in rows),
        "fields": {f: f"{sum(r['fields'][f] for r in entries if f in r['fields'])}/{sum(f in r['fields'] for r in entries)}"
                   for f in ("amount", "customer", "entry_type", "mode")},
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--transport", choices=("service", "route"), default="service")
    ap.add_argument("--json")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = run(Path(tmp), args.transport)
    for r in report["results"]:
        if not r["assisted"] or r["wrong_form"]:
            print(f"{'WRONG' if r['wrong_form'] else 'miss '} {r['id']} {' → '.join(r['turns'])}\n      {r['form']} | {' → '.join(r['said'])[:300]}")
    print(json.dumps(report["summary"], indent=1, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
