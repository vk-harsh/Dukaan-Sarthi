"""
Phase 13 E6: Resource Governor & Profile Benchmark Script.
Verifies:
- Lite profile loads ZERO speech/torch modules
- Measures process peak RSS and 3-second idle CPU%
- Checks all metrics against backend/config/perf_budget.json
Writes results/profile_benchmarks.json.
"""

import ctypes
import ctypes.wintypes
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))


def _rss_mb() -> float:
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.wintypes.DWORD),
                ("PageFaultCount", ctypes.wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
        fn = getattr(k32, "K32GetProcessMemoryInfo", None) or ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.wintypes.DWORD]
        fn.restype = ctypes.wintypes.BOOL
        if fn(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return round(pmc.PeakWorkingSetSize / (1024 * 1024), 1)
    except Exception:
        pass
    return 0.0


def main() -> None:
    t0 = time.perf_counter()
    from capabilities.governor import ResourceGovernor
    from capabilities.probe import HardwareProfileData
    from capabilities.profiles import effective_features

    gov = ResourceGovernor()
    fake_lite = HardwareProfileData(
        os_name="Windows", os_version="10.0.19045", os_build=19045, bitness=64, os_supported=True,
        cpu_model="Intel Celeron", cpu_cores=2, cpu_has_avx2=False, installed_ram_gb=4.0,
        available_ram_gb=1.9, free_disk_gb=25.0, disk_type="HDD", screen_width=1366,
        screen_height=768, dpi_scale_pct=100, audio_input_count=0,
    )
    resolved_lite = effective_features(fake_lite, "lite")
    gov.apply_profile(resolved_lite)
    lite_startup_ms = round((time.perf_counter() - t0) * 1000, 1)

    # Measure idle CPU over 3 seconds (zero background polling)
    cpu0 = time.process_time()
    wall0 = time.perf_counter()
    time.sleep(3.0)
    idle_cpu_pct = round(((time.process_time() - cpu0) / max(0.1, time.perf_counter() - wall0)) * 100.0, 2)

    heavy_loaded = gov.loaded_heavy_modules()
    budgets = ResourceGovernor.load_perf_budget().get("budgets", {})
    rss = _rss_mb()
    out = {
        "lite_startup_ms": lite_startup_ms,
        "lite_heavy_modules_imported": heavy_loaded,
        "lite_peak_rss_mb": rss,
        "idle_cpu_pct_3s": idle_cpu_pct,
        "budgets": budgets,
        "within_budget": (
            len(heavy_loaded) == 0
            and idle_cpu_pct <= budgets.get("idle_cpu_pct_max", 2.0)
            and rss <= budgets.get("lite_peak_rss_mb_max", 400.0)
        ),
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "profile_benchmarks.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    if not out["within_budget"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
