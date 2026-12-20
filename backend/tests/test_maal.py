"""What the Maal screens rely on: importing codes, paying a supplier once, and exact purchase totals."""

import pytest

from tests.test_connected_core import Shop, _ok, api, shop  # noqa: F401  (fixtures)


def _upload(api, name, text):
    return _ok(api.post("/api/ingest/upload", files={"file": (name, text.encode("utf-8"), "text/csv")}))["table_name"]


def test_import_keeps_barcodes_and_units_even_when_some_cells_are_blank(api):  # noqa: F811
    table = _upload(
        api,
        "maal_list.csv",
        "product_name,barcode,item_code,uom,sale_price,stock\n"
        "Parle-G,8901719100123,101,pkt,10,40\n"
        "Khula Chawal,,,kg,55.5,12.5\n",
    )
    assert _ok(api.post("/api/products/import", json={"table_name": table}))["created"] == 2
    by_name = {p["product_name"]: p for p in _ok(api.get("/api/products"))["products"]}
    parle, rice = by_name["Parle-G"], by_name["Khula Chawal"]
    assert (parle["barcode"], parle["sku"], parle["unit"], parle["unit_price"], parle["stock"]) == ("8901719100123", "101", "pkt", 10.0, 40.0)
    assert (rice["barcode"], rice["sku"], rice["unit"], rice["stock"]) == (None, "", "kg", 12.5)


def test_import_reports_a_repeated_barcode_and_keeps_the_rest(api):  # noqa: F811
    table = _upload(api, "dup.csv", "product_name,barcode,price\nA,8901,10\nB,8901,20\nC,8902,30\n")
    result = _ok(api.post("/api/products/import", json={"table_name": table}))
    assert result["created"] == 2 and len(result["errors"]) == 1 and "barcode" in result["errors"][0]


def test_retrying_a_supplier_payment_pays_once(api):  # noqa: F811
    sid = _ok(api.post("/api/suppliers", json={"name": "Gupta Traders"}))["supplier"]["id"]
    body = {"amount": 300, "confirmed": True, "idempotency_key": "pay-1"}
    for _ in range(2):
        assert _ok(api.post(f"/api/suppliers/{sid}/payments", json=body))["balance_due"] == -300.0
    again = _ok(api.post(f"/api/suppliers/{sid}/payments", json={**body, "idempotency_key": "pay-2"}))
    assert again["balance_due"] == -600.0
    assert _ok(api.get("/api/daybook/summary"))["expected_cash"] == -600.0


@pytest.mark.parametrize(("inclusive", "total"), [(False, 41.96), (True, 39.96)])
def test_a_purchase_paid_in_full_leaves_nothing_due(shop: Shop, inclusive, total):  # noqa: F811
    line = {"product_name": "Biscuit", "quantity": 3, "unit_cost": 13.32, "gst_rate": 5}
    p = shop.buy.commit_purchase([line], supplier_name="S", paid_amount=total, cost_includes_gst=inclusive, confirmed=True)
    assert p["total"] == total and shop.buy.list_suppliers()[0]["balance_due"] == 0.0
