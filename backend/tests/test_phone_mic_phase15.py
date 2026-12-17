"""
Phase 15 (G1-G4) Phone-as-Microphone Gateway security, TLS, QR & loopback tests.
All tests run offline over loopback/TestClient; real Android/iPhone testing is BLOCKED-ON-HUMAN.
"""

from __future__ import annotations

import io
import socket
import ssl
import sys
import time
import urllib.request
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from voice_gateway.gateway import MAX_AUDIO_BYTES, PhoneMicGateway, validate_gateway_bind_ip
from voice_gateway.qr_svg import generate_qr_svg


def _make_wav_bytes(duration_s: float = 0.5, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_s * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x01\x00" * n_frames)
    return buf.getvalue()


def test_g1_g2_bind_ip_validation_refuses_wildcard_and_public():
    # RFC1918 private IPs allowed
    assert validate_gateway_bind_ip("192.168.43.10") == "192.168.43.10"
    assert validate_gateway_bind_ip("10.0.0.2") == "10.0.0.2"
    assert validate_gateway_bind_ip("172.16.5.9") == "172.16.5.9"

    # Wildcard, public, link-local, IPv6 refused
    for bad in ("0.0.0.0", "8.8.8.8", "1.1.1.1", "169.254.1.2", "::", "::1", "not-an-ip", "127.0.0.1"):
        with pytest.raises(ValueError):
            validate_gateway_bind_ip(bad, allow_loopback=False)

    # Loopback allowed only explicitly for test harness
    assert validate_gateway_bind_ip("127.0.0.1", allow_loopback=True) == "127.0.0.1"


def test_g2_qr_svg_and_minimal_route_isolation(tmp_path: Path):
    gw = PhoneMicGateway(cert_dir=tmp_path / "certs")
    info = gw.configure(bind_ip="192.168.137.1", port=8443, use_tls=False, allow_testclient_host=True)
    assert info["qr_svg"].startswith("<svg")
    assert "</svg>" in info["qr_svg"]
    assert "pair=" in info["pairing_url"]

    assert gw.app is not None
    paths = {r.path for r in gw.app.routes if hasattr(r, "path")}
    # Main BI/khata/billing/system routes MUST NEVER exist on gateway
    for forbidden in ("/api/nl2sql", "/api/khata/commit", "/api/bills", "/api/system/capabilities", "/api/settings"):
        assert forbidden not in paths
    # Only phone UI, status, pair, audio, disconnect, text routes exist
    assert {"/", "/api/phone/status", "/api/phone/pair", "/api/phone/audio", "/api/phone/disconnect", "/api/phone/text"}.issubset(paths)


def test_g2_g3_g4_pairing_replay_expiry_single_device_rate_limit_and_fuzz(tmp_path: Path):
    routed_calls = []

    def _on_audio(raw: bytes, fmt: str) -> str:
        return "Sharma ji ko 500 udhaar likho"

    def _on_transcript(txt: str, src: str) -> dict:
        call = {"intent": "WRITE", "text": txt, "source": src}
        routed_calls.append(call)
        return dict(call)

    gw = PhoneMicGateway(cert_dir=tmp_path / "certs", on_audio=_on_audio, on_transcript=_on_transcript)
    info = gw.configure(
        bind_ip="127.0.0.1",
        port=8443,
        allow_loopback=True,
        pair_ttl_s=60.0,
        idle_timeout_s=120.0,
        text_fallback_enabled=False,
        allow_testclient_host=True,
        use_tls=False,
    )
    pair_token = info["pairing_url"].split("pair=")[1]
    client = TestClient(gw.app)

    # Check UI serves Push-to-Talk page without external URLs
    ui_resp = client.get("/")
    assert ui_resp.status_code == 200
    assert "Hold to Talk" in ui_resp.text
    assert "wakeLock" in ui_resp.text
    assert "https://" not in ui_resp.text.split("<script>")[0]  # no CDN CSS/fonts

    # Wrong Origin / wrong Host rejected
    assert client.get("/api/phone/status", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/phone/status", headers={"Host": "evil.example:8443"}).status_code == 403

    # Pair succeeds once
    p1 = client.post("/api/phone/pair", json={"pair_token": pair_token, "device_label": "Pixel-Shop"})
    assert p1.status_code == 200
    dev_token = p1.json()["device_token"]

    # Second device refused with 409 while first is active
    p2 = client.post("/api/phone/pair", json={"pair_token": pair_token, "device_label": "Second-Phone"})
    assert p2.status_code == 409

    # Valid WAV accepted, routes READ/WRITE, WRITE forces PC confirm, zero raw audio saved on disk
    wav = _make_wav_bytes(0.4)
    au = client.post("/api/phone/audio?duration_s=0.4", content=wav, headers={"X-Phone-Token": dev_token, "Content-Type": "audio/wav"})
    assert au.status_code == 200
    body = au.json()
    assert body["requires_pc_confirm"] is True
    assert not (tmp_path / "certs" / "debug_audio").exists()

    # Text fallback OFF by default -> 403
    assert client.post("/api/phone/text", json={"text": "aaj ki sale"}, headers={"X-Phone-Token": dev_token}).status_code == 403

    # Fuzz malformed, empty, bad container, overduration & >1MiB payloads cleanly (no 500 crashes)
    for bad_payload in (b"", b"short", b"RIFF" + b"\x00" * 40, b"\xff" * 2048):
        r = client.post("/api/phone/audio", content=bad_payload, headers={"X-Phone-Token": dev_token, "Content-Type": "audio/wav"})
        assert r.status_code == 400
    assert client.post("/api/phone/audio?duration_s=25", content=wav, headers={"X-Phone-Token": dev_token}).status_code == 400
    huge = b"RIFF" + b"\x00" * (MAX_AUDIO_BYTES + 100)
    assert client.post("/api/phone/audio", content=huge, headers={"X-Phone-Token": dev_token}).status_code == 413

    # Disconnect ("Phone hatao") revokes active device token and refuses replay of old pair_token
    gw.disconnect_device()
    assert client.post("/api/phone/audio", content=wav, headers={"X-Phone-Token": dev_token}).status_code == 401
    assert client.post("/api/phone/pair", json={"pair_token": pair_token}).status_code == 401

    # Rate limit after repeated bad auth (>5 within 60s)
    for _ in range(5):
        client.post("/api/phone/pair", json={"pair_token": "wrong-token"})
    assert client.post("/api/phone/pair", json={"pair_token": "wrong-token"}).status_code == 429


def test_g4_pair_expiry_and_idle_auto_off(tmp_path: Path):
    gw = PhoneMicGateway(cert_dir=tmp_path / "certs")
    info = gw.configure(
        bind_ip="127.0.0.1",
        port=8444,
        allow_loopback=True,
        pair_ttl_s=0.05,
        idle_timeout_s=0.5,
        allow_testclient_host=True,
        use_tls=False,
    )
    pair_token = info["pairing_url"].split("pair=")[1]
    time.sleep(0.08)
    client = TestClient(gw.app)
    assert client.post("/api/phone/pair", json={"pair_token": pair_token}).status_code == 401

    # Idle auto-off triggers after timeout
    time.sleep(0.55)
    assert gw.check_idle_and_expire() is True
    assert client.get("/api/phone/status").status_code == 503


def test_g4_real_loopback_https_tls_gateway(tmp_path: Path):
    # Pick a free ephemeral loopback port
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    gw = PhoneMicGateway(
        cert_dir=tmp_path / "tls_certs",
        on_audio=lambda raw, fmt: "aaj ki sale batao",
        on_transcript=lambda txt, src: {"intent": "READ", "transcript": txt, "requires_pc_confirm": False},
    )
    info = gw.start_server(bind_ip="127.0.0.1", port=port, allow_loopback=True, use_tls=True)
    assert info["cert_fingerprint"]
    pair_token = info["pairing_url"].split("pair=")[1]

    try:
        # Wait up to 3s for HTTPS uvicorn thread to bind
        unverified = ssl._create_unverified_context()
        resp_body = None
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"https://127.0.0.1:{port}/api/phone/status", context=unverified, timeout=1.0) as r:
                    resp_body = r.read().decode("utf-8")
                break
            except Exception:
                time.sleep(0.1)
        assert resp_body is not None and '"enabled":true' in resp_body.lower()

        # Complete full HTTPS pair -> WAV audio upload over loopback TLS
        import json as _json
        pair_req = urllib.request.Request(
            f"https://127.0.0.1:{port}/api/phone/pair",
            data=_json.dumps({"pair_token": pair_token, "device_label": "TLS-Loopback"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(pair_req, context=unverified, timeout=2.0) as pr:
            dev_tok = _json.loads(pr.read())["device_token"]

        wav = _make_wav_bytes(0.3)
        aud_req = urllib.request.Request(
            f"https://127.0.0.1:{port}/api/phone/audio?duration_s=0.3",
            data=wav,
            headers={"X-Phone-Token": dev_tok, "Content-Type": "audio/wav"},
            method="POST",
        )
        with urllib.request.urlopen(aud_req, context=unverified, timeout=2.0) as ar:
            ares = _json.loads(ar.read())
            assert ares["ok"] is True
            assert ares["transcript"] == "aaj ki sale batao"
    finally:
        gw.stop_server()
