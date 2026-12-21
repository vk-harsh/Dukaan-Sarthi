"""
Phase 13 E3: Pure Feature Resolver `effective_features(hardware, plan, owner_switches)`.
Effective Features = (hardware capability) AND (plan entitlement) AND (owner switches).
Never forces a feature the PC cannot run well without explicit owner override & warning.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from capabilities.probe import HardwareProfileData

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def load_plans_config() -> Dict[str, Any]:
    return json.loads((CONFIG_DIR / "plans.json").read_text(encoding="utf-8"))["plans"]


def load_hardware_profiles_config() -> Dict[str, Any]:
    return json.loads((CONFIG_DIR / "hardware_profiles.json").read_text(encoding="utf-8"))["profiles"]


def classify_hardware(hw: HardwareProfileData) -> Tuple[str, str, List[str]]:
    """Classify PC into S (Dhimi), M (Theek), or L (Tez) using AVAILABLE RAM + disk + cores."""
    reasons: List[str] = []
    if not hw.os_supported:
        reasons.append(hw.unsupported_reason or "Unsupported OS or 32-bit Windows")
        return "S", "Dhimi", reasons

    if hw.installed_ram_gb <= 4.0 or hw.available_ram_gb < 2.5 or hw.cpu_cores <= 2 or hw.disk_type == "HDD":
        if hw.installed_ram_gb <= 4.0:
            reasons.append(f"Installed RAM {hw.installed_ram_gb} GB (<=4 GB)")
        if hw.available_ram_gb < 2.5:
            reasons.append(f"Available RAM {hw.available_ram_gb} GB (<2.5 GB after Windows)")
        if hw.cpu_cores <= 2:
            reasons.append(f"CPU cores = {hw.cpu_cores}")
        if hw.disk_type == "HDD":
            reasons.append("HDD storage detected (slow large-model loads)")
        return "S", "Dhimi", reasons

    if hw.installed_ram_gb >= 14.0 and hw.available_ram_gb >= 4.5 and hw.cpu_cores >= 4:
        reasons.append(f"{hw.installed_ram_gb} GB RAM ({hw.available_ram_gb} GB free), {hw.cpu_cores} cores")
        return "L", "Tez", reasons

    reasons.append(f"{hw.installed_ram_gb} GB RAM ({hw.available_ram_gb} GB free), {hw.cpu_cores} cores")
    return "M", "Theek", reasons


def effective_features(
    hardware: HardwareProfileData,
    plan: str,
    owner_switches: Optional[Dict[str, Any]] = None,
    plans_cfg: Optional[Dict[str, Any]] = None,
    profiles_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Pure function resolving active capabilities from hardware + plan + owner switches.
    """
    switches = dict(owner_switches or {})
    plans = plans_cfg or load_plans_config()
    profiles = profiles_cfg or load_hardware_profiles_config()

    plan_key = plan.lower().strip() if plan else "lite"
    if plan_key not in plans:
        plan_key = "lite"
    plan_info = plans[plan_key]
    plan_feats: Dict[str, bool] = dict(plan_info["features"])

    hw_tier, hw_hinglish, hw_reasons = classify_hardware(hardware)
    prof = profiles[hw_tier]

    warnings: List[str] = []
    if not hardware.os_supported:
        warnings.append(hardware.unsupported_reason or "Unsupported OS detected; capped to minimal safe mode.")
    if not hardware.clock_sane:
        warnings.append("Computer system clock looks wrong; verify date before billing.")
    if hardware.free_disk_gb < 1.0:
        warnings.append(f"Low disk space ({hardware.free_disk_gb} GB free). Backups & large imports may fail.")

    force_override = bool(switches.get("force_override", False))

    # Determine hardware voice capability
    hw_can_voice = (hw_tier in ("M", "L")) and hardware.os_supported and hardware.cpu_has_avx2
    if not hw_can_voice and plan_key in ("plus", "pro"):
        if force_override:
            warnings.append("Weak PC ('Dhimi') detected, but owner forced heavier features ON — expect lag.")
        else:
            warnings.append("Hands-free listening is off because this computer has little free memory or is a slower model. Close other programs and check again. The mic button, typing and billing still work.")

    # Resolve individual features: Plan AND Hardware AND Owner switch
    resolved: Dict[str, bool] = {}
    for feat, allowed_by_plan in plan_feats.items():
        val = bool(allowed_by_plan)

        # Hardware capability constraints unless owner explicitly overrides
        if feat in ("voice_pc", "voice_phone", "spoken_briefing", "ollama_hybrid") and not hw_can_voice and not force_override:
            val = False
        if feat in ("voice_pc",) and hardware.audio_input_count == 0:
            if val:
                warnings.append("No PC microphone detected; PC voice input disabled (phone mic still possible if LAN enabled).")
            val = False
        if not hardware.os_supported:
            if feat in ("voice_pc", "voice_phone", "ollama_hybrid", "auto_mode", "spoken_briefing"):
                val = False

        # Owner explicit switches (owner may disable any feature; cannot turn ON a feature excluded by plan!)
        if feat in switches:
            req_on = bool(switches[feat])
            val = val and req_on

        # Global voice master toggle in Settings
        if switches.get("voice_enabled") is False and feat in ("voice_pc", "voice_phone", "spoken_briefing"):
            val = False

        resolved[feat] = val

    if not hardware.installed_printers:
        warnings.append("No printer installed; Print Preview / Save as PDF remain available.")

    # Determine voice model size (`none` | `tiny` | `small`)
    if not resolved.get("voice_pc") and not resolved.get("voice_phone"):
        voice_model = "none"
    else:
        max_hw_model = prof["max_voice_model"]
        plan_model = plan_info.get("default_voice_model", "tiny")
        order = {"none": 0, "tiny": 1, "small": 2}
        eff_rank = min(order.get(plan_model, 1), order.get(max_hw_model, 1))
        if force_override and plan_model != "none":
            eff_rank = order.get(plan_model, 1)
        inv = {0: "none", 1: "tiny", 2: "small"}
        voice_model = inv.get(eff_rank, "tiny")

    return {
        "plan": plan_key,
        "plan_display_name": plan_info["display_name"],
        "hardware_tier": hw_tier,
        "hardware_label": hw_hinglish,
        "hardware_reasons": hw_reasons,
        "recommended_plan": prof["recommended_plan"],
        "recommended_shell": "electron" if (hw_tier == "L" and plan_key == "pro") else prof["recommended_shell"],
        "recommended_voice_model": voice_model,
        "duckdb_memory_limit": prof["duckdb_memory_limit"],
        "duckdb_threads": prof["duckdb_threads"],
        "effective_features": resolved,
        "warnings": warnings,
        "os_supported": hardware.os_supported,
        "machine_code": hardware.machine_code,
    }
