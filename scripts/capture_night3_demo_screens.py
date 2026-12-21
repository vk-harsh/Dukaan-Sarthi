"""
Capture presentation-grade Night 3 screenshots against an isolated 90-day synthetic
"Sarthi General Store (Demo)" database into docs/night3/screens/.
"""

from __future__ import annotations

import functools
import http.server
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
DESKTOP_DIR = ROOT / "desktop"
OUT_DIR = Path(os.environ.get("E2E_OUT") or (ROOT / "docs" / "night3" / "screens"))

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.seed_demo_shop import generate_demo_shop  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main() -> None:
    if not (DESKTOP_DIR / "dist" / "index.html").exists():
        raise RuntimeError("Run `npm run build:web` in desktop/ first.")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="dukaan_night3_demo_"))
    runtime_dir = tmp_dir / "runtime"
    print("Seeding deterministic 90-day synthetic demo shop...")
    summary = generate_demo_shop(runtime_dir, seed=42, days=90)
    print(f"Seeded {summary['bills']} bills, {summary['products']} products, {summary['customers']} customers.")

    be_port = _free_port()
    web_port = _free_port()
    token = "night3_demo_tok"

    env = os.environ.copy()
    env["DUKAAN_DATA_DIR"] = str(runtime_dir)
    env["DUKAAN_LAUNCH_TOKEN"] = token
    env["DUKAAN_DISABLE_OS_HOOKS"] = "1"
    env["DUKAAN_BACKEND_PORT"] = str(be_port)

    py_exe = os.environ.get("E2E_PYTHON") or str(BACKEND_DIR / ".venv" / "Scripts" / "python.exe")
    be_proc = subprocess.Popen(
        [py_exe, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(be_port)],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    class _QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

    handler = functools.partial(_QuietHandler, directory=str(DESKTOP_DIR / "dist"))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", web_port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    try:
        ready = False
        for _ in range(150):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{be_port}/health", headers={"X-Dukaan-Token": token})
                with urllib.request.urlopen(req, timeout=0.5) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.1)
        if not ready:
            raise RuntimeError("Backend did not become healthy for demo screenshot capture.")

        e2e_env = os.environ.copy()
        e2e_env["E2E_UI_URL"] = f"http://127.0.0.1:{web_port}/?api_base=http://127.0.0.1:{be_port}&launch_token={token}"
        e2e_env["E2E_SCREENSHOT_DIR"] = str(OUT_DIR)
        res = subprocess.run(["node", "e2e/demo_screens_e2e.mjs"], cwd=str(DESKTOP_DIR), env=e2e_env)
        if res.returncode != 0:
            raise SystemExit(res.returncode)
    finally:
        be_proc.terminate()
        try:
            be_proc.wait(timeout=5)
        except Exception:
            be_proc.kill()
        httpd.shutdown()
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
