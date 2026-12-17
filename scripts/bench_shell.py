"""
Phase 13 E7: Shell Comparison Benchmark (Edge/Chrome --app vs Electron 31).
Measures Edge/Electron binary footprint and availability cleanly without launching heavy UI loops.
Writes results/shell_benchmark.json.
"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return round(total / (1024 * 1024), 1)


def main() -> None:
    edge_candidates = [
        Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Microsoft/Edge/Application/msedge.exe",
    ]
    edge_exe = next((p for p in edge_candidates if p.exists()), None)
    electron_dir = ROOT / "desktop" / "node_modules" / "electron" / "dist"
    dist_web_dir = ROOT / "desktop" / "dist"

    out = {
        "shared_react_bundle_mb": _dir_size_mb(dist_web_dir),
        "edge_app_shell": {
            "available": edge_exe is not None,
            "executable": str(edge_exe) if edge_exe else None,
            "extra_installer_disk_mb": 0.0,
            "silent_print_supported": False,
            "recommended_for": ["lite", "plus (Tier S/M)"],
        },
        "electron_shell": {
            "available": electron_dir.exists(),
            "runtime_disk_mb": _dir_size_mb(electron_dir),
            "silent_print_supported": True,
            "recommended_for": ["pro (Tier L)"],
        },
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "shell_benchmark.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
