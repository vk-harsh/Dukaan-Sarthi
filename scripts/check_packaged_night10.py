"""
Night 10: the built backend on a throwaway shop, across real process lifetimes: killed in the middle of saves, restarted,
restored, and speech with no network. No shop, printer or microphone is used; the speech is a file made by Windows' own voice.

    python scripts/check_packaged_night10.py "<...>/win-unpacked/resources/backend/dukaan-backend.exe" <version>
"""
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

EXE, VERSION = str(Path(sys.argv[1]).resolve()), sys.argv[2]
PIN, TOKEN = "4071", "night10-synthetic-token"
failed = 0


def check(name, ok, got=None):
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}{'' if ok else f'  got: {got!r}'}", flush=True)


class Shop:
    def __init__(self, root: Path):
        self.root, self.proc = root, None
        # No proxy or model hub can be reached: anything that needs the network fails instead of passing quietly.
        dead = "http://127.0.0.1:9"
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("DUKAAN_", "GEMINI", "GOOGLE", "HF_", "OLLAMA", "SUBMISSION"))}
        self.env = {**keep, "DUKAAN_DATA_DIR": str(root / "shop"), "DUKAAN_LAUNCH_TOKEN": TOKEN, "DUKAAN_DISABLE_OS_HOOKS": "1",
                    "HF_HOME": str(root / "empty_hub"), "HTTP_PROXY": dead, "HTTPS_PROXY": dead, "NO_PROXY": "127.0.0.1"}

    def start(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        began = time.perf_counter()
        self.proc = subprocess.Popen([EXE], cwd=str(self.root), env={**self.env, "DUKAAN_BACKEND_PORT": str(self.port)},
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while time.perf_counter() - began < 60:
            try:
                code, self.health = self.call("GET", "/health")
                if code == 200:
                    return (time.perf_counter() - began) * 1000
            except OSError:
                time.sleep(0.05)
        raise SystemExit("FAIL  the packaged backend did not start")

    def kill(self):
        self.proc.kill()
        self.proc.wait(20)

    def call(self, method, path, body=None, scope=None, timeout=60):
        headers = {"X-Dukaan-Token": TOKEN, "Content-Type": "application/json", **({"X-Dukaan-Shop": scope} if scope else {})}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, headers=headers,
                                     data=None if body is None else json.dumps(body).encode())
        try:
            with OPENER.open(req, timeout=timeout) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def memory_mb(self):
        out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {self.proc.pid}).WorkingSet64/1MB"], capture_output=True, text=True).stdout
        return round(float(out.strip().replace(",", ".")))

    def sell(self, key, qty=1, name="Walk-in", scope=None):
        return self.call("POST", "/api/bills/commit", {"customer_name": name, "confirmed": True, "payment_mode": "cash", "idempotency_key": key,
                         "items": [{"product_id": self.tea, "product_name": "Night10 Chai", "quantity": qty, "unit_price": 100}]}, scope)

    def lookup(self, key):
        q = urllib.parse.urlencode({"kind": "bill", "key": key, "role": "owner", "scope": self.health["shop_scope"]})
        return self.call("GET", f"/api/saves/lookup?{q}")[1]

    def stock(self):
        items = self.call("GET", "/api/products")[1]["products"]
        return next(float(p["stock"]) for p in items if p["id"] == self.tea)


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def main():
    with tempfile.TemporaryDirectory(prefix="dukaan_n10_pkg_", ignore_cleanup_errors=True) as tmp:
        s = Shop(Path(tmp))
        try:
            run(s)
        finally:
            if s.proc and s.proc.poll() is None:
                s.kill()
    print(f"\nNIGHT10_PACKAGED: {'all passed' if not failed else f'{failed} failed'}")
    raise SystemExit(bool(failed))


def run(s: Shop):
    cold = s.start()
    print(f"INFO  first start {cold:.0f} ms, backend process {s.memory_mb()} MB")
    check("the package says its own version", s.health.get("version") == VERSION, s.health)
    check("it wrote only inside the throwaway folder", (s.root / "shop").is_dir() and "dukaan_n10_pkg_" in s.call("GET", "/api/backups")[1]["folder"])
    s.tea = s.call("POST", "/api/products", {"product_name": "Night10 Chai", "unit_price": 100, "opening_stock": 500})[1]["product"]["id"]

    first = s.sell("night10-first", 2)[1]
    s.kill()
    warm = s.start()
    print(f"INFO  second start {warm:.0f} ms")
    seen = s.lookup("night10-first")
    check("a bill is still there after the process is killed", first["invoice_no"] in json.dumps(seen), seen)
    code, again = s.sell("night10-first", 2)
    check("the same save sent again gives the same bill", code == 200 and again["invoice_no"] == first["invoice_no"], (code, again))
    code, other = s.sell("night10-first", 3)
    check("a changed bill under the same key is refused", code == 409 and "SAVE_CONFLICT" in json.dumps(other), (code, other))
    check("stock moved once", s.stock() == 498, s.stock())

    # Killed while many bills are being saved, twice over
    for burst in range(2):
        keys, answered = [f"night10-burst-{burst}-{n}" for n in range(60)], {}

        def send(key):
            try:
                code, body = s.sell(key)
                if code == 200:
                    answered[key] = body["invoice_no"]
            except OSError:
                pass

        with ThreadPoolExecutor(8) as pool:
            jobs = [pool.submit(send, k) for k in keys]
            while len(answered) < 8:
                time.sleep(0.005)
            s.proc.kill()
            for j in jobs:
                j.result()
        s.proc.wait(20)
        s.start()
        kept = [k for k in keys if s.lookup(k).get("found")]
        check(f"kill {burst + 1}: it really cut the work short ({len(answered)} answered, {len(kept)} kept of 60)", len(answered) < 60)
        check(f"kill {burst + 1}: every bill the cashier was told about is there", set(answered) <= set(kept), set(answered) - set(kept))
        for k in keys:
            s.sell(k)
        check(f"kill {burst + 1}: sending all again makes no second copy, and stock agrees", s.stock() == 498 - 60 * (burst + 1), s.stock())

    before = s.stock()
    name = s.call("POST", "/api/backup")[1]["backup_file"]
    s.sell("night10-after-backup", 5, "Ravi")
    old_scope = s.health["shop_scope"]
    s.kill()
    s.start()
    check("a PIN can be set", s.call("POST", "/api/auth/pin", {"pin": PIN})[0] == 200)
    # A one-byte change in a copy of the set
    folder = Path(s.call("GET", "/api/backups")[1]["folder"])
    assert "dukaan_n10_pkg_" in str(folder)
    stem, bad = name.replace(".duckdb", ""), "dukaan_backup_damaged"
    for end in (".duckdb", ".sqlite", ".manifest.json"):
        data = (folder / (stem + end)).read_bytes()
        if end == ".manifest.json":
            data = data.replace(stem.encode(), bad.encode())
        if end == ".sqlite":
            data = data[:-40] + bytes([data[-40] ^ 0xFF]) + data[-39:]
        (folder / (bad + end)).write_bytes(data)
    code, body = s.call("GET", f"/api/backups/preview?filename={bad}.duckdb")
    check("a damaged backup is refused", code == 400, (code, body))
    code, seen = s.call("GET", f"/api/backups/preview?filename={urllib.parse.quote(name)}")
    ask = {"filename": name, "set_id": seen.get("set_id"), "pin": PIN, "confirmed": True}
    check("a wrong PIN is refused", s.call("POST", "/api/restore", {**ask, "pin": "0000"})[0] == 403)
    check("nothing changed after the refusals", s.stock() == before - 5, s.stock())
    code, body = s.call("POST", "/api/restore", ask)
    check("the good backup is restored", code == 200, (code, body))
    s.kill()
    s.start()
    check("after the restore and another kill, stock is as it was at the backup", s.stock() == before, s.stock())
    check("the later bill is gone", not s.lookup("night10-after-backup").get("found"))
    code, body = s.sell("night10-old-window", 1, scope=old_scope)
    check("a window opened before the restore cannot save into the restored shop", code == 409, (code, body))
    check("a new bill can be saved", s.sell("night10-new", 1)[0] == 200 and s.stock() == before - 1, s.stock())

    wav = s.root / "speech.wav"
    subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Speech; $v = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    f"$v.SetOutputToWaveFile('{wav}', (New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono'))); "
                    "$v.Speak('Show me the sales for today'); $v.Dispose()"], check=True, capture_output=True)
    began = time.perf_counter()
    code, body = s.call("POST", "/api/asistent/voice", {"audio_base64": base64.b64encode(wav.read_bytes()).decode(), "language": "en"}, timeout=90)
    text = json.dumps(body, ensure_ascii=False).lower()
    check("the bundled speech model loads with no network and hears the words", code == 200 and "sales" in text and "today" in text, (code, text[:400]))
    print(f"INFO  first speech answer {time.perf_counter() - began:.1f} s, backend process {s.memory_mb()} MB with the speech model loaded")


main()
