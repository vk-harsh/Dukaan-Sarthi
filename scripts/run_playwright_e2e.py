"""
Step 6: Run Playwright Keyboard-Only E2E against the built `desktop/dist` static bundle
and an isolated Uvicorn backend, capturing 6 screenshots into `docs/screenshots/` and
writing `results/e2e_keyboard_report.json`.
"""

from __future__ import annotations

import functools
import http.server
import json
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


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


sys.stdout.reconfigure(encoding="utf-8")


def main(script: str = "keyboard_e2e.mjs") -> None:
    if not (DESKTOP_DIR / "dist" / "index.html").exists():
        raise RuntimeError("Run `npm run build:web` in desktop/ before E2E tests.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="dukaan_e2e_"))
    be_port = _free_port()
    web_port = _free_port()
    token = "e2e_keyboard_step6_tok"

    env = os.environ.copy()
    env["DUKAAN_DATA_DIR"] = str(tmp_dir / "runtime")
    env["DUKAAN_LAUNCH_TOKEN"] = token
    env["DUKAAN_DISABLE_OS_HOOKS"] = "1"
    env["DUKAAN_BACKEND_PORT"] = str(be_port)

    # E2E_PYTHON lets a git worktree without its own .venv reuse the main checkout's.
    py_exe = os.environ.get("E2E_PYTHON") or str(BACKEND_DIR / ".venv" / "Scripts" / "python.exe")
    # E2E_SEED_DAYS=90 gives the shop synthetic history before the server first opens it.
    if os.environ.get("E2E_SEED_DAYS"):
        subprocess.run(
            [py_exe, str(BACKEND_DIR / "scripts" / "seed_demo_shop.py"), "--data-dir", env["DUKAAN_DATA_DIR"], "--seed", "42", "--days", os.environ["E2E_SEED_DAYS"]],
            cwd=str(BACKEND_DIR), env=env, check=True, capture_output=True, timeout=90,
        )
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
    srv_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    srv_thread.start()

    try:
        # Wait for backend health
        ready = False
        for _ in range(120):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{be_port}/health", headers={"X-Dukaan-Token": token})
                with urllib.request.urlopen(req, timeout=0.5) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.1)
        if not ready:
            raise RuntimeError("Backend did not become healthy for Playwright E2E.")

        ui_url = f"http://127.0.0.1:{web_port}/?api_base=http://127.0.0.1:{be_port}&launch_token={token}"
        e2e_env = os.environ.copy()
        e2e_env["E2E_UI_URL"] = ui_url
        # E2E_OUT keeps trial runs out of the tracked docs/ and results/ folders.
        out = os.environ.get("E2E_OUT")
        e2e_env["E2E_SCREENSHOT_DIR"] = out or str(ROOT / "docs" / "screenshots")
        e2e_env["E2E_REPORT_PATH"] = str(Path(out) / "report.json" if out else ROOT / "results" / "e2e_keyboard_report.json")

        proc = subprocess.run(
            ["node", str(DESKTOP_DIR / "e2e" / script)],
            cwd=str(DESKTOP_DIR),
            env=e2e_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        print(proc.stdout)
        if proc.returncode != 0:
            print(proc.stderr)
            raise SystemExit(proc.returncode)
    finally:
        httpd.shutdown()
        httpd.server_close()
        if be_proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(be_proc.pid), "/T", "/F"], capture_output=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main(*sys.argv[1:2])
