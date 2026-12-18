"""
Phase 12 D2: Static URL, CDN, Remote Font, and Telemetry Scanner.
Scans backend/ (source only) and desktop/src + desktop/electron + desktop/index.html
for all http:// and https:// literals. Writes results/url_scan.json.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL_RE = re.compile(r"https?://[^\s'\"`<>)]+", re.IGNORECASE)

ALLOWED_PREFIXES = (
    "http://127.0.0.1",
    "http://localhost",
    "http://testserver",
    "ws://127.0.0.1",
    "ws://localhost",
    "https://wa.me/",
    "http://www.w3.org/",
    "https://www.w3.org/",
    # Phase 15 LAN pairing URL templates (RFC1918 bind IP validated at runtime)
    "https://{st.bind_ip}",
    "http://{st.bind_ip}",
    "https://${selectedlanip}:8443",
    # Optional BYOK Google Gemini API (zero outbound calls in default Local Offline mode)
    "https://generativelanguage.googleapis.com/",
)

EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".css", ".html", ".json"}
SKIP_DIRS = {".venv", "node_modules", "__pycache__", "tests", "dist", "dist-electron", ".pytest_cache"}


def scan_urls(root: Path = ROOT) -> dict:
    findings = []
    unexpected = []
    for base in (root / "backend", root / "desktop"):
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in EXTS:
                continue
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            if p.name in ("package-lock.json",):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for idx, line in enumerate(text.splitlines(), 1):
                for m in URL_RE.finditer(line):
                    url = m.group(0)
                    rel = str(p.relative_to(root)).replace("\\", "/")
                    entry = {"file": rel, "line": idx, "url": url}
                    findings.append(entry)
                    if not any(url.lower().startswith(pref) for pref in ALLOWED_PREFIXES):
                        unexpected.append(entry)
                    elif url.lower().startswith("http://testserver") and len(url) > len("http://testserver") and url[len("http://testserver")] not in ("/", ":"):
                        unexpected.append(entry)

    out = {
        "total_urls_found": len(findings),
        "non_loopback_urls": unexpected,
        "findings": findings,
    }
    if root == ROOT:
        res_dir = ROOT / "results"
        res_dir.mkdir(exist_ok=True)
        (res_dir / "url_scan.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(scan_urls(), indent=2))
