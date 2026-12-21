"""
Night 5A Allowlisted Business Tool Registry.
Every assistant read/analytics/prediction call goes through strictly validated,
allowlisted tools backed by the real Night 4 / Night 5A services.
Never executes arbitrary SQL, shell commands, filesystem paths, or dynamic imports.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from asistent.command_policy import OWNER_ONLY_ACTIONS
from asistent.contracts import ErrorCode, RiskCategory, localized_error, new_id, normalize_lang
from bi_engine.bi_insights import generate_bi_insights
from bi_engine.demand_inventory import compute_product_demand
from bi_engine.forecast_eval import ForecastCache
from bi_engine.home_summary import hisaab, home_summary

PLANNER_SAFE_TOOLS = frozenset({
    "get_today_summary",
    "get_yesterday_sales",
    "get_sales_on_date",
    "get_last_week_sales",
    "get_top_products",
    "get_low_stock_products",
    "get_outstanding_credit",
    "get_credit_ageing",
    "get_sales_forecast",
    "get_forecast_evaluation",
    "get_product_demand",
    "get_business_insights",
    "rank_products_by_velocity",
    "prepare_purchase_list_draft",
})

_FORBIDDEN_ARG_RE = re.compile(
    r"(?i)\b(drop|delete|truncate|alter|insert|update|pragma|attach|exec|eval|system|cmd|powershell)\b|[\\/]etc[\\/]|win\.ini|\.\.[/\\]"
)


@dataclass
class ToolSpec:
    name: str
    description: str
    allowed_roles: Tuple[str, ...]
    risk: RiskCategory
    allowed_args: frozenset[str]
    handler: Callable[[Any, Dict[str, Any], str, str], Dict[str, Any]]


def _inr(val: float | int | None) -> str:
    if val is None:
        return "₹0"
    n = round(float(val))
    neg = n < 0
    s = str(abs(n))
    if len(s) > 3:
        last3, rest = s[-3:], s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        s = ",".join(reversed(parts)) + "," + last3
    return f"{'-' if neg else ''}₹{s}"


def _t(lang: str, en: str, hi: str, hinglish: str) -> str:
    lk = normalize_lang(lang)
    return en if lk == "en" else hi if lk == "hi" else hinglish


def _cache_of(ctx: Any) -> ForecastCache:
    cache = getattr(ctx, "forecast_cache", None)
    if cache is None:
        cache = ForecastCache()
        setattr(ctx, "forecast_cache", cache)
    return cache


def _handle_today_summary(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    data = home_summary(ctx.shop_ops)
    metric = str(args.get("metric") or "all")
    if metric == "bills":
        n = int(data["bills"])
        msg = _t(
            lang,
            f"{n} {'bill has' if n == 1 else 'bills have'} been created today (net sales {_inr(data['sales'])}).",
            f"आज {n} बिल बने हैं (कुल बिक्री {_inr(data['sales'])})।",
            f"Aaj {n} bill bane hain (kul bikri {_inr(data['sales'])}).",
        )
    elif metric == "cash":
        msg = _t(
            lang,
            f"Expected cash in drawer today is {_inr(data['cash_in_drawer'])}.",
            f"आज गल्ले में अपेक्षित नकद {_inr(data['cash_in_drawer'])} है।",
            f"Aaj galle mein expected cash {_inr(data['cash_in_drawer'])} hai.",
        )
    else:
        n = int(data["bills"])
        msg = _t(
            lang,
            f"Today's net sales: {_inr(data['sales'])} across {n} {'bill' if n == 1 else 'bills'}. Cash in drawer: {_inr(data['cash_in_drawer'])}.",
            f"आज की बिक्री: {_inr(data['sales'])} ({n} बिल)। गल्ले में नकद: {_inr(data['cash_in_drawer'])}।",
            f"Aaj ki bikri: {_inr(data['sales'])} ({n} bill). Galle mein cash: {_inr(data['cash_in_drawer'])}.",
        )
    return {"data": data, "summary": msg}


def _handle_yesterday_sales(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    ydate = (date.today() - timedelta(days=1)).isoformat()
    with ctx.shop_ops.op_store._lock:
        row = ctx.shop_ops.op_store.conn.execute(
            "SELECT COALESCE(SUM(total_paise - returned_paise), 0) AS p, COUNT(*) AS c "
            "FROM bills WHERE is_cancelled = 0 AND business_date = ?",
            (ydate,),
        ).fetchone()
    sales = round(int(row["p"] or 0) / 100.0, 2)
    bills = int(row["c"] or 0)
    data = {"business_date": ydate, "sales": sales, "bills": bills}
    msg = _t(
        lang,
        f"Yesterday ({ydate}): {_inr(sales)} net sales from {bills} {'bill' if bills == 1 else 'bills'}.",
        f"बीते कल ({ydate}): {bills} बिलों से {_inr(sales)} की बिक्री हुई।",
        f"Beete kal ({ydate}): {bills} bill se {_inr(sales)} ki bikri hui.",
    )
    return {"data": data, "summary": msg}


def _handle_sales_on_date(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    try:
        day = date.fromisoformat(str(args.get("business_date")))
    except ValueError:
        return {"data": {}, "error_code": ErrorCode.INVALID_TOOL_ARGS, "summary": _t(lang, "Which date?", "कौन सी तारीख?", "Kaunsi tareekh?")}
    with ctx.shop_ops.op_store._lock:
        row = ctx.shop_ops.op_store.conn.execute(
            "SELECT COALESCE(SUM(total_paise - returned_paise), 0) AS p, COUNT(*) AS c FROM bills WHERE is_cancelled = 0 AND business_date = ?",
            (day.isoformat(),),
        ).fetchone()
    sales, bills, shown = round(int(row["p"] or 0) / 100.0, 2), int(row["c"] or 0), day.strftime("%d-%m-%Y")
    return {"data": {"business_date": day.isoformat(), "sales": sales, "bills": bills}, "summary": _t(
        lang,
        f"{shown}: {_inr(sales)} net sales from {bills} {'bill' if bills == 1 else 'bills'}.",
        f"{shown}: {bills} बिलों से {_inr(sales)} की बिक्री।",
        f"{shown}: {bills} bill se {_inr(sales)} ki bikri.",
    )}


def _handle_last_week_sales(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    data = hisaab(ctx.shop_ops, ctx.ingestion_skill, days=7, include_profit=False)
    msg = _t(
        lang,
        f"Last 7 days ({data['from_date']} to {data['to_date']}): {_inr(data['total'])} net sales across {data['bills']} {'bill' if data['bills'] == 1 else 'bills'}.",
        f"पिछले 7 दिन ({data['from_date']} से {data['to_date']}): {data['bills']} बिलों से {_inr(data['total'])} की बिक्री।",
        f"Pichhle 7 din ({data['from_date']} se {data['to_date']}): {data['bills']} bill se {_inr(data['total'])} ki bikri.",
    )
    return {"data": data, "summary": msg}


_PERIOD_DAYS = {"today": (0, 0), "yesterday": (1, 1), "last_7_days": (6, 0)}  # first and last day, counted back from today


def _handle_compare_sales(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    """Two sales periods side by side. Different lengths are compared per day, and nothing is a percentage of zero."""
    periods = [p for p in args.get("periods") or [] if p in _PERIOD_DAYS]
    if len(periods) != 2 or periods[0] == periods[1]:
        return {"data": {}, "error_code": ErrorCode.INVALID_TOOL_ARGS,
                "summary": _t(lang, "I need two periods to compare.", "तुलना के लिए दो समय चाहिए।", "Tulna ke liye do samay chahiye.")}
    today = date.today()
    sides = []
    for name in sorted(periods, key=lambda p: -_PERIOD_DAYS[p][0]):  # the earlier one first
        back_from, back_to = _PERIOD_DAYS[name]
        with ctx.shop_ops.op_store._lock:
            paise = ctx.shop_ops.op_store.conn.execute(
                "SELECT COALESCE(SUM(total_paise - returned_paise), 0) FROM bills WHERE is_cancelled = 0 AND business_date BETWEEN ? AND ?",
                ((today - timedelta(days=back_from)).isoformat(), (today - timedelta(days=back_to)).isoformat()),
            ).fetchone()[0]
        sides.append({"period": name, "days": back_from - back_to + 1, "sales": round(int(paise) / 100.0, 2)})
    base, now = sides
    per_day = base["days"] != now["days"]
    a, b = (round(s["sales"] / s["days"], 2) for s in sides)
    change = round(b - a, 2)
    percent = round(100 * change / a, 1) if a > 0 else None
    label = {
        "today": _t(lang, "Today so far", "आज अब तक", "Aaj ab tak"),
        "yesterday": _t(lang, "Yesterday", "बीते कल", "Beete kal"),
        "last_7_days": _t(lang, "Last 7 days", "पिछले 7 दिन", "Pichhle 7 din"),
    }
    day = _t(lang, "/day", "/दिन", "/din") if per_day else ""
    lines = [
        f"{label[s['period']]}: {_inr(s['sales'])}" + (f" ({_inr(v)}{day})" if s["days"] > 1 else "") for s, v in ((base, a), (now, b))
    ]
    if change == 0:
        lines.append(_t(lang, "No change in net sales.", "कुल बिक्री बराबर है।", "Net bikri barabar hai."))
    else:
        pct = f" ({abs(percent):g}%)" if percent is not None else ""
        amount = f"{_inr(abs(change))}{day}{pct}"
        lines.append(
            _t(lang, f"Net sales are {amount} higher.", f"कुल बिक्री {amount} ज़्यादा है।", f"Net bikri {amount} zyada hai.") if change > 0
            else _t(lang, f"Net sales are {amount} lower.", f"कुल बिक्री {amount} कम है।", f"Net bikri {amount} kam hai.")
        )
    if "today" in periods:
        lines.append(_t(lang, "Today is not over yet.", "आज का दिन अभी बाकी है।", "Aaj ka din abhi baaki hai."))
    return {"data": {"periods": sides, "change": change, "percent": percent, "per_day": per_day, "measurement": "net_sales_change"}, "summary": "\n".join(lines)}


def _handle_top_products(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    limit = max(1, min(10, int(args.get("limit") or 5)))
    days = max(1, min(90, int(args.get("days") or 30)))
    data = hisaab(ctx.shop_ops, ctx.ingestion_skill, days=days, include_profit=False)
    top = list(data.get("top_products") or [])[:limit]
    if not top:
        msg = _t(lang, "No product sales recorded in this period.", "इस अवधि में किसी उत्पाद की बिक्री दर्ज नहीं है।", "Is period mein kisi product ki bikri nahi mili.")
    else:
        lines = [f"{i+1}. {p['product_name']} ({_inr(p['total'])})" for i, p in enumerate(top)]
        hdr = _t(lang, f"Top {len(top)} selling products (last {days} days):", f"शीर्ष {len(top)} बिकने वाले उत्पाद (पिछले {days} दिन):", f"Top {len(top)} bikne wale products (pichhle {days} din):")
        msg = f"{hdr}\n" + "\n".join(lines)
    return {"data": {"days": days, "products": top}, "summary": msg}


def _handle_owner_profit(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    days = max(1, min(365, int(args.get("days") or 30)))
    data = hisaab(ctx.shop_ops, ctx.ingestion_skill, days=days, include_profit=True)
    prof = data.get("profit")
    cov = float(data.get("profit_covers_pct") or 0.0)
    if prof is None:
        msg = _t(
            lang,
            "Profit could not be calculated yet because purchase costs are missing for recent sales.",
            "हाल की बिक्री के लिए खरीद लागत दर्ज न होने से मुनाफ़ा अभी नहीं निकाला जा सका।",
            "Haal ki bikri ke liye purchase cost missing hai, isliye munafa nahi nikal saka.",
        )
    else:
        note = ""
        if cov < 100:
            note = _t(
                lang,
                f" (Based on {cov:.0f}% of sales with recorded purchase cost.)",
                f" ({cov:.0f}% बिक्री की खरीद लागत उपलब्ध है।)",
                f" ({cov:.0f}% bikri ki khareed keemat darj hai.)",
            )
        msg = _t(
            lang,
            f"Recorded gross profit (last {days} days): {_inr(prof)}.{note}",
            f"दर्ज सकल लाभ (पिछले {days} दिन): {_inr(prof)}।{note}",
            f"Darj munafa (pichhle {days} din): {_inr(prof)}.{note}",
        )
    return {"data": {"days": days, "profit": prof, "profit_covers_pct": cov}, "summary": msg}


def _recent_daily_velocity(ctx: Any, window_days: int = 30) -> Dict[int, float]:
    """Compute actual recent net units sold per day per product_id (cancelled bills excluded, returns subtracted)."""
    since = (date.today() - timedelta(days=window_days - 1)).isoformat()
    vel: Dict[int, float] = {}
    with ctx.shop_ops.op_store._lock:
        rows = ctx.shop_ops.op_store.conn.execute(
            """
            SELECT i.product_id,
                   COALESCE(SUM(i.quantity_milli - i.returned_milli), 0) AS net_milli
            FROM bills b
            CROSS JOIN bill_items i ON i.invoice_no = b.invoice_no
            WHERE b.is_cancelled = 0 AND b.business_date >= ? AND i.product_id IS NOT NULL
            GROUP BY i.product_id
            """,
            (since,),
        ).fetchall()
    for r in rows:
        pid = int(r["product_id"])
        vel[pid] = round(max(0.0, float(r["net_milli"] or 0.0) / 1000.0) / float(window_days), 3)
    return vel


def _handle_low_stock(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    st = ctx.shop_ops.inventory.stock_status()
    raw_items = [p for p in st.get("items", []) if p.get("status") in ("out", "low")]
    vel = _recent_daily_velocity(ctx, window_days=30)
    enriched: List[Dict[str, Any]] = []
    for p in raw_items[:20]:
        pid = int(p.get("id") or p.get("product_id") or 0)
        enriched.append({
            "product_id": pid,
            "product_name": str(p.get("product_name") or ""),
            "stock": float(p.get("stock") or 0.0),
            "unit": str(p.get("unit") or "unit"),
            "status": str(p.get("status") or "low"),
            "avg_daily_sold_recent": vel.get(pid, 0.0),
        })
    counts = st.get("counts", {})
    pids = [x["product_id"] for x in enriched if x["product_id"] > 0]
    if not enriched:
        msg = _t(lang, "All tracked products are well stocked.", "सभी ट्रैक किए गए उत्पाद पर्याप्त स्टॉक में हैं।", "Sabhi tracked products ka stock theek hai.")
    else:
        names = ", ".join(f"{p['product_name']} ({p['stock']:g} {p['unit']})" for p in enriched[:5])
        more = f" (+{len(enriched) - 5} more)" if len(enriched) > 5 else ""
        msg = _t(
            lang,
            f"{counts.get('out', 0)} out of stock and {counts.get('low', 0)} low stock: {names}{more}.",
            f"{counts.get('out', 0)} उत्पाद खत्म और {counts.get('low', 0)} कम स्टॉक में हैं: {names}{more}।",
            f"{counts.get('out', 0)} item khatam aur {counts.get('low', 0)} kam stock mein hain: {names}{more}.",
        )
    return {
        "data": {
            "counts": counts,
            "items": enriched,
            "product_ids": pids,
            "window_days": 30,
            "measurement": "stock_status",
        },
        "summary": msg,
    }


def _handle_rank_velocity(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    raw_ids = args.get("product_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        return {
            "data": {"items": [], "product_ids": [], "mixed_units": False, "window_days": 30},
            "summary": _t(lang, "No products selected to rank.", "रैंक करने के लिए कोई उत्पाद नहीं चुना गया।", "Rank karne ke liye koi product nahi mila."),
            "error_code": ErrorCode.INVALID_TOOL_ARGS,
        }
    allowed_ids = []
    seen = set()
    for x in raw_ids[:50]:
        try:
            pid = int(x)
        except (TypeError, ValueError):
            continue
        if pid > 0 and pid not in seen:
            seen.add(pid)
            allowed_ids.append(pid)

    window_days = max(7, min(90, int(args.get("window_days") or 30)))
    vel = _recent_daily_velocity(ctx, window_days=window_days)
    # Re-fetch ONLY current authorized products matching the explicit subset
    prod_map = {int(p["id"]): p for p in ctx.shop_ops.inventory.list_products(include_cost=False)}
    ranked: List[Dict[str, Any]] = []
    for pid in allowed_ids:
        p = prod_map.get(pid)
        if not p:
            continue
        ranked.append({
            "product_id": pid,
            "product_name": str(p.get("product_name") or ""),
            "stock": float(p.get("stock") or 0.0),
            "unit": str(p.get("unit") or "unit"),
            "avg_daily_sold": vel.get(pid, 0.0),
            "window_days": window_days,
        })
    ranked.sort(key=lambda r: (-r["avg_daily_sold"], r["product_name"].lower(), r["product_id"]))
    units = {r["unit"].strip().lower() for r in ranked}
    mixed_units = len(units) > 1
    pids_out = [r["product_id"] for r in ranked]
    if not ranked:
        msg = _t(lang, "None of those products are available right now.", "उनमें से कोई भी उत्पाद अभी उपलब्ध नहीं है।", "Unmein se koi product abhi uplabdh nahi hai.")
    else:
        lines = [f"{i+1}. {r['product_name']} — {r['avg_daily_sold']:g} {r['unit']}/day" for i, r in enumerate(ranked[:6])]
        hdr = _t(
            lang,
            f"Ranked by recent units sold per day (last {window_days} days, within the previous list):",
            f"पिछले {window_days} दिनों में प्रति दिन बिक्री के अनुसार (उसी सूची में से):",
            f"Pichhle {window_days} din ke rozana bikri rate ke hisaab se (usi list mein se):",
        )
        unit_note = ""
        if mixed_units:
            unit_note = _t(
                lang,
                "\nNote: Products use different units (e.g. kg vs packet); compare each in its own unit.",
                "\nनोट: उत्पादों की इकाइयाँ अलग-अलग हैं (जैसे kg बनाम packet); हर इकाई को अलग समझें।",
                "\nNote: Products ki units alag hain (jaise kg vs packet); har unit ko alag dekhein.",
            )
        msg = f"{hdr}\n" + "\n".join(lines) + unit_note
    return {
        "data": {
            "items": ranked,
            "product_ids": pids_out,
            "window_days": window_days,
            "mixed_units": mixed_units,
            "measurement": "units_sold_per_day",
        },
        "summary": msg,
    }


def _handle_prepare_purchase_list_draft(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    raw_ids = args.get("product_ids")
    top_n = max(1, min(10, int(args.get("top_n") or 3)))
    lead_time_days = max(1, min(30, int(args.get("lead_time_days") or 3)))
    cover_days = max(1, min(60, int(args.get("cover_days") or 7)))

    dem = compute_product_demand(ctx.shop_ops.op_store, lead_time_days=lead_time_days, cover_days=cover_days, lang=lang)
    by_id = {int(it["product_id"]): it for it in dem.get("items", [])}

    chosen_ids: List[int] = []
    if isinstance(raw_ids, list) and raw_ids:
        seen = set()
        for x in raw_ids[:50]:
            try:
                pid = int(x)
            except (TypeError, ValueError):
                continue
            if pid > 0 and pid in by_id and pid not in seen:
                seen.add(pid)
                chosen_ids.append(pid)
    else:
        # Fallback when invoked standalone (e.g., forecast + low-stock order list)
        st = ctx.shop_ops.inventory.stock_status()
        low_ids = [int(p.get("id") or p.get("product_id") or 0) for p in st.get("items", []) if p.get("status") in ("out", "low")]
        chosen_ids = [pid for pid in low_ids if pid in by_id]

    selected_ids = chosen_ids[:top_n]
    draft_items: List[Dict[str, Any]] = []
    for pid in selected_ids:
        it = by_id[pid]
        daily = float(it.get("estimated_daily_demand") or 0.0)
        stock = float(it.get("stock") or 0.0)
        sugg = float(it.get("suggested_order_qty") or 0.0)
        if sugg <= 0:
            # Conservative fallback only when real reorder level or daily demand exists
            reorder_pt = float(it.get("reorder_point") or 0.0)
            target = max(daily * (lead_time_days + cover_days), reorder_pt)
            sugg = max(0.0, round(target - stock, 2))
        if sugg <= 0:
            sugg = 1.0  # minimum editable suggestion line so shopkeeper can adjust manually
        draft_items.append({
            "product_id": pid,
            "product_name": str(it["product_name"]),
            "current_stock": stock,
            "suggested_qty": sugg,
            "unit": str(it.get("unit") or "unit"),
            "avg_daily_sold": daily,
            "days_of_stock_left": it.get("days_of_stock_left"),
            "lead_time_days": lead_time_days,
            "cover_days": cover_days,
            "note": _t(lang, "Draft suggestion — edit before buying", "ड्राफ़्ट सुझाव — खरीदने से पहले बदल सकते हैं", "Draft sujhav — kharidne se pehle badal sakte hain"),
        })

    units = {d["unit"].strip().lower() for d in draft_items}
    draft_id = new_id("pl")
    assumptions = _t(
        lang,
        f"Assumes {lead_time_days}-day delivery lead time and {cover_days}-day stock cover. Unsaved draft — no purchase or stock change recorded.",
        f"{lead_time_days} दिन डिलीवरी समय और {cover_days} दिन के स्टॉक कवर पर आधारित। यह असहेजा ड्राफ़्ट है — कोई खरीद या स्टॉक बदलाव नहीं हुआ।",
        f"{lead_time_days} din delivery aur {cover_days} din stock cover maan kar banaya gaya. Yeh unsaved draft hai — koi purchase ya stock change nahi hua.",
    )
    if not draft_items:
        msg = _t(lang, "No qualifying low-stock products to add to a purchase draft.", "खरीद सूची के लिए कोई योग्य कम-स्टॉक उत्पाद नहीं मिला।", "Purchase list ke liye koi kam-stock product nahi mila.")
    else:
        lines = [f"{i+1}. {d['product_name']}: {d['suggested_qty']:g} {d['unit']} (stock {d['current_stock']:g})" for i, d in enumerate(draft_items)]
        hdr = _t(
            lang,
            f"Prepared unsaved purchase list ({len(draft_items)} {'item' if len(draft_items) == 1 else 'items'}):",
            f"असहेजी खरीद सूची तैयार ({len(draft_items)} उत्पाद):",
            f"Unsaved purchase list taiyaar hai ({len(draft_items)} item):",
        )
        msg = f"{hdr}\n" + "\n".join(lines) + f"\n{assumptions}"
    return {
        "data": {
            "draft_id": draft_id,
            "kind": "purchase_list",
            "unsaved": True,
            "mixed_units": len(units) > 1,
            "assumptions": assumptions,
            "lead_time_days": lead_time_days,
            "cover_days": cover_days,
            "items": draft_items,
            "product_ids": [d["product_id"] for d in draft_items],
        },
        "summary": msg,
    }


def _handle_outstanding_credit(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    ageing = ctx.shop_ops.khata_ageing()
    total = float(ageing["total_outstanding"])
    custs = ageing["customers"][:8]
    if total <= 0:
        msg = _t(lang, "All customer payments are settled.", "सभी ग्राहकों का उधार चुकता है।", "Sabhi customers ka udhaar chukta hai.")
    else:
        names = ", ".join(f"{c['customer']} ({_inr(c['balance'])})" for c in custs[:5])
        n = len(ageing["customers"])
        msg = _t(
            lang,
            f"Total pending credit: {_inr(total)} across {n} {'customer' if n == 1 else 'customers'}. Top: {names}.",
            f"कुल बाकी उधार: {_inr(total)} ({n} ग्राहक)। मुख्य: {names}।",
            f"Kul baaki udhaar: {_inr(total)} ({n} customer). Khaas: {names}.",
        )
    return {"data": ageing, "summary": msg}


def _handle_credit_ageing(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    ageing = ctx.shop_ops.khata_ageing()
    over30 = float(ageing["overdue_30_plus"])
    n = int(ageing["overdue_30_plus_accounts"])
    if over30 <= 0:
        msg = _t(
            lang,
            f"No credit has been pending for more than 30 days. Total outstanding: {_inr(ageing['total_outstanding'])}.",
            f"कोई भी उधार 30 दिन से अधिक पुराना नहीं है। कुल बाकी: {_inr(ageing['total_outstanding'])}।",
            f"Koi bhi udhaar 30 din se zyada purana nahi hai. Kul baaki: {_inr(ageing['total_outstanding'])}.",
        )
    else:
        msg = _t(
            lang,
            f"{_inr(over30)} in credit has been pending for more than 30 days across {n} {'account' if n == 1 else 'accounts'} (FIFO allocation; total due {_inr(ageing['total_outstanding'])}).",
            f"FIFO अनुसार {_inr(over30)} उधार 30 दिन से अधिक से बाकी है ({n} खाते; कुल बाकी {_inr(ageing['total_outstanding'])})।",
            f"FIFO ke hisaab se {_inr(over30)} udhaar 30 din se zyada se baaki hai ({n} khaate; kul baaki {_inr(ageing['total_outstanding'])}).",
        )
    return {"data": ageing, "summary": msg}


def _handle_sales_forecast(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    horizon = max(1, min(30, int(args.get("horizon") or 7)))
    start_tmr = bool(args.get("start_from_tomorrow", True))
    cache = _cache_of(ctx)
    # Reports picks its model over seven days; asking for one day alone could pick another model
    # and give a different figure for the same tomorrow.
    res = cache.get_or_compute(ctx.shop_ops.op_store, horizon=max(7, horizon), lang=lang, start_from_tomorrow=start_tmr)
    if horizon < 7 and res.get("days"):
        days = res["days"][:horizon]
        res = {**res, "horizon": horizon, "days": days, "target_date_end": days[-1]["business_date"]}
    if not res.get("enough_data"):
        return {
            "data": res,
            "summary": str(res.get("selection_reason") or localized_error(ErrorCode.INSUFFICIENT_HISTORY, lang)),
            "error_code": ErrorCode.INSUFFICIENT_HISTORY,
        }
    basis, end = res.get("basis_days"), res.get("history_end") or res.get("today_date")
    based = _t(lang, f" Based on {basis} days of sales up to {end}.", f" {end} तक के {basis} दिनों की बिक्री पर आधारित।",
               f" {end} tak ke {basis} din ki bikri par aadharit.")
    if res.get("low_confidence"):
        based += _t(lang, " That is little history, so treat this as a rough guess.", " इतने कम दिनों पर यह मोटा अंदाज़ा ही है।",
                    " Itne kam din par yeh mota andaza hi hai.")
    undated = int(res.get("undated_cancellations") or 0)
    if undated > 0:
        based += _t(
            lang,
            f" {undated} older cancelled {'bill' if undated == 1 else 'bills'} without a cancellation date {'was' if undated == 1 else 'were'} left out.",
            f" बिना रद्द तारीख वाले {undated} पुराने रद्द बिल छोड़ दिए गए हैं।",
            f" Bina cancel tareekh wale {undated} purane cancel bill chhod diye gaye hain.",
        )
    if horizon == 1 and res.get("tomorrow"):
        tmr = res["tomorrow"]
        rng = ""
        if tmr.get("low") is not None and tmr.get("high") is not None:
            rng = _t(
                lang,
                f" Likely range: {_inr(tmr['low'])}–{_inr(tmr['high'])}.",
                f" संभावित सीमा: {_inr(tmr['low'])}–{_inr(tmr['high'])}।",
                f" Sambhavit range: {_inr(tmr['low'])}–{_inr(tmr['high'])}.",
            )
        msg = _t(
            lang,
            f"Expected sales for tomorrow ({tmr['business_date']}): {_inr(tmr['expected'])}.{rng}{based}",
            f"आने वाले कल ({tmr['business_date']}) की अनुमानित बिक्री: {_inr(tmr['expected'])}।{rng}{based}",
            f"Aane wale kal ({tmr['business_date']}) ki expected bikri: {_inr(tmr['expected'])}.{rng}{based}",
        )
    else:
        total_exp = sum(float(d["expected"]) for d in res.get("days", []))
        msg = _t(
            lang,
            f"Expected sales for next {horizon} days ({res['target_date_start']} to {res['target_date_end']}): {_inr(total_exp)}.{based}",
            f"अगले {horizon} दिनों ({res['target_date_start']} से {res['target_date_end']}) की अनुमानित बिक्री: {_inr(total_exp)}।{based}",
            f"Agle {horizon} din ({res['target_date_start']} se {res['target_date_end']}) ki expected bikri: {_inr(total_exp)}.{based}",
        )
    return {"data": res, "summary": msg}


def _handle_forecast_evaluation(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    horizon = max(1, min(30, int(args.get("horizon") or 7)))
    res = _cache_of(ctx).get_or_compute(ctx.shop_ops.op_store, horizon=horizon, lang=lang, start_from_tomorrow=True)
    ev = res.get("evaluation")
    if not res.get("enough_data") or not ev:
        return {"data": res, "summary": str(res.get("selection_reason") or localized_error(ErrorCode.INSUFFICIENT_HISTORY, lang))}
    wape = f"{ev['wape']:.1f}%" if ev.get("wape") is not None else "N/A"
    mae = _inr(ev.get("mae"))
    undated = int(res.get("undated_cancellations") or 0)
    refund_note = _t(
        lang,
        " Reports adjust the original sale day for later returns; forecasts subtract returns on the refund day, so the two views can differ for a past day.",
        " रिपोर्ट में बाद की वापसी असली बिक्री वाले दिन से घटती है, जबकि अनुमान में वापसी वाले दिन घटती है—इसलिए किसी पिछले दिन के दोनों आँकड़े अलग दिख सकते हैं।",
        " Report mein baad ki wapsi asli bikri wale din se ghatti hai, jabki andaze mein wapsi wale din ghatti hai—isliye kisi pichhle din ke dono aankde alag dikh sakte hain.",
    )
    if undated > 0:
        refund_note += _t(
            lang,
            f" {undated} older cancelled {'bill' if undated == 1 else 'bills'} without a cancellation date {'was' if undated == 1 else 'were'} excluded.",
            f" बिना रद्द तारीख वाले {undated} पुराने रद्द बिल छोड़े गए।",
            f" Bina cancel tareekh wale {undated} purane cancel bill chhode gaye.",
        )
    msg = _t(
        lang,
        f"Checked on the last {ev['n_obs']} days, the forecast was off by about {mae} a day on average ({wape} of sales). Method: {res['display_name']}.{refund_note}",
        f"पिछले {ev['n_obs']} दिनों पर जाँचा: अनुमान रोज़ औसतन लगभग {mae} ऊपर-नीचे रहा (बिक्री का {wape})। तरीका: {res['display_name']}।{refund_note}",
        f"Pichhle {ev['n_obs']} din par jaancha: andaza roz average lagbhag {mae} upar-neeche raha (bikri ka {wape}). Tareeka: {res['display_name']}.{refund_note}",
    )
    return {"data": res, "summary": msg}


def _handle_product_demand(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    focus = str(args.get("focus") or "reorder")
    res = compute_product_demand(ctx.shop_ops.op_store, lang=lang)
    items = res.get("items", [])
    if focus == "rising":
        sel = [x for x in items if x.get("demand_trend") == "rising"][:6]
        if not sel:
            msg = _t(lang, "No products show a clear rising demand trend yet.", "अभी किसी उत्पाद में साफ़ बढ़ती माँग नहीं दिख रही।", "Abhi kisi product mein badhti maang nahi dikh rahi.")
        else:
            names = ", ".join(x["product_name"] for x in sel[:5])
            msg = _t(lang, f"{len(sel)} products have increasing demand: {names}.", f"{len(sel)} उत्पादों की माँग बढ़ रही है: {names}।", f"{len(sel)} products ki demand badh rahi hai: {names}.")
    elif focus in ("slow", "dead"):
        if focus == "dead":
            sel = [x for x in items if x.get("is_dead_stock_candidate")][:8]
            label_en, label_hi, label_hl = "60+ days", "60+ दिनों", "60+ din"
        else:
            sel = [x for x in items if x.get("is_slow_moving") or x.get("is_dead_stock_candidate")][:8]
            label_en, label_hi, label_hl = "30+ days", "30+ दिनों", "30+ din"
        if not sel:
            msg = _t(lang, f"No products have been idle for {label_en}.", f"कोई भी उत्पाद {label_hi} से बंद नहीं पड़ा है।", f"Koi bhi product {label_hl} se ruka nahi hai.")
        else:
            names = ", ".join(x["product_name"] for x in sel[:5])
            msg = _t(lang, f"{len(sel)} slow-moving items ({label_en} without sale): {names}.", f"{len(sel)} धीमे बिकने वाले उत्पाद ({label_hi} से बिक्री नहीं): {names}।", f"{len(sel)} slow-moving item ({label_hl} se sale nahi): {names}.")
    elif focus == "runout":
        sel = [x for x in items if x.get("days_of_stock_left") is not None and x["days_of_stock_left"] <= 7][:8]
        if not sel:
            msg = _t(lang, "No tracked products are expected to run out within 7 days.", "अगले 7 दिनों में किसी उत्पाद के खत्म होने की संभावना नहीं है।", "Agle 7 din mein koi product khatam hone ka andaza nahi hai.")
        else:
            desc = ", ".join(f"{x['product_name']} (~{x['days_of_stock_left']:g}d)" for x in sel[:5])
            msg = _t(lang, f"{len(sel)} items may run out within a week: {desc}.", f"{len(sel)} उत्पाद हफ्ते भर में खत्म हो सकते हैं: {desc}।", f"{len(sel)} item is hafte khatam ho sakte hain: {desc}.")
    else:
        sel = [x for x in items if x.get("needs_reorder") and x.get("suggested_order_qty", 0) > 0][:8]
        if not sel:
            msg = _t(lang, "No reorder suggestions right now.", "अभी किसी उत्पाद के लिए ऑर्डर सुझाव नहीं है।", "Abhi kisi product ka reorder suggestion nahi hai.")
        else:
            def why(x: Dict[str, Any]) -> str:  # the reason it is on the list, from the numbers in the result only
                order = f"{x['suggested_order_qty']:g} {x['unit']}"
                if x.get("stock") is not None and x["stock"] <= 0:
                    return _t(lang, f"{x['product_name']} (out of stock; order {order})", f"{x['product_name']} (स्टॉक खत्म; {order} मँगाएँ)", f"{x['product_name']} (stock khatam; {order} mangwayein)")
                left = x.get("days_of_stock_left")
                if left is not None:
                    return _t(lang, f"{x['product_name']} (~{left:g} days left; order {order})", f"{x['product_name']} (करीब {left:g} दिन का बचा; {order} मँगाएँ)", f"{x['product_name']} (karib {left:g} din ka bacha; {order} mangwayein)")
                return _t(lang, f"{x['product_name']} (below reorder level; order {order})", f"{x['product_name']} (तय सीमा से कम; {order} मँगाएँ)", f"{x['product_name']} (tay seema se kam; {order} mangwayein)")
            desc = ", ".join(why(x) for x in sel[:5])
            window = res.get("window_days", 90)
            msg = _t(lang, f"Suggested reorders: {desc}. Based on sales in the last {window} days; out-of-stock days are not counted as zero sales.",
                     f"ऑर्डर सुझाव: {desc}। पिछले {window} दिनों की बिक्री पर आधारित; स्टॉक खत्म वाले दिन शून्य बिक्री नहीं गिने।",
                     f"Reorder sujhav: {desc}. Pichhle {window} din ki bikri par; stock khatam wale din zero bikri nahi gine.")
    return {"data": {"focus": focus, "product_ids": [x["product_id"] for x in sel], "counts": res.get("counts", {}), "items": sel, "lead_time_note": res.get("lead_time_note", "")}, "summary": msg}


def _handle_business_insights(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    res = generate_bi_insights(
        ctx.shop_ops,
        ingestion=getattr(ctx, "ingestion_skill", None),
        include_profit=(role == "owner"),
        lang=lang,
    )
    ins = res.get("insights", [])[:5]
    if not ins:
        msg = _t(lang, "No notable business alerts right now.", "अभी कोई विशेष व्यवसाय सूचना नहीं है।", "Abhi koi khaas business alert nahi hai.")
    else:
        msg = "\n".join(f"• {x['title']}" for x in ins)
    return {"data": {"insights": ins}, "summary": msg}


class ToolRegistry:
    """Strictly allowlisted registry enforcing schema, role, and safe argument validation."""

    def __init__(self) -> None:
        self._tools: Dict[str, ToolSpec] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        specs = [
            ToolSpec("get_today_summary", "Today's net sales, bills count, and expected cash in drawer.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"metric"}), _handle_today_summary),
            ToolSpec("get_yesterday_sales", "Yesterday's actual recorded net sales and bill count.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_yesterday_sales),
            ToolSpec("get_sales_on_date", "Recorded net sales and bill count of one earlier date.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"business_date"}), _handle_sales_on_date),
            ToolSpec("get_last_week_sales", "Last 7 days net sales summary.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_last_week_sales),
            ToolSpec("compare_sales_periods", "Change in net sales between two named periods.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"periods"}), _handle_compare_sales),
            ToolSpec("get_top_products", "Top-selling products by revenue.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"limit", "days"}), _handle_top_products),
            ToolSpec("get_owner_profit", "Owner-only gross profit and cost coverage percentage.", ("owner",), RiskCategory.HIGH_RISK_OWNER, frozenset({"days"}), _handle_owner_profit),
            ToolSpec("get_low_stock_products", "Low-stock and out-of-stock tracked items.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_low_stock),
            ToolSpec("get_outstanding_credit", "Total pending customer credit balances.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_outstanding_credit),
            ToolSpec("get_credit_ageing", "FIFO-allocated customer credit ageing buckets and >30 day overdue total.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_credit_ageing),
            ToolSpec("get_sales_forecast", "Forecast expected sales for tomorrow or next 7/14/30 days using the shared Night 4 engine.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"horizon", "start_from_tomorrow"}), _handle_sales_forecast),
            ToolSpec("get_forecast_evaluation", "Selected forecast model, MAE, WAPE, and evaluation horizon.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"horizon"}), _handle_forecast_evaluation),
            ToolSpec("get_product_demand", "Product demand, run-out risk, reorder list, rising trends, slow/dead stock.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"focus"}), _handle_product_demand),
            ToolSpec("get_business_insights", "Prioritized evidence-backed business insights (profit omitted for staff).", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_business_insights),
            ToolSpec("rank_products_by_velocity", "Rank an explicit subset of product IDs by recent daily units sold.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"product_ids", "window_days"}), _handle_rank_velocity),
            ToolSpec("prepare_purchase_list_draft", "Prepare an editable unsaved purchase list draft (no purchase or stock change).", ("owner", "staff"), RiskCategory.DRAFT_OR_UI, frozenset({"product_ids", "top_n", "lead_time_days", "cover_days"}), _handle_prepare_purchase_list_draft),
        ]
        for s in specs:
            self._tools[s.name] = s

    def list_tools(self, role: str, planner_safe_only: bool = False) -> List[Dict[str, Any]]:
        out = []
        for s in self._tools.values():
            if role not in s.allowed_roles:
                continue
            if planner_safe_only and s.name not in PLANNER_SAFE_TOOLS:
                continue
            out.append({
                "name": s.name,
                "description": s.description,
                "risk_category": int(s.risk.value),
                "allowed_args": sorted(s.allowed_args),
            })
        return out

    def has_tool(self, name: str) -> bool:
        return name in self._tools

    def execute(self, name: str, args: Dict[str, Any], ctx: Any, role: str, lang: str = "en") -> Dict[str, Any]:
        spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "error_code": ErrorCode.UNKNOWN_TOOL, "message": localized_error(ErrorCode.UNKNOWN_TOOL, lang)}
        if role not in spec.allowed_roles or (name in OWNER_ONLY_ACTIONS and role != "owner"):
            return {"ok": False, "error_code": ErrorCode.PERMISSION_REQUIRED, "message": localized_error(ErrorCode.PERMISSION_REQUIRED, lang)}
        clean_args: Dict[str, Any] = {}
        for k, v in (args or {}).items():
            if k not in spec.allowed_args:
                return {"ok": False, "error_code": ErrorCode.INVALID_TOOL_ARGS, "message": localized_error(ErrorCode.INVALID_TOOL_ARGS, lang)}
            if isinstance(v, str) and _FORBIDDEN_ARG_RE.search(v):
                return {"ok": False, "error_code": ErrorCode.INVALID_TOOL_ARGS, "message": localized_error(ErrorCode.INVALID_TOOL_ARGS, lang)}
            clean_args[k] = v
        try:
            t0 = time.perf_counter()
            res = spec.handler(ctx, clean_args, role, lang)
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return {
                "ok": True,
                "tool_name": name,
                "latency_ms": ms,
                "data": res["data"],
                "summary": res["summary"],
                "error_code": res.get("error_code"),
            }
        except Exception:
            return {"ok": False, "error_code": ErrorCode.OPERATION_FAILED, "message": localized_error(ErrorCode.OPERATION_FAILED, lang)}


DEFAULT_TOOL_REGISTRY = ToolRegistry()
