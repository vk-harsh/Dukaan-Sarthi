"""Today's jobs must be true, few, in one language, and safe to show to staff. Reorder advice must fit the evidence."""

import re
from datetime import date, datetime, timedelta

import pytest

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.ml_engine import create_ml_engine
from bi_engine.today import today_jobs
from test_connected_core import Shop, _matches, _ok, api, shop  # noqa: F401

NOW = datetime(2026, 3, 1, 11, 0)  # the day after a month end
DAY = timedelta(days=1)


def product(shop, name, stock=0, price=100, **kw):
    pid = shop.inv.create_product({"product_name": name, "unit_price": price, "opening_stock": stock, **kw})["id"]
    _set_time(shop, "products", "id", pid, NOW - 200 * DAY)
    shop.store.conn.execute("UPDATE stock_movements SET created_at = ? WHERE product_id = ?", ((NOW - 200 * DAY).timestamp(), pid))
    return pid


def _set_time(shop, table, key, value, when):
    shop.store.conn.execute(f"UPDATE {table} SET created_at = ? WHERE {key} = ?", (when.timestamp(), value))


def sell(shop, pid, qty, when, price=100, **kw):
    """A real bill, moved back to the day it belongs to."""
    inv = shop.sell(pid, qty, price=price, **kw)["invoice_no"]
    _set_time(shop, "bills", "invoice_no", inv, when)
    for table in ("khata_entries", "stock_movements", "daybook_entries"):
        _set_time(shop, table, "source_ref", inv, when)
    for table, key in (("bills", "invoice_no"), ("daybook_entries", "source_ref")):
        shop.store.conn.execute(f"UPDATE {table} SET business_date = ? WHERE {key} = ?", (when.date().isoformat(), inv))
    return inv


def jobs(shop, owner=True, lang="hinglish", backup=NOW, now=NOW):
    return today_jobs(shop.ops, owner, lang, backup.timestamp() if backup else None, now)


def kinds(out):
    return [j["kind"] for j in out["jobs"]]


def job(out, kind):
    return next(j for j in out["jobs"] if j["kind"] == kind)


def item(shop, pid, now=NOW):
    return next(i for i in shop.inv.stock_status(now=now.timestamp())["items"] if i["id"] == pid)


def settle(shop):
    """Name the shop and close every billed day, so only the job under test is left."""
    shop.ops.update_shop_profile({"shop_name": "Gupta Store"})
    for r in shop.store.conn.execute("SELECT DISTINCT business_date FROM bills").fetchall():
        shop.ops.close_day(0, business_date=r[0])


# ---------------------------------------------------------------- reorder advice
def test_one_sale_on_the_first_day_is_not_a_three_week_order(shop):
    butter = product(shop, "Butter", 10)
    sell(shop, butter, 2, NOW - timedelta(hours=1))
    i = item(shop, butter)
    assert (i["stock"], i["avg_daily_sales"], i["status"], i["suggested_order_qty"]) == (8.0, 2.0, "ok", 0)

    sell(shop, butter, 6, NOW - timedelta(minutes=5))
    i = item(shop, butter)
    assert (i["status"], i["suggested_order_qty"]) == ("low", 6)  # back to the 8 it has seen sell, not 21 days of 8


def test_a_full_month_of_sales_still_gets_three_weeks_of_stock(shop):
    atta = product(shop, "Atta", 65)
    for d in range(30):
        sell(shop, atta, 2, NOW - d * DAY - timedelta(hours=1))
    i = item(shop, atta)
    assert (i["avg_daily_sales"], i["days_left"], i["suggested_order_qty"]) == (2.0, 2.5, 37)


def test_days_with_an_empty_shelf_do_not_hide_the_real_demand(shop):
    other = product(shop, "Other", 1000)
    tel = product(shop, "Tel", 20)
    sell(shop, other, 1, NOW - 40 * DAY)
    for d in range(30, 20, -1):  # 2 a day for 10 days, then nothing left
        sell(shop, tel, 2, NOW - d * DAY + timedelta(hours=1))
    assert item(shop, tel)["avg_daily_sales"] == 2.0  # still out of stock

    shop.inv.move_stock(tel, 30_000, "purchase", "P-1")
    _set_time(shop, "stock_movements", "source_ref", "P-1", NOW - 10 * DAY)
    for d in range(10, 0, -1):
        sell(shop, tel, 2, NOW - d * DAY + timedelta(hours=1))
    assert item(shop, tel)["avg_daily_sales"] == pytest.approx(2.0, abs=0.15)  # 40 sold in 20 days on the shelf, not in 30


def test_a_single_old_sale_does_not_become_a_daily_seller(shop):
    other, fridge = product(shop, "Other", 1000), product(shop, "Fridge", 1)
    sell(shop, other, 1, NOW - 40 * DAY)
    sell(shop, fridge, 1, NOW - 29 * DAY)
    i = item(shop, fridge)
    assert (i["status"], i["suggested_order_qty"]) == ("out", 1) and i["avg_daily_sales"] < 0.2


def test_imported_file_advice_is_capped_only_when_it_covers_few_days(tmp_path):
    ing = create_ingestion_skill(str(tmp_path / "x.duckdb"))
    ml = create_ml_engine(ing)

    def advice(days, name):
        rows = [f"{date(2026, 1, 30) + timedelta(days=d)},{p},2,60,{stock},0" for d in range(days) for p, stock in (("Butter", 8), ("Milk", 1))]
        f = tmp_path / f"{name}.csv"
        f.write_text("date,product_name,quantity,unit_price,stock,reorder_level\n" + "\n".join(rows), encoding="utf-8")
        ing.ingest_file(str(f), table_name=name)
        return {r["product_name"]: r["recommended_reorder_qty"] for r in ml.compute_alerts_and_reorder(name)["reorder_suggestions"]}

    assert advice(1, "one_day") == {"Milk": 1}
    assert advice(30, "one_month") == {"Butter": 34, "Milk": 41}
    ing.close()


# ---------------------------------------------------------------- jobs
def test_brand_new_shop_gets_the_first_steps_and_staff_only_their_own(shop):
    out = jobs(shop, backup=None)
    assert [j["action"]["screen"] for j in out["jobs"]] == ["maal", "settings", "bill"]
    assert kinds(out) == ["setup"] * 3 and out["low_confidence"] is True and out["basis_days"] == 0
    assert [j["action"]["screen"] for j in jobs(shop, owner=False)["jobs"]] == ["bill"]


def test_nothing_to_do_is_an_empty_list(shop):
    pid = product(shop, "Atta", 500, cost_price=80)
    sell(shop, pid, 1, NOW - DAY)
    settle(shop)
    assert jobs(shop)["jobs"] == [] and jobs(shop, owner=False)["jobs"] == []


def test_restock_is_urgent_only_when_tomorrow_loses_real_sales(shop):
    milk, soap = product(shop, "Doodh", 60, cost_price=50), product(shop, "Sabun", 100, cost_price=50)
    for d in range(20, 0, -1):
        sell(shop, milk, 3, NOW - d * DAY)
        sell(shop, soap, 3, NOW - d * DAY)
    settle(shop)
    out = jobs(shop)
    assert kinds(out) == ["restock"]
    j = out["jobs"][0]
    assert j["urgent"] is True and j["title"] == "Doodh mangwa lo"
    assert j["action"] == {"label": "Maal mangwao", "screen": "maal", "maal": {"tab": "purchase", "product_ids": [milk]}}
    assert "hafte mein karib 21 bikta hai" in j["reason"] and "₹2,100" in j["reason"]

    shop.inv.move_stock(milk, 15_000, "purchase")  # five days' worth: worth ordering, not today's fire
    j = jobs(shop)["jobs"][0]
    assert j["urgent"] is False and "karib 5 din mein khatam" in j["reason"]


def test_thin_evidence_is_said_out_loud_and_never_red(shop):
    ghee = product(shop, "Ghee", 5, price=500, cost_price=400)
    sell(shop, ghee, 5, NOW - DAY, price=500)
    settle(shop)
    j = job(jobs(shop), "restock")
    assert j["urgent"] is False and "abhi sirf 2 din ke bill" in j["reason"]


def test_collect_picks_the_debt_most_at_risk(shop):
    pid = product(shop, "Atta", 1000, cost_price=80)
    for who, qty, age in (("Purana", 20, 70), ("Bada", 30, 20), ("Naya", 90, 3)):
        sell(shop, pid, qty, NOW - age * DAY, payment_mode="udhaar", customer_name=who)
    settle(shop)
    j = jobs(shop)["jobs"][0]
    assert (j["kind"], j["urgent"]) == ("collect", False)
    assert j["action"] == {"label": "Khata dekho", "screen": "khata", "customer": "Purana"}
    assert j["title"] == "Purana se ₹2,000 udhaar lena hai" and "70 din" in j["reason"]
    assert kinds(jobs(shop, owner=False)) == ["collect"]


def test_owner_jobs_about_cost_counting_and_closing_never_reach_staff(shop):
    idle = product(shop, "Purani Saree", 10, price=900, cost_price=700)
    wrong = product(shop, "Chini", 1, price=50, cost_price=40)
    no_cost = product(shop, "Tel", 5000, price=200)
    sell(shop, wrong, 11, NOW - DAY, price=50)
    sell(shop, no_cost, 80, NOW - DAY, price=200)
    shop.ops.update_shop_profile({"shop_name": "Gupta Store"})

    out = jobs(shop)
    assert kinds(out) == ["close_day", "add_cost", "slow_stock"]  # at most three, most rupees first
    assert "₹16,550" in job(out, "close_day")["reason"] and job(out, "close_day")["title"].startswith("Kal ka")
    assert job(out, "slow_stock")["action"]["maal"]["product_ids"] == [idle] and "₹7,000" in job(out, "slow_stock")["title"]
    assert job(out, "add_cost")["action"]["maal"]["product_ids"] == [no_cost]

    settle(shop)
    count = job(jobs(shop), "count_stock")
    assert count["action"]["maal"] == {"tab": "stock", "product_ids": [wrong]} and "-10" in count["reason"]
    assert jobs(shop, owner=False)["jobs"] == []  # a wrong count is not an order to place


def test_backup_reminder_counts_the_bills_at_risk(shop):
    pid = product(shop, "Atta", 5000, cost_price=80)
    for d in (12, 9, 2):
        sell(shop, pid, 50, NOW - d * DAY)
    settle(shop)
    j = job(jobs(shop, backup=NOW - 10 * DAY), "backup")
    assert "10 din pehle" in j["reason"] and "2 bill" in j["reason"]
    assert "ek bhi backup nahi" in job(jobs(shop, backup=None), "backup")["reason"]
    assert jobs(shop, backup=NOW - 6 * DAY)["jobs"] == []


def test_ids_and_order_hold_from_midnight_to_midnight_and_change_the_next_day(shop):
    atta, tel = product(shop, "Atta", 40, cost_price=80), product(shop, "Tel", 900)
    for d in range(20, 0, -1):
        sell(shop, atta, 2, NOW - d * DAY)
        sell(shop, tel, 3, NOW - d * DAY, payment_mode="udhaar", customer_name="Ramesh")
    first = jobs(shop, now=datetime(2026, 3, 1, 0, 0, 0))
    assert len(first["jobs"]) == 3 and len({j["id"] for j in first["jobs"]}) == 3
    assert jobs(shop, now=datetime(2026, 3, 1, 23, 59, 59)) == first
    assert not {j["id"] for j in first["jobs"]} & {j["id"] for j in jobs(shop, now=datetime(2026, 3, 2, 0, 0, 0))["jobs"]}


def test_each_language_stays_unmixed(shop, monkeypatch):
    atta, tel = product(shop, "अ", 40, cost_price=80), product(shop, "ब", 900)
    saree, sugar = product(shop, "स", 10, cost_price=900), product(shop, "च", 1, cost_price=5)
    for d in range(20, 0, -1):
        sell(shop, atta, 2, NOW - d * DAY)
        sell(shop, tel, 3, NOW - d * DAY, payment_mode="udhaar", customer_name="र")
    sell(shop, sugar, 60, NOW - DAY)
    monkeypatch.setattr("bi_engine.today.MAX_JOBS", 99)
    seen = set()
    for owner, lang in ((True, "hinglish"), (True, "hi"), (False, "hinglish"), (False, "hi")):
        for j in jobs(shop, owner, lang, backup=None)["jobs"]:
            seen.add(j["kind"])
            text = " ".join((j["title"], j["reason"].replace("Apni Kirana Dukaan", ""), j["action"]["label"]))
            foreign = r"[A-Za-z]" if lang == "hi" else r"[ऀ-ॿ]{2,}"
            assert not re.search(foreign, text), text
    assert seen == {"restock", "collect", "slow_stock", "count_stock", "add_cost", "close_day", "backup", "setup"}


# ---------------------------------------------------------------- over HTTP
def test_http_shape_roles_and_backup_file(api):  # noqa: F811
    new = _ok(api.get("/api/home/jobs"))
    _matches("TodayJobs", {k: v for k, v in new.items() if k != "success"})
    _matches("TodayJob", new["jobs"][0])
    _matches("JobAction", new["jobs"][0]["action"])
    _matches("MaalFocus", new["jobs"][0]["action"]["maal"])

    pid = _ok(api.post("/api/products", json={"product_name": "Tea", "unit_price": 900, "cost_price": 777, "opening_stock": 2}))["product"]["id"]
    _ok(api.post("/api/bills/commit", json={"customer_name": "X", "confirmed": True, "items": [{"product_id": pid, "product_name": "Tea", "quantity": 2, "unit_price": 900}]}))
    assert api.get("/api/home/jobs?lang=en").status_code == 200
    assert api.get("/api/home/jobs?lang=fr").status_code == 422

    import main as backend_main

    backend_main.op_store.conn.execute("UPDATE bills SET created_at = created_at - 9 * 86400, total_paise = 500000")
    assert [j["kind"] for j in _ok(api.get("/api/home/jobs"))["jobs"]] == ["restock", "backup", "setup"]
    _ok(api.post("/api/backup"))
    assert [j["kind"] for j in _ok(api.get("/api/home/jobs"))["jobs"]] == ["restock", "setup"]

    staff = {"X-Dukaan-Session": _ok(api.post("/api/auth/role", json={"role": "staff"}))["session_id"]}
    seen = _ok(api.get("/api/home/jobs?lang=hi", headers=staff))["jobs"]
    assert [j["kind"] for j in seen] == ["restock"] and seen[0]["action"]["maal"] == {"tab": "stock", "product_ids": [pid]}
