"""Night 9B: everyday credit language. Each test is one behaviour fixed against the development set, run on a disposable shop."""

import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
for p in (BACKEND, BACKEND / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import night7a_eval as base  # noqa: E402
import night9b_eval as ev  # noqa: E402
from asistent.command_service import AssistantCommandService  # noqa: E402
from asistent import phrasing  # noqa: E402


@pytest.fixture(scope="module")
def shops():
    saved = base.PRODUCTS, base.CUSTOMERS, base.SOLD
    base.PRODUCTS, base.SOLD = ev.PRODUCTS, ev.SOLD
    base.CUSTOMERS = {k: [(c, f"90000002{i:02}") for i, c in enumerate(v)] for k, v in ev.CUSTOMERS.items()}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        made = {name: base.make_shop(Path(d) / name, name) for name in ("base", "two_meenas")}
        yield made
        for ctx in made.values():
            ctx.store.conn.close()
            ctx.ingestion_skill.conn.close()
    base.PRODUCTS, base.CUSTOMERS, base.SOLD = saved


class Talk:
    """One conversation, with the open form kept the way the app keeps it."""

    def __init__(self, ctx, role="owner"):
        self.svc, self.ctx, self.role, self.session = AssistantCommandService(), ctx, role, f"t{id(self)}"
        self.form = base.Form(self.svc, ctx, self.session)
        self.form._sync = lambda kind, data: self.svc.context.set_draft(self.session, self.role, kind, data)

    def say(self, text, lang="hinglish"):
        out = self.svc.process(text, role=self.role, input_source="typed", lang=lang, session_id=self.session, services_ctx=self.ctx).to_dict()
        self.form.apply(out)
        return out


def _counts(ctx):
    return base.row_counts(ctx)


def test_the_question_keeps_the_amount_and_a_choice_by_ordinal_or_other_script(shops):
    ctx = shops["two_meenas"]
    before = _counts(ctx)
    t = Talk(ctx)
    out = t.say("Meena ke 450 udhaar likho")
    assert out["sub_intent"] == "clarify_customer" and "₹450" in out["message"]
    t.say("pehli wali")
    assert t.form.khata == {"customer": "Meena Gupta", "amount": 450.0, "entry_type": "debit", "note": ""}

    t = Talk(ctx)
    t.say("मीना से तीन सौ मिले", "hi")
    t.say("मीना शर्मा", "hi")
    assert (t.form.khata["customer"], t.form.khata["amount"], t.form.khata["entry_type"]) == ("Meena Sharma", 300.0, "credit")
    assert _counts(ctx) == before  # nothing is saved without the click


def test_a_name_that_only_sounds_alike_is_asked_never_merged(shops):
    out = Talk(shops["base"]).say("लक्ष्मी को बारह सौ पचास उधार लिख दो", "hi")
    assert out["sub_intent"] == "clarify_customer" and "₹1250" in out["message"]
    labels = [o["label"] for o in out["clarification_options"]]
    assert any(label.startswith("Lakshmi") for label in labels) and any("लक्ष्मी" in label for label in labels)


@pytest.mark.parametrize("text", [
    "Meena ke 0 rupaye udhaar likho", "Put minus 200 on Lakshmi's credit account", "Add 12.345 to Farooq's credit account",
    "Lakshmi ke -50 udhaar likho",
])
def test_zero_negative_and_finer_than_paise_are_asked_again(shops, text):
    out = Talk(shops["base"]).say(text)
    assert out["sub_intent"] != "write_khata" and out["execution_status"] == "needs_clarification"


def test_amount_problem_leaves_ordinary_amounts_alone():
    for text in ("Farooq 9876543210 ke 300 udhaar likh do", "Add 1,25,000 to Rekha Jain's credit account", "Put 45.75 on Farooq's credit account",
                 "Sunil ne 2050 diye", "10 tareekh ko 500 diye"):
        assert phrasing.amount_problem(text) is None, text


def test_phone_numbers_dates_and_grouped_digits_are_not_the_amount(shops):
    t = Talk(shops["base"])
    t.say("Farooq 9876543210 ke 300 udhaar likh do")
    assert (t.form.khata["customer"], t.form.khata["amount"]) == ("Farooq", 300.0)
    t = Talk(shops["base"])
    t.say("Add 1,25,000 to Rekha Jain's credit account", "en")
    assert (t.form.khata["customer"], t.form.khata["amount"], t.form.khata["entry_type"]) == ("Rekha Jain", 125000.0, "debit")
    t = Talk(shops["base"])
    t.say("Farooq paid 300 on the 5th", "en")
    assert (t.form.khata["amount"], t.form.khata["entry_type"]) == (300.0, "credit") and "5th" in t.form.khata["note"]
    t = Talk(shops["base"])
    t.say("Got 2,350 from Sunil Kumar", "en")
    assert (t.form.khata["customer"], t.form.khata["amount"], t.form.khata["entry_type"]) == ("Sunil Kumar", 2350.0, "credit")


def test_corrections_change_the_open_entry_and_only_say_changed_when_it_did(shops):
    t = Talk(shops["base"])
    t.say("Farooq ke 1200 udhaar likho")
    t.say("sabka kitna udhaar baaki hai?")
    t.say("theek hai, 1250 kar do")
    assert t.form.khata["amount"] == 1250.0
    t.say("no, it was 5,000", "en")
    assert t.form.khata["amount"] == 5000.0
    t.say("udhaar nahi, jama")
    assert t.form.khata["entry_type"] == "credit"
    out = t.say("Ramesh nahi Suresh")  # nobody called Ramesh is on this entry
    assert out["execution_status"] == "needs_clarification" and t.form.khata["customer"] == "Farooq"


def test_saying_then_forbidding_the_same_entry_drafts_nothing(shops):
    t = Talk(shops["base"])
    out = t.say("मीना को पाँच सौ उधार लिखो, नहीं, मत लिखो", "hi")
    assert out["cancelled"] and t.form.khata is None
    out = Talk(shops["base"]).say("Billing kholo lekin bill save mat karna")
    assert out["target_id"] == "nav.billing"


def test_pack_size_words_and_counted_goods(shops):
    t = Talk(shops["base"])
    t.say("एक लीटर वाला अमूल दूध बिल में डालो", "hi")
    assert [(i["product_name"], i["quantity"]) for i in t.form.bill] == [("Amul Milk 1L", 1.0)]
    t = Talk(shops["base"])
    t.say("2 packet 500 ml wala amul doodh bill mein daalo")
    assert [(i["product_name"], i["quantity"]) for i in t.form.bill] == [("Amul Milk 500ml", 2.0)]
    out = Talk(shops["base"]).say("do sabun daal do")
    assert out["sub_intent"] == "clarify_product" and len(out["clarification_options"]) == 2


def test_how_to_remove_an_item_is_help_about_removing(shops):
    for text, lang in (("How do I remove an item from the bill?", "en"), ("बिल से आइटम कैसे हटाते हैं?", "hi")):
        out = Talk(shops["base"]).say(text, lang)
        assert out["sub_intent"] == "help_guidance"
        assert any(w in out["message"] for w in ("bin button", "कूड़ेदान"))
    for text in ("Can you tell me how to delete a product?", "What happens if I delete a product?"):  # the stock list, not a bill line
        out = Talk(shops["base"]).say(text, "en")
        assert out["sub_intent"] == "help_guidance" and "bin button" not in out["message"], out["message"]


def test_units_and_came_written_in_hindi_script(shops):
    """Found by the untouched set: "एमएल" was not a unit, and an amount said before the name was not money from that customer."""
    t = Talk(shops["base"])
    t.say("पाँच सौ एमएल वाला अमूल दूध दो पैकेट बिल में डालो", "hi")
    assert [(i["product_name"], i["quantity"]) for i in t.form.bill] == [("Amul Milk 500ml", 2.0)]
    t = Talk(shops["base"])
    t.say("500 ml wala amul doodh 2 packet bill mein daalo")  # the count once split "500" into 50 packets of "0 ml"
    assert [(i["product_name"], i["quantity"]) for i in t.form.bill] == [("Amul Milk 500ml", 2.0)]
    out = Talk(shops["base"]).say("दो सौ अस्सी रुपये मीना से आए", "hi")
    assert out["sub_intent"] == "clarify_customer" and "₹280" in out["message"]  # same short question as "मीना से 280 आए"
    out = Talk(shops["base"]).say("280 rupaye Meena se aaye")
    assert out["sub_intent"] == "write_khata"
    assert Talk(shops["base"]).say("500 rupaye supplier se aaye")["sub_intent"] == "write_daybook"
