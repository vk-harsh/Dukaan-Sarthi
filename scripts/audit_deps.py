"""
Phase 18 J2 / Phase 20 Step 5: Dependency Integrity & Vulnerability Audit Script.
Checks Python pip consistency (`pip check`), `pip-audit`, and BOTH `npm audit --omit=dev`
(ships in app) and full `npm audit` (includes devDependencies). Writes results/dependency_audit.json.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run_npm_audit(extra_args: list[str]) -> dict:
    na = subprocess.run(
        ["cmd", "/c", "npm", "audit", "--json", *extra_args],
        cwd=str(ROOT / "desktop"),
        capture_output=True,
        text=True,
    )
    try:
        parsed = json.loads(na.stdout)
        if "error" in parsed:
            return {"status": "NOT VERIFIED (offline or registry unreachable)", "error": parsed["error"]}
        vulns = parsed.get("vulnerabilities", {})
        direct_summary = {
            k: {
                "severity": v.get("severity"),
                "isDirect": bool(v.get("isDirect")),
                "fixAvailable": v.get("fixAvailable"),
            }
            for k, v in vulns.items()
            if v.get("isDirect") or v.get("severity") in ("critical", "high")
        }
        return {
            "status": "CHECKED",
            "metadata": parsed.get("metadata", {}).get("vulnerabilities", {}),
            "key_advisories": direct_summary,
        }
    except Exception:
        return {"status": "NOT VERIFIED", "stderr": na.stderr[:300]}


def main() -> None:
    py_exe = str(ROOT / "backend" / ".venv" / "Scripts" / "python.exe")
    if not Path(py_exe).exists():
        py_exe = sys.executable

    pip_check = subprocess.run([py_exe, "-m", "pip", "check"], capture_output=True, text=True)

    pip_audit_res: dict = {"status": "NOT VERIFIED", "reason": "pip-audit package not installed in venv"}
    pa = subprocess.run([py_exe, "-m", "pip_audit", "-f", "json"], capture_output=True, text=True)
    if pa.stdout.strip().startswith("{"):
        pa_json = json.loads(pa.stdout)
        vuln_pkgs = []
        for dep in pa_json.get("dependencies", []):
            vulns = dep.get("vulns") or []
            if vulns:
                vuln_pkgs.append({
                    "name": dep["name"],
                    "version": dep["version"],
                    "vuln_count": len(vulns),
                    "fix_versions": sorted({fv for v in vulns for fv in (v.get("fix_versions") or [])}),
                })
        pip_audit_res = {
            "status": "CHECKED",
            "vulnerable_packages_count": len(vuln_pkgs),
            "vulnerable_packages": vuln_pkgs,
        }

    out = {
        "pip_check_ok": pip_check.returncode == 0,
        "pip_check_output": pip_check.stdout.strip(),
        "pip_audit": pip_audit_res,
        "npm_audit_prod_only": _run_npm_audit(["--omit=dev"]),
        "npm_audit_full_with_dev": _run_npm_audit([]),
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "dependency_audit.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
