"""
"Aaj ke 3 kaam": the few things worth doing in the shop today, most costly to ignore first.

Every job is worked out from the books when asked for. Nothing is stored, so a finished job simply disappears.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from bi_engine.inventory import DAY_S, SLOW_AFTER_DAYS
from bi_engine.sales_forecast import about, rupees
from bi_engine.shop_ops import ShopOperationsService

MAX_JOBS = 3
MAX_PRODUCTS = 20  # more than this is not one job for one day
MIN_RUPEES = 100  # below this a job is not worth anyone's time
URGENT_SHARE = 0.05  # red only if tomorrow would lose this share of a day's sales
OLD_UDHAAR_DAYS = 15
BACKUP_EVERY_DAYS = 7

Pick = Callable[[str, str], str]  # (hinglish, hindi) -> the text in the shop's language
Scored = Tuple[float, Dict[str, Any]]  # rupees lost by leaving the job for a week, job


def _short(name: str) -> str:
    return name if len(name) <= 32 else name[:31].rstrip() + "…"


def _maal(tab: str, items: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"screen": "maal", "maal": {"tab": tab, "product_ids": [i["id"] for i in items]}}


def _top(items: List[Dict[str, Any]], rupees_of: Callable[[Dict[str, Any]], float]) -> Tuple[List[Dict[str, Any]], float]:
    """The items with the most rupees at stake, and their total."""
    found = sorted(((rupees_of(i), i) for i in items), key=lambda x: (-x[0], x[1]["id"]))[:MAX_PRODUCTS]
    found = [(r, i) for r, i in found if r > 0]
    return [i for _, i in found], sum(r for r, _ in found)


def restock_job(status: Dict[str, Any], owner: bool, t: Pick) -> Optional[Scored]:
    def lost_in_a_week(i: Dict[str, Any]) -> float:
        # Below zero the books are wrong, not the shelf: that is a counting job.
        if i["status"] not in ("out", "low") or i["stock"] < 0:
            return 0.0
        return min(i["avg_daily_sales"] * 7 - i["stock"], i["suggested_order_qty"]) * i["unit_price"]

    items, lost = _top(status["items"], lost_in_a_week)
    if not items:
        return None
    first, n = items[0], len(items)
    name, per_day = _short(first["product_name"]), first["avg_daily_sales"]
    if first["stock"] > 0:
        days = max(1, round(first["days_left"]))
        why = t(f"{name} karib {days} din mein khatam ho jaayega", f"{name} करीब {days} दिन में खत्म हो जाएगा")
    elif per_day * 7 >= 1:
        sold = round(per_day * 7)
        why = t(f"{name} khatam hai aur hafte mein karib {sold} bikta hai", f"{name} खत्म है और हफ्ते में करीब {sold} बिकता है")
    else:
        why = t(f"{name} khatam hai aur pichle mahine bika hai", f"{name} खत्म है और पिछले महीने बिका है")
    without = (
        t(f"in {n} cheezon ke bina hafte mein karib", f"इन {n} चीज़ों के बिना हफ्ते में करीब")
        if n > 1
        else t("iske bina hafte mein karib", "इसके बिना हफ्ते में करीब")
    )
    reason = f"{why}; {without} " + t(f"{about(lost)} ki bikri ja sakti hai", f"{about(lost)} की बिक्री जा सकती है")
    if status["low_confidence"]:
        d = status["basis_days"]
        reason += t(f" (andaza kaccha hai, abhi sirf {d} din ke bill hain)", f" (अंदाज़ा कच्चा है, अभी सिर्फ़ {d} दिन के बिल हैं)")
    what = t(f"{n} cheezein", f"{n} चीज़ें") if n > 1 else name
    day_sales = sum(i["avg_daily_sales"] * i["unit_price"] for i in status["items"])
    lost_tomorrow = sum(max(0.0, i["avg_daily_sales"] - i["stock"]) * i["unit_price"] for i in items)
    return lost, {
        "kind": "restock",
        "title": t(f"{what} mangwa lo", f"{what} मंगवा लो") if owner else t(f"Maalik ko batao: {what} kam hai", f"मालिक को बताओ: {what} कम है"),
        "reason": reason + t(".", "।"),
        "urgent": not status["low_confidence"] and lost_tomorrow >= URGENT_SHARE * day_sales,
        "action": {
            "label": t("Maal mangwao", "माल मंगवाओ") if owner else t("Maal dekho", "माल देखो"),
            **_maal("purchase" if owner else "stock", items),
        },
    }


def collect_job(balances: List[Dict[str, Any]], t: Pick) -> Optional[Scored]:
    def at_risk(b: Dict[str, Any]) -> float:
        return b["balance"] * min(1.0, b["oldest_due_days"] / 60)  # the older it is, the harder it comes back

    old = [b for b in balances if b["oldest_due_days"] >= OLD_UDHAAR_DAYS]
    if not old:
        return None
    b = min(old, key=lambda b: (-at_risk(b), b["customer"].lower()))
    name, amount, days = _short(b["customer"]), rupees(b["balance"]), b["oldest_due_days"]
    return at_risk(b), {
        "kind": "collect",
        "title": t(f"{name} se {amount} udhaar lena hai", f"{name} से {amount} उधार लेना है"),
        "reason": t(
            f"{name} ka sabse purana udhaar {days} din se baaki hai; jitna purana hota hai, utna mushkil se milta hai.",
            f"{name} का सबसे पुराना उधार {days} दिन से बाकी है; जितना पुराना होता है, उतना मुश्किल से मिलता है।",
        ),
        "urgent": False,
        "action": {"label": t("Khata dekho", "खाता देखो"), "screen": "khata", "customer": b["customer"]},
    }


def count_stock_job(items: List[Dict[str, Any]], t: Pick) -> Optional[Scored]:
    wrong, value = _top(items, lambda i: max(0.0, -(i["stock"] or 0)) * i["unit_price"])
    if not wrong:
        return None
    name, stock = _short(wrong[0]["product_name"]), f"{wrong[0]['stock']:g}"
    what = t(f"{len(wrong)} cheezon", f"{len(wrong)} चीज़ों") if len(wrong) > 1 else name
    return value, {
        "kind": "count_stock",
        "title": t(f"{what} ka stock gino", f"{what} का स्टॉक गिनो"),
        "reason": t(
            f"{name} ka stock {stock} dikh raha hai, yaani likhe hue maal se zyada bik chuka hai.",
            f"{name} का स्टॉक {stock} दिख रहा है, यानी लिखे हुए माल से ज़्यादा बिक चुका है।",
        ),
        "urgent": False,
        "action": {"label": t("Stock sahi karo", "स्टॉक सही करो"), **_maal("stock", wrong)},
    }


def slow_stock_job(items: List[Dict[str, Any]], t: Pick) -> Optional[Scored]:
    def tied(i: Dict[str, Any]) -> float:
        return i["stock"] * (i["cost_price"] or 0) if i["status"] == "slow" else 0.0

    slow, total = _top(items, tied)
    if not slow:
        return None
    name, n, d = _short(slow[0]["product_name"]), len(slow), SLOW_AFTER_DAYS
    reason = (
        t(
            f"{n} cheezein {d} din se nahi biki, sabse zyada {rupees(tied(slow[0]))} {name} mein atke hain.",
            f"{n} चीज़ें {d} दिन से नहीं बिकीं, सबसे ज़्यादा {rupees(tied(slow[0]))} {name} में अटके हैं।",
        )
        if n > 1
        else t(f"{name} {d} din se nahi bika; offer lagakar paisa nikaal sakte ho.", f"{name} {d} दिन से नहीं बिका; ऑफर लगाकर पैसा निकाल सकते हो।")
    )
    return total * 0.1, {  # clearing old stock usually costs a discount of about this much
        "kind": "slow_stock",
        "title": t(f"{rupees(total)} ka ruka hua maal nikaalo", f"{rupees(total)} का रुका हुआ माल निकालो"),
        "reason": reason,
        "urgent": False,
        "action": {"label": t("Ruka maal dekho", "रुका माल देखो"), **_maal("stock", slow)},
    }


def add_cost_job(items: List[Dict[str, Any]], basis_days: int, t: Pick) -> Optional[Scored]:
    unknown, sold = _top(
        items, lambda i: i["avg_daily_sales"] * basis_days * i["unit_price"] if i["cost_price"] is None else 0.0
    )
    if not unknown:
        return None
    name, n = _short(unknown[0]["product_name"]), len(unknown)
    what = t(f"{n} cheezon", f"{n} चीज़ों") if n > 1 else name
    return sold * 0.05, {
        "kind": "add_cost",
        "title": t(f"{what} ka kharid daam likho", f"{what} का खरीद दाम लिखो"),
        "reason": t(
            f"{name} bik raha hai par kharid daam nahi likha, isliye munafa pata nahi chalta.",
            f"{name} बिक रहा है पर खरीद दाम नहीं लिखा, इसलिए मुनाफा पता नहीं चलता।",
        ),
        "urgent": False,
        "action": {"label": t("Daam likho", "दाम लिखो"), **_maal("stock", unknown)},
    }


def close_day_job(open_day: Optional[date], cash: float, today: date, t: Pick) -> Optional[Scored]:
    if open_day is None:
        return None
    ago = (today - open_day).days
    day = t("Kal", "कल") if ago == 1 else t(f"{ago} din pehle", f"{ago} दिन पहले")
    return cash * 0.1, {
        "kind": "close_day",
        "title": t(f"{day} ka hisaab band karo", f"{day} का हिसाब बंद करो"),
        "reason": t(
            f"{day} ke hisaab se galle mein {rupees(cash)} aane the; der hone par farq pakadna mushkil hota hai.",
            f"{day} के हिसाब से गल्ले में {rupees(cash)} आने थे; देर होने पर फर्क पकड़ना मुश्किल होता है।",
        ),
        "urgent": False,
        "action": {"label": t("Hisaab band karo", "हिसाब बंद करो"), "screen": "hisaab"},
    }


def backup_job(days: int, ever: bool, bills: int, month_sales: float, t: Pick) -> Optional[Scored]:
    if days < BACKUP_EVERY_DAYS or not bills:
        return None
    last = (
        t(f"Aakhri backup {days} din pehle hua tha", f"आखिरी बैकअप {days} दिन पहले हुआ था")
        if ever
        else t("Abhi tak ek bhi backup nahi hua", "अभी तक एक भी बैकअप नहीं हुआ")
    )
    return month_sales * 0.05, {
        "kind": "backup",
        "title": t("Dukaan ke data ka backup lo", "दुकान के डेटा का बैकअप लो"),
        "reason": last
        + t(f"; computer kharab hua to {bills} bill ka hisaab chala jaayega.", f"; कंप्यूटर खराब हुआ तो {bills} बिल का हिसाब चला जाएगा।"),
        "urgent": False,
        "action": {"label": t("Backup lo", "बैकअप लो"), "screen": "settings"},
    }


def setup_jobs(has_products: bool, named: bool, has_bills: bool, printed_name: str, owner: bool, t: Pick) -> List[Dict[str, Any]]:
    steps = []
    if owner and not has_products:
        steps.append((
            "products", t("Apna maal jodo", "अपना माल जोड़ो"),
            t("Maal ki list khaali hai; list banne par stock apne aap ghatta hai aur bill jaldi banta hai.",
              "माल की लिस्ट खाली है; लिस्ट बनने पर स्टॉक अपने आप घटता है और बिल जल्दी बनता है।"),
            {"label": t("Maal jodo", "माल जोड़ो"), "screen": "maal", "maal": {"tab": "stock"}},
        ))
    if owner and not named:
        steps.append((
            "shop_name", t("Dukaan ka naam likho", "दुकान का नाम लिखो"),
            t(f"Bill par abhi \"{printed_name}\" chhapta hai; apna naam aur pata daalo.",
              f"बिल पर अभी \"{printed_name}\" छपता है; अपना नाम और पता डालो।"),
            {"label": t("Naam likho", "नाम लिखो"), "screen": "settings"},
        ))
    if not has_bills:
        steps.append((
            "first_bill", t("Pehla bill banao", "पहला बिल बनाओ"),
            t("Abhi tak ek bhi bill nahi bana; pehle bill se bikri ka hisaab shuru hoga.",
              "अभी तक एक भी बिल नहीं बना; पहले बिल से बिक्री का हिसाब शुरू होगा।"),
            {"label": t("Bill banao", "बिल बनाओ"), "screen": "bill"},
        ))
    return [
        {"kind": "setup", "title": title, "reason": reason, "urgent": False, "action": action, "step": step}
        for step, title, reason, action in steps
    ]


def today_jobs(
    ops: ShopOperationsService, owner: bool, lang: str, last_backup_at: Optional[float], now: Optional[datetime] = None
) -> Dict[str, Any]:
    today = (now or datetime.now()).date()
    # Counting days up to tonight keeps the numbers and the order the same from morning to closing time.
    tonight = datetime.combine(today + timedelta(days=1), time.min).timestamp()

    def t(hinglish: str, hi: str) -> str:
        return hi if lang == "hi" else hinglish

    status = ops.inventory.stock_status(include_cost=owner, now=tonight)
    items = status["items"]
    found = [restock_job(status, owner, t), collect_job(ops.khata_balances(now=tonight), t)]
    if owner:
        with ops.op_store._lock:
            conn = ops.op_store.conn
            last_day = conn.execute(
                "SELECT MAX(business_date) FROM bills WHERE business_date < ? AND business_date >= ? AND is_cancelled = 0",
                (today.isoformat(), (today - timedelta(days=7)).isoformat()),
            ).fetchone()[0]
            named = conn.execute("SELECT 1 FROM app_meta WHERE key = 'shop_profile'").fetchone() is not None
            unsaved_since = last_backup_at or conn.execute("SELECT MIN(created_at) FROM bills").fetchone()[0] or tonight
            unsaved_bills = conn.execute("SELECT COUNT(*) FROM bills WHERE created_at >= ?", (unsaved_since,)).fetchone()[0]
            unsaved_paise = conn.execute(
                "SELECT COALESCE(SUM(total_paise - returned_paise), 0) FROM bills WHERE created_at >= ?",
                (max(unsaved_since, tonight - 30 * DAY_S),),
            ).fetchone()[0]
        day = ops.daybook_summary(last_day) if last_day else None
        open_day = date.fromisoformat(last_day) if day and not day["is_closed"] else None
        found += [
            count_stock_job(items, t),
            slow_stock_job(items, t),
            add_cost_job(items, status["basis_days"], t),
            close_day_job(open_day, day["expected_cash"] if day else 0.0, today, t),
            backup_job(int((tonight - unsaved_since) // DAY_S), last_backup_at is not None, unsaved_bills, unsaved_paise / 100, t),
        ]
    else:
        named = True
    ranked = sorted(
        (f for f in found if f and f[0] >= MIN_RUPEES), key=lambda f: (not f[1]["urgent"], -f[0], f[1]["kind"])
    )
    jobs = [job for _, job in ranked]
    has_bills = status["basis_days"] > 0
    setup = setup_jobs(bool(items), named, has_bills, ops.get_shop_profile()["shop_name"], owner, t)
    jobs = (jobs + setup if has_bills else setup + jobs)[:MAX_JOBS]
    for job in jobs:
        what = job.pop("step", None) or job["action"].get("customer", "").lower()
        job["id"] = ":".join(filter(None, (job["kind"], today.isoformat(), what)))
    return {"jobs": jobs, "basis_days": status["basis_days"], "low_confidence": status["low_confidence"]}
