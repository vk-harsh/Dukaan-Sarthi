"""
Phase 18 J2: Dependency Integrity & Vulnerability Audit Script.
Checks Python pip consistency (`pip check`), `pip-audit` if available,
and `npm audit --json` in desktop/. Writes honest status to results/dependency_audit.json.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    py_exe = str(ROOT / "backend" / ".venv" / "Scripts" / "python.exe")
    if not Path(py_exe).exists():
        py_exe = sys.executable

    pip_check = subprocess.run([py_exe, "-m", "pip", "check"], capture_output=True, text=True)

    pip_audit_res = {"status": "NOT VERIFIED", "reason": "pip-audit package not installed in venv"}
    pa = subprocess.run([py_exe, "-m", "pip_audit", "-f", "json"], capture_output=True, text=True)
    if pa.returncode == 0 and pa.stdout.strip():
        pip_audit_res = {"status": "CHECKED", "output": json.loads(pa.stdout)}

    npm_audit_res = {"status": "NOT VERIFIED", "summary": None}
    na = subprocess.run(
        ["cmd", "/c", "npm", "audit", "--json"],
        cwd=str(ROOT / "desktop"),
        capture_output=True,
        text=True,
    )
    try:
        parsed = json.loads(na.stdout)
        if "error" in parsed:
            npm_audit_res = {"status": "NOT VERIFIED (offline or registry unreachable)", "error": parsed["error"]}
        else:
            npm_audit_res = {
                "status": "CHECKED",
                "metadata": parsed.get("metadata", {}).get("vulnerabilities", {}),
            }
    except Exception:
        npm_audit_res = {"status": "NOT VERIFIED", "stderr": na.stderr[:300]}

    out = {
        "pip_check_ok": pip_check.returncode == 0,
        "pip_check_output": pip_check.stdout.strip(),
        "pip_audit": pip_audit_res,
        "npm_audit": npm_audit_res,
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "dependency_audit.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
