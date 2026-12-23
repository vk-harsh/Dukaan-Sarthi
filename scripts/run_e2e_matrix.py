"""Every browser script, each on its own new shop, a few at a time. Writes one JSON summary.

    python scripts/run_e2e_matrix.py --out <folder> [--jobs 3] [--only name,name] [--repeat 1]

A script that fails is run once more on another new shop, and both outcomes are kept in the summary:
a pass on the second try is reported as "flaky", never as a clean pass.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEDED = {"E2E_SEED_DAYS": "90"}
RUNS: dict[str, tuple[str, dict[str, str]]] = {
    **{name: (f"{name}_e2e.mjs", {}) for name in (
        "order_reading", "night11_assistant", "night11_saves", "shopkeeper_demo", "assistant_ui",
        "keyboard", "billing", "maal", "home", "professional_ui", "uncertain_saves", "wave3", "night7a", "night8_language",
        "night8_restore", "night8_saves", "night9b", "night9c", "night10_assistant", "night10_counter", "night10_saves", "night12_talk",
    )},
    **{f"english:{g}": ("english_e2e.mjs", {"NIGHT2_GROUP": g}) for g in ("flows", "responsive")},
    **{f"home_modes:{g}": ("home_modes_e2e.mjs", {"NIGHT1_GROUP": g}) for g in ("flows", "layout")},
    **{name: (f"{name}_e2e.mjs", SEEDED) for name in ("conversation", "assistant_foundation")},
    "local_provider": ("local_provider_e2e.mjs", {**SEEDED, "SUBMISSION_MODE": "0"}),
    "predictive:empty": ("predictive_e2e.mjs", {"NIGHT4_MODE": "empty"}),
    "predictive:demo": ("predictive_e2e.mjs", {"NIGHT4_MODE": "demo", **SEEDED}),
    "night8_demo": ("night8_demo_e2e.mjs", SEEDED),
    "night10_looks": ("night10_looks_e2e.mjs", SEEDED),
    "night12_screens": ("night12_screens_e2e.mjs", SEEDED),
}


def once(name: str, out: Path) -> dict:
    script, extra = RUNS[name]
    out.mkdir(parents=True, exist_ok=True)
    env = {"E2E_PYTHON": sys.executable, **os.environ, "E2E_OUT": str(out), "PYTHONIOENCODING": "utf-8", **extra}
    began = time.monotonic()
    done = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "scripts" / "run_playwright_e2e.py"), script],
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
    text = done.stdout + done.stderr
    (out / "log.txt").write_text(text, encoding="utf-8")
    return {"exit": done.returncode, "seconds": round(time.monotonic() - began, 1), "passed": len(re.findall(r"^\s*(?:PASS|✓|ok)\b", text, re.M)),
            "failed": [line.strip()[:300] for line in text.splitlines() if re.match(r"\s*(?:FAIL|.*(?:AssertionError|TimeoutError|RuntimeError))", line)][:8]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    names = [n for n in RUNS if not args.only or n in args.only.split(",")]
    if not names:
        ap.error("no such script")

    def run(job: tuple[str, int]) -> dict:
        name, turn = job
        folder = args.out / f"{name.replace(':', '_')}_{turn}"
        tries = [once(name, folder / "first")]
        if tries[0]["exit"]:
            tries.append(once(name, folder / "again"))
        verdict = "pass" if not tries[0]["exit"] else "flaky" if not tries[-1]["exit"] else "fail"
        print(f"{verdict:5} {name} #{turn} {tries[0]['passed']} checks {tries[0]['seconds']} s", *[f"\n      {f}" for t in tries for f in t["failed"]], flush=True)
        return {"name": name, "turn": turn, "verdict": verdict, "tries": tries}

    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(run, [(n, t) for t in range(1, args.repeat + 1) for n in names]))
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    count = {v: sum(r["verdict"] == v for r in rows) for v in ("pass", "flaky", "fail")}
    (args.out / "summary.json").write_text(json.dumps({"commit": commit, **count, "runs": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(count)
    return 1 if count["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
