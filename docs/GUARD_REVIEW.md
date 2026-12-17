# Guard Integrity Review (`docs/GUARD_REVIEW.md`, Step 1)

Audit range: `git diff pre-final-hardening..HEAD -- backend/tests scripts` (conducted before finalizing `feat/p20-final-hardening`).

## 1. Existing Pre-Phase-9 Test Files Modified Since `pre-final-hardening`
| File | Exact Diff Summary | Reason | Verdict |
|---|---|---|---|
| `backend/tests/test_api_and_skills.py` | Replaced bare `TestClient(backend_main.app)` with `TestClient(..., headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN})`; 0 assertions removed, 0 skip/xfail added | Phase 10 B3 added mandatory per-launch `X-Dukaan-Token` middleware; existing assertions stayed identical | **Legitimate** |
| `backend/tests/test_explainability.py` | Added `X-Dukaan-Token` header on `TestClient` | Same B3 token header requirement | **Legitimate** |
| `backend/tests/test_ml_engine.py` | Added `X-Dukaan-Token` header on `TestClient` | Same B3 token header requirement | **Legitimate** |
| `backend/tests/test_safety_hardening.py` | Added `X-Dukaan-Token` header on `TestClient` | Same B3 token header requirement | **Legitimate** |
| `backend/tests/test_udhaar_risk.py` | Added `X-Dukaan-Token` header on `TestClient` | Same B3 token header requirement | **Legitimate** |
| `backend/tests/test_voice_khata.py` | Added `X-Dukaan-Token` header on `TestClient` | Same B3 token header requirement | **Legitimate** |
| `backend/tests/test_forecast_backtest.py` | Added 1 new test (`test_rolling_nested_backtest_croston_tiers_and_short_history`); 0 deletions | Phase 9 A4 rolling-origin & `<12M` validation coverage | **Legitimate** |

Skipped/xfailed markers across `backend/tests/`: **0** found (`git diff` returned zero `@pytest.mark.skip` / `xfail` occurrences).

## 2. Scanner & Network Guard Review (`scan_secrets.py`, `scan_urls.py`, `test_no_outbound_network.py`)
| File | Change / Allowlist / Regex Entry | Audit Assessment & Fix Applied | Verdict |
|---|---|---|---|
| `scripts/scan_secrets.py` | `vendor_priv_hex` allowlist extended to `docs/SELLER_GUIDE.md`, `docs/HUMAN_TODO.md`, `docs/SECURITY.md`; `private_key_pem` exempts `scan_secrets.py` & `MASTER_PROMPT.md`; `hist_hits` switched from unquoted `BEGIN RSA PRIVATE KEY` (which matched `scan_secrets.py` itself) to split string + RSA/OPENSSH/EC | Docs only name the external file path without holding JSON key material, so doc allowlisting is safe. **Finding:** `hist_hits` only searched RSA/OPENSSH/EC and missed PKCS#8 `"-----BEGIN PRIVATE KEY-----"` headers in history! **Fix:** added PKCS#8 header check cleanly while exempting the test fixture/docs lines. | **Needs tightening -> Fixed** |
| `scripts/scan_urls.py` | `ALLOWED_PREFIXES` added `"http://testserver"` and Phase 15 LAN pairing f-string templates (`"https://{st.bind_ip}"`, `"http://{st.bind_ip}"`, `"https://${selectedlanip}:8443"`) | **Finding:** Unanchored prefix `"http://testserver"` would match `"http://testserver.evil.com"` if added in source. **Fix:** enforced `/` or `:` boundary check after `"http://testserver"`. | **Suspicious prefix match -> Fixed** |
| `backend/tests/test_no_outbound_network.py` | `test_d2_static_url_scan_zero_cdns` filtered `if "localhost|127" not in item["url"]` | **Suspicious:** Substring match `"localhost|127" not in url` could accidentally allow `https://evil.example/?q=localhost|127`! **Fix:** tightened check to exact match `item["file"] == "backend/main.py" and item["url"] == r"http://(localhost|127\.0\.0\.1"`. | **Suspicious loose check -> Fixed** |

## 3. Mutation Self-Tests (`backend/tests/test_guard_mutations_step1.py`)
Automated self-tests planted fake secrets, PEM headers, external CDNs, public-IP socket connects, and 10 fresh DuckDB/SQLGlot SQL attacks to prove all guards actively reject violations (`pytest backend/tests/test_guard_mutations_step1.py`).
