"""
Tests for Sarthi Hands-Free (in-app DOM assistant, Hinglish CONTROL parser,
Staff vs Owner RBAC gating, safe in-app Auto mode, and opt-in local wake word).
"""

from __future__ import annotations

import base64
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.intent_router import route_utterance  # noqa: E402


def test_hinglish_control_parser_speed_and_ui_plans():
    nav_cases = [
        ("billing kholo", "switch_screen", "nav.billing", "billing"),
        ("khata dikhao", "switch_screen", "nav.khata", "daybook"),
        ("dashboard pe jao", "switch_screen", "nav.dashboard", "dashboard"),
        ("data sources kholo", "switch_screen", "nav.data_sources", "data"),
        ("insights dikhao", "switch_screen", "nav.insights", "insights"),
        ("maal kholo", "switch_screen", "nav.maal", "maal"),
        ("माल खोलो", "switch_screen", "nav.maal", "maal"),
        ("stock kholo", "switch_screen", "nav.maal", "maal"),
        ("hisaab kholo", "switch_screen", "nav.insights", "insights"),
        ("settings kholo", "switch_screen", "nav.settings", "settings"),
        ("pdf export karo", "export_pdf", "btn.export_pdf", None),
        ("excel nikalo", "export_excel", "btn.export_excel", None),
        ("neeche scroll karo", "scroll_page", "scroll.main", None),
        ("upar jao", "scroll_page", "scroll.main", None),
    ]

    t0 = time.perf_counter()
    for text, exp_sub, exp_id, exp_scr in nav_cases:
        res = route_utterance(text)
        assert res["intent_type"] == "CONTROL", f"Expected CONTROL for {text}: {res}"
        assert res["sub_intent"] == exp_sub, f"Wrong sub_intent for {text}: {res}"
        assert res["target_id"] == exp_id, f"Wrong target_id for {text}: {res}"
        assert res["risk"] == "safe_read_nav"
        assert len(res["ui_plan"]) >= 1
        if exp_scr is not None:
            assert res["target_screen"] == exp_scr
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    # 10 deterministic parses must finish well under 50 ms total (< 5 ms each)
    assert elapsed_ms < 50.0, f"Deterministic router too slow: {elapsed_ms:.2f} ms"


def test_devanagari_handsfree_routing():
    assert route_utterance("बिलिंग खोलो")["target_id"] == "nav.billing"
    assert route_utterance("डैशबोर्ड दिखाओ")["target_id"] == "nav.dashboard"
    assert route_utterance("नीचे स्क्रॉल करो")["target_id"] == "scroll.main"
    assert route_utterance("पीडीएफ एक्सपोर्ट करो")["target_id"] == "btn.export_pdf"
    r_khata = route_utterance("Sharma जी को 500 रुपये उधार लिख दो")
    assert r_khata["intent_type"] == "WRITE"
    assert r_khata["target_id"] == "form.khata_add"
    assert r_khata["amount_hint"] == 500.0
    # Phonetic Whisper punctuation/variants for navigation & khata
    assert route_utterance("Dashboard, Kolo.")["target_id"] == "nav.dashboard"
    assert route_utterance("dashboard kulu")["target_id"] == "nav.dashboard"
    assert route_utterance("Sharma ji ke 500 adha udhaar liktu.")["target_id"] == "form.khata_add"

    # Wake word / bare greeting must NOT route to DuckDB SQL preview; keep "hello how are you..." as UNKNOWN (i39)
    assert route_utterance("Hello Sarthi.")["sub_intent"] == "wake_greeting"
    assert route_utterance("Sarthi")["sub_intent"] == "wake_greeting"
    assert route_utterance("सारथी")["sub_intent"] == "wake_greeting"
    assert route_utterance("hello how are you doing today")["intent_type"] == "UNKNOWN"

    # Spoken confirmation / cancellation phrases (must NOT hijack "bill cancel karo")
    assert route_utterance("confirm kar do")["sub_intent"] == "confirm_pending"
    assert route_utterance("ise confirm kar do")["sub_intent"] == "confirm_pending"
    assert route_utterance("haan confirm")["sub_intent"] == "confirm_pending"
    assert route_utterance("कंफर्म कर दो")["sub_intent"] == "confirm_pending"
    assert route_utterance("कन्फ़र्म कर दो")["sub_intent"] == "confirm_pending"
    assert route_utterance("कॉन्फर्म कर दो")["sub_intent"] == "confirm_pending"
    assert route_utterance("cancel kar do")["sub_intent"] == "cancel_pending"
    assert route_utterance("bill cancel karo")["sub_intent"] == "cancel_bill"

    d_rep = route_utterance("ANGKITA ki jagah Ankita kar de")
    assert d_rep["sub_intent"] == "update_khata_draft"
    assert d_rep["patch"]["replace_from"] == "angkita"
    assert d_rep["patch"]["replace_to"] == "Ankita"

    # Live partial Khata draft editing (Description, Credit/Debit flip, Name, Amount)
    d1 = route_utterance("iske baare mein likh do ki yeh chini ka hai")
    assert d1["sub_intent"] == "update_khata_draft"
    assert "chini" in d1["patch"]["note"].lower()

    d2 = route_utterance("credit kar do")
    assert d2["sub_intent"] == "update_khata_draft"
    assert d2["patch"]["entry_type"] == "credit"

    d3 = route_utterance("naam change karke Ramesh kar do")
    assert d3["sub_intent"] == "update_khata_draft"
    assert d3["patch"]["customer"] == "Ramesh"

    d4 = route_utterance("amount change karke 350 kar do")
    assert d4["sub_intent"] == "update_khata_draft"
    assert d4["patch"]["amount"] == 350.0


def test_wake_word_extract_helper():
    import main as backend_main

    assert backend_main._extract_sarthi_wake("Sarthi") == (True, "")
    assert backend_main._extract_sarthi_wake("Hello Sarthi.") == (True, "")
    assert backend_main._extract_sarthi_wake("सारथी बिलिंग खोलो") == (True, "बिलिंग खोलो")
    assert backend_main._extract_sarthi_wake("Sarthi billing kholo") == (True, "billing kholo")
    assert backend_main._extract_sarthi_wake("chai peene chalein") == (False, "")


def test_prefilled_khata_write_forces_write_confirm_and_preserves_analytics():
    khata = route_utterance("Sharma ji ke 500 udhaar likh do")
    assert khata["intent_type"] == "WRITE"
    assert khata["sub_intent"] == "write_khata"
    assert khata["requires_confirmation"] is True
    assert khata["risk"] == "write_confirm"
    assert khata["target_id"] == "form.khata_add"
    assert khata["customer_hint"] == "Sharma"
    assert khata["amount_hint"] == 500.0
    # Upgrade 4 separated Billing POS (nav.billing) from Khata & Udhaar (nav.khata)
    assert [s["target_id"] for s in khata["ui_plan"]] == ["nav.khata", "form.khata_add"]
    assert khata["ui_plan"][1]["risk"] == "write_confirm"

    # Analytical "dikhao" queries must stay READ (not hijacked by navigation)
    assert route_utterance("daily sales trend dikhao")["intent_type"] == "READ"
    assert route_utterance("low stock list dikhao")["intent_type"] == "READ"
    assert route_utterance("Ramesh ka pending balance dikhao")["intent_type"] == "READ"


def test_rbac_blocks_staff_from_owner_controls_and_allows_safe_staff_nav(tmp_path, monkeypatch):
    monkeypatch.delenv("SUBMISSION_MODE", raising=False)
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "hf_rbac.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "1234")

    import main as backend_main

    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        # Owner can route to settings and cancel_bill
        r_own_settings = c.post("/api/intent/route", json={"text": "settings kholo"})
        assert r_own_settings.status_code == 200
        assert r_own_settings.json()["target_id"] == "nav.settings"

        r_own_cancel = c.post("/api/intent/route", json={"text": "bill cancel karo"})
        assert r_own_cancel.status_code == 200
        assert r_own_cancel.json()["target_id"] == "btn.cancel_bill"

        # Switch session to Staff
        sw = c.post("/api/auth/role", json={"role": "staff"})
        assert sw.status_code == 200
        sess_hdr = {"X-Dukaan-Session": sw.json()["session_id"]}

        # Staff CANNOT route to Owner-only targets (settings, cancel bill)
        r_st_settings = c.post("/api/intent/route", json={"text": "settings kholo"}, headers=sess_hdr)
        assert r_st_settings.status_code == 403

        r_st_cancel = c.post("/api/intent/route", json={"text": "invoice delete karo"}, headers=sess_hdr)
        assert r_st_cancel.status_code == 403

        # Staff CAN still open Billing, Khata, Dashboard, and prefill Khata
        assert c.post("/api/intent/route", json={"text": "billing kholo"}, headers=sess_hdr).status_code == 200
        assert c.post("/api/intent/route", json={"text": "Sharma ji ke 500 udhaar likh do"}, headers=sess_hdr).status_code == 200


def test_wake_word_default_off_and_plus_pro_gated(tmp_path, monkeypatch):
    monkeypatch.delenv("SUBMISSION_MODE", raising=False)
    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "hf_wake.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    monkeypatch.setenv("DUKAAN_OWNER_PIN", "1234")

    import main as backend_main

    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        # 1. Default OFF -> /api/asistent/wake and /wake-spot return 403
        assert c.post("/api/asistent/wake", json={"phrase": "Sarthi"}).status_code == 403
        assert c.post("/api/asistent/wake-spot", json={"audio_base64": "AAAA", "language": "auto"}).status_code == 403

        # 2. Switch to Lite keyboard-only + attempt wake_word_enabled=True -> still blocked because voice_pc is off
        c.post(
            "/api/system/setup",
            json={"completed": True, "mode_choice": "keyboard", "wake_word_enabled": True},
        )
        assert c.post("/api/asistent/wake", json={"phrase": "Sarthi"}).status_code == 403
        assert c.post("/api/asistent/wake-spot", json={"audio_base64": "AAAA", "language": "auto"}).status_code == 403

        # 3. Enable Voice (Plus/Pro switch) + Wake Word ON -> loopback wake & spotter succeed (200)
        s_on = c.post(
            "/api/system/setup",
            json={"completed": True, "mode_choice": "voice", "owner_switches": {"voice_enabled": True}, "wake_word_enabled": True},
        )
        assert s_on.status_code == 200
        assert s_on.json()["owner_switches"]["wake_word_enabled"] is True

        # Only trigger if hardware in test env supports voice_pc (PC mic feature resolved True)
        if s_on.json()["resolved"]["effective_features"].get("voice_pc"):
            w = c.post("/api/asistent/wake", json={"phrase": "Sarthi"})
            assert w.status_code == 200
            assert w.json()["triggered"] is True
            assert w.json()["phrase"] == "Sarthi"

            silent_pcm_b64 = base64.b64encode(b"\x00\x00" * 160).decode("ascii")
            ws = c.post("/api/asistent/wake-spot", json={"audio_base64": silent_pcm_b64, "language": "auto"})
            assert ws.status_code == 200
            assert ws.json()["woken"] is False


def test_voice_chunks_reuse_hardware_until_manual_refresh(tmp_path, monkeypatch):
    import main
    from unittest.mock import patch

    monkeypatch.setattr(main, "RUNTIME_DIR", tmp_path)
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "voice.duckdb"))
    monkeypatch.setenv("DUKAAN_OP_DB_PATH", str(tmp_path / "voice.sqlite"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    with TestClient(main.app, headers={"X-Dukaan-Token": main.LAUNCH_TOKEN}) as client:
        with patch.object(main, "probe_hardware", wraps=main.probe_hardware) as probe, \
                patch.object(main, "effective_features", return_value={"effective_features": {"voice_pc": True}}), \
                patch.object(main.resource_governor, "apply_profile"), \
                patch.object(main.skill_registry, "invoke", return_value={"transcript": "Sarthi"}):
            assert client.post("/api/system/setup", json={"mode_choice": "voice", "wake_word_enabled": True}).is_success
            assert probe.call_count == 1
            for _ in range(10):
                response = client.post("/api/asistent/wake-spot", json={"audio_base64": "AAAA", "language": "auto"})
                assert response.json()["woken"]
            assert client.post("/api/asistent/wake", json={"phrase": "Sarthi"}).is_success
            assert probe.call_count == 1
            assert client.get("/api/system/capabilities").is_success
            assert probe.call_count == 2


def test_windows_hardware_commands_have_no_console(tmp_path):
    import subprocess
    from unittest.mock import patch
    from capabilities.probe import _probe_disk_type_fast, _probe_printers_fast

    with patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
            patch.object(subprocess, "check_output", return_value="SSD") as run:
        assert _probe_disk_type_fast(tmp_path) == "SSD"
        assert _probe_printers_fast() == ["SSD"]
        assert run.call_count == 2
        for call in run.call_args_list:
            assert call.kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW
