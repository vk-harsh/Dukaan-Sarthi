"""
Phase 10 B3: Static Verification Script for Electron Security Flags.
Verifies contextIsolation, nodeIntegration=false, sandbox=true, CSP,
setWindowOpenHandler deny, will-navigate restriction, openExternal wa.me restriction,
and DUKAAN_LAUNCH_TOKEN propagation in desktop/electron/main.ts & preload.ts.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check_electron_security() -> dict:
    main_ts = (ROOT / "desktop" / "electron" / "main.ts").read_text(encoding="utf-8")
    preload_ts = (ROOT / "desktop" / "electron" / "preload.ts").read_text(encoding="utf-8")

    checks = {
        "contextIsolation_true": main_ts.count("contextIsolation: true") >= 2,
        "nodeIntegration_false": main_ts.count("nodeIntegration: false") >= 2,
        "sandbox_true": main_ts.count("sandbox: true") >= 2,
        "csp_configured": "Content-Security-Policy" in main_ts and "object-src 'none'" in main_ts,
        "window_open_denied": "setWindowOpenHandler(() => ({ action: 'deny' }))" in main_ts,
        "navigation_restricted": "'will-navigate'" in main_ts and "event.preventDefault()" in main_ts,
        "openExternal_wa_me_only": "shell.openExternal" in main_ts and "wa\\.me" in main_ts,
        "launch_token_propagated": "DUKAAN_LAUNCH_TOKEN" in main_ts and "getLaunchToken" in preload_ts,
    }
    return {
        "all_passed": all(checks.values()),
        "checks": checks,
    }


def main() -> None:
    res = check_electron_security()
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "electron_security_audit.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))
    if not res["all_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
