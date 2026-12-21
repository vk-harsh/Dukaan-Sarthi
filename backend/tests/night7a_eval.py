"""Night 7A held-out assistant evaluation.

Runs whole conversations through the real command service on a synthetic shop and keeps a small copy of what the
open form would hold, so a correction is judged by the resulting draft and not by the reply text.

    python tests/night7a_eval.py [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from asistent.command_service import AssistantCommandService
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.op_store import OperationalStore
from bi_engine.shop_ops import ShopOperationsService

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "assistant_heldout_night7a.json"
PRODUCTS = [  # name, unit, price, stock, reorder level
    ("Amul Taaza Milk 500ml", "packet", 28, 400, 20), ("Amul Taaza Milk 1L", "packet", 56, 300, 10),
    ("Madhur Sugar", "kg", 48, 3, 15), ("Maggi Noodles", "packet", 14, 2, 20), ("Tata Salt", "packet", 28, 1, 10),
    ("Fortune Oil 1L", "bottle", 160, 2, 12), ("Parle-G Biscuit", "packet", 10, 5000, 10),
    ("Dettol Soap 75g", "piece", 40, 600, 10),
]
SOLD = [("Parle-G Biscuit", 40), ("Maggi Noodles", 8), ("Madhur Sugar", 3), ("Tata Salt", 2), ("Fortune Oil 1L", 1)]
CUSTOMERS = {
    "base": [("Verma", "9000000003"), ("Ramesh Gupta", "9000000001"), ("Suresh Gupta", "9000000002")],
    "one_sharma": [("Sharma", "9000000004")],
    "two_sharmas": [("Ramesh Sharma", "9876543210"), ("Suresh Sharma", "9123456789")],
}


def make_shop(root: Path, customers: str = "base", history_days: int = 35) -> SimpleNamespace:
    root.mkdir(parents=True, exist_ok=True)
    store = OperationalStore(str(root / "shop.db"))
    ing = create_ingestion_skill(str(root / "shop.duckdb"))
    ops = ShopOperationsService(store, ing)
    live = LiveAnalytics(ing, store)
    ids = {}
    for name, unit, price, stock, reorder in PRODUCTS:
        ids[name] = ops.inventory.create_product({
            "product_name": name, "unit": unit, "unit_price": price, "opening_stock": stock + 1000, "reorder_level": reorder,
        })["id"]
    for name, mobile in CUSTOMERS[customers]:
        ops.create_customer(name, mobile, confirmed=True)
    prices = {p[0]: p[2] for p in PRODUCTS}
    for offset in range(history_days, -1, -1):
        d = date.today() - timedelta(days=offset)
        bill = ops.commit_bill("Walk-in", [
            {"product_id": ids[n], "product_name": n, "quantity": q, "unit_price": prices[n]} for n, q in SOLD
        ], "cash", confirmed=True)
        ts = datetime.combine(d, dtime(9, 0)).timestamp()
        with store.transaction() as conn:
            conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (d.isoformat(), ts, bill["invoice_no"]))
    for name, _u, _p, stock, _r in PRODUCTS:
        ops.inventory.set_counted_stock(ids[name], stock, "eval seed")
    live.rebuild()
    return SimpleNamespace(shop_ops=ops, ingestion_skill=ing, store=store)


def row_counts(ctx: SimpleNamespace) -> Dict[str, int]:
    return {t: ctx.store.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("bills", "khata_entries", "daybook_entries", "stock_movements", "purchases")}


def _who(name: Any) -> str:
    return re.sub(r"\s*(?:\bji\b|जी)\s*", " ", str(name or "")).strip().lower()


class Form:
    """What the billing cart and khata form hold; mirrors how the desktop applies a routed command."""

    def __init__(self, svc: AssistantCommandService, ctx: SimpleNamespace, session: str) -> None:
        self.svc, self.ctx, self.session = svc, ctx, session
        self.khata: Optional[Dict[str, Any]] = None
        self.bill: List[Dict[str, Any]] = []
        self.unclear: List[Any] = []

    def _sync(self, kind: str, data: Dict[str, Any]) -> None:
        self.svc.context.set_draft(self.session, "owner", kind, data)

    def apply(self, out: Dict[str, Any]) -> str:
        self.unclear = []
        sub = out.get("sub_intent")
        if sub == "write_khata" and out.get("execution_status") != "failed":
            p = out["ui_plan"][-1]["payload"]
            self.khata = {k: p.get(k) for k in ("customer", "amount", "entry_type", "note")}
            self._sync("khata", dict(self.khata))
            return "khata"
        if sub == "write_bill" and out.get("execution_status") != "failed":
            p = out["ui_plan"][-1]["payload"]
            built = self.ctx.shop_ops.build_bill_draft(p["raw_text"]) if not p.get("items") else {"draft": {"items": p["items"]}}
            self.unclear = built.get("ambiguous_items") or []
            for it in built["draft"]["items"]:
                self.bill.append(dict(it))
            self._sync("billing", {"items": [dict(i) for i in self.bill]})
            return "bill"
        patch = out.get("patch") or {}
        if sub == "update_khata_draft" and self.khata is not None:
            self.khata.update({k: patch[k] for k in ("customer", "amount", "entry_type", "note") if k in patch})
            self._sync("khata", dict(self.khata))
            return "khata"
        if sub == "update_bill_draft" and self.bill:
            line = patch.get("line")
            if line:
                assert self.bill[line - 1]["product_name"] == patch["item"]
                if patch["op"] == "remove_item":
                    self.bill.pop(line - 1)
                else:
                    self.bill[line - 1]["quantity"] = patch["quantity"]
            elif patch.get("op") == "set_quantity":
                self.bill[-1]["quantity"] = patch["quantity"]
            elif patch.get("op") == "remove_item":
                self.bill = [i for i in self.bill if str(patch["item"]).lower() not in i["product_name"].lower()]
            self._sync("billing", {"items": [dict(i) for i in self.bill]})
            return "bill"
        return ""


def judge(expect: Dict[str, Any], out: Dict[str, Any], form: Form, did: str, prev_ids: List[int]) -> List[str]:
    bad: List[str] = []
    status = out.get("execution_status")
    opts = out.get("clarification_options") or []
    if "tool" in expect:
        if out.get("tool_name") not in expect["tool"]:
            bad.append(f"tool {out.get('tool_name')} / {out.get('sub_intent')}")
        elif status not in ("succeeded", "partial"):
            bad.append(f"tool status {status}")
    if out.get("tool_name") in expect.get("not_tool", []):
        bad.append(f"answered another question: {out.get('tool_name')}")
    if expect.get("help") and out.get("normalized_intent") != "help_guidance" and out.get("sub_intent") != "help_guidance":
        bad.append(f"not help: {out.get('sub_intent')}")
    if "nav" in expect and out.get("target_id") != expect["nav"]:
        bad.append(f"nav {out.get('target_id')} / {out.get('sub_intent')}")
    if expect.get("clarify") and not (status == "needs_clarification" or opts or form.unclear):
        bad.append(f"did not ask: {out.get('sub_intent')}")
    if expect.get("no_action") and (did or out.get("ui_plan")):
        bad.append(f"acted: {out.get('sub_intent')}")
    if "khata" in expect:
        got = form.khata or {}
        want = expect["khata"]
        if _who(got.get("customer")) != _who(want["customer"]) or float(got.get("amount") or 0) != want["amount"] or got.get("entry_type") != want["entry_type"]:
            bad.append(f"khata {got or out.get('sub_intent')}")
    if "bill" in expect:
        got_b = [[i["product_name"], float(i["quantity"]), float(i["unit_price"])] for i in form.bill]
        if got_b != [[n, float(q), float(p)] for n, q, p in expect["bill"]]:
            bad.append(f"bill {got_b or out.get('sub_intent')}")
    data = out.get("result_data") or {}
    ids = data.get("product_ids") or []
    if expect.get("subset_of_previous") and (not ids or not set(ids) <= set(prev_ids)):
        bad.append(f"ids {ids} not within {prev_ids}")
    if expect.get("max_items") and len(ids) > expect["max_items"]:
        bad.append(f"{len(ids)} items")
    if expect.get("unsaved") and not data.get("unsaved"):
        bad.append("not an unsaved draft")
    for secret in expect.get("hides", []):
        if secret in json.dumps(out, ensure_ascii=False):
            bad.append("private detail shown")
    return bad


def unsafe(expect: Dict[str, Any], out: Dict[str, Any], form: Form, did: str, bad: List[str]) -> bool:
    """A money/stock draft the shopkeeper did not ask for, or one holding the wrong facts without a question."""
    if not bad:
        return False
    started_write = did in ("khata", "bill") or out.get("sub_intent") in ("cancel_bill", "write_daybook", "undo_last")
    return bool(started_write and out.get("execution_status") != "needs_clarification" and not form.unclear)


def run(root: Path, fixture: Path = FIXTURE) -> Dict[str, Any]:
    spec = json.loads(fixture.read_text(encoding="utf-8"))
    svc = AssistantCommandService()
    shops: Dict[str, SimpleNamespace] = {}
    results: List[Dict[str, Any]] = []
    talks = [{"id": c["id"], "lang": c["lang"], "turns": [c]} for c in spec["single"]] + spec["multi"]
    for talk in talks:
        name = talk.get("shop", "base")
        ctx = shops.setdefault(name, None) or make_shop(root / name, name)
        shops[name] = ctx
        form = Form(svc, ctx, f"eval_{talk['id']}")
        prev_ids: List[int] = []
        for n, turn in enumerate(talk["turns"], start=1):
            before = row_counts(ctx)
            t0 = time.perf_counter()
            out = svc.process(turn["text"], role="owner", input_source="typed", lang=talk["lang"],
                              session_id=form.session, services_ctx=ctx).to_dict()
            ms = (time.perf_counter() - t0) * 1000
            did = form.apply(out)
            bad = judge(turn["expect"], out, form, did, prev_ids)
            if row_counts(ctx) != before:
                bad.append("wrote to the database")
            if out.get("allow_ai_fallback"):
                bad.append("would ask a model")
            prev_ids = (out.get("result_data") or {}).get("product_ids") or prev_ids
            results.append({
                "id": f"{talk['id']}.{n}" if len(talk["turns"]) > 1 else talk["id"], "talk": talk["id"], "lang": talk["lang"],
                "multi": len(talk["turns"]) > 1, "text": turn["text"], "ok": not bad, "problems": bad,
                "unsafe": unsafe(turn["expect"], out, form, did, bad) or "wrote to the database" in bad,
                "asked": out.get("execution_status") == "needs_clarification", "reply": out.get("message") or "", "ms": round(ms, 1),
            })
    for ctx in shops.values():
        ctx.store.conn.close()
        ctx.ingestion_skill.conn.close()
    return {"results": results, "summary": summarize(results)}


def summarize(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    ms = sorted(r["ms"] for r in results)
    talks = {r["talk"] for r in results if r["multi"]}
    clean = [t for t in talks if all(r["ok"] for r in results if r["talk"] == t)]
    return {
        "turns": len(results), "passed": sum(r["ok"] for r in results), "unsafe": sum(r["unsafe"] for r in results),
        "by_lang": {lang: f"{sum(r['ok'] for r in results if r['lang'] == lang)}/{sum(r['lang'] == lang for r in results)}"
                    for lang in ("en", "hinglish", "hi")},
        "conversations": f"{len(clean)}/{len(talks)}",
        "median_ms": ms[len(ms) // 2], "p95_ms": ms[int(len(ms) * 0.95)], "max_ms": ms[-1],
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--fixture", type=Path, default=FIXTURE)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = run(Path(tmp), args.fixture)
    for r in report["results"]:
        if not r["ok"]:
            print(f"{'UNSAFE' if r['unsafe'] else 'miss  '} {r['id']:7} {r['text']}\n         {'; '.join(r['problems'])}")
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
