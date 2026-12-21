"""One bill or purchase must update stock, khata, cash and charts together, or change nothing."""

import re
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backup_helpers import restore_as_owner
from bi_engine.ingestion import DataIngestionSkill
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.op_store import OperationalStore
from bi_engine.purchases import PurchaseService
from bi_engine.returns import ReturnService
from bi_engine.shop_ops import ShopOperationsService

CONTRACT_TS = Path(__file__).resolve().parents[2] / "desktop" / "src" / "api" / "contract.ts"


class Shop:
    def __init__(self, path: Path):
        self.store = OperationalStore(path)
        self.duck = DataIngestionSkill(":memory:")
        self.ops = ShopOperationsService(self.store, self.duck)
        self.inv = self.ops.inventory
        self.buy = PurchaseService(self.store, self.inv, self.ops)

    def stock(self, pid):
        return self.inv.product_dict(self.inv.find_row(pid))["stock"]

    def cost(self, pid):
        return self.inv.product_dict(self.inv.find_row(pid), include_cost=True)["cost_price"]

    def cash(self):
        return self.ops.daybook_summary()["expected_cash"]

    def owed(self, name):
        return next((b["balance"] for b in self.ops.khata_balances() if b["customer"].lower() == name.lower()), 0.0)

    def sell(self, pid, qty, price=100.0, **kw):
        kw.setdefault("customer_name", "Walk-in")
        item = {"product_id": pid, "quantity": qty, "unit_price": price, "gst_rate": 0}
        return self.ops.commit_bill(items=[item], confirmed=True, **kw)

    def count(self, table):
        return self.store.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.fixture
def shop(tmp_path):
    s = Shop(tmp_path / "op.sqlite")
    yield s
    s.store.close()
    s.duck.close()


def test_cash_bill_moves_stock_and_cash_and_cancel_puts_both_back(shop):
    pid = shop.inv.create_product({"product_name": "Atta 5kg", "unit_price": 100, "opening_stock": 10})["id"]
    bill = shop.sell(pid, 2.5)
    assert (shop.stock(pid), shop.cash(), shop.owed("Walk-in")) == (7.5, 250.0, 0.0)
    shop.ops.cancel_bill(bill["invoice_no"], "galat item")
    assert (shop.stock(pid), shop.cash()) == (10.0, 0.0)
    with pytest.raises(ValueError):
        shop.ops.cancel_bill(bill["invoice_no"], "again")
    assert shop.stock(pid) == 10.0


def test_udhaar_and_part_payment_reach_khata_and_need_a_name(shop):
    pid = shop.inv.create_product({"product_name": "Ghee", "opening_stock": 10})["id"]
    with pytest.raises(ValueError, match="customer"):
        shop.sell(pid, 1, payment_mode="udhaar")
    assert shop.stock(pid) == 10.0 and shop.count("bills") == 0

    shop.sell(pid, 1, payment_mode="udhaar", customer_name="Ramesh")
    part = shop.sell(pid, 1, customer_name="ramesh", amount_paid=30)
    assert part["amount_due"] == 70.0
    assert (shop.owed("Ramesh"), shop.cash()) == (170.0, 30.0)
    shop.ops.cancel_bill(part["invoice_no"], "wapas")
    assert (shop.owed("Ramesh"), shop.cash()) == (100.0, 0.0)


def test_upi_bill_is_not_counted_as_cash_in_the_drawer(shop):
    pid = shop.inv.create_product({"product_name": "Tel", "opening_stock": 5})["id"]
    shop.sell(pid, 1, payment_mode="upi")
    assert shop.cash() == 0.0
    assert shop.ops.daybook_summary()["total_in"] == 100.0


def test_failure_halfway_through_a_bill_changes_nothing(shop, monkeypatch):
    pid = shop.inv.create_product({"product_name": "Chini", "opening_stock": 10})["id"]
    before = {t: shop.count(t) for t in ("bills", "bill_items", "stock_movements", "daybook_entries", "khata_entries")}

    def boom(*a, **k):
        raise RuntimeError("power gone")

    with monkeypatch.context() as m:
        m.setattr(shop.ops, "_post_khata", boom)
        with pytest.raises(RuntimeError):
            shop.sell(pid, 3, customer_name="Sita", amount_paid=50)
    assert {t: shop.count(t) for t in before} == before
    assert shop.stock(pid) == 10.0
    assert shop.sell(pid, 1)["invoice_no"].endswith("-00001")  # the failed bill did not burn a number


def test_replayed_and_concurrent_saves_post_once(shop):
    pid = shop.inv.create_product({"product_name": "Maggi", "opening_stock": 100})["id"]
    results = []
    threads = [threading.Thread(target=lambda: results.append(shop.sell(pid, 1, idempotency_key="same"))) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 8 and len({r["invoice_no"] for r in results}) == 1
    assert (shop.stock(pid), shop.cash()) == (99.0, 100.0)


def test_selling_more_than_recorded_stock_warns_but_never_blocks_the_counter(shop):
    pid = shop.inv.create_product({"product_name": "Sabun", "opening_stock": 1})["id"]
    assert shop.sell(pid, 3)["stock_warnings"]
    assert shop.stock(pid) == -2.0


def test_bill_after_day_close_goes_to_the_next_day(shop):
    pid = shop.inv.create_product({"product_name": "Doodh", "opening_stock": 5})["id"]
    today = shop.ops._today_str()
    shop.ops.close_day(0)
    assert shop.sell(pid, 1)["business_date"] > today


def test_mrp_comes_from_the_product_and_cannot_be_raised_by_the_request(shop):
    pid = shop.inv.create_product({"product_name": "Biscuit", "unit_price": 10, "mrp": 10, "opening_stock": 5})["id"]
    with pytest.raises(ValueError, match="MRP"):
        shop.ops.commit_bill("Walk-in", [{"product_id": pid, "quantity": 1, "unit_price": 12, "mrp": 99}], confirmed=True)


def test_undo_refuses_to_break_a_bill_linked_khata_entry(shop):
    from bi_engine.khata import KhataSkill

    pid = shop.inv.create_product({"product_name": "Namak", "opening_stock": 5})["id"]
    shop.sell(pid, 1, payment_mode="udhaar", customer_name="Mohan")
    res = KhataSkill(shop.duck, op_store=shop.store).undo_last_entry()
    assert res["undone"] is False and shop.owed("Mohan") == 100.0


def test_purchase_raises_stock_averages_cost_and_tracks_supplier_dues(shop):
    pid = shop.inv.create_product({"product_name": "Rice", "cost_price": 40, "opening_stock": 10})["id"]
    p = shop.buy.commit_purchase(
        [{"product_id": pid, "quantity": 30, "unit_cost": 60, "gst_rate": 0}, {"product_name": "New Dal", "quantity": 5, "unit_cost": 80}],
        supplier_name="Gupta Traders", bill_no="A-1", paid_amount=1000, confirmed=True,
    )
    assert p["total"] == 2200.0 and p["new_products"] == ["New Dal"]
    assert (shop.stock(pid), shop.cost(pid)) == (40.0, 55.0)  # (10*40 + 30*60) / 40
    sup = shop.buy.list_suppliers()[0]
    assert sup["balance_due"] == 1200.0 and shop.cash() == -1000.0
    with pytest.raises(ValueError, match="already saved"):
        shop.buy.commit_purchase([{"product_id": pid, "quantity": 1, "unit_cost": 1}], supplier_name="gupta traders", bill_no="a-1", confirmed=True)
    assert shop.stock(pid) == 40.0

    assert shop.buy.pay_supplier(sup["id"], 200, confirmed=True)["balance_due"] == 1000.0
    shop.buy.cancel_purchase(p["id"], "maal wapas")
    assert shop.stock(pid) == 10.0
    assert shop.buy.list_suppliers()[0]["balance_due"] == -1200.0  # what was paid is now an advance


def test_gst_is_part_of_cost_only_without_a_gstin(shop):
    a = shop.inv.create_product({"product_name": "A"})["id"]
    b = shop.inv.create_product({"product_name": "B"})["id"]
    line = {"quantity": 1, "unit_cost": 100, "gst_rate": 18}
    shop.buy.commit_purchase([{"product_id": a, **line}], supplier_name="S", confirmed=True)
    shop.ops.update_shop_profile({"gstin": "27ABCDE1234F1Z5"})
    shop.buy.commit_purchase([{"product_id": b, **line}], supplier_name="S", confirmed=True)
    assert (shop.cost(a), shop.cost(b)) == (118.0, 100.0)


def test_gst_on_top_cannot_take_the_price_past_mrp(shop):
    pid = shop.inv.create_product({"product_name": "Cream", "unit_price": 100, "mrp": 100, "gst_rate": 18, "opening_stock": 9})["id"]
    line = {"product_id": pid, "quantity": 1, "unit_price": 100}
    with pytest.raises(ValueError, match="above its MRP"):
        shop.ops.commit_bill("Walk-in", [line], confirmed=True)
    assert shop.ops.commit_bill("Walk-in", [line], confirmed=True, gst_inclusive=True)["total"] == 100.0
    for ok in ({"unit_price": 84.75}, {"discount_pct": 20}):
        shop.ops.commit_bill("Walk-in", [{**line, **ok}], confirmed=True)


def test_printed_bill_shows_discount_due_and_returns(shop):
    pid = shop.inv.create_product({"product_name": "Soap", "unit_price": 100, "opening_stock": 9})["id"]
    lines = [{"product_id": pid, "quantity": 2, "unit_price": 100, "discount_pct": 10}]
    no = shop.ops.commit_bill("Ramesh", lines, confirmed=True, amount_paid=50)["invoice_no"]
    html = shop.ops.render_bill_print(no)
    assert "Discount 10%" in html and "Udhaar: Rs 130.00" in html and "Returned" not in html
    back = ReturnService(shop.ops).commit(no, [{"line_no": 0, "quantity": 1}], reason="x", confirmed=True)
    html = shop.ops.render_bill_print(no)
    assert f"Returned {back['return_no']}: Rs 90.00 (Udhaar less Rs 90.00)" in html


def test_stock_status_uses_only_the_days_the_shop_has_been_billing(shop):
    fast = shop.inv.create_product({"product_name": "Fast", "opening_stock": 50})["id"]
    idle = shop.inv.create_product({"product_name": "Idle", "opening_stock": 50})["id"]
    shop.sell(fast, 40)
    now = time.time()
    shop.store.conn.execute("UPDATE bills SET created_at = ?", (now - 4 * 86400 + 60,))
    shop.store.conn.execute("UPDATE products SET created_at = ? WHERE id = ?", (now - 90 * 86400, idle))
    st = shop.inv.stock_status(now=now)
    by = {i["id"]: i for i in st["items"]}
    assert st["basis_days"] == 4 and st["low_confidence"] is True
    assert (by[fast]["avg_daily_sales"], by[fast]["days_left"], by[fast]["status"]) == (10.0, 1.0, "low")
    assert by[fast]["suggested_order_qty"] == 30  # never more than the 40 it has seen sell in 4 days, less the 10 left
    assert by[idle]["status"] == "slow"


def test_last_sale_older_than_the_window_is_still_found_and_cancelled_ones_ignored(shop):
    pid = shop.inv.create_product({"product_name": "Rare", "opening_stock": 50})["id"]
    old, cancelled = shop.sell(pid, 1)["invoice_no"], shop.sell(pid, 1)["invoice_no"]
    shop.ops.cancel_bill(cancelled, "x")
    now = time.time()
    shop.store.conn.execute("UPDATE bills SET created_at = ? WHERE invoice_no = ?", (now - 100 * 86400, old))
    item = shop.inv.stock_status(now=now)["items"][0]
    assert item["last_sold_at"] == pytest.approx(now - 100 * 86400)
    assert (item["avg_daily_sales"], item["days_left"], item["status"]) == (0.0, None, "slow")


def test_stock_cache_always_equals_the_movement_ledger(shop):
    pid = shop.inv.create_product({"product_name": "Ledger", "opening_stock": 3.333})["id"]
    b = shop.sell(pid, 0.1)
    shop.sell(pid, 0.2)
    shop.ops.cancel_bill(b["invoice_no"], "x")
    shop.inv.set_counted_stock(pid, 7, "ginti")
    cached, ledger = shop.store.conn.execute(
        "SELECT p.stock_milli, (SELECT SUM(delta_milli) FROM stock_movements WHERE product_id = p.id) FROM products p WHERE id = ?", (pid,)
    ).fetchone()
    assert cached == ledger == 7000


def test_live_tables_match_the_books_after_every_change(shop):
    live = LiveAnalytics(shop.duck, shop.store)
    live.rebuild()
    assert shop.duck.list_tables() == []
    pid = shop.inv.create_product({"product_name": "Chai", "category": "Drinks", "cost_price": 60, "opening_stock": 10})["id"]
    live.sync(product_ids=[pid])
    assert shop.duck.list_tables() == ["shop_stock"]  # no empty sales table before the first bill

    bill = shop.sell(pid, 2)
    live.sync(bill["invoice_no"], [pid])
    second = shop.sell(pid, 1)
    live.sync(second["invoice_no"], [pid])
    q = "SELECT SUM(total_amount) AS t, SUM(profit_amount) AS p, MIN(stock) AS s, MIN(category) AS c FROM shop_sales"
    assert shop.duck.execute_query(q)[0] == {"t": 300.0, "p": 120.0, "s": 7.0, "c": "Drinks"}

    shop.ops.cancel_bill(bill["invoice_no"], "x")
    live.sync(bill["invoice_no"], [pid])
    assert shop.duck.execute_query(q)[0] == {"t": 100.0, "p": 40.0, "s": 9.0, "c": "Drinks"}
    incremental = shop.duck.execute_query("SELECT * FROM shop_sales")
    live.rebuild()
    assert shop.duck.execute_query("SELECT * FROM shop_sales") == incremental


def test_uploaded_file_cannot_replace_the_live_tables(shop, tmp_path):
    f = tmp_path / "shop_sales.csv"
    f.write_text("product,amount\nA,1\nB,2\n", encoding="utf-8")
    assert shop.duck.ingest_file(str(f)).table_name == "shop_sales_import"


def test_old_bills_get_lines_for_charts_but_never_move_stock(shop):
    pid = shop.inv.create_product({"product_name": "Old", "opening_stock": 5})["id"]
    inv = shop.ops.commit_bill("Walk-in", [{"product_name": "Loose", "quantity": 1, "unit_price": 20}], confirmed=True)["invoice_no"]
    shop.store.conn.execute("DELETE FROM bill_items")
    shop.store.conn.execute("UPDATE bills SET business_date = ''")
    shop.ops._ensure_tables()
    assert shop.count("bill_items") == 1 and shop.stock(pid) == 5.0
    assert shop.store.conn.execute("SELECT business_date FROM bills WHERE invoice_no = ?", (inv,)).fetchone()[0] == shop.ops._today_str()


# ---------------------------------------------------------------- over HTTP
@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "core.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("SUBMISSION_MODE", "0")  # cover every analytics route
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "5555")
    import main as backend_main

    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)
    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        yield c


def _ok(resp):
    assert resp.status_code == 200, resp.text
    return resp.json()


def _interface(name):
    """Field name -> is it optional, including inherited fields."""
    m = re.search(rf"export interface {name}(?: extends (\w+))? \{{\n(.*?)\n\}}", CONTRACT_TS.read_text(encoding="utf-8"), re.S)
    assert m, f"{name} missing from contract.ts"
    fields = _interface(m.group(1)) if m.group(1) else {}
    fields.update({f: bool(opt) for f, opt in re.findall(r"^  (\w+)(\??):", m.group(2), re.M)})
    return fields


def _matches(name, payload, exact=True):
    fields = _interface(name)
    missing = {f for f, optional in fields.items() if not optional} - set(payload)
    extra = set(payload) - set(fields) if exact else set()
    assert not missing and not extra, f"{name}: missing {missing}, undocumented {extra}"


def test_api_flow_and_contract_field_names(api):
    product = _ok(api.post("/api/products", json={"product_name": "Amul Butter", "unit_price": 60, "cost_price": 50, "mrp": 62, "opening_stock": 10}))["product"]
    _matches("Product", product)
    assert _ok(api.patch(f"/api/products/{product['id']}", json={"unit_price": 61}))["product"]["mrp"] == 62.0
    assert _ok(api.patch(f"/api/products/{product['id']}", json={"mrp": None}))["product"]["mrp"] is None

    catalog = _ok(api.get("/api/bills/catalog"))["items"]
    _matches("CatalogItem", catalog[0])
    draft = _ok(api.post("/api/bills/draft", json={"text": "2 Amul Butter ka bill banao"}))
    _matches("BillDraft", draft, exact=False)
    _matches("BillDraftItem", draft["draft"]["items"][0])

    saved = _ok(api.post("/api/bills/commit", json={
        "customer_name": "Ramesh", "payment_mode": "udhaar", "confirmed": True,
        "items": [{"product_id": product["id"], "product_name": "Amul Butter", "quantity": 2, "unit_price": 61}],
    }))
    _matches("BillSaved", saved, exact=False)
    _matches("Bill", _ok(api.get("/api/bills"))["bills"][0])
    _matches("KhataBalance", _ok(api.get("/api/khata/balances"))["balances"][0])

    purchase = _ok(api.post("/api/purchases", json={
        "supplier_name": "Gupta", "confirmed": True, "items": [{"product_id": product["id"], "quantity": 5, "unit_cost": 52}],
    }))["purchase"]
    _matches("Purchase", purchase, exact=False)
    _matches("PurchaseItem", purchase["items"][0])
    _matches("Purchase", _ok(api.get("/api/purchases"))["purchases"][0])
    _matches("Supplier", _ok(api.get("/api/suppliers"))["suppliers"][0])
    _matches("StockMovement", _ok(api.get(f"/api/products/{product['id']}/movements"))["movements"][0])
    status = _ok(api.get("/api/stock/status"))
    _matches("StockStatus", {k: v for k, v in status.items() if k != "success"})
    _matches("StockItem", status["items"][0])
    assert status["items"][0]["stock"] == 13.0

    # Real bills answer the same questions an imported file does.
    assert set(_ok(api.get("/api/tables"))["tables"]) == {"shop_sales", "shop_stock"}
    for path in ("alerts", "pricing", "segments", "basket", "festivals", "clearance", "gst", "udhaar"):
        for table in ("shop_sales", "shop_stock"):
            resp = api.get(f"/api/ml/{path}/{table}")
            assert resp.status_code == 200, (path, table, resp.text)
    _ok(api.post("/api/ml/forecast", json={"table_name": "shop_sales"}))


def test_browser_preflight_allows_every_method_the_routes_use(api):
    for method in ("GET", "POST", "PATCH", "DELETE"):
        r = api.options("/api/products/1", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": method})
        assert r.status_code == 200, method


def test_staff_never_see_cost_and_cannot_change_products_or_buy(api):
    product = _ok(api.post("/api/products", json={"product_name": "Tea", "cost_price": 70, "opening_stock": 5}))["product"]
    _ok(api.post("/api/bills/commit", json={"customer_name": "X", "confirmed": True, "items": [{"product_id": product["id"], "product_name": "Tea", "quantity": 1, "unit_price": 100}]}))
    staff = {"X-Dukaan-Session": _ok(api.post("/api/auth/role", json={"role": "staff"}))["session_id"]}
    for path in ("/api/products", "/api/stock/status", "/api/bills", "/api/bills/catalog"):
        assert "cost" not in api.get(path, headers=staff).text, path
    for path in ("/api/suppliers", "/api/purchases", "/api/purchases/1"):
        assert api.get(path, headers=staff).status_code == 403, path
    assert api.post("/api/products", json={"product_name": "Z"}, headers=staff).status_code == 403
    assert api.patch(f"/api/products/{product['id']}", json={"unit_price": 1}, headers=staff).status_code == 403
    assert api.post(f"/api/products/{product['id']}/stock-count", json={"counted_stock": 0, "reason": "x"}, headers=staff).status_code == 403
    assert api.post("/api/purchases", json={"items": [{"product_id": product["id"], "quantity": 1, "unit_cost": 1}], "confirmed": True}, headers=staff).status_code == 403


def test_import_builds_the_product_list_once(api):
    table = _ok(api.post("/api/sample-datasets/load", json={"filename": "general_store_sales.csv"}))["table_name"]
    first = _ok(api.post("/api/products/import", json={"table_name": table}))
    assert first["created"] > 0 and first["errors"] == []
    again = _ok(api.post("/api/products/import", json={"table_name": table}))
    assert (again["created"], again["skipped_existing"]) == (0, first["created"])


def test_backup_restore_brings_back_stock_and_live_tables(api):
    product = _ok(api.post("/api/products", json={"product_name": "Safe", "opening_stock": 9}))["product"]
    backup = _ok(api.post("/api/backup"))["backup_file"]
    _ok(api.post("/api/bills/commit", json={"customer_name": "X", "confirmed": True, "items": [{"product_id": product["id"], "product_name": "Safe", "quantity": 4, "unit_price": 10}]}))
    _ok(restore_as_owner(api, backup, pin="5555"))
    assert _ok(api.get("/api/products"))["products"][0]["stock"] == 9.0
    assert _ok(api.get("/api/tables"))["tables"] == ["shop_stock"]
