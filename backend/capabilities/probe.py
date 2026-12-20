"""
Phase 13 E1: Windows Hardware & Environment Probe.
No admin rights, zero network calls, strict subprocess timeouts, and fully injectable for tests.
Measures AVAILABLE RAM (not only installed RAM), disk type/space, CPU cores/flags, audio mics,
installed printers, private RFC1918 IPv4 addresses, screen DPI, and clock sanity.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import hashlib
import ipaddress
import os
import platform
import shutil
import socket
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


@dataclass
class HardwareProfileData:
    os_name: str
    os_version: str
    os_build: int
    bitness: int
    os_supported: bool
    cpu_model: str
    cpu_cores: int
    cpu_has_avx2: bool
    installed_ram_gb: float
    available_ram_gb: float
    free_disk_gb: float
    disk_type: str  # "SSD", "HDD", "unknown"
    screen_width: int
    screen_height: int
    dpi_scale_pct: int
    audio_input_count: int
    audio_input_devices: List[str] = field(default_factory=list)
    installed_printers: List[str] = field(default_factory=list)
    private_ipv4_list: List[str] = field(default_factory=list)
    clock_sane: bool = True
    machine_code: str = ""
    unsupported_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _win32_memory() -> tuple[float, float]:
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.wintypes.DWORD),
                ("dwMemoryLoad", ctypes.wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        ms = MEMORYSTATUSEX()
        ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            return (
                round(ms.ullTotalPhys / (1024 ** 3), 2),
                round(ms.ullAvailPhys / (1024 ** 3), 2),
            )
    except Exception:
        pass
    return 0.0, 0.0


def _win32_screen_and_dpi() -> tuple[int, int, int]:
    try:
        user32 = ctypes.windll.user32
        w = int(user32.GetSystemMetrics(0)) or 1366
        h = int(user32.GetSystemMetrics(1)) or 768
        try:
            dpi = int(user32.GetDpiForSystem())
            scale = round(dpi / 96.0 * 100)
        except Exception:
            scale = 100
        return w, h, scale
    except Exception:
        return 1366, 768, 100


def _win32_audio_inputs() -> tuple[int, List[str]]:
    try:
        count = int(ctypes.windll.winmm.waveInGetNumDevs())
        names = [f"Microphone #{i + 1}" for i in range(max(0, count))]
        return max(0, count), names
    except Exception:
        return 0, []


def _probe_disk_type_fast(data_path: Path) -> str:
    try:
        # Fast timeout, no admin rights required
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", "Get-PhysicalDisk | Select-Object -ExpandProperty MediaType"],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=1.5,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        txt = out.upper()
        if "SSD" in txt or "NVME" in txt:
            return "SSD"
        if "HDD" in txt:
            return "HDD"
    except Exception:
        pass
    return "unknown"


def _probe_printers_fast() -> List[str]:
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", "Get-Printer | Select-Object -ExpandProperty Name"],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=1.5,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return [line.strip() for line in out.splitlines() if line.strip()][:10]
    except Exception:
        return []


def _probe_private_ipv4() -> List[str]:
    ips: List[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip_s = str(info[4][0])
            ip_obj = ipaddress.ip_address(ip_s)
            if ip_obj.is_private and not ip_obj.is_loopback and ip_s not in ips:
                ips.append(ip_s)
    except Exception:
        pass
    return ips


def _win32_avx2_flag() -> bool:
    try:
        # PF_AVX2_INSTRUCTIONS_AVAILABLE = 40 in Win32 kernel32!IsProcessorFeaturePresent
        if ctypes.windll.kernel32.IsProcessorFeaturePresent(40):
            return True
        # Fall back cleanly to SSE2 (10) check if older Windows API
        return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(10))
    except Exception:
        return True


def _machine_fingerprint(cpu_model: str) -> str:
    raw = f"{platform.node()}|{cpu_model}|{platform.machine()}|{os.name}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16].upper()


def probe_hardware(
    data_dir: Optional[Path] = None,
    system_override: Optional[Dict[str, Any]] = None,
) -> HardwareProfileData:
    """
    Collect local hardware capability metrics (no admin, no network, injectable override for tests).
    """
    if system_override is not None:
        return HardwareProfileData(**system_override)

    target_dir = Path(data_dir or ".").resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    free_bytes = shutil.disk_usage(target_dir).free
    free_gb = round(free_bytes / (1024 ** 3), 2)

    os_name = platform.system()
    ver_str = platform.version()
    parts = [p for p in ver_str.split(".") if p.isdigit()]
    build_num = int(parts[2]) if len(parts) >= 3 else 0
    bitness = 64 if ("64" in platform.machine() or sys.maxsize > 2 ** 32) else 32
    os_supported = (os_name.lower() == "windows" and bitness == 64 and (build_num == 0 or build_num >= 17763))
    unsupported_reason = None
    if os_name.lower() == "windows" and bitness != 64:
        unsupported_reason = "32-bit Windows is not supported by Electron 31 / DuckDB; 64-bit Windows 10/11 required."
    elif os_name.lower() == "windows" and build_num and build_num < 17763:
        unsupported_reason = f"Windows build {build_num} is older than Windows 10 1809 (17763); upgrade required."

    cpu_model = platform.processor() or platform.machine() or "x86_64"
    cores = os.cpu_count() or 2
    avx2 = _win32_avx2_flag()
    tot_ram, avail_ram = _win32_memory()
    disk_type = _probe_disk_type_fast(target_dir)
    scr_w, scr_h, dpi = _win32_screen_and_dpi()
    audio_cnt, audio_devs = _win32_audio_inputs()
    printers = _probe_printers_fast()
    priv_ips = _probe_private_ipv4()
    yr = datetime.now(timezone.utc).year
    clock_sane = 2024 <= yr <= 2035

    return HardwareProfileData(
        os_name=os_name,
        os_version=ver_str,
        os_build=build_num,
        bitness=bitness,
        os_supported=os_supported,
        cpu_model=cpu_model,
        cpu_cores=cores,
        cpu_has_avx2=avx2,
        installed_ram_gb=tot_ram,
        available_ram_gb=avail_ram,
        free_disk_gb=free_gb,
        disk_type=disk_type,
        screen_width=scr_w,
        screen_height=scr_h,
        dpi_scale_pct=dpi,
        audio_input_count=audio_cnt,
        audio_input_devices=audio_devs,
        installed_printers=printers,
        private_ipv4_list=priv_ips,
        clock_sane=clock_sane,
        machine_code=_machine_fingerprint(cpu_model),
        unsupported_reason=unsupported_reason,
    )


import sys
