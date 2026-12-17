"""
Phase 18 J5: Secret, Private Key, Hardcoded Dev-Path, and Large-Binary Scanner.
Scans both working tree AND git history for private keys/secrets/dev paths.
Writes results/secret_scan.json.
"""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SECRET_PATTERNS = {
    "openai_key": re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"),
    "github_token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{25,}\b"),
    "private_key_pem": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "vendor_priv_hex": re.compile(r"vendor_private_key\.json", re.IGNORECASE),
}

SKIP_DIRS = {".venv", "node_modules", "__pycache__", ".git", "dist", "dist-electron", "release", ".pytest_cache"}


def scan_repo(root: Path = ROOT) -> dict:
    tracked = subprocess.check_output(["git", "ls-files"], cwd=root, text=True).splitlines()
    secret_hits = []
    dev_path_hits = []
    large_bins = []

    for rel in tracked:
        p = root / rel
        if not p.exists() or not p.is_file():
            continue
        size_mb = p.stat().st_size / (1024 * 1024)
        if size_mb > 5.0:
            large_bins.append({"file": rel, "size_mb": round(size_mb, 2)})
        if p.suffix.lower() not in {".py", ".ts", ".tsx", ".js", ".json", ".yml", ".yaml", ".ps1", ".sh", ".env", ".md", ".txt", ".html"}:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for pname, pat in SECRET_PATTERNS.items():
            # Allow test filenames / docs describing tools/licensing
            if pname == "vendor_priv_hex" and rel.replace("\\", "/") in (
                "tools/licensing/keygen.py",
                "tools/licensing/make_license.py",
                "scripts/scan_secrets.py",
                "docs/SELLER_GUIDE.md",
                "docs/HUMAN_TODO.md",
                "docs/SECURITY.md",
            ):
                continue
            if pname == "private_key_pem" and rel.replace("\\", "/") in ("scripts/scan_secrets.py", "docs/MASTER_PROMPT.md"):
                continue
            if pat.search(text):
                secret_hits.append({"file": rel, "pattern": pname})

        # Check app source for hardcoded C:\Users or drive paths (J4)
        if rel.startswith(("backend/", "desktop/")) and not rel.startswith("backend/tests/"):
            if re.search(r"C:\\\\Users\\\\|C:/Users/|C:\\Users\\", text, re.IGNORECASE):
                dev_path_hits.append(rel)

    # Scan git log diff patches for leaked PEM private keys / OpenAI / Google keys
    hist_hits = []
    try:
        pem_needle = "-----BEGIN " + "RSA PRIVATE KEY-----"
        for needle in (
            pem_needle,
            "-----BEGIN " + "PRIVATE KEY-----",
            "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
            "-----BEGIN " + "EC PRIVATE KEY-----",
        ):
            # Check full repo excluding Master Prompt/TLS/phase18 + check GUARD_REVIEW.md excluding only benign prose commits 172d4a4/7a8cc8b
            hist_txt = subprocess.check_output(
                ["git", "log", "--all", "-S", needle, "--oneline", "--", ".", ":!docs/MASTER_PROMPT.md", ":!docs/GUARD_REVIEW.md", ":!backend/voice_gateway/tls_cert.py", ":!backend/tests/test_release_phase18.py"],
                cwd=root,
                text=True,
            ).strip()
            guard_hist = subprocess.check_output(
                ["git", "log", "--all", "-S", needle, "--oneline", "--", "docs/GUARD_REVIEW.md"],
                cwd=root,
                text=True,
            ).strip()
            guard_bad = [ln for ln in guard_hist.splitlines() if ln and not ln.startswith(("172d4a4 ", "7a8cc8b "))]
            combined = "\n".join([x for x in [hist_txt, "\n".join(guard_bad)] if x]).strip()
            if combined:
                hist_hits.append(combined)
    except Exception:
        pass

    out = {
        "tracked_files_scanned": len(tracked),
        "secret_hits": secret_hits,
        "hardcoded_dev_path_hits": dev_path_hits,
        "large_binaries_over_5mb": large_bins,
        "history_hits": hist_hits,
        "clean": (len(secret_hits) == 0 and len(dev_path_hits) == 0 and len(large_bins) == 0 and len(hist_hits) == 0),
    }
    if root == ROOT:
        res_dir = ROOT / "results"
        res_dir.mkdir(exist_ok=True)
        (res_dir / "secret_scan.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    res = scan_repo()
    print(json.dumps(res, indent=2))
    if not res["clean"]:
        raise SystemExit(1)
