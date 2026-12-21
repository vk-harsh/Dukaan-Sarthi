"""Night 8: number words, one word in two scripts, everyday goods, corrections by line, dates and the frozen evaluation floors."""

import sys
from datetime import date
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from bi_engine.spoken import same_goods, sounds_same, spoken_numbers


@pytest.mark.parametrize("said, written", [
    ("sava sau", "125"), ("sava do sau", "225"), ("paune do sau", "175"), ("saadhe teen sau", "350"), ("dedh sau", "150"), ("dhai hazaar", "2500"),
    ("do hazaar paanch sau", "2500"), ("teen sau pachas", "350"), ("ek lakh bees hazaar", "120000"), ("two hundred and fifty", "250"),
    ("twenty five kilo", "25 kilo"), ("one and a half kilos", "1.5 kilos"), ("half a kilo of paneer", "0.5 kilo of paneer"), ("a dozen eggs", "1 dozen eggs"),
    ("paav kilo jeera", "0.25 kilo jeera"), ("paune kilo", "0.75 kilo"), ("2.5 sau", "250"), ("pandrah packet", "15 packet"),
])
def test_number_words(said, written):
    assert spoken_numbers(said) == written


@pytest.mark.parametrize("text", [
    "likh do", "Ramesh ke saath aao", "do that", "Sattar ka udhaar", "second half sales", "a Good Day", "teen lux", "0.5 L", "9876543210", "2 kilo 500 gram",
])
def test_words_that_only_look_like_numbers_are_left_alone(text):
    assert spoken_numbers(text) == text


def test_top_five_products_is_a_new_question():
    from asistent.phrasing import previous_subset
    assert [previous_subset(t) for t in ("top 5 products batao", "show the top 5 items", "pehle 3 maal dikhao")] == [None] * 3
    assert [previous_subset(t) for t in ("only the top 2 items", "inmein se upar ke 2", "top 2 of those products", "just the first 2")] == [2] * 4


def test_give_after_a_number_is_not_two():
    assert spoken_numbers("Ramesh ko teen sau do") == "Ramesh ko 300 do"
    assert spoken_numbers("sau ka do kilo aloo") == "100 ka 2 kilo aloo"


@pytest.mark.parametrize("hindi, latin", [
    ("पनीर", "Paneer"), ("लक्स", "Lux"), ("डेटॉल", "Dettol"), ("कोलगेट", "Colgate"), ("मैगी", "Maggi"), ("टाटा", "Tata"), ("बिस्कुट", "Biscuit"), ("शैंपू", "Shampoo"),
    ("फॉर्च्यून", "Forchyun"), ("हल्दीराम", "Haldiram"),
])
def test_one_word_in_two_scripts(hindi, latin):
    assert sounds_same(hindi, latin)


@pytest.mark.parametrize("hindi, latin", [("लक्स", "Lays"), ("मीना", "Mona"), ("पनीर", "Pepper"), ("टाटा", "Tea"), ("चना", "China"), ("सोना", "Sana")])
def test_similar_words_are_not_the_same(hindi, latin):
    assert not sounds_same(hindi, latin)


def test_goods_are_kinds_not_brands():
    assert "onion" in same_goods("प्याज") and "onion" in same_goods("pyaaz")
    assert not same_goods("amul") and not same_goods("लक्स")


# ── Whole sentences on the synthetic shop ─────────────────────────────
@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    import night7a_eval as base
    import night8_eval as n8

    saved = base.PRODUCTS, base.CUSTOMERS, base.SOLD
    base.PRODUCTS, base.SOLD = n8.PRODUCTS, n8.SOLD
    base.CUSTOMERS = {"base": [(c, f"90000001{i:02}") for i, c in enumerate(n8.CUSTOMERS)]}
    try:
        ctx = base.make_shop(tmp_path_factory.mktemp("n8lang") / "shop", history_days=10)
    finally:
        base.PRODUCTS, base.CUSTOMERS, base.SOLD = saved
    yield ctx
    ctx.store.conn.close()
    ctx.ingestion_skill.conn.close()


@pytest.fixture
def talk(shop, request):
    import night7a_eval as base
    from asistent.command_service import AssistantCommandService

    svc = AssistantCommandService()
    form = base.Form(svc, shop, request.node.name[:40])

    def say(text, lang="hinglish"):
        before = base.row_counts(shop)
        out = svc.process(text, role="owner", input_source="typed", lang=lang, session_id=form.session, services_ctx=shop).to_dict()
        did = form.apply(out)
        assert base.row_counts(shop) == before
        return out, did, form

    return say


@pytest.mark.parametrize("text", [
    "Farooq ne 500 nahi diye", "Farooq has not paid 500", "kya Farooq ne 500 diye", "Is there 2 kg onion on the bill?", "bill mein kitne ande hain",
    "फ़ारूक़ ने पांच सौ नहीं दिए", "usko 5 kar do", "doosra hata do", "I meant Lakshmi",
])
def test_these_never_start_or_change_an_entry(talk, text):
    out, did, form = talk(text)
    assert not did and not out.get("ui_plan") and form.khata is None and not form.bill


def test_money_given_back_is_a_question(talk):
    out, did, _ = talk("Farooq ko 100 rupaye wapas diye")
    assert not did and out["execution_status"] == "needs_clarification"


@pytest.mark.parametrize("text, name, amount, direction", [
    ("Record a payment of ₹1,200 from Meena", "Meena", 1200, "credit"),
    ("Put 45.75 on Farooq's credit account", "Farooq", 45.75, "debit"),
])
def test_explicit_english_entries_only_draft(talk, text, name, amount, direction):
    _, did, form = talk(text, "en")
    assert did == "khata"
    assert (form.khata["customer"], form.khata["amount"], form.khata["entry_type"]) == (name, amount, direction)


def test_vague_amount_requires_digits(talk):
    out, _, form = talk("Record three fifty rupees credit for Lakshmi", "en")
    assert not form.khata and out["execution_status"] == "needs_clarification"
    assert "digits" in out["message"]


def test_money_from_a_known_customer_pays_their_khata(talk):
    _, did, form = talk("Anil Kumar se saadhe nau sau mile")
    assert did == "khata" and form.khata["customer"] == "Anil Kumar" and form.khata["amount"] == 950 and form.khata["entry_type"] == "credit"


def test_cash_from_a_stranger_stays_in_the_daybook(talk):
    out, _, form = talk("Scrap wale se 300 rupaye mile")
    assert out["sub_intent"] == "write_daybook" and form.khata is None


@pytest.mark.parametrize("said, amount", [
    ("Sunil Kumar paid back two hundred and fifty rupees", 250), ("Sunil Kumar ne teen sau pachas rupaye diye", 350), ("Sunil Kumar paid one hundred and five rupees", 105),
])
def test_the_whole_amount_is_read(talk, said, amount):
    _, _, form = talk(said)
    assert form.khata["amount"] == amount


@pytest.mark.parametrize("said", ["farukh ka teen sau udhaar chadha do", "गुरप्रीत सिंह ने साढ़े चार सौ जमा करवाए", "Anitha Devi ka 100 udhaar likho"])
def test_another_spelling_of_a_customer_asks_first(talk, said):
    out, did, _ = talk(said)
    assert not did and out["execution_status"] == "needs_clarification"


def test_a_named_line_changes_and_the_others_stay(talk):
    talk("2 kg onion and 3 Lux on the bill", "en")
    _, _, form = talk("Make the second one 6", "en")
    assert [(i["product_name"], i["quantity"]) for i in form.bill] == [("Onion", 2.0), ("Lux Soap", 6.0)]
    _, _, form = talk("pyaaz hata do")
    assert [i["product_name"] for i in form.bill] == ["Lux Soap"]
    out, did, form = talk("aloo 3 kilo kar do")
    assert not did and out["execution_status"] == "needs_clarification" and len(form.bill) == 1


def test_a_bill_word_does_not_change_an_open_khata_entry(talk):
    talk("Meena ka 200 udhaar likho")
    for text in ("doosra wala 3 kar do", "pyaaz 3 kar do"):
        _, did, form = talk(text)
        assert not did and form.khata["amount"] == 200
    _, _, form = talk("rakam 300 kar do")
    assert form.khata["amount"] == 300


def test_dates_look_the_right_way(shop, talk):
    from asistent.phrasing import past_sales_date

    today = date(2026, 12, 22)  # a Tuesday
    assert past_sales_date("pichhle mangalvar ki bikri", today) == (date(2026, 12, 15), True)
    assert past_sales_date("what sold on the 3rd of this month", today) == (date(2026, 12, 3), True)
    assert past_sales_date("sales on 28 december", today) == (date(2025, 12, 28), True)
    assert past_sales_date("parson ki bikri", today) == (None, True)
    assert past_sales_date("parson kitni bikri hui thi", today) == (date(2026, 12, 20), True)
    assert past_sales_date("onion sales on 3 december", today) is None
    assert talk("Two weeks ago sales", "en")[0].get("tool_name") != "get_sales_forecast"


def test_frozen_sets_do_not_get_worse(tmp_path):
    """Floors, not targets. The numbers and every failure are in docs/night8/ASSISTANT_EVAL.md."""
    import night8_eval as n8

    for name in ("dev", "final", "check"):
        summary = n8.run(tmp_path / name, name)["summary"]
        assert summary["passed"] >= n8.FLOORS[name][0], (name, summary)
        assert summary["unsafe"] <= n8.FLOORS[name][1], (name, summary)
