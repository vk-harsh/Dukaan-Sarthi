"""Night 2 regression tests: backend English translations for jobs, forecasts, and voice language commands."""

from __future__ import annotations

import re

from bi_engine.intent_router import route_utterance
from bi_engine.sales_forecast import forecast_sales
from test_today import DAY, NOW, api, jobs, product, sell, shop  # noqa: F401

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
HINGLISH_MARKERS = re.compile(
    r"\b(mangwa|udhaar|kharid|galle|hisaab|abhi tak|din mein|bikta|bikri|cheezon|baaki|maal|pehle|pichle|daam|andaza|kaccha|pakka)\b",
    re.IGNORECASE,
)


def _assert_clean_english(text: str) -> None:
    assert text.strip(), "Empty English text"
    assert not DEVANAGARI.search(text), f"Devanagari leaked into English output: {text!r}"
    assert not HINGLISH_MARKERS.search(text), f"Hinglish leaked into English output: {text!r}"


def test_today_jobs_english_covers_all_kinds(shop):  # noqa: F811
    p_low = product(shop, "Widget", stock=3, price=500, cost_price=300)
    p_neg = product(shop, "Cable", stock=0, price=400, cost_price=250)
    p_slow = product(shop, "Old Lamp", stock=10, price=800, cost_price=600)
    p_nocost = product(shop, "Notebook", stock=20, price=300)

    sell(shop, p_low, 2, NOW - 2 * DAY, price=500)
    sell(shop, p_neg, 2, NOW - 2 * DAY, price=400)
    sell(shop, p_nocost, 3, NOW - 2 * DAY, price=300)
    sell(shop, p_slow, 1, NOW - 45 * DAY, price=800)
    sell(shop, p_low, 1, NOW - 20 * DAY, price=500, payment_mode="udhaar", customer_name="Ramesh")

    res_owner = jobs(shop, owner=True, lang="en", backup=None)
    assert res_owner["jobs"]
    for job in res_owner["jobs"]:
        _assert_clean_english(job["title"])
        _assert_clean_english(job["reason"])
        _assert_clean_english(job["action"]["label"])

    res_staff = jobs(shop, owner=False, lang="en", backup=None)
    for job in res_staff["jobs"]:
        _assert_clean_english(job["title"])
        _assert_clean_english(job["reason"])
        _assert_clean_english(job["action"]["label"])
        assert "cost" not in job["title"].lower()
        assert "profit" not in job["title"].lower()


def test_today_jobs_english_setup_new_shop(shop):  # noqa: F811
    res = jobs(shop, owner=True, lang="en", backup=None)
    assert len(res["jobs"]) == 3
    for job in res["jobs"]:
        _assert_clean_english(job["title"])
        _assert_clean_english(job["reason"])
        _assert_clean_english(job["action"]["label"])


def test_sales_forecast_english_messages(shop):  # noqa: F811
    few = forecast_sales(shop.ops.op_store, days=7, lang="en", now=NOW)
    assert not few["enough_data"]
    _assert_clean_english(few["message"])
    assert "more day" in few["message"].lower()

    pid = product(shop, "Rice", stock=100, price=1000)
    for d in range(1, 22):
        sell(shop, pid, 1 + (d % 3), NOW - d * DAY, price=1000)
    full = forecast_sales(shop.ops.op_store, days=7, lang="en", now=NOW)
    assert full["enough_data"]
    _assert_clean_english(full["message"])
    assert "estimate" in full["message"].lower()


def test_today_http_english_and_invalid_lang(api):  # noqa: F811
    jobs_en = api.get("/api/home/jobs?lang=en")
    assert jobs_en.status_code == 200
    for job in jobs_en.json()["jobs"]:
        _assert_clean_english(job["title"])
        _assert_clean_english(job["reason"])
        _assert_clean_english(job["action"]["label"])

    fc_en = api.get("/api/forecast/sales?days=7&lang=en")
    assert fc_en.status_code == 200
    _assert_clean_english(fc_en.json()["message"])

    assert api.get("/api/home/jobs?lang=fr").status_code == 422
    assert api.get("/api/forecast/sales?days=7&lang=fr").status_code == 422


def test_voice_language_switch_routes_english_separately():
    en_res = route_utterance("english karo")
    assert en_res["intent_type"] == "CONTROL"
    assert en_res["sub_intent"] == "set_ui_lang"
    assert en_res["ui_plan"][0]["target_id"] == "lang.en"
    assert en_res["ui_plan"][0]["payload"]["lang"] == "en"

    hinglish_res = route_utterance("hinglish karo")
    assert hinglish_res["ui_plan"][0]["target_id"] == "lang.hinglish"
    assert hinglish_res["ui_plan"][0]["payload"]["lang"] == "hinglish"

    hi_res = route_utterance("hindi karo")
    assert hi_res["ui_plan"][0]["target_id"] == "lang.hi"
    assert hi_res["ui_plan"][0]["payload"]["lang"] == "hi"
