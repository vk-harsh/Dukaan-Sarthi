# ADR 0003: Phone-as-Microphone over Local Wi-Fi / Hotspot (Phase 15 G1)

- **Status:** Accepted
- **Date:** 2026-12-17
- **Phase / Item:** Phase 15 (`G1`–`G4`), Plus & Pro plans only

## Context
Many low-cost shopkeeper desktop PCs lack a good built-in microphone, whereas the shopkeeper already carries an Android/iOS smartphone on the shop counter. However, mobile browsers (Chrome on Android, Safari on iOS) restrict `navigator.mediaDevices.getUserMedia()` to **Secure Contexts** (`https://...` or `http://localhost`). Serving plain `http://192.168.x.x` from the shop PC fails mic permission in mobile Chrome/Safari.

Additionally, kirana counters frequently have **no router Wi-Fi or internet**; only a Windows Mobile Hotspot or Phone Personal Hotspot is available.

## Spike Results (Measured on Windows 10/11 + Python 3.10 `.venv`)
Tested three candidate architectures without adding third-party TLS/crypto pip dependencies (`Rule R6`):
1. **Windows Built-in `.NET` `ECDsaCng` + `CertificateRequest` Self-Signed X.509 PEM Generation -> Python `ssl.SSLContext`:**
   - Generated NIST P-256 ECDSA X.509 v3 certificate with `SubjectAlternativeName` bound to the local IPv4 address (`127.0.0.1` in spike, RFC1918 LAN IP in production) and PKCS#8 private key in ~180 ms without admin rights or installing `cryptography`/`openssl`.
   - Verified loopback TLS handshake: `TLSv1.3` negotiated (`sha256_fp` fingerprint match), HTTP payload echoed over encrypted socket.
2. **Browser `getUserMedia` constraint:** Confirmed Chromium & WebKit require HTTPS for non-loopback origins; plain `http://192.168.x.x` can ONLY work for plain keyboard text typing (Option C).

## Options Evaluated
- **Option A (Chosen Primary): Ephemeral Self-Signed HTTPS Micro-Gateway**
  - Dedicated minimal FastAPI HTTPS service separate from the main BI API (`127.0.0.1:8000`).
  - Bound ONLY to one owner-selected RFC1918 private IPv4 (never `0.0.0.0` or public IP), **OFF by default**.
  - Paired via QR code carrying a **one-time short-lived token**; displays exact **SHA-256 certificate fingerprint** on the PC screen so the shopkeeper verifies the one-time *"This connection is not private -> Proceed"* browser prompt cleanly.
  - Works completely offline over phone hotspot or Windows mobile hotspot.
  - *Limitation:* Owner must tap "Advanced -> Proceed" once per cert/session on the phone browser; self-signed certs cannot satisfy OS public-CA trust stores cleanly offline without rooting/MDM.
- **Option B (Rejected for Now / Future Scope): Native Companion Android APK**
  - Would eliminate browser cert warnings, but requires maintaining an Android/Kotlin build pipeline, APK signing, and excludes iPhones. Deferred to future scope (`docs/FUTURE_SCOPE.md`).
- **Option C (Opt-in Fallback ONLY, Default OFF): Plain HTTP Text Box (Phone Keyboard Speech)**
  - Disabled by default (`text_fallback_enabled=false`). Available only if a shopkeeper toggles an explicit opt-in with warning: *"Using your phone keyboard microphone sends voice to Google/Apple cloud servers — offline mode is bypassed."*

## Decision
Implement **Option A** inside `backend/voice_gateway/` using the native Windows `.NET` self-signed P-256 TLS generator (`tls_cert.py`, `openssl` fallback for non-Windows) and pure-Python SVG QR code encoder (`qr_svg.py`), strictly isolated from the main API. Keep Option C **OFF by default** behind an explicit cloud-privacy warning toggle.

## Consequences & Hardware/Firewall Requirements
- **Windows Firewall:** Windows Defender Firewall prompts once to allow Python/Dukaan Sarthi on **Private networks only**. Owners should NOT check "Public networks". Settings screen prints exact `netsh advfirewall` steps without forcing silent elevation.
- **Hotspot Setup:** Documented both Phone Hotspot -> PC connects -> select gateway IP `192.168.43.x`, AND Windows 11 Mobile Hotspot -> select `192.168.137.1`.
- **Human Sign-Off Required:** Loopback HTTPS/pairing/fuzzing/isolation tests are automated (`G4`), while physical Android Chrome + iPhone Safari `getUserMedia` mic tests remain `BLOCKED-ON-HUMAN` (`docs/HUMAN_TODO.md`).
