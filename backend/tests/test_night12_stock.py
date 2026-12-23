"""Night 12: every page gives the same order quantity and the same "not selling" answer (L9, L10)."""

import re
from datetime import datetime, timedelta
from datetime import time as dtime
from types import SimpleNamespace

import pytest

from asistent.tool_registry import _handle_prepare_purchase_list_draft, _handle_product_demand
from bi_engine.bi_insights import generate_bi_insights
from bi_engine.demand_inventory import compute_product_demand
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.ml_engine import create_ml_engine
from bi_engine.op_store import OperationalStore
from bi_engine.returns import ReturnService
from bi_engine.shop_ops import ShopOperationsService

DAY = 86400
LANGS = ("en", "hi", "hinglish")


class Shop:
    def __init__(self, root):
        self.store = OperationalStore(str(root / "op.sqlite"))
        self.duck = create_ingestion_skill(str(root / "shop.duckdb"))
        self.ops = ShopOperationsService(self.store, self.duck)
        self.noon = datetime.combine(datetime.now().date(), dtime(12)).timestamp()

    def add(self, name, stock=0, days_ago=60, **more):
        pid = int(self.ops.inventory.create_product({"product_name": name, "unit_price": 100, "opening_stock": stock, **more})["id"])
        self.store.conn.execute("UPDATE products SET created_at = ? WHERE id = ?", (self.noon - days_ago * DAY, pid))
        self.store.conn.execute("UPDATE stock_movements SET created_at = ? WHERE product_id = ?", (self.noon - days_ago * DAY, pid))
        return pid

    def sell(self, pid, qty, days_ago=0):
        bill = self.ops.commit_bill("Walk-in", [{"product_id": pid, "product_name": "x", "quantity": qty, "unit_price": 100}], "cash", confirmed=True)
        at = self.noon - days_ago * DAY
        day = datetime.fromtimestamp(at).date().isoformat()
        self.store.conn.execute("UPDATE bills SET created_at = ?, business_date = ? WHERE invoice_no = ?", (at, day, bill["invoice_no"]))
        self.store.conn.execute("UPDATE stock_movements SET created_at = ? WHERE source_ref = ?", (at, bill["invoice_no"]))
        return bill["invoice_no"]

    @property
    def now(self):
        return datetime.fromtimestamp(self.noon + 3600)

    def everywhere(self, pid):
        """The order quantity for one item on each page (0 when a page does not list it)."""
        ctx = SimpleNamespace(shop_ops=self.ops, ingestion_skill=self.duck)
        stock = next(i for i in self.ops.inventory.stock_status()["items"] if i["id"] == pid)
        live = LiveAnalytics(self.duck, self.store)
        live.rebuild()
        ml = create_ml_engine(self.duck)
        ml.own_stock = lambda: self.ops.inventory.stock_status()["items"]
        alerts = {r["product_name"]: r["recommended_reorder_qty"] for r in ml.compute_alerts_and_reorder("shop_sales")["reorder_suggestions"]}
        name = stock["product_name"]
        got = {"inventory": stock["suggested_order_qty"], "analysis": alerts.get(name, 0)}
        for lang in LANGS:
            got[f"reports {lang}"] = next(i for i in compute_product_demand(self.store, lang=lang)["items"] if i["product_id"] == pid)["suggested_order_qty"]
            said = re.search(rf"{re.escape(name)} \([^)]*?(?:order |; )(\d+(?:\.\d+)?) ", _handle_product_demand(ctx, {"focus": "reorder"}, "owner", lang)["summary"])
            got[f"sarthi {lang}"] = float(said[1]) if said else 0
            draft = _handle_prepare_purchase_list_draft(ctx, {}, "owner", lang)["data"]["items"]
            got[f"list {lang}"] = next((i["suggested_qty"] for i in draft if i["product_id"] == pid), 0)
        return got


@pytest.fixture
def shop(tmp_path):
    s = Shop(tmp_path)
    yield s
    s.duck.close()
    s.store.close()


def agreed(shop, pid):
    got = shop.everywhere(pid)
    assert len(set(got.values())) == 1, got
    return got["inventory"]


def test_the_order_quantity_is_the_same_everywhere_after_every_change(shop):
    oil = shop.add("Sunflower Oil 1L", stock=23, unit="ltr")
    shop.sell(shop.add("Other", 500), 1, days_ago=45)
    last = [shop.sell(oil, 1, days_ago=d) for d in range(1, 21)][-1]
    first = agreed(shop, oil)
    assert first > 0  # 5 left, about 0.7 a day
    today = shop.sell(oil, 2)
    after_sale = agreed(shop, oil)
    assert after_sale > first
    line = shop.store.conn.execute("SELECT line_no FROM bill_items WHERE invoice_no = ?", (today,)).fetchone()[0]
    ReturnService(shop.ops).commit(today, [{"line_no": line, "quantity": 2}], reason="wapas", confirmed=True)
    assert agreed(shop, oil) == first
    shop.ops.cancel_bill(last, "galat")
    assert agreed(shop, oil) < first
    shop.ops.inventory.set_counted_stock(oil, 60, "maal aaya")
    assert agreed(shop, oil) == 0


def test_empty_history_and_an_empty_shelf_agree_too(shop):
    shop.sell(shop.add("Other", 500), 1, days_ago=45)
    assert agreed(shop, shop.add("Never sold, none left", stock=0)) == 1
    assert agreed(shop, shop.add("Never sold, in stock", stock=9)) == 0
    gone = shop.add("Sold out", stock=6)
    for d in range(8, 2, -1):
        shop.sell(gone, 1, days_ago=d)
    assert agreed(shop, gone) > 0


def test_naming_a_number_of_days_still_gives_an_order_for_those_days(shop):
    oil = shop.add("Oil", stock=22)
    shop.sell(shop.add("Other", 500), 1, days_ago=45)
    for d in range(1, 21):
        shop.sell(oil, 1, days_ago=d)
    ctx = SimpleNamespace(shop_ops=shop.ops)
    small, big = (_handle_prepare_purchase_list_draft(ctx, {"cover_days": c}, "owner", "en")["data"] for c in (3, 30))
    assert small["items"][0]["suggested_qty"] < big["items"][0]["suggested_qty"] and big["cover_days"] == 30
    assert "30 days of stock" in big["assumptions"]


def idle(shop, lang="en"):
    out = generate_bi_insights(shop.ops, now=shop.now, lang=lang)["insights"]
    return next((i["title"] for i in out if i["id"] == "slow_moving_stock"), None)


@pytest.mark.parametrize("lang", LANGS)
def test_a_new_shop_that_sold_its_only_item_today_has_nothing_unsold(shop, lang):
    shop.sell(shop.add("Naya Namak", stock=10, days_ago=0), 1)
    counts = compute_product_demand(shop.store, now=shop.now)["counts"]
    assert (counts["slow_moving"], counts["dead_stock"]) == (0, 0) and idle(shop, lang) is None
    assert shop.ops.inventory.stock_status(now=shop.now.timestamp())["counts"]["slow"] == 0
    said = _handle_product_demand(SimpleNamespace(shop_ops=shop.ops), {"focus": "slow"}, "owner", lang)
    assert said["data"]["items"] == [] and "Naya Namak" not in said["summary"]


@pytest.mark.parametrize("days, slow, dead", [(0, 0, 0), (29, 0, 0), (30, 1, 0), (31, 1, 0), (59, 1, 0), (60, 0, 1), (61, 0, 1)])
@pytest.mark.parametrize("how", ["sold", "never sold"])
def test_days_unsold_are_counted_to_the_day(shop, days, slow, dead, how):
    pid = shop.add("Item", stock=10, days_ago=90 if how == "sold" else days)
    if how == "sold":
        shop.sell(pid, 1, days_ago=days)
    counts = compute_product_demand(shop.store, now=shop.now)["counts"]
    assert (counts["slow_moving"], counts["dead_stock"]) == (slow, dead)
    assert shop.ops.inventory.stock_status(now=shop.now.timestamp())["counts"]["slow"] == dead
    assert (idle(shop) is None) == (slow + dead == 0)


def test_what_was_empty_and_just_refilled_is_not_called_unsold(shop):
    pid = shop.add("Refilled", stock=0, days_ago=90)
    shop.ops.inventory.move_stock(pid, 12_000, "purchase", "P-1")
    assert idle(shop) is None and shop.ops.inventory.stock_status()["counts"]["slow"] == 0


def test_a_sale_that_came_back_in_full_is_not_a_sale(shop):
    pid = shop.add("Came back", stock=10, days_ago=90)
    shop.sell(pid, 1, days_ago=70)
    bill = shop.sell(pid, 1, days_ago=2)
    assert idle(shop) is None
    line = shop.store.conn.execute("SELECT line_no FROM bill_items WHERE invoice_no = ?", (bill,)).fetchone()[0]
    ReturnService(shop.ops).commit(bill, [{"line_no": line, "quantity": 1}], reason="wapas", confirmed=True)
    assert idle(shop) and shop.ops.inventory.stock_status()["counts"]["slow"] == 1


@pytest.mark.parametrize("text,tab", [("suppliers kholo", "suppliers"), ("open suppliers", "suppliers"), ("supplier ko 5000 upi se diye", "suppliers"), ("open inventory", None)])
def test_a_page_command_opens_the_right_part_of_inventory(text, tab):
    from asistent.command_service import AssistantCommandService

    out = AssistantCommandService().process(text, "owner", session_id="n12-tab", shop_id="s")
    assert out.selected_action == "nav.maal" and out.arguments.get("tab") == tab, (out.message, out.arguments)


@pytest.mark.parametrize("lang, by_level, by_sales, rule", [
    ("en", "low-stock level of 24 btl", "for up to 21 days", "fills up to that level"),
    ("hinglish", "Aapne 24 btl par", "21 din tak ke liye", "us seema tak"),
    ("hi", "आपने 24 btl पर", "21 दिन तक के लिए", "उस सीमा तक"),
])
def test_an_order_that_only_fills_the_shops_own_level_says_so(shop, lang, by_level, by_sales, rule):
    """6 bottles sold, 22 suggested: only the owner's level of 24 can be the reason, never '21 days of sales'."""
    ids = []
    for name, level in (("Water", 24), ("Oil", 3)):
        pid = shop.add(name, stock=8, days_ago=40, reorder_level=level, unit="btl")
        ids.append(pid)
        for d in (20, 10, 1):
            shop.sell(pid, 2, days_ago=d)
    shop.store.conn.commit()
    out = compute_product_demand(shop.store, now=shop.now, lang=lang)
    water, oil = (next(i for i in out["items"] if i["product_id"] == p) for p in ids)
    assert water["suggested_order_qty"] == 22 and by_level in water["explanation"] and by_sales not in water["explanation"], water["explanation"]
    assert 0 < oil["suggested_order_qty"] <= 6 and by_sales in oil["explanation"], oil["explanation"]
    assert rule in out["lead_time_note"]
