"""
Phase 13 Capability Profiles, Plans, Ed25519 Offline Licensing, Setup, Resource Governor,
Shell Comparison, and Support Report Tests (E1-E9).
"""

import io
import json
import sys
import time
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT / "backend"
TOOLS_DIR = ROOT / "tools" / "licensing"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from capabilities.ed25519_pure import generate_keypair
from capabilities.governor import ResourceGovernor
from capabilities.licensing import verify_offline_license
from capabilities.probe import HardwareProfileData, probe_hardware
from capabilities.profiles import effective_features
from make_license import sign_license_payload


def _fake_hw(**overrides) -> HardwareProfileData:
    base = dict(
        os_name="Windows",
        os_version="10.0.22631",
        os_build=22631,
        bitness=64,
        os_supported=True,
        cpu_model="Intel Core i5",
        cpu_cores=4,
        cpu_has_avx2=True,
        installed_ram_gb=8.0,
        available_ram_gb=4.2,
        free_disk_gb=50.0,
        disk_type="SSD",
        screen_width=1920,
        screen_height=1080,
        dpi_scale_pct=100,
        audio_input_count=1,
        audio_input_devices=["Mic 1"],
        installed_printers=["Thermal-58"],
        private_ipv4_list=["192.168.1.50"],
        clock_sane=True,
        machine_code="TESTMACHINE1234",
        unsupported_reason=None,
    )
    base.update(overrides)
    return HardwareProfileData(**base)


def test_e1_real_and_injected_probe():
    hw_live = probe_hardware()
    assert hw_live.cpu_cores >= 1
    assert hw_live.machine_code
    hw_inj = probe_hardware(system_override=_fake_hw(installed_ram_gb=2.0, available_ram_gb=0.9).to_dict())
    assert hw_inj.installed_ram_gb == 2.0


def test_e3_effective_features_matrix():
    # 1. 2 GB / HDD / Win10 weak PC -> Tier S (Dhimi)
    s2 = effective_features(_fake_hw(installed_ram_gb=2.0, available_ram_gb=0.9, disk_type="HDD", cpu_cores=2), "lite")
    assert s2["hardware_tier"] == "S" and s2["hardware_label"] == "Dhimi"
    assert s2["effective_features"]["voice_pc"] is False
    assert s2["recommended_voice_model"] == "none"

    # 2. 4 GB -> Tier S
    s4 = effective_features(_fake_hw(installed_ram_gb=4.0, available_ram_gb=1.8), "plus")
    assert s4["hardware_tier"] == "S"
    assert s4["effective_features"]["voice_pc"] is False
    assert len(s4["warnings"]) >= 1
    assert not any("Ollama" in w for w in s4["warnings"])  # shown in the offline-only build too

    # 3. 8 GB -> Tier M (Theek) with tiny voice on Plus
    m8 = effective_features(_fake_hw(installed_ram_gb=8.0, available_ram_gb=4.0, cpu_cores=4), "plus")
    assert m8["hardware_tier"] == "M" and m8["hardware_label"] == "Theek"
    assert m8["effective_features"]["voice_pc"] is True
    assert m8["recommended_voice_model"] == "tiny"

    # 4. 16 GB+ -> Tier L (Tez) with small voice & Electron on Pro
    l16 = effective_features(_fake_hw(installed_ram_gb=16.0, available_ram_gb=8.5, cpu_cores=8), "pro")
    assert l16["hardware_tier"] == "L" and l16["hardware_label"] == "Tez"
    assert l16["recommended_voice_model"] == "small"
    assert l16["recommended_shell"] == "electron"

    # 5. No microphone
    no_mic = effective_features(_fake_hw(audio_input_count=0, audio_input_devices=[]), "plus")
    assert no_mic["effective_features"]["voice_pc"] is False
    assert any("microphone" in w.lower() for w in no_mic["warnings"])

    # 6. No printer -> warning cleanly emitted, billing unaffected
    no_prt = effective_features(_fake_hw(installed_printers=[]), "lite")
    assert no_prt["effective_features"]["billing"] is True
    assert any("printer" in w.lower() for w in no_prt["warnings"])

    # 7. Unsupported OS -> no crash, voice/auto disabled + warning
    bad_os = effective_features(_fake_hw(bitness=32, os_supported=False, unsupported_reason="32-bit OS"), "pro")
    assert bad_os["hardware_tier"] == "S"
    assert bad_os["effective_features"]["voice_pc"] is False
    assert bad_os["effective_features"]["auto_mode"] is False

    # 8. Pro on weak PC with explicit owner force_override -> warns clearly and unlocks override
    pro_weak_ov = effective_features(
        _fake_hw(installed_ram_gb=4.0, available_ram_gb=1.8, cpu_cores=2),
        "pro",
        owner_switches={"force_override": True},
    )
    assert pro_weak_ov["effective_features"]["voice_pc"] is True
    assert any("expect lag" in w.lower() for w in pro_weak_ov["warnings"])

    # 9. Owner disables voice on Plus -> voice OFF cleanly
    plus_voff = effective_features(_fake_hw(installed_ram_gb=8.0, available_ram_gb=4.0), "plus", {"voice_enabled": False})
    assert plus_voff["effective_features"]["voice_pc"] is False
    assert plus_voff["effective_features"]["voice_phone"] is False


def test_e4_ed25519_offline_license_sign_tamper_expiry_rollback():
    sk, pk = generate_keypair()
    sk_hex = sk.hex()
    pk_hex = pk.hex()

    doc = sign_license_payload(sk_hex, {
        "customer_id": "CUST-001",
        "plan": "pro",
        "machine_code": "MACH-A",
        "expires_at": "2030-01-01",
        "feature_overrides": {"auto_mode": False},
    })

    # Valid signature & matching machine
    st_ok = verify_offline_license(doc, machine_code="MACH-A", public_key_hex=pk_hex, now_epoch=1780000000.0, last_seen_epoch=1770000000.0)
    assert st_ok.valid is True and st_ok.plan == "pro"

    # Tampered plan -> falls back safely to Lite
    tampered = json.loads(json.dumps(doc))
    tampered["payload"]["plan"] = "plus"
    st_tamper = verify_offline_license(tampered, machine_code="MACH-A", public_key_hex=pk_hex, now_epoch=1780000000.0)
    assert st_tamper.valid is False and st_tamper.plan == "lite"

    # Wrong machine code -> falls back to Lite
    st_mach = verify_offline_license(doc, machine_code="MACH-OTHER", public_key_hex=pk_hex, now_epoch=1780000000.0)
    assert st_mach.valid is False and st_mach.plan == "lite"

    # Expired -> falls back cleanly to Lite (never deletes/locks data)
    st_exp = verify_offline_license(doc, machine_code="MACH-A", public_key_hex=pk_hex, now_epoch=1920000000.0)
    assert st_exp.valid is False and st_exp.plan == "lite" and "data & exports remain accessible" in st_exp.reason

    # Clock rollback -> falls back to Lite
    st_back = verify_offline_license(doc, machine_code="MACH-A", public_key_hex=pk_hex, now_epoch=1760000000.0, last_seen_epoch=1770000000.0)
    assert st_back.valid is False and st_back.plan == "lite"


def test_e5_e6_e9_setup_governor_and_support_report_zip(tmp_path, monkeypatch):
    # Ensure Lite backend startup in a fresh Python process NEVER imports faster_whisper/torch
    import subprocess
    chk = subprocess.check_output(
        [
            sys.executable,
            "-c",
            (
                "import os, sys; sys.path.insert(0, r'" + str(BACKEND_DIR) + "'); "
                "os.environ['DUKAAN_DISABLE_OS_HOOKS']='1'; "
                "import main; from capabilities.governor import ResourceGovernor; "
                "print(','.join(ResourceGovernor.loaded_heavy_modules()))"
            ),
        ],
        text=True,
    ).strip()
    assert chk == "", f"Heavy speech/torch modules imported in Lite startup: {chk}"
    gov = ResourceGovernor(voice_idle_timeout_s=0.1)

    monkeypatch.setenv("DUKAAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUKAAN_DB_PATH", str(tmp_path / "p13.duckdb"))
    monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
    import main as backend_main
    monkeypatch.setattr(backend_main, "RUNTIME_DIR", tmp_path)

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as c:
        caps = c.get("/api/system/capabilities").json()
        assert caps["success"] is True
        assert caps["resolved"]["hardware_label"] in ("Dhimi", "Theek", "Tez")

        saved = c.post("/api/system/setup", json={"completed": True, "language": "hinglish", "mode_choice": "keyboard"}).json()
        assert saved["setup_state"]["completed"] is True
        assert saved["resolved"]["effective_features"]["voice_pc"] is False

        # Commit a private khata entry with phone/customer name, then verify Support Report excludes customer data!
        c.post("/api/khata/commit", json={"customer": "SecretCustomer9876543210", "item": "Atta", "quantity": 1, "unit": "kg", "amount": 250.0, "confirmed": True})
        rep = c.get("/api/system/support-report")
        assert rep.status_code == 200
        zf = zipfile.ZipFile(io.BytesIO(rep.content))
        names = set(zf.namelist())
        assert {"hardware_probe.json", "versions.json", "redacted_logs.txt", "migration_state.json", "license_status.json"} <= names
        for name in names:
            body_text = zf.read(name).decode("utf-8", errors="ignore")
            assert "SecretCustomer9876543210" not in body_text
            assert "9876543210" not in body_text
