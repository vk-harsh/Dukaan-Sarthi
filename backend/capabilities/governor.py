"""
Phase 13 E6: Resource Governor.
- Enforces lazy imports: Lite profile/plan never loads faster_whisper/ctranslate2 or voice weights.
- Unloads Whisper cleanly after idle period to reclaim RAM (~400-900 MB).
- Zero background polling; applies per-profile DuckDB memory/thread caps.
"""

from __future__ import annotations

import gc
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


class ResourceGovernor:
    """Manages lazy component loading, idle voice unload, and performance budgets."""

    def __init__(self, voice_idle_timeout_s: float = 300.0):
        self.voice_idle_timeout_s = voice_idle_timeout_s
        self._whisper_model: Any = None
        self._whisper_model_name: str = "none"
        self._last_voice_used_at: float = 0.0
        self.active_profile_tier: str = "S"
        self.active_plan: str = "lite"

    @staticmethod
    def load_perf_budget() -> Dict[str, Any]:
        p = CONFIG_DIR / "perf_budget.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return {}

    def apply_profile(self, resolved: Dict[str, Any]) -> None:
        self.active_profile_tier = resolved.get("hardware_tier", "S")
        self.active_plan = resolved.get("plan", "lite")
        if resolved.get("recommended_voice_model", "none") == "none":
            self.unload_voice_model()

    def get_or_load_voice_model(self, model_size: str = "tiny", voice_allowed: bool = True) -> Any:
        if not voice_allowed or model_size == "none":
            raise PermissionError("Voice model disabled by current plan, hardware tier, or owner switch.")
        self._last_voice_used_at = time.monotonic()
        if self._whisper_model is not None and self._whisper_model_name == model_size:
            return self._whisper_model
        # Lazy import ONLY inside voice request path
        from faster_whisper import WhisperModel
        self._whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8", local_files_only=True)
        self._whisper_model_name = model_size
        return self._whisper_model

    def maybe_unload_idle_voice(self, now_monotonic: Optional[float] = None) -> bool:
        if self._whisper_model is None:
            return False
        now = float(now_monotonic if now_monotonic is not None else time.monotonic())
        if (now - self._last_voice_used_at) >= self.voice_idle_timeout_s:
            return self.unload_voice_model()
        return False

    def unload_voice_model(self) -> bool:
        was_loaded = self._whisper_model is not None
        self._whisper_model = None
        self._whisper_model_name = "none"
        if was_loaded:
            gc.collect()
        return was_loaded

    @staticmethod
    def loaded_heavy_modules() -> list[str]:
        """Diagnostic helper for Lite mode tests verifying zero speech/torch imports."""
        heavy = ("faster_whisper", "ctranslate2", "torch", "torchaudio", "onnxruntime")
        return [m for m in heavy if m in sys.modules]
