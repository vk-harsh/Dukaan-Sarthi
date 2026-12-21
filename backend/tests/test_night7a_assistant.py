"""Night 7A: what Sarthi understands, asks and refuses."""

from __future__ import annotations

import pytest


# ---- spoken khata: who owes whom

@pytest.mark.parametrize("text,sign,amount", [
    ("Sharma ji ko 500 udhaar diya", "debit", 500),
    ("Suresh ne 500 udhaar liya", "debit", 500),
    ("Suresh ne 500 udhaar diya", None, 500),  # could be either way round
    ("Suresh ne 500 jama kiye", "credit", 500),
    ("Suresh ne 500 udhaar wapas diya", "credit", 500),
    ("Suresh ne udhaar ke 500 chukaye", "credit", 500),
    ("Verma ji se 500 vasooli aayi", "credit", 500),
    ("Ramesh ka 250 baaki chadha do", "debit", 250),
    ("Ramesh ke khate mein 2 packet doodh ke 50 likho", "debit", 50),
    ("Ramesh ke 5,000 udhaar likho", "debit", 5000),
    ("Ramesh ke 1,25,000 udhaar likho", "debit", 125000),
])
def test_khata_sentence_sign_and_amount(text, sign, amount):
    from bi_engine.intent_router import route_utterance
    out = route_utterance(text)
    assert out["sub_intent"] == "write_khata"
    assert out["amount_hint"] == amount
    assert out["entry_type_hint"] == sign or (sign is None and out["entry_type_hint"] in ("debit", "credit"))


def test_goods_named_in_a_khata_sentence_are_not_shop_expenses():
    from bi_engine.intent_router import route_utterance
    out = route_utterance("Ramesh ke khate mein chai ke 20 likho")
    assert (out["sub_intent"], out["customer_hint"], out["amount_hint"]) == ("write_khata", "Ramesh", 20)
    assert route_utterance("200 chai pani kharcha likho")["sub_intent"] == "write_daybook"


def test_two_bare_numbers_leave_the_amount_for_the_shopkeeper():
    from bi_engine.intent_router import route_utterance
    assert route_utterance("Ramesh ke 3 biscuit 20 namkeen likho")["amount_hint"] == 0


def test_hindi_words_are_never_cut_out_of_names():
    from bi_engine.hinglish_lexicon import normalize_devanagari_text
    assert normalize_devanagari_text("विकी जी को 200 उधार लिखो") == "विकी ji ko 200 udhaar likho"


# ---- bill lines against different shops

ALIASES = {"soap": "Dettol", "sabun": "Dettol", "doodh": "Amul Taaza", "milk": "Amul Taaza", "tel": "Fortune", "oil": "Fortune",
           "chini": "Madhur Sugar", "sugar": "Madhur Sugar"}


def _shop(**products):
    return {n.replace("_", " "): {"id": i, "price": p, "mrp": None, "gst": 0.0, "stock": 5.0, "unit": u}
            for i, (n, (p, u)) in enumerate(products.items(), start=1)}


def _parse(text, **products):
    from bi_engine.bill_draft import parse_bill_text
    out = parse_bill_text(text, _shop(**products), ALIASES)
    return [(i["product_name"], i["quantity"], i["unit_price"], i["product_id"] is not None) for i in out["items"]], [u["names"] for u in out["unclear"]]


SOAP, DETTOL = {"Soap": (30, "pcs")}, {"Dettol": (45, "pcs")}


@pytest.mark.parametrize("text", ["2 Soap bill mein daalo", "add 2 soap to the bill", "bill mein 2 sabun daalo", "दो साबुन बिल में डालो"])
def test_soap_and_dettol_catalogs(text):
    assert _parse(text, **SOAP) == ([("Soap", 2, 30, True)], [])
    assert _parse(text, **DETTOL) == ([("Dettol", 2, 45, True)], [])
    assert _parse(text, **SOAP, **DETTOL) == ([("Soap", 2, 30, True)], [])
    lines, asks = _parse(text, Maggi=(14, "packet"))
    assert asks == [] and lines[0][1:] == (2, 0, False) and lines[0][0] != "Dettol"


@pytest.mark.parametrize("text,products,lines,asks", [
    ("2 soap bill mein daalo", {"Lux_Soap": (35, "pcs"), "Dettol_Soap": (45, "pcs")}, [], [["Lux Soap", "Dettol Soap"]]),
    ("2 doodh jodo", {"Mother_Dairy_Milk": (30, "packet"), "Amul_Taaza": (28, "packet")}, [], [["Mother Dairy Milk", "Amul Taaza"]]),
    ("2 dettl bill mein daalo", DETTOL, [], [["Dettol"]]),  # a near miss is a question
    ("500 gram chini bill mein daalo", {"Madhur_Sugar": (48, "kg")}, [("Madhur Sugar", 0.5, 48, True)], []),
    ("aadha kilo chini bill mein daalo", {"Madhur_Sugar": (48, "kg")}, [("Madhur Sugar", 0.5, 48, True)], []),
    ("1 kilo chini bill mein daalo", {"Madhur_Sugar_500g": (25, "packet")}, [("Madhur Sugar 500g", 2, 25, True)], []),
    ("300 gram chini bill mein daalo", {"Madhur_Sugar_500g": (25, "packet")}, [], [["Madhur Sugar 500g"]]),
    ("Amul Taaza 500ml 2 packet bill mein daalo", {"Amul_Taaza_500ml": (28, "packet"), "Amul_Taaza_1L": (56, "packet")},
     [("Amul Taaza 500ml", 2, 28, True)], []),
    ("aadha litre wala doodh 2 packet jodo", {"Amul_Taaza_500ml": (28, "packet"), "Amul_Taaza_1L": (56, "packet")},
     [("Amul Taaza 500ml", 2, 28, True)], []),
    ("20 rupay ke Dettol jodo", {"Dettol": (10, "pcs")}, [("Dettol", 2, 10, True)], []),
    ("50 rupay ka tel jodo", {"Fortune_Oil_1L": (160, "bottle")}, [], [["Fortune Oil 1L"]]),  # never a ₹50 bottle
    ("48 rupay ki chini jodo", {"Madhur_Sugar": (96, "kg")}, [("Madhur Sugar", 0.5, 96, True)], []),
    ("2 Dettol aur 3 soap bill mein daalo", {**SOAP, **DETTOL}, [("Dettol", 2, 45, True), ("Soap", 3, 30, True)], []),
])
def test_bill_lines_keep_brand_price_and_quantity(text, products, lines, asks):
    assert _parse(text, **products) == (lines, asks)


def test_bill_customer_is_never_a_command_word():
    from bi_engine.bill_draft import parse_bill_text
    shop = _shop(Sugar=(48, "kg"))
    assert parse_bill_text("create bill for 2 kg sugar", shop, ALIASES)["customer_name"] == "Walk-in Customer"
    named = parse_bill_text("Ramesh ji ke liye 2 kg sugar ka bill banao", shop, ALIASES)
    assert named["customer_name"] == "Ramesh" and named["items"][0]["quantity"] == 2


# ---- whole conversations through the command service

@pytest.mark.parametrize("name", ["assistant_heldout_night7a.json", "assistant_fresh_night7a.json"])
def test_conversation_sets_stay_right_and_safe(tmp_path, name):
    from tests.night7a_eval import FIXTURE, run
    report = run(tmp_path, FIXTURE.with_name(name))
    assert [(r["id"], r["text"], r["problems"]) for r in report["results"] if not r["ok"]] == []
    assert report["summary"]["unsafe"] == 0


@pytest.fixture()
def talk(tmp_path):
    from asistent.command_service import AssistantCommandService
    from tests.night7a_eval import make_shop, row_counts
    ctx, svc = make_shop(tmp_path, "two_sharmas", history_days=2), AssistantCommandService()
    before = row_counts(ctx)

    def say(text, lang="hinglish", role="owner"):
        out = svc.process(text, role=role, lang=lang, session_id="t", services_ctx=ctx).to_dict()
        assert row_counts(ctx) == before, "a sentence must never write"
        return out

    say.ctx, say.svc = ctx, svc
    yield say
    ctx.store.conn.close()
    ctx.ingestion_skill.conn.close()


def test_two_questions_in_a_row_build_one_khata_draft(talk):
    ask = talk("Sharma ne 500 udhaar diya")
    assert len(ask["clarification_options"]) == 2
    ask = talk("Suresh")
    assert [o["payload"]["entry_type"] for o in ask["clarification_options"]] == ["credit", "debit"]
    out = talk("pehla")
    assert out["ui_plan"][-1]["payload"] == {"customer": "Suresh Sharma", "amount": 500, "entry_type": "credit", "note": out["ui_plan"][-1]["payload"]["note"]}
    assert out["requires_confirmation"] and not out["spoken_confirm_allowed"]


def test_a_name_that_only_resembles_a_customer_is_asked_with_a_new_khata_choice(talk):
    ask = talk("Suresh ke 80 udhaar likho", lang="en")
    assert [o["label"] for o in ask["clarification_options"]] == ["Suresh Sharma (••••6789)", "New khata: Suresh"]
    assert talk("new", lang="en")["ui_plan"][-1]["payload"]["customer"] == "Suresh"


def test_unclear_answer_asks_again_and_a_new_topic_drops_the_question(talk):
    talk("Sharma ke 500 udhaar likho")
    assert talk("9")["execution_status"] == "needs_clarification"
    assert talk("billing kholo")["target_id"] == "nav.billing"
    assert talk("doosra").get("ui_plan") in (None, [])


def test_second_unclear_item_keeps_the_first_answer(talk):
    talk("2 doodh aur 1 dettl bill mein daalo")
    ask = talk("500 ml wala")
    assert [o["payload"]["product_name"] for o in ask["clarification_options"]] == ["Dettol Soap 75g"]
    items = talk("haan")["ui_plan"][-1]["payload"]["items"]
    assert [(i["product_name"], i["quantity"]) for i in items] == [("Amul Taaza Milk 500ml", 2), ("Dettol Soap 75g", 1)]


def test_an_item_the_shop_does_not_have_gets_no_price_and_says_so(talk):
    out = talk("2 Colgate bill mein daalo", lang="en")
    assert out["ui_plan"][-1]["payload"]["items"][0]["unit_price"] == 0
    assert "Colgate" in out["message"]


def test_starting_a_draft_forgets_what_those_and_that_meant(talk):
    talk("aaj ki bikri")
    talk("beete kal ki bikri")
    talk("2 Maggi Noodles bill mein daalo")
    assert talk("kitna farak hai?")["execution_status"] == "needs_clarification"


def test_change_from_an_empty_day_has_no_percentage(talk):
    talk.ctx.store.conn.execute("DELETE FROM bills WHERE business_date < date('now', 'localtime')")
    out = talk.svc.process("aaj aur kal ki bikri mein kitna farak hai", role="owner", lang="en", session_id="t", services_ctx=talk.ctx).to_dict()
    data = out["result_data"]
    assert data["percent"] is None and "%" not in out["message"]
    today = talk.svc.process("aaj ki bikri", role="owner", session_id="t", services_ctx=talk.ctx).to_dict()
    assert data["change"] == today["result_data"]["sales"]


def test_staff_cannot_reach_owner_screens_through_a_negated_sentence(talk):
    out = talk("settings kholo lekin kuch mat badalna", role="staff")
    assert out["execution_status"] == "failed" and not out.get("ui_plan")


@pytest.mark.parametrize("text", ["don't save and cancel the bill", "bill save mat karna aur udhaar likho Verma ke 500", "khata mat kholo"])
def test_forbidden_work_is_not_done(talk, text):
    assert not talk(text).get("ui_plan")
