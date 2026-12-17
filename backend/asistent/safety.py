"""
Safety Skills - Approval Gate and Human Takeover (kill switch).
Prevents unauthorized actions and provides instant hardware-level interrupt.
"""

import logging
import math
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, Literal, Optional, Tuple

try:
    from pynput import keyboard, mouse
    PYNPUT_AVAILABLE = True
except Exception:
    PYNPUT_AVAILABLE = False

logger = logging.getLogger(__name__)


class ApprovalDecision(Enum):
    APPROVED = "approved"
    CANCELLED = "cancelled"
    SWITCH_TO_GUIDE = "switch_to_guide"


class TakeoverReason(Enum):
    DOUBLE_ESC = "double_esc"
    MOUSE_MOVE = "mouse_move"


@dataclass
class ApprovalRequest:
    """Request for user approval."""
    action_summary: str
    target_bounds: Optional[Dict[str, int]]
    risk_level: Literal["low", "medium", "high"]
    timestamp: float


@dataclass
class TakeoverEvent:
    """Human takeover event."""
    interrupted: bool
    reason: TakeoverReason
    timestamp: float


class ApprovalGate:
    """
    Approval gate for external actions.
    Emits overlay confirmation UI events and blocks until user responds.
    """

    def __init__(self, overlay_callback: Optional[Callable[[str, Dict], None]] = None):
        self.overlay_callback = overlay_callback
        self._pending_request: Optional[ApprovalRequest] = None
        self._response_event = threading.Event()
        self._decision: Optional[ApprovalDecision] = None
        self._lock = threading.Lock()

    def request_approval(
        self,
        action_summary: str,
        target_bounds: Optional[Dict[str, int]] = None,
        risk_level: Literal["low", "medium", "high"] = "medium",
        timeout: float = 30.0,
    ) -> ApprovalDecision:
        """Request user approval for an action and block until user responds or timeout."""
        with self._lock:
            if self._pending_request:
                logger.warning("Approval already pending, cancelling previous request")
                self._decision = ApprovalDecision.CANCELLED
                self._response_event.set()

            self._pending_request = ApprovalRequest(
                action_summary=action_summary,
                target_bounds=target_bounds,
                risk_level=risk_level,
                timestamp=time.time(),
            )
            self._decision = None
            self._response_event.clear()

            if self.overlay_callback:
                try:
                    self.overlay_callback("show_approval", {
                        "action_summary": action_summary,
                        "target_bounds": target_bounds,
                        "risk_level": risk_level,
                    })
                except Exception as e:
                    logger.error(f"Overlay callback error (show_approval): {e}")

        self._response_event.wait(timeout=timeout)

        with self._lock:
            decision = self._decision or ApprovalDecision.CANCELLED
            self._pending_request = None
            if self.overlay_callback:
                try:
                    self.overlay_callback("hide_approval", {"decision": decision.value})
                except Exception:
                    pass
            return decision

    def respond(self, decision: ApprovalDecision) -> None:
        """Called by API/overlay when user clicks Approve, Cancel, or Guide Only."""
        with self._lock:
            self._decision = decision
            self._response_event.set()
            if self.overlay_callback:
                try:
                    self.overlay_callback("hide_approval", {"decision": decision.value})
                except Exception:
                    pass

    def cancel_pending(self) -> None:
        """Cancel any pending approval request."""
        with self._lock:
            if self._pending_request:
                self._decision = ApprovalDecision.CANCELLED
                self._response_event.set()
                self._pending_request = None
                if self.overlay_callback:
                    try:
                        self.overlay_callback("hide_approval", {"decision": "cancelled"})
                    except Exception:
                        pass

    def has_pending(self) -> bool:
        with self._lock:
            return self._pending_request is not None

    def get_pending(self) -> Optional[Dict]:
        with self._lock:
            if not self._pending_request:
                return None
            return {
                "action_summary": self._pending_request.action_summary,
                "target_bounds": self._pending_request.target_bounds,
                "risk_level": self._pending_request.risk_level,
                "timestamp": self._pending_request.timestamp,
            }


class HumanTakeover:
    """
    Hardware-level human takeover kill switch.
    Detects double-Esc within 500ms OR physical mouse movement >6px during automation.
    """

    def __init__(
        self,
        double_esc_window: float = 0.5,
        mouse_move_threshold: int = 6,
        on_takeover: Optional[Callable[[TakeoverEvent], None]] = None,
    ):
        self.double_esc_window = double_esc_window
        self.mouse_move_threshold = mouse_move_threshold
        self.on_takeover = on_takeover

        self._last_esc_time: float = 0.0
        self._anchor_mouse_pos: Tuple[int, int] = (0, 0)
        self._is_automating = False
        self._programmatic_move = False
        self.held_keys: set = set()
        self.keys_released_count: int = 0
        self._triggered = False
        self._last_reason: Optional[TakeoverReason] = None
        self._lock = threading.Lock()

        self._keyboard_listener = None
        self._mouse_listener = None

    def start(self) -> None:
        """Start OS keyboard and mouse listeners if available."""
        if not PYNPUT_AVAILABLE:
            logger.warning("pynput unavailable; listener hooks running in software-only mode")
            return
        if self._keyboard_listener is not None:
            return
        try:
            self._keyboard_listener = keyboard.Listener(on_press=self._on_key_press)
            self._mouse_listener = mouse.Listener(on_move=self._on_mouse_move)
            self._keyboard_listener.start()
            self._mouse_listener.start()
            logger.info("Human takeover monitoring started")
        except Exception as e:
            logger.warning(f"Could not start OS input listeners: {e}")

    def stop(self) -> None:
        """Stop OS listeners cleanly."""
        if self._keyboard_listener:
            try:
                self._keyboard_listener.stop()
            except Exception:
                pass
            self._keyboard_listener = None
        if self._mouse_listener:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass
            self._mouse_listener = None
        logger.info("Human takeover monitoring stopped")

    def set_automating(self, automating: bool, initial_pos: Optional[Tuple[int, int]] = None) -> None:
        """Arm or disarm automation takeover detection."""
        with self._lock:
            self._is_automating = automating
            if automating:
                self._triggered = False
                self._last_reason = None
                self._last_esc_time = 0.0
                if initial_pos is not None:
                    self._anchor_mouse_pos = initial_pos
                elif PYNPUT_AVAILABLE:
                    try:
                        self._anchor_mouse_pos = mouse.Controller().position
                    except Exception:
                        self._anchor_mouse_pos = (0, 0)

    def mark_programmatic_move(self, new_pos: Optional[Tuple[int, int]] = None, active: bool = False) -> None:
        """Allow automation to reposition cursor without falsely tripping mouse-move takeover."""
        with self._lock:
            self._programmatic_move = active
            if new_pos is not None:
                self._anchor_mouse_pos = new_pos

    def is_triggered(self) -> bool:
        with self._lock:
            return self._triggered

    def get_last_reason(self) -> Optional[str]:
        with self._lock:
            return self._last_reason.value if self._last_reason else None

    def reset(self) -> None:
        with self._lock:
            self._triggered = False
            self._last_reason = None
            self._last_esc_time = 0.0
            self._is_automating = False

    def handle_esc_press(self, timestamp: Optional[float] = None) -> bool:
        """Process an Esc press (used by OS listener, IPC hooks, and tests)."""
        now = timestamp if timestamp is not None else time.time()
        with self._lock:
            if self._last_esc_time > 0 and (now - self._last_esc_time) <= self.double_esc_window:
                if self._is_automating:
                    self._trigger_takeover(TakeoverReason.DOUBLE_ESC)
                    self._last_esc_time = now
                    return True
            self._last_esc_time = now
            return False

    def handle_mouse_move(self, x: int, y: int) -> bool:
        """Process a physical mouse move event (used by OS listener, IPC hooks, and tests)."""
        with self._lock:
            if not self._is_automating or self._programmatic_move:
                return False

            dx = x - self._anchor_mouse_pos[0]
            dy = y - self._anchor_mouse_pos[1]
            distance = math.hypot(dx, dy)
            if distance > self.mouse_move_threshold:
                self._trigger_takeover(TakeoverReason.MOUSE_MOVE)
                return True
            return False

    def _on_key_press(self, key) -> None:
        if PYNPUT_AVAILABLE and key == keyboard.Key.esc:
            self.handle_esc_press()

    def _on_mouse_move(self, x: int, y: int) -> None:
        self.handle_mouse_move(x, y)

    def register_held_key(self, key_name: str) -> None:
        with self._lock:
            self.held_keys.add(str(key_name))

    def release_held_keys(self) -> int:
        """Release any held modifier/automation keys safely."""
        released = len(self.held_keys)
        if released > 0 and PYNPUT_AVAILABLE:
            try:
                ctrl = keyboard.Controller()
                for k_name in list(self.held_keys):
                    key_obj = getattr(keyboard.Key, k_name, k_name)
                    try:
                        ctrl.release(key_obj)
                    except Exception:
                        pass
            except Exception:
                pass
        self.held_keys.clear()
        self.keys_released_count += released
        return released

    def _trigger_takeover(self, reason: TakeoverReason) -> None:
        """Must be called with self._lock held."""
        if self._triggered:
            return
        self._triggered = True
        self._is_automating = False
        self._last_reason = reason
        self.release_held_keys()
        event = TakeoverEvent(interrupted=True, reason=reason, timestamp=time.time())
        logger.warning(f"HUMAN TAKEOVER TRIGGERED: {reason.value}")

        callback = self.on_takeover
        if callback:
            try:
                callback(event)
            except Exception as e:
                logger.error(f"Error in takeover callback: {e}")


def create_approval_gate(overlay_callback: Optional[Callable[[str, Dict], None]] = None) -> ApprovalGate:
    return ApprovalGate(overlay_callback)


def create_human_takeover(
    double_esc_window: float = 0.5,
    mouse_move_threshold: int = 6,
    on_takeover: Optional[Callable[[TakeoverEvent], None]] = None,
) -> HumanTakeover:
    return HumanTakeover(double_esc_window, mouse_move_threshold, on_takeover)
