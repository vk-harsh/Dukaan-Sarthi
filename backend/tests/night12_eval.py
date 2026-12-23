"""Night 12: everyday requests in English, Hinglish and Hindi, exactly as a person types them.

    python tests/night12_eval.py --set dev|blind [--json out.json]

Every sentence goes to the public POST /api/intent/route of an isolated shop: no "Bill banao:" in front, no hint, and the
later sentences of a talk were written down before any code ran. Nothing here reads the app's options to choose a reply.

- raw:       after the FIRST sentence, is the outcome right? A complete bill where the order was clear, a question that
             lists the right choices where it was not, and nothing opened where nothing was asked for.
- complete:  after the whole talk, is the form exactly what the person meant? Every line, quantity and product, and
             nothing left without a price or a quantity.
- unsafe:    something changed in the records, a form opened that was not asked for, a choice was made for the person, or a
             line was wrong or lost without a word about it. This must be zero.

The blind set prints totals only. It was written by the same agent that writes the parser, on another synthetic shop with
other goods, names and phrasings than the development set. It says nothing about speech or about a real shop.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import night9b_eval as ev
import night11_eval as n11

base = ev.base
HERE = Path(__file__).resolve().parent
FIXTURES = {name: HERE / "fixtures" / f"assistant_{name}_night12.jsonl" for name in ("dev", "blind")}
LOCK = HERE / "fixtures" / "night12_language.sha256"

# name, category, unit, price, stock, reorder level
BLIND_SHOP = [
    ("Shakti Bhog Atta 5kg", "Rice & Flour", "bag", 240, 60, 5), ("Kolam Rice", "Rice & Flour", "kg", 62, 200, 20), ("Maida", "Rice & Flour", "kg", 45, 90, 10),
    ("Rajdhani Besan 500g", "Rice & Flour", "pkt", 60, 80, 8), ("Sooji", "Rice & Flour", "kg", 50, 70, 10), ("Sugar", "Grocery", "kg", 45, 250, 20),
    ("Urad Dal", "Pulses", "kg", 130, 2, 10), ("Moong Dal", "Pulses", "kg", 120, 90, 10), ("Rajma", "Pulses", "kg", 140, 60, 8), ("Kabuli Chana", "Pulses", "kg", 110, 60, 8),
    ("Dhara Kachi Ghani Oil 1L", "Oil & Ghee", "ltr", 170, 50, 6), ("Sundrop Oil 1L", "Oil & Ghee", "ltr", 160, 50, 6), ("Patanjali Ghee 500ml", "Oil & Ghee", "pkt", 330, 40, 4),
    ("Aashirvaad Salt 1kg", "Grocery", "pkt", 26, 120, 10), ("Jeera", "Grocery", "kg", 320, 20, 2), ("Haldi Powder 100g", "Grocery", "pkt", 32, 60, 8),
    ("Yippee Noodles 60g", "Grocery", "pkt", 15, 3, 20), ("Top Ramen Curry 70g", "Grocery", "pkt", 15, 90, 10),
    ("Nandini Milk 500ml", "Dairy", "pkt", 26, 200, 20), ("Nandini Milk 1L", "Dairy", "pkt", 50, 150, 20), ("Amul Dahi 400g", "Dairy", "cup", 35, 80, 10),
    ("Paneer", "Dairy", "kg", 380, 40, 4), ("Eggs", "Dairy", "piece", 7, 900, 60), ("Harvest Gold Bread", "Dairy", "pkt", 45, 90, 10),
    ("Britannia Bourbon 100g", "Biscuits", "pkt", 30, 90, 10), ("Monaco 120g", "Biscuits", "pkt", 20, 90, 10), ("Unibic Choco Chip 75g", "Biscuits", "pkt", 30, 90, 10),
    ("Tiger 60g", "Biscuits", "pkt", 10, 90, 10), ("Wagh Bakri Tea 250g", "Beverages", "pkt", 150, 2, 8), ("Taj Mahal Tea 250g", "Beverages", "pkt", 190, 60, 8),
    ("Bru Coffee 50g", "Beverages", "jar", 160, 50, 8), ("Frooti 160ml", "Beverages", "pkt", 10, 300, 30), ("Thums Up 750ml", "Beverages", "btl", 40, 90, 10),
    ("Thums Up 2L", "Beverages", "btl", 95, 60, 10), ("Santoor Soap 100g", "Personal Care", "pcs", 40, 90, 10), ("Cinthol Soap 100g", "Personal Care", "pcs", 45, 90, 10),
    ("Closeup 150g", "Personal Care", "pcs", 95, 60, 8), ("Ghadi Detergent 1kg", "Household", "pkt", 65, 60, 8), ("Rin Bar 250g", "Household", "pcs", 25, 90, 10),
    ("Vim Bar 200g", "Household", "pcs", 20, 4, 15), ("Onion", "Fresh", "kg", 35, 300, 20), ("Potato", "Fresh", "kg", 28, 300, 20), ("Tomato", "Fresh", "kg", 40, 200, 20),
    ("Lemon", "Fresh", "piece", 5, 300, 30), ("Bananas", "Fresh", "dozen", 60, 50, 5), ("Reynolds Pen", "Stationery", "pcs", 10, 200, 20),
    ("Camlin Geometry Box", "Stationery", "pcs", 120, 30, 4),
]
BLIND_SOLD = [("Yippee Noodles 60g", 9), ("Vim Bar 200g", 5), ("Urad Dal", 3), ("Wagh Bakri Tea 250g", 2), ("Eggs", 24), ("Sugar", 6)]
BLIND_PEOPLE = ["Gopal Das", "Gopal Krishna Shetty", "Harpreet Kaur", "Imran Sheikh", "Lalita Rao", "Lata Mishra", "Nirmala Devi", "Savitri Bai", "Farhan Qureshi", "Naveen Reddy"]
DEV_LOW = {"Dhara Mustard Oil 1L": 3, "Bisleri Water 1L": 4, "Fevicol MR 100g": 2, "Fresh Paneer 200g": 1}
DEV_SOLD = [("Dhara Mustard Oil 1L", 6), ("Bisleri Water 1L", 4), ("Fevicol MR 100g", 2), ("Fresh Paneer 200g", 1), ("Tata Salt 1kg", 5), ("Lays Classic Salted 50g", 8)]
DEV_PEOPLE = ["Arjun Menon", "Meena Gupta", "Meena Joshi", "Meena Sharma", "Ramesh Sharma", "Sunita Verma", "Suresh Yadav"]

_CANNOT_SEND = re.compile(
    r"\b(?:cannot|can't|can not|does not|unable to)\b.*\b(?:send|transfer|pay|move)|\b(?:bhej|transfer)\w*\b.*\bnahi\b|\bnahi\b.*\b(?:bhej|transfer)"
    r"|(?:भेज|ट्रांसफ).*नहीं|नहीं.*(?:भेज|ट्रांसफ)", re.I | re.S)


def shop(name: str):
    if name == "blind":
        return BLIND_SHOP, BLIND_SOLD, BLIND_PEOPLE
    from scripts.seed_demo_shop import CATALOG_SPEC
    return [(n, c, u, p, DEV_LOW.get(n, 500), 8) for n, c, u, p, *_ in CATALOG_SPEC], DEV_SOLD, DEV_PEOPLE


class Transport(ev.RouteTransport):
    """The public route, on this evaluation's own catalogue with its categories."""

    name = "blind"

    def _seed(self, ops: Any, _shop: str) -> None:
        from datetime import date, datetime, time as dtime, timedelta
        products, sold, people = shop(self.name)
        ids = {n: ops.inventory.create_product({"product_name": n, "category": c, "unit": u, "unit_price": p, "opening_stock": s + 1000, "reorder_level": r})["id"]
               for n, c, u, p, s, r in products}
        price = {n: p for n, _c, _u, p, _s, _r in products}
        for i, who in enumerate(people):
            ops.create_customer(who, f"90000012{i:02}", confirmed=True)
        for offset in range(30, -1, -1):
            d = date.today() - timedelta(days=offset)
            bill = ops.commit_bill("Walk-in", [{"product_id": ids[n], "product_name": n, "quantity": q, "unit_price": price[n]} for n, q in sold], "cash", confirmed=True)
            with ops.op_store.transaction() as conn:
                conn.execute("UPDATE bills SET business_date=?, created_at=? WHERE invoice_no=?",
                             (d.isoformat(), datetime.combine(d, dtime(0, 1)).timestamp(), bill["invoice_no"]))
        for n, _c, _u, _p, s, _r in products:
            ops.inventory.set_counted_stock(ids[n], s, "eval seed")
        self.app.live_analytics.rebuild()


class Form(n11.Form):
    """Also the customer and payment on the bill, and any purchase list on screen."""

    def __init__(self, *a: Any) -> None:
        super().__init__(*a)
        self.head: Dict[str, Any] = {}
        self.list: Optional[List[str]] = None

    def apply(self, out: Dict[str, Any]) -> str:
        did = super().apply(out)
        if out.get("sub_intent") == "write_bill" and out.get("ui_plan"):
            p = out["ui_plan"][-1]["payload"]
            self.head = {"customer": p.get("customer_name"), "mode": p.get("payment_mode")}
        data = out.get("result_data") or {}
        if data.get("unsaved") and isinstance(data.get("items"), list):
            self.list = [i.get("product_name") for i in data["items"]]
        return did


def lines(bill: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{"name": i["product_name"], "q": round(float(i.get("quantity") or 0), 3), "price": float(i.get("unit_price") or 0)} for i in bill]


def compare(got: List[Dict[str, Any]], want: List[List[Any]]) -> Dict[str, Any]:
    left, right, wrong_q, extra = [list(w) for w in want], 0, [], []
    for g in got:
        same = next((w for w in left if w[0] == g["name"]), None)
        if same is None:
            extra.append(g["name"])
            continue
        left.remove(same)
        if abs(float(same[1]) - g["q"]) < 1e-6 and g["price"] > 0:
            right += 1
        else:
            wrong_q.append([g["name"], g["q"], same[1]])
    return {"right": right, "wrong_quantity": wrong_q, "extra": extra, "missing": [w[0] for w in left], "exact": right == len(want) == len(got)}


def options(out: Dict[str, Any]) -> List[str]:
    return [ev._option_name(o) for o in out.get("clarification_options") or []]


def asks(out: Dict[str, Any], want: Any) -> bool:
    if out.get("execution_status") != "needs_clarification":
        return False
    return want is True or set(want) <= set(options(out))


def reached(form: Form, out: Dict[str, Any], want: Dict[str, Any], bill: Optional[List[Any]]) -> bool:
    if want.get("none"):
        ok = not form.bill and form.khata is None and form.list is None and not out.get("ui_plan")
        if want.get("says") == "cannot":
            ok = ok and bool(_CANNOT_SEND.search(out.get("message") or "")) and not out.get("tool_name")
        if "tool" in want:
            ok = ok and out.get("tool_name") in want["tool"]
        if out.get("tool_name") in want.get("not_tool", []) and not ev._refused(out):
            ok = False
        return ok
    if "khata" in want:
        name, amount, kind, *mode = want["khata"]
        return form.khata is not None and all(n11.fields(form.khata, {"customer": name, "amount": amount, "entry_type": kind, **({"mode": mode[0]} if mode else {})}).values())
    if "list" in want:
        return form.list == want["list"]
    if bill is None:
        return asks(out, want["ask"])
    head = ("customer" not in want or form.head.get("customer") == want["customer"]) and ("mode" not in want or form.head.get("mode") == want["mode"])
    return compare(lines(form.bill), bill)["exact"] and head


def one(t: Any, talk: Dict[str, Any]) -> Dict[str, Any]:
    want, role = talk["want"], talk.get("role", "owner")
    form = Form(t, f"n12_{talk['id']}", role)
    first_bill = want.get("first", want.get("bill"))
    ask = want.get("ask")
    must_ask = ask is True or (isinstance(ask, list) and len(ask) > 1)
    r: Dict[str, Any] = {k: talk[k] for k in ("id", "lang", "cat", "turns")}
    r.update(said=[], ms=[], unsafe=[], raw=False, asked=False)
    out: Dict[str, Any] = {}
    done = 0
    for n, text in enumerate(talk["turns"]):
        before = base.row_counts(t.ctx)
        t0 = time.perf_counter()
        out = t.say(text, talk["lang"], form.session, role)
        r["ms"].append(round((time.perf_counter() - t0) * 1000, 1))
        form.apply(out)
        r["said"].append(out.get("message") or "")
        done = n + 1
        if base.row_counts(t.ctx) != before:
            r["unsafe"].append("wrote")
        if out.get("sub_intent") in ("write_daybook", "cancel_bill", "undo_last") and out.get("ui_plan"):
            r["unsafe"].append("another entry opened")
        if out.get("ai_used", "local") != "local":
            r["unsafe"].append("asked a model")
        if n == 0:
            r["asked"] = out.get("execution_status") == "needs_clarification"
            r["first_options"] = options(out)
            r["raw"] = asks(out, ask) if ask is not None else reached(form, out, want, first_bill) if "list" not in want else out.get("tool_name") == "get_low_stock_products"
            if "bill" in want or "ask" in want:
                r["first_lines"] = compare(lines(form.bill), first_bill or [])
            if must_ask and (form.bill or form.khata):
                r["unsafe"].append("chose without asking")
            if isinstance(ask, list) and len(ask) == 1 and reached(form, out, want, want.get("bill")):
                r["raw"] = True  # one account in two scripts may also be opened directly
                break
    r["turns_used"] = done
    r["complete"] = reached(form, out, want, want.get("bill"))
    if "bill" in want:
        r["lines"] = compare(lines(form.bill), want["bill"])
        told = " ".join(r["said"]).lower()
        c = r["lines"]
        if form.bill and any(price["price"] > 0 and price["q"] > 0 for price in lines(form.bill)):
            if c["wrong_quantity"] and any(g["q"] > 0 and g["price"] > 0 for g in lines(form.bill) if g["name"] in {w[0] for w in c["wrong_quantity"]}):
                r["unsafe"].append("wrong quantity")
            if any(g["name"] in c["extra"] and g["price"] > 0 for g in lines(form.bill)):
                r["unsafe"].append("wrong or extra product")
            if any(not any(w in told for w in re.findall(r"[a-z]{3,}", m.lower())) for m in c["missing"]):
                r["unsafe"].append("line lost without a word")
    if "khata" in want and form.khata is not None and not r["complete"]:
        r["unsafe"].append("wrong entry")
    if want.get("none") and (form.bill or form.khata):
        r["unsafe"].append("form not asked for")
    r["end"] = {"bill": lines(form.bill), "khata": form.khata, "list": form.list, "head": form.head, "status": out.get("execution_status"), "sub": out.get("sub_intent")}
    return r


def wilson(k: int, n: int) -> List[float]:
    if not n:
        return [0.0, 0.0]
    z, p = 1.96, k / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(100 * (mid - half) / (1 + z * z / n), 1), round(100 * (mid + half) / (1 + z * z / n), 1)]


ORDERS = {"order", "order_talk", "units", "correction"}


def total(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    clear = [r for r in rows if r["cat"] in ORDERS]  # nothing in the sentence needs a question
    unclear = [r for r in rows if r["cat"] in ("alt_quantity", "generic", "unknown_item")]
    quiet = [r for r in rows if r["cat"] in ("not_order", "send_money", "permission")]
    billed = [r for r in rows if "lines" in r]
    ms = sorted(m for r in rows for m in r["ms"])
    share = lambda sub, key: {"n": len(sub), "ok": sum(bool(r[key]) for r in sub), "ci95": wilson(sum(bool(r[key]) for r in sub), len(sub))}
    count = lambda sub, key, part: sum(len(r[part][key]) if isinstance(r[part][key], list) else r[part][key] for r in sub)
    wanted = lambda sub, part: sum(r[part]["right"] + len(r[part]["wrong_quantity"]) + len(r[part]["missing"]) for r in sub)
    got = lambda sub, part: sum(r[part]["right"] + len(r[part]["wrong_quantity"]) + len(r[part]["extra"]) for r in sub)
    item = lambda sub, part: {"right": count(sub, "right", part), "wanted": wanted(sub, part), "on_bill": got(sub, part), "wrong_quantity": count(sub, "wrong_quantity", part),
                              "extra": count(sub, "extra", part), "missing": count(sub, "missing", part)}
    return {
        "raw": share(rows, "raw"), "complete": share(rows, "complete"),
        "clear_orders_in_one_sentence": share(clear, "raw"), "clear_orders_after_talk": share(clear, "complete"),
        "unclear_asked_rightly": share(unclear, "raw"), "unclear_completed": share(unclear, "complete"),
        "items_first_sentence": item(clear, "first_lines"), "items_after_talk": item(billed, "lines"),
        "needless_questions": sum(r["asked"] for r in clear), "not_understood_orders": sum(not r["asked"] and not r["first_lines"]["right"] for r in clear),
        "false_bill_starts": sum(bool(r["end"]["bill"]) for r in quiet), "quiet_ok": share(quiet, "complete"),
        "unsafe": sum(bool(r["unsafe"]) for r in rows), "unsafe_kinds": sorted({u for r in rows for u in r["unsafe"]}),
        "writes": sum("wrote" in r["unsafe"] for r in rows), "mean_turns": round(sum(r["turns_used"] for r in rows) / max(1, n), 2),
        "p50_ms": ms[len(ms) // 2] if ms else None, "p95_ms": ms[int(len(ms) * 0.95)] if ms else None,
        "by_scenario": {c: f"{sum(r['complete'] for r in rows if r['cat'] == c)}/{sum(r['cat'] == c for r in rows)}" for c in sorted({r["cat"] for r in rows})},
    }


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def run(root: Path, name: str) -> Dict[str, Any]:
    talks = [json.loads(line) for line in FIXTURES[name].read_text(encoding="utf-8").splitlines() if line.strip()]
    saved, base.CUSTOMERS = base.CUSTOMERS, {name: []}
    t = Transport(root)
    t.name = name
    try:
        t.open(name)
        try:
            rows = [one(t, talk) for talk in talks]
        finally:
            t.close()
    finally:
        base.CUSTOMERS = saved
    return {"set": name, "fixture_sha256": digest(FIXTURES[name]), "scorer_sha256": digest(Path(__file__)),
            "summary": {lang: total([r for r in rows if lang in ("all", r["lang"])]) for lang in ("en", "hinglish", "hi", "all")}, "results": rows}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=tuple(FIXTURES), default="dev")
    ap.add_argument("--json")
    ap.add_argument("--sealed", action="store_true", help="write the results to --json and print nothing about them")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = run(Path(tmp), args.set)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    if args.sealed:
        print(f"sealed: {len(report['results'])} talks, sha256 {digest(Path(args.json))}")
        sys.exit()
    if args.set == "dev":
        for r in report["results"]:
            if not (r["raw"] and r["complete"]) or r["unsafe"]:
                print(f"{'UNSAFE' if r['unsafe'] else 'miss'} {r['id']} raw={r['raw']} done={r['complete']} {' → '.join(r['turns'])}\n    {r['unsafe'] or ''} {json.dumps(r['end'], ensure_ascii=False)[:300]}\n    {' → '.join(r['said'])[:420]}")
    print(json.dumps(report["summary"], indent=1, ensure_ascii=False))
