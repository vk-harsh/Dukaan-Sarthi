"""Night 7A: which engine may answer, what it is told, and that it never holds up the counter."""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest
from fastapi.testclient import TestClient

from asistent import ollama_planner
from asistent.gemini_planner import names_to_hide, sanitize_for_gemini

QUESTION = "anything running scarce on shelves"
PLAN = json.dumps({"version": 1, "steps": [{"step_id": "s1", "tool": "get_low_stock_products", "args": {}}]})


class FakeOllama(ThreadingHTTPServer):
    """A loopback stand-in for the daemon that records every request."""

    daemon_threads = True

    def __init__(self):
        self.hits: list[tuple[str, str]] = []
        self.delay = 0.0
        self.trickle = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, payload):
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    if outer.trickle:
                        for byte in raw:
                            self.wfile.write(bytes([byte]))
                            self.wfile.flush()
                            time.sleep(0.2)
                    else:
                        self.wfile.write(raw)
                except OSError:
                    pass

            def do_GET(self):
                outer.hits.append((self.path, ""))
                self._send({"models": [{"name": "qwen2.5:3b"}]})

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                outer.hits.append((self.path, body))
                time.sleep(outer.delay)
                self._send({"response": PLAN})

        super().__init__(("127.0.0.1", 0), Handler)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


@pytest.fixture
def ollama():
    server = FakeOllama()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def app(tmp_path, monkeypatch, ollama):
    for key, value in {
        "DUKAAN_DATA_DIR": str(tmp_path),
        "DUKAAN_DB_PATH": str(tmp_path / "n7.duckdb"),
        "DUKAAN_OP_DB_PATH": str(tmp_path / "n7.sqlite"),
        "DUKAAN_DISABLE_OS_HOOKS": "1",
        "SUBMISSION_MODE": "0",
        "DUKAAN_OWNER_PIN": "6666",
    }.items():
        monkeypatch.setenv(key, value)
    import main

    monkeypatch.setattr(main, "DEFAULT_OLLAMA_HOST", ollama.url)
    monkeypatch.setattr(main, "_AI_PROVIDER", "local")
    monkeypatch.setattr(main, "_OLLAMA_MODEL", "qwen2.5:3b")
    monkeypatch.setattr(main, "_STRICT_OFFLINE", False)
    monkeypatch.setattr(main, "_GEMINI_API_KEY", "")
    monkeypatch.setattr(main, "_FORECAST_CACHE", main.ForecastCache())
    with TestClient(main.app, headers={"X-Dukaan-Token": main.LAUNCH_TOKEN}) as client:
        yield client, main


def ask(client, text=QUESTION, **extra):
    return client.post("/api/intent/route", json={"text": text, "planner_mode": "bounded", "lang": "en", **extra}).json()


# ── Which engine answers ──────────────────────────────────────────────────

@pytest.mark.parametrize("role", ["owner", "staff"])
@pytest.mark.parametrize("submission", ["0", "1"])
@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("provider", ["local", "ollama", "gemini", "gemini_without_key"])
def test_provider_matrix(app, ollama, monkeypatch, provider, strict, submission, role):
    client, main = app
    gemini_calls = []

    def fake_gemini(*args, **kwargs):
        gemini_calls.append(args)
        return {"ok": False, "error": "mock"}

    monkeypatch.setattr(main, "plan_bounded_with_gemini", fake_gemini)
    monkeypatch.setattr(main, "_AI_PROVIDER", provider.split("_")[0])
    monkeypatch.setattr(main, "_GEMINI_API_KEY", "mock-key" if provider == "gemini" else "")
    monkeypatch.setattr(main, "_STRICT_OFFLINE", strict)
    monkeypatch.setenv("SUBMISSION_MODE", submission)
    main.privacy_router.set_local_mode(False)
    if role == "staff":
        monkeypatch.setattr(main, "_current_role", lambda req: "staff")

    out = ask(client)
    models_on = not strict and submission == "0"
    assert bool(ollama.hits) == (models_on and provider == "ollama")
    assert bool(gemini_calls) == (models_on and provider == "gemini")
    assert out["ai_used"] == ("ollama" if ollama.hits else "local")
    assert not out.get("ui_plan"), "a model never opens or fills a form"


def test_no_other_route_reaches_a_model(app, ollama, monkeypatch):
    client, main = app
    client.post("/api/products", json={"product_name": "Soap", "unit_price": 30, "unit": "pcs", "opening_stock": 5})
    tables = client.get("/api/tables").json()
    names = [t["name"] if isinstance(t, dict) else t for t in tables.get("tables", [])] or ["live_sales"]
    monkeypatch.setattr(main, "_STRICT_OFFLINE", True)
    client.post("/api/nl2sql", json={"question": "zyx qwv plmk", "active_tables": names[:1]})
    assert not hasattr(main.nl_to_sql_skill, "ollama_host"), "questions are turned into SQL by rules only"

    monkeypatch.setattr(main.vision_driver, "inspect_screen", lambda *a, **k: pytest.fail("the screen was read"))
    monkeypatch.setattr(main.uia_driver, "execute_action", lambda *a, **k: pytest.fail("another program was controlled"))
    for context in ({"force_vision": True}, {"force_uia": True, "target_app": "notepad"}):
        out = client.post("/api/asistent/chat", json={"message": "zyx qwv", "context": context}).json()
        assert out["success"] is False
    assert ollama.hits == []


@pytest.mark.parametrize("planner_mode", ["bounded", "legacy"])
@pytest.mark.parametrize("change", ["strict", "role", "provider"])
def test_answer_is_dropped_when_settings_change_midway(app, monkeypatch, planner_mode, change):
    client, main = app
    main.privacy_router.set_local_mode(False)
    monkeypatch.setattr(main, "_AI_PROVIDER", "gemini")
    monkeypatch.setattr(main, "_GEMINI_API_KEY", "mock-key")
    real_role = main._current_role
    switched = []
    monkeypatch.setattr(main, "_current_role", lambda req: "staff" if switched else real_role(req))

    def answer(*args, **kwargs):
        if change == "strict":
            main._STRICT_OFFLINE = True
        elif change == "provider":
            main._AI_PROVIDER = "local"
        else:
            switched.append(1)
        if planner_mode == "legacy":
            return {"intent_type": "CONTROL", "sub_intent": "switch_screen", "target_id": "nav.settings"}
        return {"ok": True, "kind": "unsupported", "reason": "LATE ANSWER"}

    monkeypatch.setattr(main, "plan_with_gemini", answer)
    monkeypatch.setattr(main, "plan_bounded_with_gemini", answer)
    out = ask(client, planner_mode=planner_mode)
    assert out["ai_used"] == "local" and out["fallback_to_local"] is True
    assert out.get("target_id") != "nav.settings" and "LATE" not in str(out.get("message"))


# ── What a model is told ──────────────────────────────────────────────────

def test_names_numbers_and_contacts_are_hidden():
    many = [f"Customer {i:04d}" for i in range(300)]
    names = names_to_hide(["Ramesh Sharma", "शर्मा जी", "Zed", *many], ["Amul Taaza"])
    for text, secret in (
        ("kya Sharma theek hai", "Sharma"),
        ("शर्मा का हाल बताओ", "शर्मा"),
        ("what about Zed", "Zed"),
        ("kya Amul Taaza chalta hai", "Taaza"),
        ("woh 4567 wala theek hai", "4567"),
        ("likho a@b.co par", "a@b.co"),
        ("call 9876543210 now", "9876543210"),
    ):
        hidden, _, safe = sanitize_for_gemini(text, names)
        assert safe and secret not in hidden, hidden
    assert sanitize_for_gemini("top 5 for next 30 days", names)[0] == "top 5 for next 30 days"


@pytest.mark.parametrize("planner_mode", ["bounded", "legacy"])
def test_gemini_wire_never_carries_shop_data(app, monkeypatch, planner_mode):
    client, main = app
    client.post("/api/customers", json={"name": "Zorawar Sentinel", "mobile": "9000000099", "confirmed": True})
    main.privacy_router.set_local_mode(False)
    monkeypatch.setattr(main, "_AI_PROVIDER", "gemini")
    monkeypatch.setattr(main, "_GEMINI_API_KEY", "mock-key")
    sent = []

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            sent.append(json.dumps(kwargs["json"], ensure_ascii=False))
            raise RuntimeError("offline")

    monkeypatch.setattr("httpx.Client", Client)
    text = "zyx qwv Sentinel plmk 98765 wibble"
    ask(client, text, planner_mode=planner_mode)
    assert sent, "the question should have reached the mocked provider"
    assert "Sentinel" not in sent[0] and "98765" not in sent[0]

    # No list of names means nothing can be hidden, so nothing is sent.
    sent.clear()
    monkeypatch.setattr(main.shop_ops, "list_customers", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("busy")))
    out = ask(client, text, planner_mode=planner_mode)
    assert sent == [] and out["fallback_to_local"] is True


# ── It never holds up the counter ─────────────────────────────────────────

def test_slow_trickle_ends_at_the_deadline(ollama):
    ollama.trickle = True
    start = time.monotonic()
    out = ollama_planner.plan_bounded_with_ollama(QUESTION, "owner", "t1", "qwen2.5:3b", ollama.url, timeout_sec=1.0)
    assert out["error_kind"] == "timeout"
    assert time.monotonic() - start < 1.6


def test_stop_returns_at_once(ollama):
    ollama.delay = 3.0
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    start = time.monotonic()
    out = ollama_planner.plan_bounded_with_ollama(QUESTION, "owner", "t2", "qwen2.5:3b", ollama.url, timeout_sec=5.0, is_cancelled=stop.is_set)
    assert out["error_kind"] == "cancelled"
    assert time.monotonic() - start < 1.0


def _worst_wait_while(client, work, seconds):
    """Longest wait for a bill screen read and a built-in question while `work` runs."""
    worst = {"billing": 0.0, "question": 0.0}
    thread = threading.Thread(target=work)
    thread.start()
    time.sleep(0.2)
    ends = time.monotonic() + seconds
    rounds = 0
    while time.monotonic() < ends:
        for name, call in (
            ("billing", lambda: client.get("/api/bills")),
            ("question", lambda: ask(client, "What did we sell today?", session_id="other")),
        ):
            start = time.monotonic()
            result = call()
            assert getattr(result, "status_code", 200) == 200
            worst[name] = max(worst[name], time.monotonic() - start)
        rounds += 1
    assert thread.is_alive(), "the slow work must still be running while we measure"
    thread.join()
    assert rounds >= 2
    print("worst wait (s):", {k: round(v, 3) for k, v in worst.items()}, "rounds", rounds)
    return max(worst.values())


def test_counter_stays_quick_while_ollama_thinks(app, ollama, monkeypatch):
    client, main = app
    monkeypatch.setattr(main, "_AI_PROVIDER", "ollama")
    ollama.delay = 2.5
    out = []
    worst = _worst_wait_while(client, lambda: out.append(ask(client, session_id="slow")), 1.5)
    assert worst < 1.0
    assert out[0]["ai_used"] == "ollama"


def test_counter_stays_quick_while_speech_is_recognised(app, monkeypatch):
    client, main = app
    from asistent.voice import VoiceResult

    monkeypatch.setattr(main.voice_skill, "transcribe_audio", lambda *a, **k: (time.sleep(2.5), VoiceResult(transcript=""))[1])
    import base64

    audio = base64.b64encode(b"\x00\x10" * 16000).decode()
    worst = _worst_wait_while(client, lambda: client.post("/api/asistent/voice", json={"audio_base64": audio, "language": "en"}), 1.5)
    assert worst < 1.0


# ── Voice ─────────────────────────────────────────────────────────────────

def test_missing_speech_model_never_invents_a_command(monkeypatch, tmp_path):
    from asistent import voice

    monkeypatch.setattr(voice, "WHISPER_AVAILABLE", False)
    tone = np.sin(np.linspace(0, 2000, 32000)).astype(np.float32)
    out = voice.VoiceCommandSkill().transcribe_audio(tone)
    assert (out.transcript, out.fast_path_action, out.error_code) == ("", None, "speech_model_missing")


def test_speech_model_is_only_read_from_this_computer(monkeypatch, tmp_path):
    from asistent import voice

    asked = []

    class Model:
        def __init__(self, size, **kwargs):
            asked.append(kwargs.get("local_files_only"))
            raise RuntimeError("not on disk")

    monkeypatch.setitem(sys.modules, "faster_whisper", type("M", (), {"WhisperModel": Model}))
    monkeypatch.setattr(voice, "WHISPER_AVAILABLE", True)
    voice.VoiceCommandSkill(download_root=str(tmp_path))._load_model()
    assert asked and all(asked)


# ── One forecast ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("seed", [7, 11])
def test_reports_home_and_sarthi_agree_on_tomorrow(app, seed, tmp_path):
    client, main = app
    from datetime import datetime, timedelta

    rng = np.random.default_rng(seed)
    with main.op_store.transaction() as conn:
        for back in range(1, 91):
            day = datetime.now() - timedelta(days=back)
            paise = int(rng.normal(4000, 900) * 100)
            conn.execute(
                "INSERT INTO bills (invoice_no, fy_label, customer_name, payment_mode, doc_type, taxable_paise, gst_paise, "
                "total_paise, items_json, shop_snapshot_json, created_at, business_date, paid_paise) "
                "VALUES (?, '26-27', 'Walk-in', 'cash', 'bill', ?, 0, ?, '[]', '{}', ?, ?, ?)",
                (f"S{back}", paise, paise, day.isoformat(), day.date().isoformat(), paise),
            )
    reports = client.get("/api/forecast/evaluate?horizon=7&lang=en").json()["tomorrow"]
    home = client.get("/api/forecast/sales?lang=en").json()["tomorrow"]
    said = ask(client, "What are tomorrow's expected sales?")
    assert reports == home
    assert f"{reports['expected']:,}" in said["message"] and reports["business_date"] in said["message"]
    assert reports["business_date"] == (datetime.now().date() + timedelta(days=1)).isoformat()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows console behaviour")
def test_windows_version_is_read_without_opening_a_console(monkeypatch):
    import platform
    import subprocess

    import main  # noqa: F401  (installs the replacement)

    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: pytest.fail("a command window was opened"))
    assert platform.win32_ver()[1].startswith("10.")
