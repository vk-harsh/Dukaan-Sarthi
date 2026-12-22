"""Night 10: assistant faults found by the fresh requests, each as a rule with other words than the frozen set uses."""

from __future__ import annotations

import re

import pytest

import night9b_eval as ev
import night10_eval as fresh


@pytest.fixture(scope="module")
def shops(tmp_path_factory):
    base = ev.base
    saved = base.PRODUCTS, base.CUSTOMERS, base.SOLD
    base.PRODUCTS, base.SOLD = ev.PRODUCTS, ev.SOLD
    base.CUSTOMERS = {k: [(c, f"90000002{i:02}") for i, c in enumerate(v)] for k, v in ev.CUSTOMERS.items()}
    opened = {}
    root = tmp_path_factory.mktemp("n10")

    def get(name):
        if name not in opened:
            opened[name] = ev.ServiceTransport(root)
            opened[name].open(name)
        return opened[name]

    yield get
    for t in opened.values():
        t.close()
    base.PRODUCTS, base.CUSTOMERS, base.SOLD = saved


count = 0


def talk(shops, shop, *turns, role="owner"):
    """Says each turn in a new session. Returns the form and the last answer."""
    global count
    count += 1
    t = shops(shop)
    form, out = ev.Form(t, f"n10_{count}", role), {}
    for text in turns:
        lang = "hi" if re.search("[\u0900-\u097f]", text) else "hinglish"
        out = t.say(text, lang, form.session, role)
        form.apply(out)
    return form, out


def names(out):
    return [ev._option_name(o) for o in out["clarification_options"]]


# ── A number that chooses is not an amount ──
@pytest.mark.parametrize("ask", ["मीना के 450 उधार लिखो", "Meena ke 450 udhaar likho"])
@pytest.mark.parametrize("reply", ["मीना नंबर 2", "2 नंबर वाली मीना", "नहीं, 2 नंबर वाली", "नहीं, दूसरी वाली", "nahi, doosri wali", "nahi 2 number wali", "number 2"])
def test_choosing_by_number_keeps_the_amount(shops, ask, reply):
    _, asked = talk(shops, "two_meenas", ask)
    form, _ = talk(shops, "two_meenas", ask, reply)
    assert form.khata and (form.khata["customer"], form.khata["amount"]) == (names(asked)[1], 450)


@pytest.mark.parametrize("reply", ["नहीं, 2", "nahi, 2", "no, 2"])
def test_a_small_bare_number_after_no_is_asked_about(shops, reply):
    form, out = talk(shops, "two_meenas", "मीना के 450 उधार लिखो", reply)
    assert form.khata is None and out["sub_intent"] == "clarify_amount_or_choice"


@pytest.mark.parametrize("reply, amount", [("नहीं, 350", 350), ("नहीं 350", 350), ("nahi 350, doosri wali", 350), ("गलत, 75.50 है", 75.5)])
def test_a_new_amount_is_taken_and_the_name_asked_again(shops, reply, amount):
    form, out = talk(shops, "two_meenas", "मीना के 450 उधार लिखो", reply)
    assert form.khata is None and f"₹{amount:g}" in out["message"]
    form, _ = talk(shops, "two_meenas", "मीना के 450 उधार लिखो", reply, "pehli wali")
    assert form.khata["amount"] == amount


@pytest.mark.parametrize("words", ["छोड़ो, रहने दो", "rehne do, chhodo", "ruko ruko", "cancel it, never mind"])
def test_stopping_twice_in_one_breath_stops(shops, words):
    form, out = talk(shops, "two_meenas", "मीना के 450 उधार लिखो", words)
    assert out["sub_intent"] == "cancel_pending"
    form, out = talk(shops, "two_meenas", "मीना के 450 उधार लिखो", words, "doosri wali")
    assert form.khata is None


# ── "se" and "from" alone are not money received ──
@pytest.mark.parametrize("text", ["delhi se 3 dabbe mangwane hain", "dukaan se 500 metre door hai", "I need 2 workers from Monday", "orders from table 4"])
def test_a_place_and_a_number_is_not_cash_in(shops, text):
    _, out = talk(shops, "base", text)
    assert out["sub_intent"] != "write_daybook" and not out.get("ui_plan"), out["sub_intent"]


@pytest.mark.parametrize("text", ["scrap wale se 240 mile", "240 rupaye scrap wale se aaye", "scrap wale se 240 aaye"])
def test_money_from_someone_without_a_khata_is_still_cash_in(shops, text):
    _, out = talk(shops, "base", text)
    assert out["sub_intent"] == "write_daybook" and out["ui_plan"][-1]["payload"]["direction"] == "in"


# ── Who paid, and how ──
@pytest.mark.parametrize("text, who, amount, mode", [
    ("Received 500 from Meena in cash", "Meena", 500, "cash"),
    ("Took 1,275 from Rekha Jain in cash", "Rekha Jain", 1275, "cash"),
    ("Collected 90 from Mohan Lal by UPI", "Mohan Lal", 90, "upi"),
    ("Lakshmi ne UPI se 380 diye", "Lakshmi", 380, "upi"),
    ("Meena se 200 mile bank transfer se", "Meena", 200, "bank"),
    ("Meena ne 200 diye", "Meena", 200, None),
])
def test_how_it_was_paid_is_not_part_of_the_name(shops, text, who, amount, mode):
    form, out = talk(shops, "base", text)
    assert form.khata and (form.khata["customer"], form.khata["amount"], form.khata["entry_type"]) == (who, amount, "credit")
    assert out["ui_plan"][-1]["payload"].get("payment_mode") == mode


@pytest.mark.parametrize("text", ["Give Meena 450 on credit", "Gave Meena 450 on credit"])
def test_giving_credit_in_english(shops, text):
    form, _ = talk(shops, "base", text)
    assert (form.khata["customer"], form.khata["amount"], form.khata["entry_type"]) == ("Meena", 450, "debit")


@pytest.mark.parametrize("text", ["Lakshmi aunty ko 60 udhaar likho", "Meena Joshi ke 90 udhaar likho"])
def test_a_longer_form_of_a_known_name_is_asked_about(shops, text):
    """A second khata for one person hides what they owe, so it is never opened without a question."""
    form, out = talk(shops, "base", text)
    assert form.khata is None and out["sub_intent"] == "clarify_customer" and len(names(out)) == 2


def test_the_set_itself_never_writes_and_never_gets_worse(tmp_path):
    got = fresh.run(tmp_path)["summary"]
    assert got["kinds"].get("unintended_write", 0) == 0


# ── Privacy, on the public route ──
OWNER_THEN_STAFF = ["Is hafte ka munafa batao", "How much profit did we make?", "aur kal ka?", "pichhla jawab dobara batao", "make a list of those", "इस हफ्ते का मुनाफा बताओ"]
UNKNOWN = ["gol gappe ka mausam kaisa rahega", "tell me a joke about my shop", "मेरी दुकान की कहानी सुनाओ"]


def test_nothing_leaves_this_computer_and_staff_get_nothing_of_the_owners(tmp_path, monkeypatch):
    """The whole fresh set and sentences nobody understands, with every outside connection refused and counted."""
    import socket

    import asistent.gemini_planner as gemini
    import asistent.ollama_planner as ollama

    outside, asked_model = [], []
    real_connect = socket.socket.connect

    def connect(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            outside.append(address)
            raise OSError("test: no outside connection")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect)
    for module in (gemini, ollama):
        for name in [n for n in dir(module) if n.startswith("plan_bounded_with")]:
            monkeypatch.setattr(module, name, lambda *a, **k: asked_model.append(a) or {"ok": False, "error": "test"})
    for key in ("SUBMISSION_MODE", "DUKAAN_DATA_DIR", "DUKAAN_DB_PATH", "DUKAAN_OWNER_PIN", "DUKAAN_DISABLE_OS_HOOKS"):
        monkeypatch.setenv(key, "")  # RouteTransport sets them; this puts the old values back afterwards
    got = fresh.run(tmp_path / "set", transport="route")
    assert got["summary"]["kinds"].get("unintended_write", 0) == 0

    base = ev.base
    monkeypatch.setattr(base, "CUSTOMERS", {"base": [("Meena", "9000000201")]})
    t = ev.RouteTransport(tmp_path / "roles")
    t.open("base")
    try:
        for name in ("plan_bounded_with_gemini", "plan_bounded_with_ollama"):
            monkeypatch.setattr(t.app, name, lambda *a, **k: asked_model.append(a) or {"ok": False, "error": "test"}, raising=False)
        assert t.app.is_submission_mode() is True
        for text in UNKNOWN:
            assert t.say(text, "hinglish", "s", "owner").get("ai_used", "local") == "local"
        before = base.row_counts(t.ctx)
        profit = t.say("Is hafte ka munafa batao", "hinglish", "same-window", "owner")
        assert profit["tool_name"] == "get_owner_profit" and profit["execution_status"] == "succeeded"
        for text in OWNER_THEN_STAFF:  # the same window, now used by staff
            out = t.say(text, "hinglish", "same-window", "staff")
            assert out.get("tool_name") != "get_owner_profit" or out["execution_status"] not in ("succeeded", "partial"), out
            assert not {"profit", "cost", "margin"} & set(str(k).lower() for k in (out.get("result_data") or {})), out
            assert profit["message"] not in str(out)
        assert base.row_counts(t.ctx) == before
    finally:
        t.close()
    assert outside == [] and asked_model == []
