"""
Night 10: every kind of save is all or nothing, one form is saved once however often it is sent, and a restore brings
back exactly the books of the backup. Amounts are checked with the separate ledger of test_night10_ledger.
"""

from __future__ import annotations

import copy
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from backup_helpers import restore_as_owner
from night10_clock import App
from test_night10_ledger import Shop, three_sales


@pytest.fixture
def shop(tmp_path, monkeypatch):
    app = App(tmp_path, monkeypatch, datetime(2026, 5, 14, 10, 0))
    # A failed save is answered with 500, as in the running app, instead of raising inside the test.
    app.close()
    from fastapi.testclient import TestClient

    def quiet():
        app._context = TestClient(app.main.app, headers={"X-Dukaan-Token": app.main.LAUNCH_TOKEN}, raise_server_exceptions=False)
        app.http = app._context.__enter__()

    app._open = quiet
    app._open()
    yield Shop(app)
    app.close()


class FailsAt:
    """Stands in for the database connection and refuses the n-th statement that would change something."""

    CHANGES = re.compile(r"\s*(INSERT|UPDATE|DELETE|COMMIT)", re.I)

    def __init__(self, conn, n):
        self._conn, self._left, self.failed = conn, n, False

    def execute(self, sql, *args):
        if self.CHANGES.match(sql):
            self._left -= 1
            if self._left == 0:
                self.failed = True
                raise sqlite3.OperationalError("disk I/O error")
        return self._conn.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._conn, name)


TABLES = ("bills", "bill_items", "bill_returns", "bill_sequences", "daybook_entries", "daybook_closures", "khata_entries",
          "khata_audit_log", "stock_movements", "products", "purchases", "purchase_items", "suppliers", "supplier_ledger", "customers")


def everything(app):
    return {t: app.rows(f"SELECT * FROM {t}") for t in TABLES}


def writes(shop):
    """name -> (path, body, table that gets one row)"""
    _, coffee, soap, bill = three_sales(shop)
    credit = next(i for i, b in shop.book.bills.items() if b["mode"] == "udhaar")
    line = dict(product_id=coffee, quantity=1, unit_price=100)
    buy = dict(supplier_name="Naya Supplier", bill_no="S-7", paid_amount=20, confirmed=True, idempotency_key="f-buy",
               items=[dict(product_name="Naya Maal", quantity=3, unit_cost=10), dict(product_id=soap, quantity=2, unit_cost=12)])
    return {
        "part-paid bill": ("/api/bills/commit", dict(customer_name="Meena", items=[line, dict(line, product_id=soap, unit_price=30)],
                           payment_mode="cash", amount_paid=50, confirmed=True, idempotency_key="f-bill"), "bills"),
        "credit": ("/api/khata/commit", dict(customer="Meena", item="Chini", quantity=1, amount=40, action="udhaar_debit",
                   confirmed=True, idempotency_key="f-khata"), "khata_entries"),
        "payment": ("/api/daybook/entry", dict(direction="in", amount=5, mode="cash", category="udhaar_received", party_name="Meena",
                    confirmed=True, idempotency_key="f-pay"), "daybook_entries"),
        "return": (f"/api/bills/{bill}/returns", dict(items=[dict(line_no=0, quantity=1)], refund_mode="cash", reason="x",
                   confirmed=True, idempotency_key="f-back"), "bill_returns"),
        "cancel": (f"/api/bills/{credit}/cancel", dict(reason="galat"), None),
        "purchase": ("/api/purchases", buy, "purchases"),
        "close": ("/api/daybook/close", dict(counted_cash=595), "daybook_closures"),
    }


@pytest.mark.parametrize("name", ["part-paid bill", "credit", "payment", "return", "cancel", "purchase", "close"])
def test_a_failure_at_any_statement_leaves_nothing_behind(shop, name):
    path, body, table = writes(shop)[name]
    app, store = shop.app, shop.app.main.op_store
    before, real, n = everything(app), store.conn, 0
    while True:
        n += 1
        assert n < 60
        store.conn = FailsAt(real, n)
        r = app.http.post(path, json=body)
        failed, store.conn = store.conn.failed, real
        if not failed:
            break
        assert r.status_code >= 400, (n, r.text)
        assert not real.in_transaction and everything(app) == before, f"statement {n} left something behind"
        if body.get("idempotency_key") and table in ("bills", "khata_entries"):
            found = app.get("/api/saves/lookup", kind="bill" if table == "bills" else "khata", key=body["idempotency_key"],
                            role="owner", scope=app.main._scope)
            assert found["found"] is False
    assert r.status_code == 200, r.text
    assert n > 2, "the failures were never reached"
    after = everything(app)
    if table and table != "daybook_closures":
        assert len(after[table]) == len(before[table]) + 1
        assert app.post(path, body)
        assert everything(app) == after  # sent once more: nothing new


@pytest.mark.parametrize("name", ["part-paid bill", "credit", "payment", "return", "purchase"])
def test_ten_presses_at_once_save_once(shop, name):
    path, body, table = writes(shop)[name]
    before = len(everything(shop.app)[table])
    with ThreadPoolExecutor(10) as pool:
        got = list(pool.map(lambda _: shop.app.http.post(path, json=body), range(10)))
    assert {r.status_code for r in got} == {200}, [r.text for r in got]
    assert len(everything(shop.app)[table]) == before + 1
    assert sum('"idempotent_replay":false' in r.text for r in got) == 1


def test_two_customers_buying_the_same_thing_are_two_bills(shop):
    tea, *_ = three_sales(shop)
    first, body = shop.sell([(tea, 1000, 5000)])
    second, _ = shop.sell([(tea, 1000, 5000)])
    assert first != second
    shop.reconcile()


def test_restore_brings_back_the_books_of_that_moment(shop):
    app = shop.app
    tea, coffee, soap, bill = three_sales(shop)
    lost_key = "sold-before-the-backup"
    shop.sell([(tea, 1500, 5000)], mode="upi", customer="Asha", paid=2500, key=lost_key)
    shop.reconcile()
    scope = app.main._scope
    name = app.post("/api/backup", {})["backup_file"]
    then = copy.deepcopy(shop.book)

    # A busy afternoon and the next day, all of which the owner is about to give up.
    shop.give_back(bill, [(0, 1000)])
    late, late_body = shop.sell([(coffee, 2000, 10000)], mode="udhaar", customer="Meena")
    shop.close(shop.book.drawer("2026-05-14"))
    app.clock.set(datetime(2026, 5, 15, 12, 0))
    shop.cancel(late)
    shop.entry("out", 7700, "expense")
    shop.reconcile()

    # A damaged set and a wrong PIN change nothing.
    folder = app.main.RUNTIME_DIR / "backups"
    good = (folder / name.replace(".duckdb", ".sqlite")).read_bytes()
    (folder / name.replace(".duckdb", ".sqlite")).write_bytes(good[:-4096])
    assert restore_as_owner(app.http, name).status_code == 400
    (folder / name.replace(".duckdb", ".sqlite")).write_bytes(good)
    assert restore_as_owner(app.http, name, pin="9999").status_code == 403
    shop.reconcile()

    r = restore_as_owner(app.http, name)
    assert r.status_code == 200, r.text
    shop.book = then
    shop.reconcile()
    # A window that was open before the restore may not write into these books, and its question gets no false "not found".
    old = {"X-Dukaan-Shop": scope}
    assert app.http.post("/api/bills/commit", json=late_body, headers=old).status_code == 409
    asked = dict(kind="bill", key=late_body["idempotency_key"], role="owner")
    assert app.http.get("/api/saves/lookup", params={**asked, "scope": scope}).status_code == 409
    assert app.get("/api/saves/lookup", **asked, scope=app.main._scope)["found"] is False
    assert app.get("/api/saves/lookup", kind="bill", key=lost_key, role="owner", scope=app.main._scope)["found"] is True

    app.restart()
    shop.reconcile()
    shop.sell([(soap, 1000, 3000)])  # and the shop goes on from there
    shop.reconcile()


def test_a_restore_that_breaks_in_the_middle_keeps_todays_books(shop, monkeypatch):
    from bi_engine import backup as bk

    app = shop.app
    tea, *_ = three_sales(shop)
    name = app.post("/api/backup", {})["backup_file"]
    shop.sell([(tea, 1000, 5000)])

    broken = []

    def stop(step):
        if step == "between_databases" and not broken:  # once: going back must be able to work
            broken.append(step)
            raise OSError("test: the disk went away")

    monkeypatch.setattr(bk, "_step", stop)
    r = restore_as_owner(app.http, name)
    assert r.status_code == 400 and "ROLLED_BACK" in r.text, r.text
    monkeypatch.setattr(bk, "_step", lambda step: None)
    shop.reconcile()
    shop.sell([(tea, 1000, 5000)])
    app.restart()
    shop.reconcile()


def test_the_copy_made_before_an_upgrade_has_every_saved_row(tmp_path):
    """The copy used to be of the main file only, so rows still in the write-ahead log were missing from it."""
    from bi_engine.op_store import OperationalStore

    store = OperationalStore(tmp_path / "shop.sqlite")
    reader = sqlite3.connect(tmp_path / "shop.sqlite")
    try:
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM app_meta").fetchone()  # keeps the log from being folded into the main file
        store.conn.execute("INSERT INTO app_meta (key, value) VALUES ('night10', 'kept')")
        saved = store._pre_migration_backup("test")
    finally:
        reader.close()
        store.close()
    copy_ = sqlite3.connect(saved)
    try:
        assert copy_.execute("SELECT value FROM app_meta WHERE key = 'night10'").fetchall() == [("kept",)]
        assert copy_.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    finally:
        copy_.close()
