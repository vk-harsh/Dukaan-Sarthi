"""Run Night 5A assistant_foundation_e2e.mjs and capture synthetic screenshots against a 90-day isolated demo DB."""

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
OUT_DIR = Path(os.environ.get("E2E_OUT") or (ROOT / "docs" / "night5a" / "screens"))

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.seed_demo_shop import generate_demo_shop  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="dukaan_night5a_"))
    runtime_dir = tmp_dir / "runtime"
    print("Seeding 90-day synthetic demo for Night 5A...")
    generate_demo_shop(runtime_dir, seed=42, days=90)

    be_port = _free_port()
    web_port = _free_port()
    token = "night5a_tok"
    env = os.environ.copy()
    env.update(
        DUKAAN_DATA_DIR=str(runtime_dir),
        DUKAAN_LAUNCH_TOKEN=token,
        DUKAAN_DISABLE_OS_HOOKS="1",
        DUKAAN_BACKEND_PORT=str(be_port),
    )
    py_exe = str(BACKEND_DIR / ".venv" / "Scripts" / "python.exe")
    be_proc = subprocess.Popen(
        [py_exe, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(be_port)],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    class _Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", web_port), functools.partial(_Quiet, directory=str(DESKTOP_DIR / "dist")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    try:
        for _ in range(150):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{be_port}/health", headers={"X-Dukaan-Token": token})
                with urllib.request.urlopen(req, timeout=0.5) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.1)
        e2e_env = os.environ.copy()
        e2e_env["E2E_UI_URL"] = f"http://127.0.0.1:{web_port}/?api_base=http://127.0.0.1:{be_port}&launch_token={token}"
        e2e_env["E2E_SCREENSHOT_DIR"] = str(OUT_DIR)
        res = subprocess.run(["node", "e2e/assistant_foundation_e2e.mjs"], cwd=str(DESKTOP_DIR), env=e2e_env)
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
