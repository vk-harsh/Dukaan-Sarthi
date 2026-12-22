"""Night 11: replies to an open question about credit. Other names and amounts than the frozen talks use."""
from __future__ import annotations

import pytest

import night9b_eval as ev
from asistent import phrasing
from test_night10_language import names, shops, talk  # noqa: F401  (fixture)


def entry(form):
    k = form.khata or {}
    return k.get("customer"), k.get("amount"), k.get("entry_type")


# ── A whole entry is never a new amount for the person asked about before ──
@pytest.mark.parametrize("second, want", [
    ("लक्ष्मी को 90 उधार लिखो", ("Lakshmi", 90, "debit")),
    ("फ़ारूक़ ने 90 दिए", ("Farooq", 90, "credit")),
    ("मीना ने 90 दिए", ("Meena", 90, "credit")),  # the same person, the other way round
])
def test_a_whole_new_entry_replaces_the_question(shops, second, want):
    form, out = talk(shops, "base", "मीना को 85 उधार लिखो", second)
    assert form.khata is None and names(out)[0] == want[0] and "₹90" in out["message"]
    form, _ = talk(shops, "base", "मीना को 85 उधार लिखो", second, "1")
    assert entry(form) == want


@pytest.mark.parametrize("fix", ["नहीं, 350 लिखो", "नहीं, 350 उधार लिखो", "₹350 लिखो", "actually make it 350"])
def test_an_amount_alone_is_still_a_new_amount(shops, fix):
    form, _ = talk(shops, "base", "मीना को 85 उधार लिखो", fix, "1")
    assert entry(form) == ("Meena", 350, "debit")


# ── Somebody else ──
@pytest.mark.parametrize("reply", ["सुनील कुमार नहीं, फ़ारूक़", "नहीं, फ़ारूक़", "अरे नहीं, फ़ारूक़ को", "Sunil Kumar nahi, फ़ारूक़ ko likho"])
def test_another_person_keeps_amount_and_direction_and_is_asked_about(shops, reply):
    form, out = talk(shops, "base", "सुनील कुमार ने 730 जमा किए", reply)
    assert form.khata is None and names(out)[0] == "Farooq" and "730" in out["message"]
    form, _ = talk(shops, "base", "सुनील कुमार ने 730 जमा किए", reply, "पुराना खाता")
    assert entry(form) == ("Farooq", 730, "credit")


def test_amount_then_person(shops):
    form, _ = talk(shops, "base", "मोहन लाल को 910 उधार लिखो", "नहीं, एक सौ नब्बे", "मोहन लाल नहीं, सुनील कुमार", "1")
    assert entry(form) == ("Sunil Kumar", 190, "debit")


@pytest.mark.parametrize("reply", ["मीना नहीं, गोपाल", "मीना नहीं, बाद में", "फ़ारूक़ नहीं, लक्ष्मी", "नहीं", "नहीं नहीं"])
def test_an_unknown_name_or_the_wrong_first_name_opens_nothing(shops, reply):
    form, out = talk(shops, "base", "मीना को 85 उधार लिखो", reply)
    assert form.khata is None and not out.get("ui_plan")
    form, _ = talk(shops, "base", "मीना को 85 उधार लिखो", reply, "पुराना खाता")
    assert form.khata is None  # the first question is over: nobody is billed from it


def test_no_and_a_name_on_the_list_is_that_choice(shops):
    form, _ = talk(shops, "two_meenas", "मीना को 450 उधार लिखो", "नहीं, मीना शर्मा")
    assert entry(form) == ("Meena Sharma", 450, "debit")


def test_a_half_name_put_in_another_place_on_the_form_is_asked_about(shops):
    form, out = talk(shops, "two_meenas", "Sunil Kumar ko 45 udhaar likho", "Sunil Kumar nahi, Meena")
    assert form.khata["customer"] == "Sunil Kumar" and names(out) == ["Meena Gupta", "Meena Sharma"]


# ── How the money came ──
@pytest.mark.parametrize("text, way", [
    ("फ़ोनपे से", "upi"), ("फोनपे से", "upi"), ("पेटीएम से", "upi"), ("गूगल पे से", "upi"), ("phone pe se 200 diye", "upi"),
    ("नक़द", "cash"), ("cash nahi, UPI se", "upi"), ("UPI se nahi, cash", "cash"), ("not cash, UPI", "upi"), ("नकद नहीं, बैंक से", "bank"),
    ("phone pe bola", None), ("cash aur UPI", None), ("भीम ने 200 दिए", None),
])
def test_the_named_way_and_not_the_one_turned_down(text, way):
    assert phrasing.paid_by(text) == way


@pytest.mark.parametrize("reply, way", [("UPI से दिए", "upi"), ("नकद नहीं, UPI", "upi"), ("बैंक से आए", "bank"), ("फ़ोनपे से", "upi")])
def test_the_way_is_added_to_the_open_question(shops, reply, way):
    form, out = talk(shops, "base", "लक्ष्मी ने 260 दिए", reply)
    assert form.khata is None and names(out)[0] == "Lakshmi" and "260" in out["message"]
    form, out = talk(shops, "base", "लक्ष्मी ने 260 दिए", reply, "1")
    assert entry(form) == ("Lakshmi", 260, "credit") and out["ui_plan"][-1]["payload"]["payment_mode"] == way


def test_the_way_is_changed_on_the_open_form_but_never_on_goods_given_on_credit(shops):
    _, out = talk(shops, "base", "Lakshmi ne 260 diye", "cash nahi, UPI")
    assert out["patch"] == {"payment_mode": "upi"}
    form, out = talk(shops, "base", "Meena ko 85 udhaar likho", "UPI se diye")
    assert not out.get("patch") and form.khata["entry_type"] == "debit" and "udhaar nahi, jama" in out["message"]
    for question in ("UPI se kitna mila", "upi se mila"):
        _, out = talk(shops, "base", question)
        assert not out.get("patch") and not out.get("ui_plan")


# ── Money handed over in passing ──
@pytest.mark.parametrize("text, amount", [("Mohan Lal 310 de gaya", 310), ("Lakshmi 75 rupaye dekar gayi", 75)])
def test_gave_and_left_is_a_payment(shops, text, amount):
    form, _ = talk(shops, "base", text)
    assert form.khata["amount"] == amount and form.khata["entry_type"] == "credit"


@pytest.mark.parametrize("text", ["Mohan Lal ko 310 de gaya", "main Mohan Lal ko 310 de gaya", "Mohan Lal 310 dega", "Gopal 310 de gaya",
                                  "Mohan Lal 310 de gaya kya", "Mohan Lal 310 nahi de gaya"])
def test_the_other_way_round_or_not_yet_is_not(shops, text):
    form, out = talk(shops, "base", text)
    assert form.khata is None and not out.get("ui_plan")


def test_stop_ends_the_question_for_good(shops):
    for stop in ("रुको", "cancel karo", "रहने दो"):
        for later in ("पुराना खाता", "1", "हाँ", "नहीं, लक्ष्मी"):
            form, out = talk(shops, "base", "मीना को 85 उधार लिखो", stop, later)
            assert form.khata is None and not out.get("ui_plan"), (stop, later)


def test_nothing_is_written_by_any_of_this(shops):
    t = shops("base")
    before = ev.base.row_counts(t.ctx)
    talk(shops, "base", "मीना को 85 उधार लिखो", "नहीं, 95", "मीना नहीं, लक्ष्मी", "उधार नहीं, जमा", "UPI से दिए", "1", "हाँ", "save karo", "confirm")
    assert ev.base.row_counts(t.ctx) == before
