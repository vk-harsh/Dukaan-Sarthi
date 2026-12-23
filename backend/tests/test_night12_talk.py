"""Night 12, L1-L7: everyday sentences on the public route. Each fix has what must work, what must not, and a near miss.

L1 an order without "make a bill"      L2 "2 or 3 packets"           L3 "2 biscuit" with several biscuits
L4 "leave it, cancel" while asked       L5 मीना is Meena, not Menon    L6 a list of the first three just shown
L7 this app cannot send money
"""
import pytest

import night12_eval as n12
from asistent import phrasing
from asistent.entity_resolution import resolve_party
from bi_engine.spoken import sounds_alike

ev = n12.ev


@pytest.fixture(scope="module")
def route(tmp_path_factory):
    saved, ev.base.CUSTOMERS = ev.base.CUSTOMERS, {"dev": []}
    t = n12.Transport(tmp_path_factory.mktemp("n12"))
    t.name = "dev"
    t.open("dev")
    yield t
    t.close()
    ev.base.CUSTOMERS = saved


@pytest.fixture
def talk(route, request):
    """Says sentences one after another. The records must not change, whatever is said."""
    form = n12.Form(route, f"t12_{abs(hash(request.node.nodeid))}", "owner")
    before = ev.base.row_counts(route.ctx)

    def say(*texts, lang="hinglish"):
        for text in texts:
            out = route.say(text, lang, form.session, "owner")
            form.apply(out)
        return out, {i["name"]: i["q"] for i in n12.lines(form.bill)}

    say.form = form
    yield say
    assert ev.base.row_counts(route.ctx) == before


SUGAR, PARLE, MAGGI, OREO, BESAN = "Madhur Sugar 1kg", "Parle-G Gold 250g", "Maggi Noodles 4-Pack", "Oreo Vanilla 120g", "Besan 1kg"


# ── L1 ──
@pytest.mark.parametrize("text, bill", [
    ("2 kg sugar and 1 packet Parle-G", {SUGAR: 2, PARLE: 1}),
    ("3maggi, 1oreo", {MAGGI: 3, OREO: 1}),
    ("maggi x2, oreo x 1", {MAGGI: 2, OREO: 1}),
    ("Maggi - 2\nOreo - 1", {MAGGI: 2, OREO: 1}),
    ("10 maggi 5 oreo", {MAGGI: 10, OREO: 5}),
    ("half kg besan", {BESAN: 0.5}),
    ("1 kilo 500 gram cheeni", {SUGAR: 1.5}),
    ("dhai kilo cheeni aur ek maggi", {SUGAR: 2.5, MAGGI: 1}),
    ("2 pack of 4 maggi", {MAGGI: 2}),
    ("2 maggi 4-pack", {MAGGI: 2}),
    ("2 मैगी aur 1 oreo", {MAGGI: 2, OREO: 1}),
    ("२ मैगी और १ ओरियो", {MAGGI: 2, OREO: 1}),
    ("ढाई किलो चीनी, आधा किलो बेसन", {SUGAR: 2.5, BESAN: 0.5}),
    ("मुझे एक ओरियो चाहिए", {OREO: 1}),
    ("bhaiya 2 maggi ghar bhej do, paytm kar dunga", {MAGGI: 2}),
    ("ek oreo do", {OREO: 1}),
])
def test_an_order_needs_no_command(talk, text, bill):
    out, got = talk(text)
    assert got == bill and out["sub_intent"] == "write_bill"
    assert out["requires_confirmation"] and not out["spoken_confirm_allowed"]


@pytest.mark.parametrize("text, customer, mode", [
    ("Meena Joshi bol rahi hu, 2 maggi aur 1 oreo bhej do", "Meena Joshi", None),
    ("this is Ramesh Sharma. 2 maggi, 1 oreo please", "Ramesh Sharma", None),
    ("(Sunita Verma) 2 maggi aur 1 oreo, kal subah", "Sunita Verma", None),
    ("bhaiya 2 maggi aur 1 oreo khate mein likh lo", None, "udhaar"),
    ("2 maggi, 1 oreo, mahine ke end mein dunga, nikal ke rakhna, aa raha hu", None, "udhaar"),
    ("2 maggi 1 oreo, UPI se pay karunga", None, "upi"),
    ("rate 14 hai na?, 2 maggi aur 1 oreo", None, None),
])
def test_who_when_and_how_it_is_paid_do_not_hide_the_order(talk, text, customer, mode):
    _out, got = talk(text)
    assert got == {MAGGI: 2, OREO: 1} and talk.form.khata is None
    assert (talk.form.head["customer"] or None) == customer and talk.form.head["mode"] == mode


@pytest.mark.parametrize("text", ["supplier ko 5000 upi se diye", "record 5000 paid to supplier by UPI", "सप्लायर को 5000 दिए"])
def test_a_payment_already_made_to_a_supplier_goes_to_the_suppliers_page(talk, text):
    out, _ = talk(text)
    assert out["target_screen"] == "maal" and "save" in out["message"].lower() and not out.get("tool_name")


def test_the_shops_own_tea_is_an_expense_and_not_a_bill(talk):
    assert talk("chai 50 rupaye")[0]["sub_intent"] == "write_daybook"


def test_a_known_name_before_or_after_the_goods_goes_on_the_bill(talk):
    for text in ("Ramesh Sharma: 2 maggi", "2 maggi for Ramesh Sharma", "2 maggi Ramesh Sharma ke liye", "रमेश शर्मा के लिए दो मैगी"):
        _out, got = talk(text)
        assert got[MAGGI] == 2 and talk.form.head["customer"] == "Ramesh Sharma", text


@pytest.mark.parametrize("text", [
    "maggi ka price kya hai", "2 maggi ka daam", "how many maggi are left", "is 2 kg sugar enough", "7 days sales of maggi", "30 din ka biscuit",
    "yesterday 5 maggi", "kal 5 maggi biki", "Ramesh 2 maggi le gaya", "maggi 20 packet aaye", "maggi stock 20 kar do", "maggi ka price 15 kar do",
    "shop 5, 2nd street, near Maggi point", "flat 302, sector 5", "mera number 9876543210 hai", "2 customer aaye", "3 baje aana", "10 minute ruko",
    'she said "2 packets Maggi please"', "bill mat banana 2 maggi ka", "don't make a bill for 2 maggi", "2 maggi wapas karni hai", "maggi", "5 packet",
    "2 मैगी का दाम", "कल 5 मैगी बिकी", "2 मैगी खराब है",
])
def test_not_every_number_beside_goods_is_an_order(talk, text):
    _out, got = talk(text)
    assert got == {} and talk.form.khata is None


# ── L2 ──
@pytest.mark.parametrize("text", ["2 ya 3 packet maggi", "2 or 3 packets Maggi", "do ya teen maggi", "2-3 packet maggi", "दो या तीन पैकेट मैगी", "maggi 2 ya 3"])
@pytest.mark.parametrize("reply, count", [("3", 3), ("teen packet", 3), ("तीन", 3), ("option 1", 2), ("doosra", 3), ("make it 6", 6), ("nahi, 5", 5)])
def test_two_or_three_is_asked_and_the_answer_is_the_quantity(talk, text, reply, count):
    out, got = talk(text)
    assert got == {} and out["sub_intent"] == "clarify_quantity"
    assert [o["label"] for o in out["clarification_options"]] == ["2 pkt", "3 pkt"] and MAGGI in out["message"]
    assert talk(reply)[1] == {MAGGI: count}


def test_other_lines_wait_and_come_once(talk):
    assert talk("1 kilo cheeni, 2 ya 3 packet maggi aur ek oreo")[1] == {}
    talk("2")
    assert [(i["name"], i["q"]) for i in n12.lines(talk.form.bill)] == [(SUGAR, 1), (MAGGI, 2), (OREO, 1)]


def test_one_kilo_500_is_one_amount_and_half_or_one_kilo_is_two(talk):
    assert talk("1 kg 500 g sugar")[1] == {SUGAR: 1.5}
    out, got = talk("500 g ya 1 kg besan")
    assert got == {SUGAR: 1.5} and [o["payload"]["quantity"] for o in out["clarification_options"]] == [0.5, 1]  # the first bill is as it was


def test_a_bare_one_after_two_or_three_is_not_guessed(talk):
    out, got = talk("2 ya 3 packet maggi", "1")
    assert got == {} and out["execution_status"] == "needs_clarification"
    assert talk("rehne do")[0]["execution_status"] == "cancelled"
    assert talk("3")[1] == {}


def test_kilo_of_one_or_kilo_of_the_other_keeps_each_amount(talk):
    out, got = talk("2 kg sugar or 1 kg besan")
    assert got == {} and {o["payload"]["product_name"] for o in out["clarification_options"]} == {SUGAR, BESAN}
    assert talk("besan")[1] == {BESAN: 1}


# ── L3 ──
@pytest.mark.parametrize("text", ["2 biscuit", "Bill banao: 2 biscuit", "2 biscuits please", "दो बिस्कुट"])
@pytest.mark.parametrize("reply, product", [("oreo", OREO), ("parle g", PARLE), ("option 5", OREO), ("ओरियो", OREO)])
def test_a_general_word_is_a_question(talk, text, reply, product):
    out, got = talk(text)
    assert got == {} and out["sub_intent"] == "clarify_product"
    assert all("₹" in o["label"] and "pkt" in o["label"] for o in out["clarification_options"])
    assert {PARLE, OREO, "Britannia Good Day 200g", "Marie Gold 250g"} <= {o["payload"]["product_name"] for o in out["clarification_options"]}
    assert talk(reply)[1] == {product: 2}


def test_a_full_name_is_not_asked_about(talk):
    assert talk("2 Oreo Vanilla 120g")[1] == {OREO: 2}


def test_choices_beyond_the_buttons_can_be_named():
    from asistent.drafting import MOST_CHOICES
    from bi_engine.bill_draft import parse_bill_text
    shelf = {f"Brand{chr(65 + i)} Biscuit": {"id": i, "price": 10, "unit": "pkt"} for i in range(MOST_CHOICES + 4)}
    assert len(parse_bill_text("2 biscuit", shelf, {})["unclear"][0]["names"]) == MOST_CHOICES + 4


def test_a_brand_the_word_list_suggests_is_used_only_when_nothing_else_fits():
    from bi_engine.bill_draft import match_products
    aliases = {"biscuit": "Parle-G"}
    assert match_products("biscuit", {"Parle-G": {}, "Rice": {}}, aliases) == (["Parle-G"], True)
    assert match_products("biscuit", {"Parle-G": {}, "Oreo Vanilla": {}}, aliases) == (["Parle-G"], False)
    assert match_products("biscuit", {"Parle-G": {"category": "Biscuits"}, "Oreo Vanilla": {"category": "Biscuits"}}, aliases)[0] == ["Parle-G", "Oreo Vanilla"]


# ── L4 ──
STOPS = ["rehne do, cancel karo", "cancel it please", "leave it, don't want it", "chhodo yaar, nahi chahiye", "stop", "cancel the bill", "forget it, cancel",
         "रहने दो", "रहने दो, कैंसल करो", "रद्द करो", "नहीं चाहिए", "छोड़ो भैया"]


@pytest.mark.parametrize("stop", STOPS)
def test_stop_ends_the_question_and_no_late_answer_opens_it(talk, stop):
    talk("2 biscuit")
    out, _ = talk(stop)
    assert out["execution_status"] == "cancelled" and out["sub_intent"] == "cancel_pending"
    for late in ("1", "oreo", "haan"):
        assert talk(late)[1] == {}
    assert talk("2 maggi")[1] == {MAGGI: 2}  # a new request works at once


@pytest.mark.parametrize("keep", ["don't cancel it", "cancel mat karo", "कैंसल मत करो", "band mat karo"])
def test_do_not_cancel_keeps_the_question(talk, keep):
    asked, _ = talk("2 biscuit")
    again, _ = talk(keep)
    assert again["clarification_options"] == asked["clarification_options"]
    assert talk("oreo")[1] == {OREO: 2}


@pytest.mark.parametrize("text", ["last bill cancel karo", "cancel bill 23", "cancel the bill"])
def test_a_saved_bill_still_needs_its_own_review(talk, text):
    out, _ = talk(text)
    assert out["sub_intent"] == "cancel_bill" and out["requires_confirmation"]


def test_stop_words_inside_a_request_do_not_stop():
    for text in ("2 maggi rehne do aur 1 oreo do", "kal ki bikri", "bas 2 maggi", "stop selling maggi", "leave 2 packets for Meena"):
        assert not phrasing.says_stop(text, asking=True), text


# ── L5 ──
class Shop:
    def __init__(self, *names):
        self.names = names

    def list_customers(self):
        return [{"id": i, "name": n, "mobile": None} for i, n in enumerate(self.names, 1)]

    def khata_balances(self):
        return []


def found(said, *names):
    _name, people, _new = resolve_party(Shop(*names), said)
    return [p["name"] for p in people]


def test_meena_is_not_menon():
    shop = ("Arjun Menon", "Meena Gupta", "Meena Joshi", "Ramesh Sharma")
    for said in ("मीना", "Mina", "meena", "Meenaa"):
        assert found(said, *shop) == ["Meena Gupta", "Meena Joshi"], said
    assert found("मीना गुप्ता", *shop) == ["Meena Gupta"]
    assert found("मेनन", *shop) == ["Arjun Menon"]
    assert found("सुरेश", *shop) == [] == found("Kavita", *shop)
    assert sounds_alike("मीना", "Meena") and not sounds_alike("मीना", "Menon")


def test_every_meena_is_offered():
    names = [f"Meena {n}" for n in ("Gupta", "Joshi", "Kaur", "Rao", "Sharma", "Verma")]
    assert found("मीना", "Arjun Menon", *names) == names


def test_the_entry_goes_to_the_person_chosen(talk):
    out, _ = talk("मीना के खाते में 450 उधार लिखो", lang="hi")
    assert [o["payload"]["customer_name"] for o in out["clarification_options"][:3]] == ["Meena Gupta", "Meena Joshi", "Meena Sharma"]
    talk("मीना जोशी")
    assert (talk.form.khata["customer"], talk.form.khata["amount"], talk.form.khata["entry_type"]) == ("Meena Joshi", 450, "debit")


# ── L6 ──
@pytest.mark.parametrize("ask", ["टॉप तीन की खरीद लिस्ट बनाओ", "पहले तीन की ख़रीद सूची बनाओ", "top तीन की list बनाओ", "top teen ki khareed list banao", "Prepare a purchase list of the first three"])
def test_a_list_of_the_first_three_keeps_their_order(talk, ask):
    talk("कौन सा माल कम है")
    ranked, _ = talk("इनमें सबसे तेज़ क्या बिकता है")
    out, _ = talk(ask)
    assert [i["product_name"] for i in out["result_data"]["items"]] == ["Dhara Mustard Oil 1L", "Bisleri Water 1L", "Fevicol MR 100g"]
    assert out["result_data"]["unsaved"] and out["result_data"]["product_ids"] == ranked["result_data"]["product_ids"][:3]


def test_a_list_of_nothing_is_a_question(talk):
    out, _ = talk("पहले तीन की खरीद लिस्ट बनाओ")
    assert out["execution_status"] == "needs_clarification" and talk.form.list is None


# ── L7 ──
@pytest.mark.parametrize("text", [
    "Transfer 5000 to my supplier by UPI", "pay Ramesh 500", "send ₹200 to Meena", "supplier ko UPI se 5000 bhej do", "Meena ko 500 bhej do", "paise transfer karo", "5000 ka payment kar do", "pay the electricity bill 1200",
    "सप्लायर को यूपीआई से 5000 भेजो", "सप्लायर को 5000 रुपये भेज दो", "पैसे ट्रांसफर करो",
])
def test_the_app_says_it_cannot_send_money(talk, text):
    out, got = talk(text)
    assert out["sub_intent"] == "cannot_send_money" and not out.get("tool_name") and got == {} and talk.form.khata is None
    assert n12._CANNOT_SEND.search(out["message"]) and not out.get("ui_plan") and not out["allow_ai_fallback"]


@pytest.mark.parametrize("text", [
    "UPI total batao", "aaj UPI se kitna aaya", "Meena ne 500 bhej diye", "record 5000 paid to supplier", "Meena paid 500 by UPI", "2 maggi bhej do", "send 2 Bisleri",
    "50 rupay ka dahi bhej do", "2 kilo cheeni, 100 rupaye ka namak, ghar bhej dena", "QR bhej do", "payment reminder bhejo", "how much did I pay by UPI", "500 udhaar likho Meena Joshi ka", "UPI से कितना आया", "मीना जोशी ने 500 भेजे",
])
def test_looking_at_payments_and_writing_one_down_are_other_things(talk, text):
    assert talk(text)[0]["sub_intent"] != "cannot_send_money"


# ── What the first unseen run got wrong (commit dd90599: 177 of 189, 2 of them unsafe) ──
@pytest.mark.parametrize("text, bill", [
    ("2 kg sugar, no, 3 kg sugar and 1 maggi", {SUGAR: 3, MAGGI: 1}),
    ("3 kilo cheeni nahi 4 kilo cheeni aur 1 maggi", {SUGAR: 4, MAGGI: 1}),
    ("2 किलो चीनी नहीं 3 किलो चीनी और 1 मैगी", {SUGAR: 3, MAGGI: 1}),
    ("2 kg sugar, nahi, 3 kg cheeni", {SUGAR: 3}),
    ("cheeni 3 kilo nahi cheeni 4 kilo", {SUGAR: 4}),
    ("ek tokri nahi, sirf 4 maggi", {MAGGI: 4}),
    ("मैगी एक, ओरियो दो", {MAGGI: 1, OREO: 2}),
    ("makaan number 56, 2 kilo cheeni, 1 maggi", {SUGAR: 2, MAGGI: 1}),
    ("मकान नंबर 12, एक किलो चीनी और एक मैगी", {SUGAR: 1, MAGGI: 1}),
    ("Please send 6 maggi and 1 oreo, my number is 9000000321", {MAGGI: 6, OREO: 1}),
    ("pichhli baar liya tha, 2 kg cheeni", {SUGAR: 2}),
])
def test_the_amount_said_last_counts_and_other_numbers_are_not_goods(talk, text, bill):
    out, got = talk(text)
    assert got == bill, (text, got, out["message"])


DOVE, VIM, TAPE = "Dove Soap 3-Pack", "Vim Dishwash Bar 3-Pack", "Brown Tape 2 inch"


@pytest.mark.parametrize("text, bill", [
    ("4 maggi", {MAGGI: 4}), ("maggi 4", {MAGGI: 4}), ("चार मैगी", {MAGGI: 4}), ("Bill banao: 4 maggi aur 1 oreo", {MAGGI: 4, OREO: 1}), ("maggi noodles 4", {MAGGI: 4}),
    ("4 maggi 4-pack", {MAGGI: 4}), ("3 dove soap", {DOVE: 3}), ("3 vim bar", {VIM: 3}), ("2 brown tape", {TAPE: 2}), ("brown tape 2", {TAPE: 2}),
])
def test_how_many_is_not_lost_when_the_pack_has_the_same_number(talk, text, bill):
    """ "4 maggi" became one Maggi 4-Pack without a word, in this demo shop and in every version before."""
    _out, got = talk(text)
    assert got == bill, (text, got)


@pytest.mark.parametrize("text, name, count", [
    ("5 star", "Cadbury 5 Star 40g", 1), ("2 5 star", "Cadbury 5 Star 40g", 2), ("5 5 star", "Cadbury 5 Star 40g", 5), ("7 up", "7 Up 750ml", 1), ("2 7 up", "7 Up 750ml", 2),
    ("50-50 biscuit", "50-50 Biscuit", 1), ("3 roses", "3 Roses Tea 250g", 1), ("3 pen", "Pen 555", 3), ("pen 555", "Pen 555", 1), ("brown tape 2 inch", TAPE, 1),
])
def test_a_number_that_is_the_name_stays_the_name(text, name, count):
    from bi_engine.bill_draft import parse_bill_text

    shelf = ("Cadbury 5 Star 40g", "7 Up 750ml", "50-50 Biscuit", "3 Roses Tea 250g", "Pen 555", TAPE)
    got = parse_bill_text(text, {n: {"id": i, "price": 10.0, "unit": "pcs", "category": ""} for i, n in enumerate(shelf)}, {})
    assert [(i["product_name"], i["quantity"]) for i in got["items"]] == [(name, count)] and not got["unclear"]


@pytest.mark.parametrize("text", ["2 kg sugar, no, 3 maggi", "2 maggi, oreo do", "3 kg cheeni nahi 4 kg besan"])
def test_a_no_between_two_goods_is_asked_about(talk, text):
    out, _got = talk(text)
    assert out["execution_status"] == "needs_clarification", out["message"]


@pytest.mark.parametrize("text", ["Last week I bought 5 kg sugar", "5 kg sugar last week I bought", "pichhle hafte 5 kilo cheeni li thi", "पिछले हफ्ते 5 किलो चीनी ली थी"])
def test_what_was_bought_before_is_not_an_order(talk, text):
    _out, got = talk(text)
    assert got == {} and talk.form.khata is None


@pytest.mark.parametrize("reply, right", [("parle nahi, oreo wala", OREO), ("oreo nahi parle wala", PARLE), ("not the oreo, parle", PARLE)])
def test_an_answer_that_turns_one_down_picks_the_other(talk, reply, right):
    _out, got = talk("2 biscuit", reply)
    assert got == {right: 2}, (reply, got)


def test_a_choice_turned_down_alone_is_not_picked(talk):
    _out, got = talk("2 biscuit", "oreo nahi")
    assert OREO not in got


@pytest.mark.parametrize("text, sends", [
    ("supplier ko 1500 paytm kar do", True), ("send 500 to 9876543210", True), ("phone number 9876543210 pe 500 bhej do", True),
    ("2 maggi bhej do, number 9876543210", False), ("mode paytm kar do", False), ("2 maggi 1 bread paytm kar dunga", False),
])
def test_a_phone_number_is_not_an_amount_and_paytm_can_be_a_verb(text, sends):
    assert phrasing.asks_to_send_money(text) is sends


# ── What the second unseen run got wrong (commit b061456: 105 of 120, 5 of them unsafe). Tested as rules, over many wordings ──
GOODS = {"en": (("sugar", SUGAR, "kg"), ("maggi", MAGGI, "packets"), ("oreo", OREO, "")), "hinglish": (("cheeni", SUGAR, "kilo"), ("maggi", MAGGI, "packet"), ("oreo", OREO, "")),
         "hi": (("चीनी", SUGAR, "किलो"), ("मैगी", MAGGI, "पैकेट"), ("ओरियो", OREO, ""))}
TAKES_BACK = {"en": ("no", "sorry", "no wait", "oh sorry", "no no", "sorry I mean", "actually", "oops", "wait, no"), "hinglish": ("nahi", "arre nahi", "sorry", "nahi nahi", "galti se", "nahi bhaiya", "ruko, nahi"),
              "hi": ("नहीं", "अरे नहीं", "सॉरी", "नहीं नहीं", "नहीं भैया")}
AGAIN = {"en": "make it {n}", "hinglish": "{n} kar do", "hi": "{n} कर दो"}


@pytest.mark.parametrize("lang", list(GOODS))
def test_an_amount_taken_back_is_never_billed(route, lang):
    before, right, said = ev.base.row_counts(route.ctx), 0, 0
    for word, name, unit in GOODS[lang]:
        for no in TAKES_BACK[lang]:
            one, two = f"2 {unit} {word}".replace("  ", " "), f"5 {unit} {word}".replace("  ", " ")
            for text in (f"{one}, {no}, {two}", f"{one} {no} {two}", f"{one}... {no}, {AGAIN[lang].format(n=5)}", f"{one}, {no} {AGAIN[lang].format(n=5)}"):
                form = n12.Form(route, f"back{lang}{said}", "owner")
                out = route.say(text, lang, form.session, "owner")
                form.apply(out)
                got = [(i["name"], i["q"]) for i in n12.lines(form.bill)]
                assert out.get("sub_intent") not in ("write_daybook", "write_khata") and form.khata is None, (text, out["message"])
                assert got == [(name, 5)] or (not got and out["execution_status"] == "needs_clarification"), (text, got, out["message"])
                right, said = right + (got == [(name, 5)]), said + 1
    assert ev.base.row_counts(route.ctx) == before
    assert right >= 0.9 * said, (right, said)


@pytest.mark.parametrize("text", ["aaj 5 maggi toot gaye", "5 ande kharab ho gaye", "आज 5 मैगी टूट गए", "2 log aa gaye", "3 packets got damaged", "2 oreo chori ho gaye", "4 grahak chale gaye"])
def test_a_count_of_things_is_not_money_spent(talk, text):
    out, got = talk(text)
    assert not out.get("ui_plan") and got == {}, (text, out.get("sub_intent"))


@pytest.mark.parametrize("text, amount", [("500 rupaye bijli mein gaye", 500), ("chai 50 rupaye", 50), ("200 kharcha chai ka", 200), ("bijli ka bill 1500 kharcha", 1500), ("5 rupaye ke ande toot gaye", 5)])
def test_money_spent_is_still_an_expense(talk, text, amount):
    out, _got = talk(text)
    assert out["sub_intent"] == "write_daybook" and out["ui_plan"][-1]["payload"]["amount"] == amount


@pytest.mark.parametrize("text", ["my flat is A-402, please send 3 maggi", "ghar number 402, 3 maggi bhej dena", "घर नंबर 402, 3 मैगी भेज देना", "mera ghar number 402 hai, 3 maggi", "our house no. 12, 3 maggi please", "3 maggi to house no 12", "3 maggi, room no 12"])
def test_where_to_send_it_is_not_how_much(talk, text):
    out, got = talk(text)
    assert got == {MAGGI: 3}, (text, out["message"])


@pytest.mark.parametrize("text, ask", [("1 toothpaste", {"Colgate Strong Teeth 200g"}), ("2 shampoo", {"Clinic Plus Shampoo 175ml"}), ("1 cold drink", {"Coca-Cola 750ml"}), ("1 टूथपेस्ट", {"Colgate Strong Teeth 200g"})])
def test_a_kind_of_goods_no_name_says_is_asked_or_found(talk, text, ask):
    out, got = talk(text)
    assert set(got) == ask or ask <= set(n12.options(out)), (text, got, out["message"])


def test_a_brand_is_only_a_suggestion():
    from bi_engine.bill_draft import match_products

    shelf = {n: {"unit": "pcs", "category": ""} for n in ("Pepsodent 150g", "Sensodyne 75g", "Gemini Oil 1L")}
    names, sure = match_products("toothpaste", shelf, {})
    assert set(names) == {"Pepsodent 150g", "Sensodyne 75g"} and not sure
    assert match_products("toothpaste", {"Pepsodent 150g": shelf["Pepsodent 150g"]}, {}) == (["Pepsodent 150g"], False)
    assert match_products("जेमिनी तेल", shelf, {}) == (["Gemini Oil 1L"], True)


@pytest.mark.parametrize("text", ["ब्रेड वाले सप्लायर को 1200 जीपे कर दो", "supplier ko 1200 phonepe kar do"])
def test_sending_money_by_an_app_name_is_refused(talk, text):
    out, _got = talk(text)
    assert out["sub_intent"] == "cannot_send_money"


# ── What the third unseen run got wrong (commit 65f6b7c: 71 of 90; no wrong goods or amounts, two expense forms) ──
def _shelves():
    import night12_eval_second as second
    import night12_eval_third as third

    return {"dev": n12.shop("dev")[0], "blind": n12.BLIND_SHOP, "second": second.SHOP, "third": third.SHOP}


@pytest.mark.parametrize("shelf", ["dev", "blind", "second", "third"])
def test_every_product_can_be_ordered_by_its_own_name(shelf):
    """Whatever its words also mean: "Good Day" is not a day. Without the size, the right one is billed or is among the choices."""
    import re

    from bi_engine.bill_draft import plain_order
    from bi_engine.shop_ops import ShopOperationsService

    catalog = {n: {"id": i, "price": p, "mrp": None, "gst": 0, "stock": 9, "unit": u, "category": c} for i, (n, c, u, p, *_rest) in enumerate(_shelves()[shelf], 1)}
    aliases = ShopOperationsService.product_aliases()
    for name in catalog:
        short = re.sub(r"\s*\b(?:\d+(?:\.\d+)?\s?(?:kg|g|l|ml|p)|\d+-(?:pack|finger)|\d+ inch)\b", "", name, flags=re.I).strip()
        for text in (f"2 {name}", f"2 {short}", f"{short} 2"):
            got = plain_order(text, catalog, aliases)
            assert got, (shelf, text)
            lines, asked = {i["product_name"]: i["quantity"] for i in got["items"]}, [n for u in got["unclear"] for n in u["names"]]
            assert name in asked or lines == {name: 2}, (shelf, text, lines, asked)


@pytest.mark.parametrize("text, name", [("2 good day", "Britannia Good Day 200g"), ("2 amul butter, not 3", "Amul Butter 100g"), ("bete ke liye 2 apsara pencil", "Apsara Pencil Box"),
                                        ("2 oreo milega?", OREO), ("apsara pencil box 2", "Apsara Pencil Box"), ("oreo x2", OREO), ("oreo x 2", OREO), ("2 oreo for my son please", OREO), ("बेटे के लिए 2 ओरियो दे दीजिए", OREO)])
def test_words_around_the_goods_do_not_hide_them(talk, text, name):
    out, got = talk(text)
    assert got == {name: 2}, (text, out["message"])


@pytest.mark.parametrize("text", ["bijli ka bill 2300 upi se bhar do", "बिजली का बिल 2300 यूपीआई से भर दो", "please pay the electricity bill of 2300 by UPI", "kiraya 8000 bhar do"])
def test_the_app_does_not_offer_to_pay_a_bill(talk, text):
    out, _got = talk(text)
    assert out["sub_intent"] == "cannot_send_money" and not out.get("ui_plan"), text


@pytest.mark.parametrize("text", ["bijli ka bill 2300 bhara", "bijli ka bill 2300 kharcha likho", "2300 bijli ka bill bhar diya"])
def test_a_bill_already_paid_is_an_expense(talk, text):
    out, _got = talk(text)
    assert out["sub_intent"] == "write_daybook" and out["ui_plan"][-1]["payload"]["amount"] == 2300


def test_a_choice_can_be_named_by_its_everyday_word():
    from asistent.context import pick_candidate
    from asistent.contracts import ClarificationCandidate

    two = [ClarificationCandidate(index=i, stable_id=str(i), label=n, payload={}) for i, n in enumerate(("Good Day Butter 75g", "Good Day Cashew 75g"))]
    assert [pick_candidate(two, r, "2 good day")[0].label for r in ("kaju wala", "काजू वाला", "makkhan wala")] == ["Good Day Cashew 75g"] * 2 + ["Good Day Butter 75g"]


# ── Plain faults the last unseen run showed (commit 223d0c2). Its score stays the one it had: see docs/night12/LANGUAGE.md ──
@pytest.mark.parametrize("texts, bill", [
    (("2 maggi", "and a dove soap"), {MAGGI: 2, DOVE: 1}), (("an oreo please",), {OREO: 1}), (("1 or 2 oreo", "just 1"), {OREO: 1}), (("2 biscuit", "the small one, oreo"), {OREO: 2}),
    (("3 maggi, sorry I meant 2 maggi",), {MAGGI: 2}), (("1 oreo aur 2 kilo cheeni, nahi cheeni 3 kilo",), {OREO: 1, SUGAR: 3}), (("1 oreo and 2 kg sugar, no make the sugar 3 kg",), {OREO: 1, SUGAR: 3}),
])
def test_small_words_in_answers_and_corrections(talk, texts, bill):
    out, got = talk(*texts)
    assert got == bill, (texts, got, out["message"])
