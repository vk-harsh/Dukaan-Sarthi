"""
Phase 15 (G2-G4): Isolated Minimal HTTPS Phone-as-Microphone Gateway.
- Exposes ONLY audio, pairing, status & phone UI routes (never BI/SQL/khata).
- Default OFF. Binds ONLY to one RFC1918 private IPv4 (loopback allowed only in local tests).
- One-time short-lived QR pairing token, single active device, rate-limiting, idle auto-off,
  Host/Origin validation, size/duration/rate caps, zero disk storage unless debug enabled.
"""

from __future__ import annotations

import hashlib
import io
import ipaddress
import secrets
import ssl
import struct
import threading
import time
import wave
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from voice_gateway.qr_svg import generate_qr_svg
from voice_gateway.tls_cert import generate_self_signed_cert

_RFC1918_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)

MAX_AUDIO_BYTES = 1_048_576  # 1 MiB cap per utterance
MAX_AUDIO_DURATION_SEC = 15.0
MAX_AUDIO_PER_MINUTE = 20
MAX_FAILED_AUTH_PER_MIN = 5


def is_rfc1918_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address((ip_str or "").strip())
    except ValueError:
        return False
    if addr.version != 4 or addr.is_unspecified or addr.is_multicast or addr.is_link_local or addr.is_loopback:
        return False
    return any(addr in net for net in _RFC1918_NETS)


def validate_gateway_bind_ip(ip_str: str, allow_loopback: bool = False) -> str:
    clean = (ip_str or "").strip()
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError as exc:
        raise ValueError(f"Invalid IP address for Phone Mic Gateway: {clean!r}") from exc
    if addr.version != 4:
        raise ValueError("Only IPv4 private addresses are allowed for Phone Mic Gateway.")
    if addr.is_unspecified:
        raise ValueError("Wildcard bind 0.0.0.0 is forbidden for Phone Mic Gateway.")
    if allow_loopback and addr.is_loopback:
        return str(addr)
    if not is_rfc1918_ip(clean):
        raise ValueError(
            f"Refusing non-RFC1918 IP {clean!r}. Gateway binds only to a single private LAN IP (10.x/172.16-31.x/192.168.x)."
        )
    return str(addr)


def validate_audio_payload(raw_bytes: bytes, content_type: str = "", claimed_duration_s: Optional[float] = None) -> Dict[str, Any]:
    """
    Fuzz-safe audio validation: accepts valid WAV PCM or browser WebM/Opus headered chunks
    within byte/duration caps without touching disk or crashing on malformed data.
    """
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) < 16:
        raise ValueError("Empty or truncated audio payload.")
    if len(raw_bytes) > MAX_AUDIO_BYTES:
        raise OverflowError(f"Audio payload exceeds max limit ({len(raw_bytes)} > {MAX_AUDIO_BYTES} bytes).")
    if claimed_duration_s is not None and (claimed_duration_s <= 0 or claimed_duration_s > MAX_AUDIO_DURATION_SEC):
        raise ValueError(f"Audio duration must be between 0 and {MAX_AUDIO_DURATION_SEC}s.")

    head = bytes(raw_bytes[:16])
    # WAV container check (header RIFF....WAVE)
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        try:
            with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
                channels = wf.getnchannels()
                rate = wf.getframerate()
                frames = wf.getnframes()
                if channels not in (1, 2) or rate < 8000 or rate > 96000:
                    raise ValueError("Unsupported WAV channels or sample rate.")
                dur = frames / float(rate)
                if dur <= 0 or dur > MAX_AUDIO_DURATION_SEC:
                    raise ValueError(f"WAV duration {dur:.2f}s outside allowed 0..{MAX_AUDIO_DURATION_SEC}s window.")
                return {"format": "wav", "duration_s": round(dur, 3), "sample_rate": rate, "bytes": len(raw_bytes)}
        except ValueError:
            raise
        except (wave.Error, struct.error, EOFError) as exc:
            raise ValueError(f"Malformed WAV audio data: {exc}") from exc

    # WebM/EBML (1A 45 DF A3) or Ogg (OggS) or MP4/M4A (ftyp at offset 4) from mobile browsers
    if head[:4] == b"\x1a\x45\xdf\xa3" or head[:4] == b"OggS" or head[4:8] == b"ftyp":
        if "audio" in content_type or "webm" in content_type or "ogg" in content_type or not content_type:
            return {"format": "container", "duration_s": claimed_duration_s or 1.0, "bytes": len(raw_bytes)}

    raise ValueError("Unrecognized or malformed audio container header.")


PHONE_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no"/>
<title>Dukaan Sarthi - Phone Mic</title>
<style>
  * { box-sizing: border-box; font-family: system-ui, -apple-system, 'Noto Sans Devanagari', sans-serif; }
  body { margin: 0; background: linear-gradient(160deg,#eff6ff,#dbeafe); color: #0f172a; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 16px; }
  .card { width: 100%; max-width: 420px; background: rgba(255,255,255,0.88); border: 1px solid #bfdbfe; border-radius: 24px; padding: 24px; box-shadow: 0 20px 50px rgba(30,58,138,0.12); text-align: center; }
  .badge { display: inline-flex; align-items: center; gap: 8px; padding: 6px 14px; border-radius: 999px; font-size: 13px; font-weight: 700; margin-bottom: 16px; }
  .ok { background: #dcfce7; color: #166534; }
  .off { background: #fee2e2; color: #991b1b; }
  .mic-live { background: #fef3c7; color: #92400e; }
  .ptt { width: 180px; height: 180px; border-radius: 999px; border: none; background: #2563eb; color: #fff; font-size: 18px; font-weight: 800; cursor: pointer; touch-action: none; user-select: none; box-shadow: 0 12px 30px rgba(37,99,235,0.35); transition: transform .12s, background .15s; margin: 14px auto; display: flex; flex-direction: column; align-items: center; justify-content: center; }
  .ptt.recording { background: #dc2626; transform: scale(1.06); box-shadow: 0 0 0 14px rgba(220,38,38,0.18); }
  .ptt:disabled { background: #94a3b8; cursor: not-allowed; box-shadow: none; }
  .help { font-size: 14px; color: #334155; line-height: 1.45; margin: 10px 0 16px; }
  .log { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 14px; padding: 10px 12px; font-size: 13px; text-align: left; min-height: 54px; color: #1e293b; }
  .fallback { margin-top: 16px; padding-top: 14px; border-top: 1px dashed #cbd5e1; text-align: left; }
  .warn { font-size: 12px; color: #9a3412; background: #ffedd5; padding: 8px 10px; border-radius: 10px; margin-bottom: 8px; }
  input[type=text] { width: 100%; padding: 10px 12px; border: 1px solid #93c5fd; border-radius: 10px; font-size: 15px; }
  .btn-sm { margin-top: 8px; width: 100%; padding: 10px; border-radius: 10px; border: none; background: #0f172a; color: #fff; font-weight: 700; cursor: pointer; }
</style>
</head>
<body>
<div class="card">
  <h2 style="margin:0 0 8px;font-size:20px;">__ASSISTANT_NAME__ Phone Mic</h2>
  <div id="connBadge" class="badge off">Disconnected</div>
  <div id="micBadge" class="badge" style="display:none;">MIC ACTIVE</div>
  <div>
    <button id="pttBtn" class="ptt" disabled>
      <span style="font-size:32px;margin-bottom:6px;">&#127908;</span>
      <span id="pttLabel">Hold to Talk</span>
    </button>
  </div>
  <p class="help">
    Button dabaye rakhein aur bolein. Chhodte hi mic turant band ho jayega (max 15s).
    <br/><strong>Note:</strong> Bill/Khata WRITE hamesha PC screen par confirm hoga.
  </p>
  <div id="statusLog" class="log">Pairing check ho raha hai...</div>
  __TEXT_FALLBACK_HTML__
</div>
<script>
(() => {
  const params = new URLSearchParams(window.location.search);
  const pairToken = params.get('pair') || '';
  let sessionToken = sessionStorage.getItem('ds_phone_session') || '';
  let recorder = null;
  let stream = null;
  let stopTimer = null;
  let wakeLock = null;
  const connBadge = document.getElementById('connBadge');
  const micBadge = document.getElementById('micBadge');
  const pttBtn = document.getElementById('pttBtn');
  const pttLabel = document.getElementById('pttLabel');
  const logEl = document.getElementById('statusLog');

  function setConn(connected, text) {
    connBadge.className = 'badge ' + (connected ? 'ok' : 'off');
    connBadge.textContent = text;
    pttBtn.disabled = !connected;
  }
  async function acquireWake() {
    try { if ('wakeLock' in navigator && !wakeLock) wakeLock = await navigator.wakeLock.request('screen'); } catch (_) {}
  }
  async function releaseWake() {
    try { if (wakeLock) { await wakeLock.release(); wakeLock = null; } } catch (_) {}
  }
  async function initPair() {
    if (pairToken && !sessionToken) {
      const r = await fetch('/api/phone/pair', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({pair_token: pairToken, device_label: navigator.userAgent.slice(0, 48)})
      });
      const d = await r.json();
      if (!r.ok) { setConn(false, 'Pairing Failed'); logEl.textContent = d.detail || 'Pairing rejected.'; return; }
      sessionToken = d.device_token;
      sessionStorage.setItem('ds_phone_session', sessionToken);
      history.replaceState({}, '', '/');
    }
    if (sessionToken) {
      setConn(true, 'Connected');
      logEl.textContent = 'Ready! Bolne ke liye neela button dabaye rakhein.';
      acquireWake();
    } else {
      setConn(false, 'QR Scan Required');
      logEl.textContent = 'PC screen se naya QR code scan karein.';
    }
  }
  async function stopRecording() {
    if (stopTimer) { clearTimeout(stopTimer); stopTimer = null; }
    pttBtn.classList.remove('recording');
    micBadge.style.display = 'none';
    pttLabel.textContent = 'Hold to Talk';
    if (recorder && recorder.state === 'recording') recorder.stop();
    if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
  }
  async function startRecording(e) {
    e.preventDefault();
    if (!sessionToken || pttBtn.disabled) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      logEl.textContent = 'Mic requires HTTPS secure context. Accept self-signed cert once or use Text option.';
      return;
    }
    try {
      await acquireWake();
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks = [];
      recorder = new MediaRecorder(stream);
      const t0 = Date.now();
      recorder.ondataavailable = ev => { if (ev.data.size > 0) chunks.push(ev.data); };
      recorder.onstop = async () => {
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
        const dur = Math.max(0.2, (Date.now() - t0) / 1000);
        const r = await fetch('/api/phone/audio?duration_s=' + dur.toFixed(2), {
          method: 'POST',
          headers: { 'X-Phone-Token': sessionToken, 'Content-Type': blob.type || 'audio/webm' },
          body: blob
        });
        const d = await r.json();
        logEl.textContent = r.ok ? (d.message || d.transcript || 'Sent to PC') : (d.detail || 'Rejected');
        if (r.status === 401 || r.status === 403) { sessionToken = ''; setConn(false, 'Disconnected'); releaseWake(); }
      };
      recorder.start();
      pttBtn.classList.add('recording');
      micBadge.className = 'badge mic-live';
      micBadge.style.display = 'inline-flex';
      pttLabel.textContent = 'Listening...';
      stopTimer = setTimeout(stopRecording, 14500);
    } catch (err) {
      logEl.textContent = 'Mic error: ' + err.message;
      stopRecording();
    }
  }
  pttBtn.addEventListener('pointerdown', startRecording);
  ['pointerup','pointercancel','pointerleave'].forEach(ev => pttBtn.addEventListener(ev, stopRecording));
  const txtBtn = document.getElementById('sendTextBtn');
  if (txtBtn) {
    txtBtn.addEventListener('click', async () => {
      const val = document.getElementById('txtInput').value.trim();
      if (!val || !sessionToken) return;
      const r = await fetch('/api/phone/text', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Phone-Token': sessionToken },
        body: JSON.stringify({ text: val })
      });
      const d = await r.json();
      logEl.textContent = r.ok ? (d.message || 'Sent') : (d.detail || 'Rejected');
      document.getElementById('txtInput').value = '';
    });
  }
  initPair();
})();
</script>
</body>
</html>
"""


@dataclass
class PhoneGatewayState:
    bind_ip: str
    port: int
    allowed_origin: str
    assistant_name: str = "Sarthi"
    pair_ttl_s: float = 180.0
    idle_timeout_s: float = 300.0
    text_fallback_enabled: bool = False
    debug_store_audio: bool = False
    trusted_phone_confirm: bool = False
    allow_testclient_host: bool = False

    enabled: bool = True
    pair_token: str = ""
    pair_token_issued_at: float = 0.0
    pair_token_used: bool = False

    paired_device_token: str = ""
    paired_device_label: str = ""
    paired_at: float = 0.0
    last_activity_at: float = field(default_factory=time.monotonic)
    mic_active: bool = False
    last_transcript: str = ""
    last_result: Optional[Dict[str, Any]] = None
    cert_fingerprint: str = ""

    auth_failures: List[float] = field(default_factory=list)
    audio_timestamps: List[float] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


class PhoneMicGateway:
    """
    Isolated LAN HTTPS Voice Gateway controller + FastAPI micro-app.
    OFF by default; started explicitly by the PC owner when enabling Phone Mic.
    """

    def __init__(
        self,
        cert_dir: Path,
        on_audio: Optional[Callable[[bytes, str], str]] = None,
        on_transcript: Optional[Callable[[str, str], Dict[str, Any]]] = None,
        assistant_name: str = "Sarthi",
    ) -> None:
        self.cert_dir = Path(cert_dir)
        self.on_audio = on_audio
        self.on_transcript = on_transcript
        self.assistant_name = assistant_name
        self.state: Optional[PhoneGatewayState] = None
        self.app: Optional[FastAPI] = None
        self._server: Optional[uvicorn.Server] = None
        self._thread: Optional[threading.Thread] = None

    def configure(
        self,
        bind_ip: str,
        port: int = 8443,
        allow_loopback: bool = False,
        pair_ttl_s: float = 180.0,
        idle_timeout_s: float = 300.0,
        text_fallback_enabled: bool = False,
        debug_store_audio: bool = False,
        allow_testclient_host: bool = False,
        use_tls: bool = True,
    ) -> Dict[str, Any]:
        clean_ip = validate_gateway_bind_ip(bind_ip, allow_loopback=allow_loopback)
        scheme = "https" if use_tls else "http"
        fingerprint = ""
        if use_tls:
            cert_path, key_path, fingerprint = generate_self_signed_cert(clean_ip, self.cert_dir)
            self._cert_path, self._key_path = cert_path, key_path
        else:
            self._cert_path = self._key_path = None

        origin = f"{scheme}://{clean_ip}:{port}"
        pair_token = secrets.token_urlsafe(18)
        now = time.monotonic()
        self.state = PhoneGatewayState(
            bind_ip=clean_ip,
            port=port,
            allowed_origin=origin,
            assistant_name=self.assistant_name,
            pair_ttl_s=pair_ttl_s,
            idle_timeout_s=idle_timeout_s,
            text_fallback_enabled=text_fallback_enabled,
            debug_store_audio=debug_store_audio,
            allow_testclient_host=allow_testclient_host,
            pair_token=pair_token,
            pair_token_issued_at=now,
            last_activity_at=now,
            cert_fingerprint=fingerprint,
        )
        self.app = self._build_app(self.state)
        pairing_url = f"{origin}/?pair={pair_token}"
        qr_svg = generate_qr_svg(pairing_url)
        return {
            "enabled": True,
            "bind_ip": clean_ip,
            "port": port,
            "scheme": scheme,
            "pairing_url": pairing_url,
            "pair_token_expires_in_s": int(pair_ttl_s),
            "cert_fingerprint": fingerprint,
            "qr_svg": qr_svg,
            "text_fallback_enabled": text_fallback_enabled,
        }

    def start_server(
        self,
        bind_ip: str,
        port: int = 8443,
        allow_loopback: bool = False,
        pair_ttl_s: float = 180.0,
        idle_timeout_s: float = 300.0,
        text_fallback_enabled: bool = False,
        use_tls: bool = True,
    ) -> Dict[str, Any]:
        info = self.configure(
            bind_ip=bind_ip,
            port=port,
            allow_loopback=allow_loopback,
            pair_ttl_s=pair_ttl_s,
            idle_timeout_s=idle_timeout_s,
            text_fallback_enabled=text_fallback_enabled,
            use_tls=use_tls,
        )
        assert self.app is not None
        config_kwargs: Dict[str, Any] = {
            "app": self.app,
            "host": info["bind_ip"],
            "port": info["port"],
            "log_level": "warning",
            "access_log": False,
        }
        if use_tls and self._cert_path and self._key_path:
            config_kwargs["ssl_certfile"] = str(self._cert_path)
            config_kwargs["ssl_keyfile"] = str(self._key_path)
            config_kwargs["ssl_version"] = ssl.PROTOCOL_TLS_SERVER
        self._server = uvicorn.Server(uvicorn.Config(**config_kwargs))
        self._thread = threading.Thread(target=self._server.run, daemon=True, name="PhoneMicGateway")
        self._thread.start()
        return info

    def stop_server(self) -> None:
        if self.state:
            with self.state.lock:
                self.state.enabled = False
                self.state.paired_device_token = ""
                self.state.paired_device_label = ""
                self.state.mic_active = False
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._server = None
        self._thread = None

    def disconnect_device(self) -> Dict[str, Any]:
        if not self.state:
            return {"connected": False}
        with self.state.lock:
            old = self.state.paired_device_label
            self.state.paired_device_token = ""
            self.state.paired_device_label = ""
            self.state.mic_active = False
            self.state.pair_token = secrets.token_urlsafe(18)
            self.state.pair_token_issued_at = time.monotonic()
            self.state.pair_token_used = False
        return {"connected": False, "revoked_device": old}

    def check_idle_and_expire(self, now: Optional[float] = None) -> bool:
        """Auto-turn-off active device/gateway when idle beyond `idle_timeout_s`. Returns True if expired."""
        if not self.state or not self.state.enabled:
            return False
        ts = now if now is not None else time.monotonic()
        with self.state.lock:
            if (ts - self.state.last_activity_at) > self.state.idle_timeout_s:
                self.state.enabled = False
                self.state.paired_device_token = ""
                self.state.paired_device_label = ""
                self.state.mic_active = False
                return True
        return False

    def status_snapshot(self) -> Dict[str, Any]:
        if not self.state:
            return {"enabled": False, "connected": False, "mic_active": False}
        self.check_idle_and_expire()
        st = self.state
        with st.lock:
            return {
                "enabled": st.enabled,
                "connected": bool(st.paired_device_token),
                "device_label": st.paired_device_label or None,
                "mic_active": st.mic_active,
                "bind_ip": st.bind_ip,
                "port": st.port,
                "cert_fingerprint": st.cert_fingerprint,
                "text_fallback_enabled": st.text_fallback_enabled,
                "last_transcript": st.last_transcript or None,
                "last_result": st.last_result,
            }

    def _build_app(self, st: PhoneGatewayState) -> FastAPI:
        # Strictly minimal micro-API: NO BI/SQL/khata/billing/system routes exist here.
        app = FastAPI(title="Dukaan Sarthi Phone Mic Gateway", docs_url=None, redoc_url=None, openapi_url=None)
        gateway_ref = self

        @app.middleware("http")
        async def _gateway_security_guard(request: Request, call_next):
            gateway_ref.check_idle_and_expire()
            if not st.enabled:
                return JSONResponse(status_code=503, content={"detail": "Phone Mic Gateway stopped or timed out due to idle."})

            host_hdr = (request.headers.get("host") or "").lower()
            allowed_host = f"{st.bind_ip}:{st.port}"
            valid_hosts = {allowed_host, st.bind_ip}
            if st.allow_testclient_host:
                valid_hosts.add("testserver")
            if host_hdr not in valid_hosts:
                return JSONResponse(status_code=403, content={"detail": "Invalid Host header for Phone Mic Gateway."})

            origin_hdr = request.headers.get("origin")
            if origin_hdr:
                ok_origins = {st.allowed_origin, f"https://{st.bind_ip}", f"http://{st.bind_ip}"}
                if st.allow_testclient_host:
                    ok_origins.add("http://testserver")
                if origin_hdr not in ok_origins:
                    return JSONResponse(status_code=403, content={"detail": "Foreign Origin rejected by Phone Mic Gateway."})

            return await call_next(request)

        def _check_auth_rate_limit(now: float) -> bool:
            st.auth_failures = [t for t in st.auth_failures if now - t < 60.0]
            return len(st.auth_failures) < MAX_FAILED_AUTH_PER_MIN

        def _require_paired_device(request: Request) -> Optional[JSONResponse]:
            now = time.monotonic()
            with st.lock:
                if not _check_auth_rate_limit(now):
                    return JSONResponse(status_code=429, content={"detail": "Too many failed auth attempts. Wait 60s."})
                tok = request.headers.get("x-phone-token") or ""
                if not st.paired_device_token or not secrets.compare_digest(tok, st.paired_device_token):
                    st.auth_failures.append(now)
                    return JSONResponse(status_code=401, content={"detail": "Unpaired or revoked phone session."})
                st.last_activity_at = now
            return None

        @app.get("/", response_class=HTMLResponse)
        def phone_ui():
            fb_html = ""
            if st.text_fallback_enabled:
                fb_html = (
                    '<div class="fallback">'
                    '<div class="warn">Privacy notice: Phone keyboard voice typing uses Google/Apple cloud speech servers, bypassing local offline mode.</div>'
                    '<input id="txtInput" type="text" placeholder="Type ya phone keyboard mic use karein..."/>'
                    '<button id="sendTextBtn" class="btn-sm">Send Text</button></div>'
                )
            page = (
                PHONE_HTML_TEMPLATE
                .replace("__ASSISTANT_NAME__", escape(st.assistant_name))
                .replace("__TEXT_FALLBACK_HTML__", fb_html)
            )
            return HTMLResponse(content=page)

        @app.get("/api/phone/status")
        def phone_status():
            return {
                "enabled": st.enabled,
                "connected": bool(st.paired_device_token),
                "mic_active": st.mic_active,
                "text_fallback_enabled": st.text_fallback_enabled,
            }

        @app.post("/api/phone/pair")
        async def phone_pair(request: Request):
            try:
                body = await request.json()
            except Exception:
                return JSONResponse(status_code=400, content={"detail": "Malformed JSON body."})
            if not isinstance(body, dict):
                return JSONResponse(status_code=400, content={"detail": "Expected JSON object."})
            tok = str(body.get("pair_token") or "")
            label = escape(str(body.get("device_label") or "Shopkeeper Phone")[:48])
            now = time.monotonic()

            with st.lock:
                if not _check_auth_rate_limit(now):
                    return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded on pairing."})
                if st.paired_device_token:
                    return JSONResponse(
                        status_code=409,
                        content={"detail": "Another phone is already connected. Disconnect it from the PC first."},
                    )
                if st.pair_token_used or not st.pair_token:
                    st.auth_failures.append(now)
                    return JSONResponse(status_code=401, content={"detail": "Pairing token already used."})
                if (now - st.pair_token_issued_at) > st.pair_ttl_s:
                    st.auth_failures.append(now)
                    return JSONResponse(status_code=401, content={"detail": "Pairing token expired."})
                if not secrets.compare_digest(tok, st.pair_token):
                    st.auth_failures.append(now)
                    return JSONResponse(status_code=401, content={"detail": "Invalid pairing token."})

                st.pair_token_used = True
                dev_tok = secrets.token_urlsafe(24)
                st.paired_device_token = dev_tok
                st.paired_device_label = label
                st.paired_at = now
                st.last_activity_at = now
                return {"paired": True, "device_token": dev_tok, "device_label": label}

        def _process_transcript(transcript: str) -> Dict[str, Any]:
            clean_text = (transcript or "").strip()
            with st.lock:
                st.last_transcript = clean_text
            if gateway_ref.on_transcript and clean_text:
                res = gateway_ref.on_transcript(clean_text, "phone_mic")
            else:
                res = {"intent": "UNKNOWN", "transcript": clean_text, "requires_pc_confirm": False}
            # Safety G2: WRITE actions from phone NEVER execute silently; force PC confirmation unless owner override
            if isinstance(res, dict) and res.get("intent") == "WRITE" and not st.trusted_phone_confirm:
                res["requires_pc_confirm"] = True
                res["message"] = "Draft prepared from phone voice. Confirm cleanly on PC screen."
            with st.lock:
                st.last_result = res
            return res

        @app.post("/api/phone/audio")
        async def phone_audio(request: Request):
            auth_err = _require_paired_device(request)
            if auth_err is not None:
                return auth_err

            now = time.monotonic()
            with st.lock:
                st.audio_timestamps = [t for t in st.audio_timestamps if now - t < 60.0]
                if len(st.audio_timestamps) >= MAX_AUDIO_PER_MINUTE:
                    return JSONResponse(status_code=429, content={"detail": "Audio rate limit exceeded."})
                st.audio_timestamps.append(now)
                st.mic_active = True

            try:
                content_len = request.headers.get("content-length")
                if content_len and content_len.isdigit() and int(content_len) > MAX_AUDIO_BYTES:
                    return JSONResponse(status_code=413, content={"detail": "Audio payload exceeds 1 MiB cap."})

                raw = await request.body()
                dur_q = request.query_params.get("duration_s")
                claimed_dur = float(dur_q) if dur_q else None
                meta = validate_audio_payload(raw, request.headers.get("content-type", ""), claimed_dur)

                if st.debug_store_audio:
                    dbg_dir = gateway_ref.cert_dir / "debug_audio"
                    dbg_dir.mkdir(parents=True, exist_ok=True)
                    digest = hashlib.sha256(raw).hexdigest()[:12]
                    (dbg_dir / f"clip_{digest}.bin").write_bytes(raw)

                if gateway_ref.on_audio:
                    transcript = gateway_ref.on_audio(raw, meta["format"])
                else:
                    transcript = ""

                routed = _process_transcript(transcript)
                return {"ok": True, "audio_meta": meta, "transcript": transcript, **routed}
            except OverflowError as exc:
                return JSONResponse(status_code=413, content={"detail": str(exc)})
            except ValueError as exc:
                return JSONResponse(status_code=400, content={"detail": str(exc)})
            finally:
                with st.lock:
                    st.mic_active = False

        @app.post("/api/phone/text")
        async def phone_text(request: Request):
            auth_err = _require_paired_device(request)
            if auth_err is not None:
                return auth_err
            if not st.text_fallback_enabled:
                return JSONResponse(status_code=403, content={"detail": "Text fallback is disabled (Option C OFF by default)."})
            try:
                body = await request.json()
            except Exception:
                return JSONResponse(status_code=400, content={"detail": "Malformed JSON."})
            text = str((body or {}).get("text") or "").strip()[:300]
            if not text:
                return JSONResponse(status_code=400, content={"detail": "Empty text command."})
            routed = _process_transcript(text)
            return {"ok": True, "transcript": text, **routed}

        @app.post("/api/phone/disconnect")
        def phone_disconnect(request: Request):
            auth_err = _require_paired_device(request)
            if auth_err is not None:
                return auth_err
            gateway_ref.disconnect_device()
            return {"connected": False}

        return app
