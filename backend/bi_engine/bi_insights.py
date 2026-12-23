"""
Evidence-backed, role-safe Business Intelligence insights derived strictly from real shop data.

Principles:
- Every insight cites exact supporting numbers, date range, and limitations.
- Never infers causation from correlation.
- Never labels customers as dishonest or unreliable (factual balance + age only).
- Excludes owner-only profit/margin insights when `include_profit=False`.
- Returns a prioritized, concise, deduplicated list (max 6 insights).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import numpy as np

from bi_engine.demand_inventory import compute_product_demand
from bi_engine.forecast_data import prepare_daily_sales
from bi_engine.ingestion import DataIngestionSkill
from bi_engine.live_analytics import SALES_VIEW
from bi_engine.shop_ops import ShopOperationsService

WEEKDAYS = {
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "hi": ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"),
    "hinglish": ("Somvaar", "Mangalvaar", "Budhvaar", "Guruvaar", "Shukravaar", "Shanivaar", "Ravivaar"),
}


def _inr(val: float) -> str:
    return f"₹{round(val):,}".replace(",", ",")


def generate_bi_insights(
    ops: ShopOperationsService,
    ingestion: Optional[DataIngestionSkill] = None,
    include_profit: bool = False,
    now: Optional[datetime] = None,
    lang: str = "en",
) -> Dict[str, Any]:
    ref_now = now or datetime.now()
    today = ref_now.date()
    series = prepare_daily_sales(ops.op_store, now=ref_now, window_days=90, include_partial_today=False)
    insights: List[Dict[str, Any]] = []
    wd_names = WEEKDAYS.get(lang, WEEKDAYS["en"])

    def _t(en: str, hi: str, hg: str) -> str:
        return hi if lang == "hi" else (hg if lang == "hinglish" else en)

    # 1. Comparable 7-day sales movement (only when prior 7-day baseline > 0)
    if len(series.net_sales) >= 14:
        recent_7 = sum(series.net_sales[-7:])
        prior_7 = sum(series.net_sales[-14:-7])
        if prior_7 > 0:
            pct = round(100.0 * (recent_7 - prior_7) / prior_7)
            if abs(pct) >= 5:
                direction = "up" if pct > 0 else "down"
                title = (
                    _t(f"Sales were {pct}% higher than the prior 7 days", f"बिक्री पिछले 7 दिनों से {pct}% अधिक रही", f"Bikri pichhle 7 din se {pct}% zyada rahi")
                    if direction == "up"
                    else _t(f"Sales were {-pct}% lower than the prior 7 days", f"बिक्री पिछले 7 दिनों से {-pct}% कम रही", f"Bikri pichhle 7 din se {-pct}% kam rahi")
                )
                insights.append({
                    "id": "sales_trend_7d",
                    "kind": "sales_trend",
                    "severity": "good" if direction == "up" else "warning",
                    "title": title,
                    "evidence": f"₹{round(recent_7):,} vs ₹{round(prior_7):,}",
                    "date_range": f"{series.dates[-14].isoformat()} → {series.dates[-1].isoformat()}",
                    "limitation": _t("Correlation only; compares completed days excluding today.", "केवल तुलना; आज के अधूरे दिन को छोड़कर पूरे दिनों पर आधारित।", "Sirf tulna; aaj ka adhoora din chhodkar poore dinon par aadharit."),
                    "action_screen": "hisaab",
                })

    # 2. Best-performing weekday (requires >= 21 days history)
    if len(series.rows) >= 21:
        by_wd: Dict[int, List[float]] = {w: [] for w in range(7)}
        for r in series.rows:
            if not r["in_shutdown"]:
                by_wd[int(r["weekday"])].append(float(r["net_sales"]))
        avgs = [(w, float(np.mean(vals))) for w, vals in by_wd.items() if len(vals) >= 3]
        if avgs:
            best_w, best_avg = max(avgs, key=lambda x: x[1])
            overall = float(np.mean([x[1] for x in avgs]))
            if overall > 0 and best_avg >= overall * 1.12:
                wname = wd_names[best_w]
                insights.append({
                    "id": "best_weekday",
                    "kind": "best_weekday",
                    "severity": "info",
                    "title": _t(f"{wname} is typically your strongest sales day", f"{wname} आमतौर पर आपकी सबसे अच्छी बिक्री का दिन है", f"{wname} aam taur par sabse zyada bikri wala din hai"),
                    "evidence": _t(f"Avg ₹{round(best_avg):,} vs ₹{round(overall):,} overall weekday average", f"औसत ₹{round(best_avg):,} (सामान्य औसत ₹{round(overall):,})", f"Ausat ₹{round(best_avg):,} (aam ausat ₹{round(overall):,})"),
                    "date_range": f"{series.dates[0].isoformat()} → {series.dates[-1].isoformat()}",
                    "limitation": _t("Based on observed averages across available weeks.", "उपलब्ध हफ़्तों के औसत पर आधारित।", "Uplabdh hafton ke ausat par aadharit."),
                    "action_screen": "hisaab",
                })

    # 3. Robust unusual recent day (MAD-based modified z-score, >= 14 days)
    if len(series.net_sales) >= 14:
        arr = np.array(series.net_sales[:-1], dtype=float)
        latest = series.net_sales[-1]
        med = float(np.median(arr))
        mad = float(np.median(np.abs(arr - med)))
        if mad > 0:
            z = 0.6745 * (latest - med) / mad
            if abs(z) >= 2.8:
                latest_d = series.dates[-1].isoformat()
                insights.append({
                    "id": f"anomaly_{latest_d}",
                    "kind": "anomaly",
                    "severity": "good" if z > 0 else "warning",
                    "title": _t(
                        f"Unusual {'high' if z > 0 else 'low'} sales on {latest_d}",
                        f"{latest_d} को सामान्य से {'अधिक' if z > 0 else 'कम'} बिक्री रही",
                        f"{latest_d} ko aam se {'zyada' if z > 0 else 'kam'} bikri rahi",
                    ),
                    "evidence": f"₹{round(latest):,} vs median ₹{round(med):,}",
                    "date_range": latest_d,
                    "limitation": _t("Flagged statistically; does not identify the cause.", "सांख्यिकीय रूप से चिह्नित; कारण की पुष्टि नहीं करता।", "Statistical sanket; kaaran ki pushti nahi karta."),
                    "action_screen": "hisaab",
                })

    # 4. Product demand & inventory signals
    demand = compute_product_demand(ops.op_store, now=ref_now, window_days=90, lang=lang)
    rising = [i for i in demand["items"] if i["demand_trend"] == "rising" and i["total_sold_window"] >= 3]
    if rising:
        top = sorted(rising, key=lambda x: -x["total_revenue_window"])[0]
        insights.append({
            "id": "rising_product",
            "kind": "rising_demand",
            "severity": "good",
            "title": _t(f"Demand rising for {top['product_name']}", f"{top['product_name']} की माँग बढ़ रही है", f"{top['product_name']} ki maang badh rahi hai"),
            "evidence": _t(f"~{top['avg_daily_sales']:g} {top['unit']}/day over the last 30 days ({len(rising)} rising items)", f"~{top['avg_daily_sales']:g} {top['unit']}/दिन ({len(rising)} उत्पाद बढ़ते क्रम में)", f"~{top['avg_daily_sales']:g} {top['unit']}/din ({len(rising)} item badh rahe hain)"),
            "date_range": f"{(today - timedelta(days=90)).isoformat()} → {today.isoformat()}",
            "limitation": _t("Compares recent 14 days against prior 14 days; may reflect short-term fluctuation.", "पिछले 14 दिनों की तुलना उससे पहले के 14 दिनों से; अस्थायी उतार-चढ़ाव संभव है।", "Pichhle 14 din vs usse pehle ke 14 din; chhota badlav ho sakta hai."),
            "action_screen": "maal",
        })

    idle_cnt = demand["counts"]["slow_moving"] + demand["counts"]["dead_stock"]
    if idle_cnt > 0:
        insights.append({
            "id": "slow_moving_stock",
            "kind": "slow_stock",
            "severity": "info",
            "title": _t(
                f"{idle_cnt} {'item has' if idle_cnt == 1 else 'items have'} not sold in 30+ days",
                f"{idle_cnt} उत्पाद 30+ दिनों से नहीं बिके हैं",
                f"{idle_cnt} cheez 30+ din se nahi biki hain",
            ),
            "evidence": _t(
                f"{demand['counts']['dead_stock']} idle 60+ days, {demand['counts']['slow_moving']} idle 30–59 days",
                f"{demand['counts']['dead_stock']} उत्पाद 60+ दिन से, {demand['counts']['slow_moving']} उत्पाद 30–59 दिन से बंद",
                f"{demand['counts']['dead_stock']} item 60+ din, {demand['counts']['slow_moving']} item 30–59 din",
            ),
            "date_range": f"As of {today.isoformat()}",
            "limitation": _t("Counts items in stock, from their last sale or from the day they were added. Items already on the order list are left out.", "स्टॉक में मौजूद चीज़ें, आखिरी बिक्री या जोड़े जाने के दिन से गिनकर। ऑर्डर सूची वाली चीज़ें शामिल नहीं।", "Stock mein maujood cheezein, aakhri bikri ya jodne ke din se ginkar. Order list wali cheezein shamil nahi."),
            "action_screen": "maal",
        })

    # 5. Factual FIFO overdue credit ageing (ONLY aged unpaid debit slices > 30 days — NEVER recent credit!)
    ageing = ops.khata_ageing(ref_now.timestamp())
    overdue_30_amt = float(ageing["overdue_30_plus"])
    overdue_30_n = int(ageing["overdue_30_plus_accounts"])
    if overdue_30_amt > 0:
        insights.append({
            "id": "credit_aging_30",
            "kind": "credit_aging",
            "severity": "warning",
            "title": _t(
                f"₹{round(overdue_30_amt):,} in credit has been pending for more than 30 days",
                f"₹{round(overdue_30_amt):,} उधार 30 दिनों से अधिक से बाकी है",
                f"₹{round(overdue_30_amt):,} udhaar 30 din se zyada se baaki hai",
            ),
            "evidence": _t(
                f"{overdue_30_n} {'account' if overdue_30_n == 1 else 'accounts'} (FIFO-allocated unpaid debt >30 days; total due ₹{round(ageing['total_outstanding']):,})",
                f"{overdue_30_n} खाते (FIFO अनुसार 30 दिन से अधिक पुराना उधार; कुल बाकी ₹{round(ageing['total_outstanding']):,})",
                f"{overdue_30_n} khaate (FIFO ke hisaab se 30 din se zyada purana udhaar; kul baaki ₹{round(ageing['total_outstanding']):,})",
            ),
            "date_range": f"As of {today.isoformat()}",
            "limitation": _t("Based on FIFO ledger allocation of recorded balances and entry age; no personal scoring is performed.", "FIFO खाता आवंटन और दर्ज तिथि पर आधारित; कोई व्यक्तिगत स्कोरिंग नहीं की जाती।", "FIFO allocation aur darj tareekh par aadharit; koi personal scoring nahi."),
            "action_screen": "khata",
        })

    # 6. Owner-only low margin products (strictly omitted for staff!)
    if include_profit and ingestion is not None:
        try:
            since = (today - timedelta(days=30)).isoformat()
            rows = ingestion.execute_query(
                f"SELECT product_name, SUM(taxable_amount) AS rev, SUM(profit_amount) AS prof "
                f"FROM {SALES_VIEW} WHERE date >= DATE '{since}' AND profit_amount IS NOT NULL "
                f"GROUP BY product_name HAVING SUM(taxable_amount) >= 500 "
                f"ORDER BY SUM(profit_amount) / NULLIF(SUM(taxable_amount), 0) ASC LIMIT 3"
            )
            low_m = [r for r in rows if r["rev"] and (r["prof"] / r["rev"]) < 0.08]
            if low_m:
                p = low_m[0]
                pct_m = round(100.0 * p["prof"] / p["rev"], 1)
                insights.append({
                    "id": "low_margin_owner",
                    "kind": "low_margin",
                    "severity": "info",
                    "title": _t(
                        f"Low recorded margin on {p['product_name']} ({pct_m}%)",
                        f"{p['product_name']} पर दर्ज मार्जिन कम है ({pct_m}%)",
                        f"{p['product_name']} par darj margin kam hai ({pct_m}%)",
                    ),
                    "evidence": _t(
                        f"Taxable sales ₹{round(p['rev']):,}, gross profit ₹{round(p['prof']):,}",
                        f"कर-योग्य बिक्री ₹{round(p['rev']):,}, सकल लाभ ₹{round(p['prof']):,}",
                        f"Taxable bikri ₹{round(p['rev']):,}, gross profit ₹{round(p['prof']):,}",
                    ),
                    "date_range": f"{since} → {today.isoformat()}",
                    "limitation": _t("Owner-only metric; covers lines with recorded purchase cost only.", "केवल मालिक के लिए; केवल दर्ज ख़रीद लागत वाली बिक्री शामिल।", "Sirf maalik ke liye; sirf darj kharid daam wali bikri shamil."),
                    "action_screen": "maal",
                })
        except Exception:
            pass

    return {
        "as_of_date": today.isoformat(),
        "insights": insights[:6],
    }
