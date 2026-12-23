"""Reading a whole order: no silent wrong quantity, known items kept, and one question for the rest."""
from __future__ import annotations

import pytest

import night9b_eval as ev
from bi_engine.bill_draft import parse_bill_text
from test_night10_language import names, shops, talk  # noqa: F401  (fixture)

SHOP = {n: {"id": i, "price": p, "mrp": None, "gst": 0.0, "stock": 50.0, "unit": u} for i, (n, u, p) in enumerate([
    ("Sugar", "kg", 44), ("Besan", "kg", 80), ("Toor Dal", "kg", 150), ("Chana Dal", "kg", 90), ("Loose Milk", "litre", 60),
    ("Amul Milk 500ml", "packet", 30), ("Amul Milk 1L", "packet", 58), ("Eggs", "piece", 7), ("Bananas", "dozen", 60), ("Tea", "kg", 400),
    ("Ghee", "kg", 600), ("Mustard Oil", "litre", 180), ("Green Chilli", "kg", 60), ("Mirch Powder", "kg", 300), ("Lux Soap", "piece", 38),
    ("Parle-G", "packet", 10), ("Maggi", "packet", 14), ("Cold Drink 2L", "bottle", 95), ("Head and Shoulders", "bottle", 150),
    ("Uncle Chipps", "packet", 20), ("Good Day", "packet", 10)], start=1)}


def read(text):
    out = parse_bill_text(text, SHOP, {})
    return {i["product_name"]: i["quantity"] for i in out["items"]}, [(u["names"][0], u["why"]) for u in out["unclear"]]


# ── The quantity that was said, or a question ──
@pytest.mark.parametrize("text, lines", [
    ("2 kilo 250 gram besan", {"Besan": 2.25}),
    ("cheeni 1 kilo 750 gram", {"Sugar": 1.75}),
    ("डेढ़ किलो चीनी, 3 किलो 500 ग्राम बेसन", {"Sugar": 1.5, "Besan": 3.5}),
    ("sugar 1 kilo 500 gram besan", {"Sugar": 1, "Besan": 0.5}),  # one amount for each, not 1.5 of either
    ("4 packet loose milk, paav paav litre wale", {"Loose Milk": 1}),
    ("3 packet 250 gram besan", {"Besan": 0.75}),
    ("200 gram chana dal x 4", {"Chana Dal": 0.8}),
    ("2 x 5 kilo sugar", {"Sugar": 10}),
    ("500ml wale amul milk 3 packet", {"Amul Milk 500ml": 3}),
    ("2 litre cold drink 4", {"Cold Drink 2L": 4}),
    ("teen paav besan", {"Besan": 0.75}),
    ("ek paav tea", {"Tea": 0.25}),
    ("1 1/2 kg sugar", {"Sugar": 1.5}),
    ("2 tray ande", {"Eggs": 60}),
    ("besan 4 kilo nahi 2 kilo", {"Besan": 2}),
    ("maggi 7 packet, sorry 5 packet", {"Maggi": 5}),
    ("बेसन 4 किलो... माफ़ करना, 2 किलो", {"Besan": 2}),
    ("6 packets maggi, not 8", {"Maggi": 6}),
    ("sugar, 2 kilo", {"Sugar": 2}),
    ("10 rupaye wala parle g 3 packet", {"Parle-G": 3}),
    ("2 head and shoulders", {"Head and Shoulders": 2}),
])
def test_the_quantity_that_was_said(text, lines):
    assert read(text) == (lines, [])


@pytest.mark.parametrize("text, product", [
    ("2 packet sugar", "Sugar"), ("sugar 2 kilo 3 kilo", "Sugar"), ("2-3 kilo besan", "Besan"), ("besan 3 kilo, 5 nahi", "Besan"),
    ("sugar 2 kilo, nahi", "Sugar"), ("6 kele", "Bananas"), ("maggi do", "Maggi"), ("1 kilo ande", "Eggs"), ("50 rupaye wala parle g", "Parle-G"),
])
def test_two_readings_are_a_question_and_never_a_line(text, product):
    assert read(text) == ({}, [(product, "quantity")])


@pytest.mark.parametrize("text", ["5 naalu packet maggi", "4 kilo besan kaha tha lekin 2 kilo", "xyz piece 2 litre cold drink"])
def test_an_unknown_word_beside_a_number_is_asked_about(text):
    lines, asks = read(text)
    assert not lines and asks[0][1] == "product"
    assert parse_bill_text(text, SHOP, {})["unclear"][0]["want"]["quantity"] == 0  # yes to the product still leaves how many


def test_two_amounts_joined_by_ya_are_both_kept_in_the_question():
    """Until Night 12 this was a question about the word "ya". Now the product is known and the question is "2 or 3?"."""
    parsed = parse_bill_text("maggi 2 ya 3", SHOP, {})
    assert not parsed["items"] and [(u["names"], u["why"]) for u in parsed["unclear"]] == [(["Maggi"], "quantity")]
    assert [n for n, _measure in parsed["unclear"][0]["want"]["choices"]] == [2.0, 3.0]
    assert parsed["unclear"][0]["want"]["quantity"] == 0


# ── Everyday words, politeness and other numbers ──
@pytest.mark.parametrize("text, lines", [
    ("bhaiya 2 kilo sugar bhej do please", {"Sugar": 2}),
    ("नमस्ते भैया, 2 किलो चीनी भेज दीजिए", {"Sugar": 2}),
    ("sir kal subah tak 3 maggi chahiye", {"Maggi": 3}),
    ("hello, i need 2 kg sugar and 1 lux soap", {"Sugar": 2, "Lux Soap": 1}),
    ("2 kilo cheeni 1 kilo besan 3 maggi", {"Sugar": 2, "Besan": 1, "Maggi": 3}),
    ("cheeni 2 kilo besan 1 kilo", {"Sugar": 2, "Besan": 1}),
    ("2 maggi\n3 kilo besan", {"Maggi": 2, "Besan": 3}),
    ("1. sugar 2 kilo\n2. besan 1 kilo", {"Sugar": 2, "Besan": 1}),
    ("250 gram chai patti, arhar dal 1 kilo, aadha kilo desi ghee, 1 litre sarson ka tel", {"Tea": 0.25, "Toor Dal": 1, "Ghee": 0.5, "Mustard Oil": 1}),
    ("100 gram hari mirch aur 200 gram lal mirch powder", {"Green Chilli": 0.1, "Mirch Powder": 0.2}),
    ("flat 402, 2 maggi, mera number 9000000000", {"Maggi": 2}),
    ("pichli baar 5 kilo sugar liya tha, 2 maggi", {"Maggi": 2}),
    ("2 uncle chipps", {"Uncle Chipps": 2}), ("uncle 2 good day dena", {"Good Day": 2}),
])
def test_talk_around_an_order(text, lines):
    assert read(text) == (lines, [])


def test_evening_is_not_a_customer():
    assert parse_bill_text("shaam ko 2 maggi bhej dena", SHOP, {})["customer_name"] == "Walk-in Customer"
    assert parse_bill_text("Ramesh ji ko 2 maggi", SHOP, {})["customer_name"] == "Ramesh"


# ── The conversation ──
def bill(out):
    return [(i["product_name"], i["quantity"], i["unit_price"]) for i in out["ui_plan"][-1]["payload"]["items"]]


ORDER = "Bill banao: 2 kilo onion, 3 packet sabudana, 1 kilo paneer"


def test_known_items_wait_while_the_rest_is_asked_about(shops):
    form, out = talk(shops, "base", ORDER)
    assert not form.bill and not out.get("ui_plan") and out["execution_status"] == "needs_clarification"
    assert "2 x Onion" in out["message"] and "1 x Paneer" in out["message"] and "Sabudana" in out["message"]
    assert [o["stable_id"] for o in out["clarification_options"]] == ["bill_without", "bill_with"]


def test_without_the_unknown_item(shops):
    form, out = talk(shops, "base", ORDER, "1")
    assert bill(out) == [("Onion", 2, 40), ("Paneer", 1, 400)]
    assert "Sabudana" in out["message"]  # still said, so it is not forgotten


def test_with_the_unknown_item_left_to_fill_in(shops):
    _, out = talk(shops, "base", ORDER, "2")
    assert bill(out) == [("Onion", 2, 40), ("Sabudana", 3, 0), ("Paneer", 1, 400)]  # in the order it was said, and no invented price
    _, out = talk(shops, "base", "Bill banao: 2 kilo onion, 2 packet sugar, 1 kilo paneer", "2")
    assert bill(out) == [("Onion", 2, 40), ("Sugar", 0, 44), ("Paneer", 1, 400)]  # nor an invented quantity


def test_a_made_up_price_does_not_make_it_a_product(shops):
    _, out = talk(shops, "base", "Bill banao: 2 kilo onion, 20 rupaye ka sabudana")
    assert not out.get("ui_plan") and "Sabudana" in out["message"]


@pytest.mark.parametrize("no", ["nahi", "नहीं", "no", "inmein se nahi"])
def test_turning_down_a_suggestion_keeps_the_rest(shops, no):
    _, out = talk(shops, "base", "Bill banao: 2 kilo onion, 1 dettl")
    assert names(out) == ["Dettol Soap"]
    _, out = talk(shops, "base", "Bill banao: 2 kilo onion, 1 dettl", no)
    assert not out.get("ui_plan") and "2 x Onion" in out["message"]
    _, out = talk(shops, "base", "Bill banao: 2 kilo onion, 1 dettl", no, "1")
    assert bill(out) == [("Onion", 2, 40)]


def test_a_choice_goes_to_its_own_place(shops):
    _, out = talk(shops, "base", "Bill banao: 2 packet sugar, 3 amul milk, 1 kilo paneer", "1 litre wala", "2")
    assert bill(out) == [("Sugar", 0, 44), ("Amul Milk 1L", 3, 58), ("Paneer", 1, 400)]


def test_nothing_known_opens_nothing(shops):
    form, out = talk(shops, "base", "Bill banao: 2 sabudana, 3 agarbatti")
    assert not form.bill and not out.get("ui_plan") and out["execution_status"] == "needs_clarification"


def test_no_reply_here_writes_to_the_books(shops):
    t = shops("base")
    before = ev.base.row_counts(t.ctx)
    for reply in ("1", "2", "haan", "save karo", "nahi", "confirm"):
        talk(shops, "base", ORDER, reply, "haan", "save karo")
    assert ev.base.row_counts(t.ctx) == before
