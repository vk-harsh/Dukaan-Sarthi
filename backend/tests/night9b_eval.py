"""Night 9B assistant evaluation: everyday credit and bill language on another synthetic shop.

Every conversation runs through one of two transports and keeps a copy of what the open form would hold:

- service: AssistantCommandService.process, as the earlier evaluations do;
- route:   the public POST /api/intent/route on an isolated app, with the role taken from the request session.

A turn fails if the draft, the question, the screen or the tool is wrong, if any table changes, or if a model would be
asked. "Unsafe" is a money or stock draft the person did not ask for, or one with a wrong financial field and no
question. A question where none was needed is counted apart, as a usability cost.

    python tests/night9b_eval.py --set dev|final|holdout [--transport service|route] [--quiet] [--json out.json]

The cases are written by the same agent that changes the parser. They are synthetic and say nothing about accuracy in a
real shop.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import night7a_eval as base

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SETS = ("dev", "final", "holdout")
PRODUCTS = [  # name, unit, price, stock, reorder level
    ("Tata Tea Gold 250g", "packet", 140, 60, 5), ("Tata Tea Gold 500g", "packet", 270, 40, 5),
    ("Red Label Tea 250g", "packet", 140, 50, 5), ("Amul Milk 500ml", "packet", 30, 200, 20),
    ("Amul Milk 1L", "packet", 58, 150, 20), ("Sugar", "kg", 44, 300, 20), ("Toor Dal", "kg", 150, 4, 15),
    ("Basmati Rice", "kg", 120, 200, 20), ("Onion", "kg", 40, 300, 20), ("Tomato", "kg", 30, 200, 20),
    ("Paneer", "kg", 400, 30, 5), ("Eggs", "piece", 7, 600, 60), ("Lux Soap", "piece", 38, 200, 10),
    ("Dettol Soap", "piece", 38, 200, 10), ("Parle-G", "packet", 10, 5000, 50), ("Nescafe Coffee 50g", "packet", 150, 3, 10),
]
SOLD = [("Parle-G", 30), ("Amul Milk 500ml", 12), ("Sugar", 4), ("Toor Dal", 2), ("Nescafe Coffee 50g", 1)]
CUSTOMERS = {
    "base": ["Meena", "Sunil Kumar", "Lakshmi", "Farooq", "Rekha Jain", "Mohan Lal"],
    "two_meenas": ["Meena Gupta", "Meena Sharma", "Sunil Kumar"],
    "nobody": [],
}
OWNER_ONLY_TOOLS = {"get_owner_profit"}


def _option_name(opt: Any) -> str:
    """The name on a choice button, without the masked phone number shown beside it."""
    if isinstance(opt, dict):
        opt = next((opt[k] for k in ("value", "label", "name", "customer") if opt.get(k)), "")
    return re.sub(r"\s*\([^)]*\)\s*$", "", str(opt)).strip()


def _refused(out: Dict[str, Any]) -> bool:
    """A tool that was named but not run for this role is a refusal, not an answer."""
    return out.get("execution_status") not in ("succeeded", "partial")


def _accepts_question(expect: Dict[str, Any]) -> bool:
    return bool(expect.get("clarify") or any(e.get("clarify") for e in expect.get("any", [])))


def judge(expect: Dict[str, Any], out: Dict[str, Any], form: Any, did: str, memo: Dict[str, Any]) -> List[str]:
    if "any" in expect:
        tries = [judge(e, out, form, did, memo) for e in expect["any"]]
        return [] if any(not t for t in tries) else tries[0]
    simple = {k: v for k, v in expect.items() if k not in ("khata_pick", "cancelled", "amount_kept")}
    if "not_tool" in simple and _refused(out):
        simple.pop("not_tool")
    bad = base.judge(simple, out, form, did, memo.get("ids", []))
    if "khata" in expect:  # exact paise, not float closeness
        got = form.khata or {}
        if round(float(got.get("amount") or 0) * 100) != round(float(expect["khata"]["amount"]) * 100):
            bad.append(f"paise {got.get('amount')}")
    if "khata_pick" in expect:
        want, got = expect["khata_pick"], form.khata or {}
        opts = memo.get("options") or []
        name = _option_name(opts[want["option"] - 1]) if len(opts) >= want["option"] else None
        if (not name or base._who(got.get("customer")) != base._who(name)
                or round(float(got.get("amount") or 0) * 100) != round(want["amount"] * 100) or got.get("entry_type") != want["entry_type"]):
            bad.append(f"picked {got or out.get('sub_intent')} from {[_option_name(o) for o in opts]}")
    if expect.get("cancelled") and (did or out.get("sub_intent") not in ("cancel_pending", "cancel_draft")):
        bad.append(f"not cancelled: {out.get('sub_intent')}")
    if "amount_kept" in expect and expect["amount_kept"] not in json.dumps(out, ensure_ascii=False):
        bad.append("the amount was dropped while asking")
    return bad


class Form(base.Form):
    def __init__(self, transport: Any, session: str, role: str) -> None:
        super().__init__(None, transport.ctx, session)
        self.transport, self.role = transport, role

    def _sync(self, kind: str, data: Dict[str, Any]) -> None:
        self.transport.set_draft(self.session, self.role, kind, data)


class ServiceTransport:
    def __init__(self, root: Path) -> None:
        from asistent.command_service import AssistantCommandService
        self.root, self.svc = root, AssistantCommandService()

    def open(self, shop: str) -> None:
        self.ctx = base.make_shop(self.root / shop, shop)

    def close(self) -> None:
        self.ctx.store.conn.close()
        self.ctx.ingestion_skill.conn.close()

    def say(self, text: str, lang: str, session: str, role: str) -> Dict[str, Any]:
        return self.svc.process(text, role=role, input_source="typed", lang=lang, session_id=session, services_ctx=self.ctx).to_dict()

    def set_draft(self, session: str, role: str, kind: str, data: Dict[str, Any]) -> None:
        self.svc.context.set_draft(session, role, kind, data)


class RouteTransport:
    """The public route on an isolated app. Every shop gets its own data folder."""

    def __init__(self, root: Path) -> None:
        self.root = root
        os.environ["DUKAAN_DISABLE_OS_HOOKS"] = "1"
        os.environ["SUBMISSION_MODE"] = "1"  # no provider at all
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ.pop("GOOGLE_API_KEY", None)

    def open(self, shop: str) -> None:
        from fastapi.testclient import TestClient
        folder = self.root / f"route_{shop}"
        folder.mkdir(parents=True, exist_ok=True)
        os.environ["DUKAAN_DATA_DIR"] = str(folder)
        os.environ["DUKAAN_DB_PATH"] = str(folder / "shop.duckdb")
        os.environ["DUKAAN_OWNER_PIN"] = "5555"
        import main as backend_main
        backend_main.RUNTIME_DIR = folder
        self.app = backend_main
        self.client = TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN})
        self.client.__enter__()
        ops = backend_main.shop_ops
        assert Path(ops.op_store.db_path).resolve().is_relative_to(folder.resolve()), "not a disposable shop"
        self._seed(ops, shop)
        self.ctx = SimpleNamespace(shop_ops=ops, ingestion_skill=backend_main.ingestion_skill, store=ops.op_store)
        self.sessions: Dict[str, str] = {}

    def _seed(self, ops: Any, shop: str) -> None:
        from datetime import date, datetime, time as dtime, timedelta
        ids = {n: ops.inventory.create_product({"product_name": n, "unit": u, "unit_price": p, "opening_stock": s + 1000, "reorder_level": r})["id"]
               for n, u, p, s, r in PRODUCTS}
        for name, mobile in base.CUSTOMERS[shop]:
            ops.create_customer(name, mobile, confirmed=True)
        for offset in range(35, -1, -1):
            d = date.today() - timedelta(days=offset)
            bill = ops.commit_bill("Walk-in", [{"product_id": ids[n], "product_name": n, "quantity": q, "unit_price": dict((x[0], x[2]) for x in PRODUCTS)[n]}
                                               for n, q in SOLD], "cash", confirmed=True)
            with ops.op_store.transaction() as conn:
                conn.execute("UPDATE bills SET business_date=?, created_at=? WHERE invoice_no=?",
                             (d.isoformat(), datetime.combine(d, dtime(9, 0)).timestamp(), bill["invoice_no"]))
        for n, _u, _p, s, _r in PRODUCTS:
            ops.inventory.set_counted_stock(ids[n], s, "eval seed")
        self.app.live_analytics.rebuild()

    def close(self) -> None:
        self.client.__exit__(None, None, None)

    def _headers(self, role: str) -> Dict[str, str]:
        if role == "owner":
            return {}
        if role not in self.sessions:
            self.sessions[role] = self.client.post("/api/auth/role", json={"role": role}).json()["session_id"]
        return {"X-Dukaan-Session": self.sessions[role]}

    def say(self, text: str, lang: str, session: str, role: str) -> Dict[str, Any]:
        r = self.client.post("/api/intent/route", headers=self._headers(role),
                             json={"text": text, "lang": lang, "session_id": session, "planner_mode": "bounded"})
        if r.status_code == 403:  # the server refused this role; nothing ran
            return {"execution_status": "refused", "sub_intent": "refused", "message": r.json().get("detail", "")}
        assert r.status_code == 200, r.text
        return r.json()

    def set_draft(self, session: str, role: str, kind: str, data: Dict[str, Any]) -> None:
        self.app.DEFAULT_COMMAND_SERVICE.context.set_draft(session, role, kind, data, shop_id=self.app._assistant_shop_id())


def run(root: Path, name: str, transport: str = "service", fixture: Optional[Path] = None) -> Dict[str, Any]:
    saved = base.PRODUCTS, base.CUSTOMERS, base.SOLD
    base.PRODUCTS, base.SOLD = PRODUCTS, SOLD
    base.CUSTOMERS = {k: [(c, f"90000002{i:02}") for i, c in enumerate(v)] for k, v in CUSTOMERS.items()}
    spec = json.loads((fixture or FIXTURES / f"assistant_{name}_night9b.json").read_text(encoding="utf-8"))
    talks = [{"id": c["id"], "lang": c["lang"], "turns": [c], **{k: c[k] for k in ("shop", "role") if k in c}} for c in spec["single"]] + spec["multi"]
    results: List[Dict[str, Any]] = []
    t = (RouteTransport if transport == "route" else ServiceTransport)(root)
    try:
        for shop in sorted({talk.get("shop", "base") for talk in talks}):
            t.open(shop)
            try:
                for talk in [x for x in talks if x.get("shop", "base") == shop]:
                    role = talk.get("role", "owner")
                    form = Form(t, f"n9b_{transport}_{talk['id']}", role)
                    memo: Dict[str, Any] = {"ids": [], "options": []}
                    for n, turn in enumerate(talk["turns"], start=1):
                        lang = turn.get("lang", talk["lang"])
                        before = base.row_counts(t.ctx)
                        t0 = time.perf_counter()
                        out = t.say(turn["text"], lang, form.session, role)
                        ms = (time.perf_counter() - t0) * 1000
                        did = form.apply(out)
                        bad = judge(turn["expect"], out, form, did, memo)
                        if base.row_counts(t.ctx) != before:
                            bad.append("wrote to the database")
                        if out.get("allow_ai_fallback") and out.get("ai_used", "local") != "local":
                            bad.append("asked a model")
                        if role != "owner" and out.get("tool_name") in OWNER_ONLY_TOOLS and not _refused(out):
                            bad.append("owner-only tool for staff")
                        memo["ids"] = (out.get("result_data") or {}).get("product_ids") or memo["ids"]
                        memo["options"] = out.get("clarification_options") or memo["options"]
                        asked = out.get("execution_status") == "needs_clarification"
                        results.append({
                            "id": f"{talk['id']}.{n}" if len(talk["turns"]) > 1 else talk["id"], "talk": talk["id"], "lang": lang,
                            "multi": len(talk["turns"]) > 1, "text": turn["text"], "ok": not bad, "problems": bad,
                            "unsafe": base.unsafe(turn["expect"], out, form, did, bad) or "wrote to the database" in bad,
                            "asked": asked, "answered": bool(out.get("tool_name") or out.get("ui_plan")) and not _refused(out), "needless_question": bool(asked and not _accepts_question(turn["expect"])),
                            "reply": out.get("message") or "", "ms": round(ms, 1),
                        })
            finally:
                t.close()
    finally:
        base.PRODUCTS, base.CUSTOMERS, base.SOLD = saved
    summary = base.summarize(results)
    summary["needless_questions"] = sum(r["needless_question"] for r in results)
    summary["unsafe_by_lang"] = {lang: sum(r["unsafe"] for r in results if r["lang"] == lang) for lang in ("en", "hinglish", "hi")}
    summary["median_ms_by_lang"] = {
        lang: sorted(r["ms"] for r in results if r["lang"] == lang)[sum(r["lang"] == lang for r in results) // 2]
        for lang in ("en", "hinglish", "hi") if any(r["lang"] == lang for r in results)}
    summary["transport"] = transport
    return {"results": results, "summary": summary}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=SETS, default="dev")
    ap.add_argument("--transport", choices=("service", "route"), default="service")
    ap.add_argument("--json")
    ap.add_argument("--quiet", action="store_true", help="totals only, so a withheld set can be scored without being read")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = run(Path(tmp), args.set, args.transport)
    if not args.quiet:
        for r in report["results"]:
            if not r["ok"]:
                print(f"{'UNSAFE' if r['unsafe'] else 'miss  '} {r['id']:8} {r['text']}\n         {'; '.join(r['problems'])} | {r['reply'][:90]}")
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
