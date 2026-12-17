# ADR 0004: Offline Ed25519 Licence Cryptography (`cryptography` + Pure Fallback)

- **Status:** Accepted (Phase 20 Step 5)
- **Date:** 2026-12-17
- **Supersedes:** Earlier temporary zero-dependency pure-Python primary verifier (`ed25519_pure.py` retained solely as fallback)

## Context
Dukaan Sarthi + Assistant issues signed offline JSON `.lic` files (`tools/licensing/`) verified locally in `backend/capabilities/licensing.py` using an embedded public key. While Phase 13 used pure-Python `ed25519_pure.py` to avoid adding external pip packages before PyInstaller testing, custom cryptography risks timing side-channels and edge-case malleability.

## Evaluation Criteria (Windows 10/11 64-bit)
Evaluated `cryptography` (`51.0.1`, `Apache-2.0 OR BSD-3-Clause`, wheel ~4.0 MB):
1. Installs cleanly inside Windows Python 3.10 `.venv` (`pip check` passes with zero broken deps).
2. Tested standalone PyInstaller `--onedir` bundling into Windows `.exe` (`PYINSTALLER_CRYPTOGRAPHY_OK e5564300c360ac72`): imports cleanly and passes RFC 8032 sign/verify inside the compiled `.exe`.
3. Cross-checked all RFC 8032 Section 7.1 test vectors (`TEST 1`, `TEST 2`, `TEST 3`, `TEST SHA(abc)`) and negative malleability checks (`S >= L`, altered message, altered signature, wrong key, truncated bytes) identically between `cryptography` and `ed25519_pure`.

## Decision
- Use **`cryptography.hazmat.primitives.asymmetric.ed25519`** as the **primary library** for key generation/signing (`tools/licensing/keygen.py`, `make_license.py`) and offline licence verification (`capabilities/licensing.py`).
- Keep `backend/capabilities/ed25519_pure.py` **only as a tested fallback** when `cryptography` is absent, while enforcing strict canonical scalar check (`S < L` per RFC 8032 §5.1.7) across both paths.
- Store only `EMBEDDED_VENDOR_PUBLIC_KEY_HEX` in app code; client-side licence verification remains a commercial convenience barrier (preventing casual JSON editing), not unbreakable DRM against binary patching.
