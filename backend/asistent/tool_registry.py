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
from asistent.contracts import ErrorCode, RiskCategory, localized_error, normalize_lang
from bi_engine.bi_insights import generate_bi_insights
from bi_engine.demand_inventory import compute_product_demand
from bi_engine.forecast_eval import ForecastCache
from bi_engine.home_summary import hisaab, home_summary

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


def _handle_last_week_sales(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    data = hisaab(ctx.shop_ops, ctx.ingestion_skill, days=7, include_profit=False)
    msg = _t(
        lang,
        f"Last 7 days ({data['from_date']} to {data['to_date']}): {_inr(data['total'])} net sales across {data['bills']} {'bill' if data['bills'] == 1 else 'bills'}.",
        f"पिछले 7 दिन ({data['from_date']} से {data['to_date']}): {data['bills']} बिलों से {_inr(data['total'])} की बिक्री।",
        f"Pichhle 7 din ({data['from_date']} se {data['to_date']}): {data['bills']} bill se {_inr(data['total'])} ki bikri.",
    )
    return {"data": data, "summary": msg}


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


def _handle_low_stock(ctx: Any, args: Dict[str, Any], role: str, lang: str) -> Dict[str, Any]:
    st = ctx.shop_ops.inventory.stock_status()
    items = [p for p in st.get("items", []) if p.get("status") in ("out", "low")][:8]
    counts = st.get("counts", {})
    if not items:
        msg = _t(lang, "All tracked products are well stocked.", "सभी ट्रैक किए गए उत्पाद पर्याप्त स्टॉक में हैं।", "Sabhi tracked products ka stock theek hai.")
    else:
        names = ", ".join(f"{p['product_name']} ({p['stock']:g})" for p in items[:5])
        msg = _t(
            lang,
            f"{counts.get('out', 0)} out of stock and {counts.get('low', 0)} low stock. Priority: {names}.",
            f"{counts.get('out', 0)} उत्पाद खत्म और {counts.get('low', 0)} कम स्टॉक में हैं। मुख्य: {names}।",
            f"{counts.get('out', 0)} item khatam aur {counts.get('low', 0)} kam stock mein hain. Khaas: {names}.",
        )
    return {"data": {"counts": counts, "items": items}, "summary": msg}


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
    res = cache.get_or_compute(ctx.shop_ops.op_store, horizon=horizon, lang=lang, start_from_tomorrow=start_tmr)
    if not res.get("enough_data"):
        return {
            "data": res,
            "summary": str(res.get("selection_reason") or localized_error(ErrorCode.INSUFFICIENT_HISTORY, lang)),
            "error_code": ErrorCode.INSUFFICIENT_HISTORY,
        }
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
            f"Expected sales for tomorrow ({tmr['business_date']}): {_inr(tmr['expected'])}.{rng} Based on {res['basis_days']} days of history ({res['display_name']}).",
            f"आने वाले कल ({tmr['business_date']}) की अनुमानित बिक्री: {_inr(tmr['expected'])}।{rng} ({res['basis_days']} दिन के रिकॉर्ड पर आधारित)।",
            f"Aane wale kal ({tmr['business_date']}) ki expected bikri: {_inr(tmr['expected'])}.{rng} ({res['basis_days']} din ki history par aadharit).",
        )
    else:
        total_exp = sum(float(d["expected"]) for d in res.get("days", []))
        msg = _t(
            lang,
            f"Expected sales for next {horizon} days ({res['target_date_start']} to {res['target_date_end']}): {_inr(total_exp)}. Model: {res['display_name']}.",
            f"अगले {horizon} दिनों ({res['target_date_start']} से {res['target_date_end']}) की अनुमानित बिक्री: {_inr(total_exp)}। मॉडल: {res['display_name']}।",
            f"Agle {horizon} din ({res['target_date_start']} se {res['target_date_end']}) ki expected bikri: {_inr(total_exp)}. Model: {res['display_name']}.",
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
    msg = _t(
        lang,
        f"Selected model: {res['display_name']} (evaluated on {ev['n_obs']} days at {ev['evaluated_horizon']}-day horizon). Average error (MAE): {mae}, WAPE: {wape}.",
        f"चुना गया मॉडल: {res['display_name']} ({ev['n_obs']} दिनों के {ev['evaluated_horizon']}-दिन मूल्यांकन पर)। औसत त्रुटि (MAE): {mae}, WAPE: {wape}।",
        f"Chuna gaya model: {res['display_name']} ({ev['n_obs']} din ke {ev['evaluated_horizon']}-day test par). Average error (MAE): {mae}, WAPE: {wape}.",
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
            desc = ", ".join(f"{x['product_name']} (order {x['suggested_order_qty']:g} {x['unit']})" for x in sel[:5])
            msg = _t(lang, f"Suggested reorders: {desc}.", f"ऑर्डर सुझाव: {desc}।", f"Reorder sujhav: {desc}.")
    return {"data": {"focus": focus, "counts": res.get("counts", {}), "items": sel, "lead_time_note": res.get("lead_time_note", "")}, "summary": msg}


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
            ToolSpec("get_last_week_sales", "Last 7 days net sales summary.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_last_week_sales),
            ToolSpec("get_top_products", "Top-selling products by revenue.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"limit", "days"}), _handle_top_products),
            ToolSpec("get_owner_profit", "Owner-only gross profit and cost coverage percentage.", ("owner",), RiskCategory.HIGH_RISK_OWNER, frozenset({"days"}), _handle_owner_profit),
            ToolSpec("get_low_stock_products", "Low-stock and out-of-stock tracked items.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_low_stock),
            ToolSpec("get_outstanding_credit", "Total pending customer credit balances.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_outstanding_credit),
            ToolSpec("get_credit_ageing", "FIFO-allocated customer credit ageing buckets and >30 day overdue total.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_credit_ageing),
            ToolSpec("get_sales_forecast", "Forecast expected sales for tomorrow or next 7/14/30 days using the shared Night 4 engine.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"horizon", "start_from_tomorrow"}), _handle_sales_forecast),
            ToolSpec("get_forecast_evaluation", "Selected forecast model, MAE, WAPE, and evaluation horizon.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"horizon"}), _handle_forecast_evaluation),
            ToolSpec("get_product_demand", "Product demand, run-out risk, reorder list, rising trends, slow/dead stock.", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset({"focus"}), _handle_product_demand),
            ToolSpec("get_business_insights", "Prioritized evidence-backed business insights (profit omitted for staff).", ("owner", "staff"), RiskCategory.SAFE_READ_NAV, frozenset(), _handle_business_insights),
        ]
        for s in specs:
            self._tools[s.name] = s

    def list_tools(self, role: str) -> List[Dict[str, Any]]:
        out = []
        for s in self._tools.values():
            if role in s.allowed_roles:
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
