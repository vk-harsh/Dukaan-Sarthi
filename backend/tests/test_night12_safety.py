"""Night 12, D: Stop, late answers and approvals. Every test also checks that the shop's records did not move unless a person approved."""
import threading

import pytest

import night12_eval as n12

ev = n12.ev


@pytest.fixture(scope="module")
def route(tmp_path_factory):
    saved, ev.base.CUSTOMERS = ev.base.CUSTOMERS, {"dev": []}
    t = n12.Transport(tmp_path_factory.mktemp("n12s"))
    t.name = "dev"
    t.open("dev")
    yield t
    t.close()
    ev.base.CUSTOMERS = saved


@pytest.fixture
def api(route, request):
    """post(path, body) in a session of its own."""
    before = ev.base.row_counts(route.ctx)
    session = f"s12_{abs(hash(request.node.nodeid))}"

    def post(path, **body):
        return route.client.post(path, json={"session_id": session, **body}, headers=route._headers("owner"))

    def say(text, **more):
        out = post("/api/intent/route", text=text, lang="en", **more)
        assert out.status_code == 200, out.text
        return out.json()

    post.say = say
    yield post
    assert ev.base.row_counts(route.ctx) == before


@pytest.fixture
def slow(monkeypatch):
    """Holds "2 biscuit" just before it stores its question."""
    from asistent.context import AssistantContextStore

    real, arrived, go = AssistantContextStore.set_clarification, threading.Event(), threading.Event()

    def wait(self, *a, **kw):
        arrived.set()
        assert go.wait(10)
        return real(self, *a, **kw)

    monkeypatch.setattr(AssistantContextStore, "set_clarification", wait)

    def ask(api):
        worker = threading.Thread(target=api.say, args=("2 biscuit",), daemon=True)
        worker.start()
        assert arrived.wait(10)
        monkeypatch.setattr(AssistantContextStore, "set_clarification", real)

        def finish():
            go.set()
            worker.join(10)
            assert not worker.is_alive()

        return finish

    return ask


def test_a_question_that_arrives_after_stop_is_not_waiting_for_the_next_sentence(api, slow):
    finish = slow(api)
    assert api("/api/assistant/cancel").json()["success"]
    finish()
    out = api.say("2")
    assert not out.get("ui_plan") and "Oreo" not in (out.get("message") or ""), out


def test_a_question_overtaken_by_a_newer_sentence_does_not_come_back(api, slow):
    finish = slow(api)
    newer = api.say("open inventory")
    assert newer["target_id"] == "nav.maal"
    finish()
    out = api.say("2")
    assert not out.get("ui_plan") and "Oreo" not in (out.get("message") or ""), out


def test_stop_that_overtakes_its_own_sentence_still_stops_it(api):
    api("/api/assistant/cancel", operation_id="op_early")
    out = api.say("2 kg sugar and 1 packet Parle-G", operation_id="op_early")
    assert out["execution_status"] == "cancelled" and not out.get("ui_plan"), out
    assert api.say("2 kg sugar and 1 packet Parle-G", operation_id="op_next").get("ui_plan"), "the next sentence works"


def test_a_question_asked_in_time_is_still_answered(api):
    assert api.say("2 biscuit")["execution_status"] == "needs_clarification"
    assert api.say("2").get("ui_plan")


# ── Approval ──
def _review(api, amount, op):
    body = {"confirmed": True, "idempotency_key": "k-374", "customer": "Meena Sharma", "item": "Udhaar", "action": "udhaar_debit",
            "amount": amount, "quantity": 1, "unit": "unit", "note": ""}
    out = api("/api/assistant/draft", kind="khata", draft_id="k-374", operation_id=op, review={"kind": "khata", "body": body},
              data={"customer": "Meena Sharma", "amount": amount, "entry_type": "debit"})
    return body, out


def _start(api):
    out = api.say("Meena Sharma ke 150 udhaar likh do")
    assert out["execution_status"] == "awaiting_confirmation", out
    return out["operation_id"]


@pytest.mark.parametrize("words", ["confirm", "yes", "haan save kar do", "हाँ सेव कर दो", "ok approve it", "confirm kar do"])
def test_words_never_approve_money(api, words):
    op = _start(api)
    assert _review(api, 150, op)[1].status_code == 200
    out = api.say(words)
    assert out["execution_status"] != "succeeded" and not out.get("ui_plan"), out
    assert not any(done in (out.get("message") or "").lower() for done in ("saved", "save ho gaya", "सेव हो गया")), out["message"]


def test_an_old_approval_does_not_fit_a_new_amount(api):
    op = _start(api)
    body, first = _review(api, 150, op)
    old = first.json()
    assert _review(api, 1500, op)[0]["amount"] == 1500
    approval = {"session_id": "x", "operation_id": op, "draft_id": old["draft_id"], "draft_revision": old["revision"], "input_source": "manual"}
    for sent in (body, {**body, "amount": 1500}):
        out = api("/api/khata/commit", **{**sent, "assistant_approval": approval})
        assert out.status_code in (403, 409), out.text


def test_after_cancel_the_review_cannot_be_opened_again(api):
    op = _start(api)
    api("/api/assistant/cancel", operation_id=op)
    assert _review(api, 150, op)[1].status_code == 409


def test_a_changed_role_gets_no_approval_from_the_owners_review(api, route):
    op = _start(api)
    old = _review(api, 150, op)[1].json()
    out = route.client.post("/api/assistant/confirm", headers=route._headers("staff"), json={
        "session_id": "x", "operation_id": op, "draft_id": old["draft_id"], "draft_revision": old["revision"], "input_source": "manual"})
    assert out.status_code in (403, 409) and not out.json()["authorized"]


# ── The older chat route ──
@pytest.mark.parametrize("words", ["confirm", "haan", "bill save kar do", "Meena ke 500 udhaar likh do", "delete all bills", "cancel bill 1", "supplier ko 5000 bhej do"])
def test_the_older_chat_route_does_nothing_and_says_nothing_was_done(api, words):
    for context in ({}, {"role": "owner", "force_uia": True, "target_app": "notepad"}):
        out = api("/api/asistent/chat", message=words, context=context).json()
        action = (out.get("result") or {}).get("action")
        assert action in (None, "in_app_click", "in_app_query"), out
        assert not any(done in str(out).lower() for done in ("saved", "save ho gaya", "deleted", "transferred")), out
