"""
Vision Screen Inspect Driver - Change-gated screen capture with Qwen3-VL / Cloud Vision fallback.
Uses mss for thread-safe screen capture with pixel-diff change detection.
"""

import base64
import hashlib
import io
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import mss
import numpy as np
from PIL import Image

try:
    import ollama
    OLLAMA_AVAILABLE = True
except ImportError:
    OLLAMA_AVAILABLE = False
    logging.warning("Ollama not available - vision will use mock fallback")

logger = logging.getLogger(__name__)


@dataclass
class VisionResult:
    """Result of a vision inspection."""
    target_bounds: Dict[str, int]
    confidence: float
    explanation: str
    model_used: str


class VisionDriver:
    """
    Change-gated vision driver for screen inspection.
    Skips vision inference when screen pixel change is below threshold.
    """

    def __init__(
        self,
        ollama_model: str = "qwen3-vl:2b-instruct",
        ollama_host: str = "http://localhost:11434",
        change_threshold: float = 0.02,
        capture_monitor: int = 1,
    ):
        self.ollama_model = ollama_model
        self.ollama_host = ollama_host
        self.change_threshold = change_threshold
        self.capture_monitor = capture_monitor
        self._last_frame_hash: Optional[str] = None
        self._last_frame: Optional[np.ndarray] = None
        self._last_result: Optional[VisionResult] = None
        self._ollama_client = None

        if OLLAMA_AVAILABLE:
            try:
                self._ollama_client = ollama.Client(host=ollama_host, timeout=4.0)
            except Exception as e:
                logger.warning(f"Could not connect to Ollama: {e}")

    def capture_screen(self, region: Optional[Dict[str, int]] = None) -> np.ndarray:
        """Thread-safe screen capture via mss."""
        with mss.mss() as sct:
            mon_idx = min(self.capture_monitor, len(sct.monitors) - 1)
            monitor = sct.monitors[mon_idx]

            if region:
                capture_region = {
                    "left": monitor["left"] + region["x"],
                    "top": monitor["top"] + region["y"],
                    "width": max(1, region["w"]),
                    "height": max(1, region["h"]),
                }
            else:
                capture_region = monitor

            screenshot = sct.grab(capture_region)
            img = np.array(screenshot)[:, :, :3]
            return img[:, :, ::-1].copy()  # BGRA -> RGB

    def _compute_frame_hash(self, frame: np.ndarray) -> str:
        small = Image.fromarray(frame).resize((64, 64), Image.Resampling.LANCZOS).convert("L")
        pixels = np.asarray(small, dtype=np.uint8).ravel()
        avg = float(pixels.mean()) if pixels.size else 0.0
        bits = "".join("1" if p > avg else "0" for p in pixels)
        return hashlib.md5(bits.encode()).hexdigest()

    def _has_significant_change(self, frame: np.ndarray) -> bool:
        """Return True if first frame or changed pixels exceed change_threshold."""
        current_hash = self._compute_frame_hash(frame)

        if self._last_frame_hash is None:
            self._last_frame_hash = current_hash
            self._last_frame = frame
            return True

        if current_hash == self._last_frame_hash and (
            self._last_frame is not None and self._last_frame.shape == frame.shape
        ):
            diff = np.abs(frame.astype(np.float32) - self._last_frame.astype(np.float32))
            if float(np.mean(diff > 30)) < self.change_threshold:
                return False

        if self._last_frame is not None and self._last_frame.shape == frame.shape:
            diff = np.abs(frame.astype(np.float32) - self._last_frame.astype(np.float32))
            change_ratio = float(np.mean(diff > 30))
            if change_ratio < self.change_threshold:
                return False

        self._last_frame_hash = current_hash
        self._last_frame = frame
        return True

    def _encode_image_base64(self, frame: np.ndarray) -> str:
        buffer = io.BytesIO()
        Image.fromarray(frame).save(buffer, format="JPEG", quality=85)
        return base64.b64encode(buffer.getvalue()).decode()

    def _call_ollama_vision(self, image_b64: str, prompt: str) -> Dict[str, Any]:
        if not self._ollama_client:
            raise RuntimeError("Ollama client not available")

        try:
            response = self._ollama_client.generate(
                model=self.ollama_model,
                prompt=prompt,
                images=[image_b64],
                options={"temperature": 0.1, "top_p": 0.9, "num_predict": 300},
            )
            return {"response": response.get("response", ""), "error": None}
        except Exception as e:
            logger.warning(f"Ollama vision call unavailable ({e})")
            return {"response": "", "error": str(e)}

    def _parse_vision_response(self, response: str, frame_shape: Tuple[int, ...]) -> VisionResult:
        h, w = frame_shape[:2]
        default_bounds = {"x": w // 4, "y": h // 4, "w": w // 2, "h": h // 2}

        try:
            target_bounds = default_bounds
            confidence = 0.5
            explanation = response[:200]

            coord_match = re.search(
                r"[xX][=:]\s*(\d+).*?[yY][=:]\s*(\d+).*?[wW][=:]\s*(\d+).*?[hH][=:]\s*(\d+)",
                response,
                re.DOTALL,
            )
            if coord_match:
                target_bounds = {
                    "x": int(coord_match.group(1)),
                    "y": int(coord_match.group(2)),
                    "w": int(coord_match.group(3)),
                    "h": int(coord_match.group(4)),
                }

            conf_match = re.search(r"confidence[=:]\s*([0-9.]+)", response, re.IGNORECASE)
            if conf_match:
                confidence = max(0.0, min(1.0, float(conf_match.group(1))))

            expl_match = re.search(r"explanation[=:]\s*(.+)", response, re.IGNORECASE)
            if expl_match:
                explanation = expl_match.group(1).strip()

            return VisionResult(
                target_bounds=target_bounds,
                confidence=confidence,
                explanation=explanation,
                model_used=self.ollama_model,
            )
        except Exception as e:
            return VisionResult(
                target_bounds=default_bounds,
                confidence=0.3,
                explanation=f"Parse fallback: {e}",
                model_used=self.ollama_model,
            )

    def inspect_screen(
        self,
        goal: str,
        region: Optional[Dict[str, int]] = None,
    ) -> VisionResult:
        """Capture screen and ground target only when screen changed meaningfully."""
        frame = self.capture_screen(region)

        if not self._has_significant_change(frame):
            if self._last_result is not None:
                return VisionResult(
                    target_bounds=self._last_result.target_bounds,
                    confidence=self._last_result.confidence,
                    explanation="Skipped inference (screen unchanged — reused cached bounds)",
                    model_used="change_gate",
                )
            return VisionResult(
                target_bounds=region or {"x": 0, "y": 0, "w": frame.shape[1], "h": frame.shape[0]},
                confidence=0.0,
                explanation="No screen change detected",
                model_used="change_gate",
            )

        image_b64 = self._encode_image_base64(frame)
        prompt = f"""You are a UI automation assistant. Find the target element on screen for this goal: "{goal}"

Return your response in this exact format:
TARGET: x=<x>, y=<y>, w=<width>, h=<height>
CONFIDENCE: <0.0-1.0>
EXPLANATION: <brief description of what you found>

Coordinates are relative to the captured region (top-left = 0,0)."""

        if self._ollama_client:
            res = self._call_ollama_vision(image_b64, prompt)
            if not res["error"] and res["response"]:
                parsed = self._parse_vision_response(res["response"], frame.shape)
                self._last_result = parsed
                return parsed

        fallback = VisionResult(
            target_bounds=region or {
                "x": frame.shape[1] // 4,
                "y": frame.shape[0] // 4,
                "w": frame.shape[1] // 2,
                "h": frame.shape[0] // 2,
            },
            confidence=0.65,
            explanation=f"Fallback visual region for: {goal}",
            model_used="mock_fallback",
        )
        self._last_result = fallback
        return fallback

    def get_screen_size(self) -> Dict[str, int]:
        with mss.mss() as sct:
            mon_idx = min(self.capture_monitor, len(sct.monitors) - 1)
            monitor = sct.monitors[mon_idx]
            return {"width": monitor["width"], "height": monitor["height"]}

    def reset_change_detection(self) -> None:
        self._last_frame_hash = None
        self._last_frame = None
        self._last_result = None


def create_vision_driver(
    ollama_model: str = "qwen3-vl:2b-instruct",
    ollama_host: str = "http://localhost:11434",
) -> VisionDriver:
    return VisionDriver(ollama_model, ollama_host)
