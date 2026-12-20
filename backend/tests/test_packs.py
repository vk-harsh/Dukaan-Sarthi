"""Business packs: plain data, chosen by the owner, and their bill details reach the printed bill."""

import pytest

from bi_engine.packs import PACKS
from tests.test_connected_core import _matches, _ok, api, shop  # noqa: F401  (fixtures)


def test_every_pack_follows_the_contract():
    assert [p["id"] for p in PACKS] == ["general", "kirana", "clothing", "mobile"]
    for pack in PACKS:
        _matches("Pack", pack)
        keys = [f["key"] for f in pack["fields"] + pack["bill_fields"]]
        assert len(keys) == len(set(keys)), pack["id"]
        assert pack["units"], pack["id"]
        for field in pack["fields"] + pack["bill_fields"]:
            _matches("PackField", field)
            assert field["type"] in ("text", "number", "date", "choice")
            assert bool(field["options"]) == (field["type"] == "choice")


def test_owner_chooses_the_pack_and_products_keep_their_details(api):  # noqa: F811
    first = _ok(api.get("/api/packs"))
    _matches("PackList", {k: v for k, v in first.items() if k != "success"})
    assert first["active"] == "general"

    assert _ok(api.post("/api/packs/active", json={"pack_id": "clothing"}))["active"] == "clothing"
    _ok(api.post("/api/products", json={"product_name": "Kurta - M", "attributes": {"size": "M"}}))
    _ok(api.post("/api/packs/active", json={"pack_id": "mobile"}))
    assert _ok(api.get("/api/products"))["products"][0]["attributes"] == {"size": "M"}

    assert api.post("/api/packs/active", json={"pack_id": "spaceship"}).status_code == 400
    staff = {"X-Dukaan-Session": _ok(api.post("/api/auth/role", json={"role": "staff"}))["session_id"]}
    assert api.post("/api/packs/active", json={"pack_id": "kirana"}, headers=staff).status_code == 403
    assert _ok(api.get("/api/packs", headers=staff))["active"] == "mobile"


def test_bill_details_are_saved_per_line_and_printed_safely(shop):  # noqa: F811
    items = [
        {"product_name": "Phone", "quantity": 1, "unit_price": 9000, "attributes": {"imei": "490154203237518", "note": " "}},
        {"product_name": "Cover", "quantity": 1, "unit_price": 99},
        {"product_name": "TV", "quantity": 1, "unit_price": 100, "attributes": {"imei": "<b>X1</b>"}},
    ]
    bill = shop.ops.commit_bill("Walk-in", items, confirmed=True)
    assert [i["attributes"] for i in bill["items"]] == [{"imei": "490154203237518"}, {}, {"imei": "<b>X1</b>"}]
    html = shop.ops.render_bill_print(bill["invoice_no"], "a4")
    assert "IMEI / Serial no.: 490154203237518" in html
    assert "<b>X1" not in html and "&lt;b&gt;X1" in html


def test_bills_saved_before_packs_still_print(shop):  # noqa: F811
    inv = shop.ops.commit_bill("Walk-in", [{"product_name": "Old", "quantity": 1, "unit_price": 5}], confirmed=True)["invoice_no"]
    shop.store.conn.execute("UPDATE bills SET items_json = json_remove(items_json, '$[0].attributes')")
    assert "Old" in shop.ops.render_bill_print(inv, "a4")


@pytest.mark.parametrize("attributes", [None, {}])
def test_blank_details_are_fine(shop, attributes):  # noqa: F811
    bill = shop.ops.commit_bill("Walk-in", [{"product_name": "A", "quantity": 1, "unit_price": 5, "attributes": attributes}], confirmed=True)
    assert bill["items"][0]["attributes"] == {}
