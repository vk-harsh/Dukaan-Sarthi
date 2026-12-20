"""
Windows UI Automation Driver - Inspect and interact with external Windows apps
using pywinauto / uiautomation for Excel, File Explorer, Tally, etc.
"""

import logging
import re
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

from functools import cached_property
from importlib.util import find_spec
@dataclass
class UIAControl:
    """Represents a UI Automation control."""
    name: str
    control_type: str
    automation_id: str
    class_name: str
    bounds: Dict[str, int]
    is_enabled: bool
    is_visible: bool
    children: List["UIAControl"]


@dataclass
class UIAResult:
    """Result of a UIA operation."""
    matched_control: Optional[str]
    bounds: Dict[str, int]
    executed: bool
    control_info: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class UIADriver:
    """
    Windows UI Automation driver for inspecting and controlling external apps.
    Uses pywinauto UIA backend on Windows and supports deterministic mock_mode for headless tests.
    """

    def __init__(self, mock_mode: Optional[bool] = None):
        self.backend = "uia"
        self.mock_mode = (find_spec("pywinauto") is None) if mock_mode is None else mock_mode
        self._wrapper_cache: Dict[str, Any] = {}

    @cached_property
    def _desktop(self):
        if self.mock_mode:
            return None
        try:
            from pywinauto import Desktop
            return Desktop(backend=self.backend)
        except ImportError:
            self.mock_mode = True
            return None

    def find_window(self, title_regex: str) -> Optional[Any]:
        """Find a visible window by title regex."""
        if self.mock_mode or self._desktop is None:
            return self._mock_find_window(title_regex)

        try:
            for window in self._desktop.windows():
                title = window.window_text() or ""
                if title and re.search(title_regex, title, re.IGNORECASE):
                    return window
            return None
        except Exception as e:
            logger.error(f"Error finding window: {e}")
            return None

    def _mock_find_window(self, title_regex: str) -> Optional[Dict[str, Any]]:
        if re.search(r"nonexistent|missing_window_xyz", title_regex, re.IGNORECASE):
            return None
        return {
            "title": f"Mock Window ({title_regex})",
            "bounds": {"x": 100, "y": 100, "w": 800, "h": 600},
        }

    def get_window_bounds(self, window: Any) -> Dict[str, int]:
        if self.mock_mode or isinstance(window, dict):
            return window.get("bounds", {"x": 0, "y": 0, "w": 800, "h": 600})

        try:
            rect = window.rectangle()
            return {"x": rect.left, "y": rect.top, "w": rect.width(), "h": rect.height()}
        except Exception:
            return {"x": 0, "y": 0, "w": 800, "h": 600}

    def _inspect_with_wrappers(self, title_regex: str, limit: int = 80) -> List[Tuple[UIAControl, Any]]:
        window = self.find_window(title_regex)
        if not window:
            return []

        if self.mock_mode or isinstance(window, dict):
            return [(c, None) for c in self._mock_inspect()]

        results: List[Tuple[UIAControl, Any]] = []
        try:
            for ctrl in window.descendants():
                if len(results) >= limit:
                    break
                try:
                    rect = ctrl.rectangle()
                    info = ctrl.element_info
                    model = UIAControl(
                        name=ctrl.window_text() or getattr(info, "name", "") or "",
                        control_type=getattr(info, "control_type", "") or "",
                        automation_id=getattr(info, "automation_id", "") or "",
                        class_name=ctrl.class_name() or "",
                        bounds={
                            "x": int(rect.left),
                            "y": int(rect.top),
                            "w": int(rect.width()),
                            "h": int(rect.height()),
                        },
                        is_enabled=bool(ctrl.is_enabled()),
                        is_visible=bool(ctrl.is_visible()),
                        children=[],
                    )
                    results.append((model, ctrl))
                except Exception:
                    continue
        except Exception as e:
            logger.error(f"Error inspecting window: {e}")
        return results

    def inspect_window(self, title_regex: str) -> List[UIAControl]:
        """Inspect controls in a window."""
        return [item[0] for item in self._inspect_with_wrappers(title_regex)]

    def _mock_inspect(self) -> List[UIAControl]:
        return [
            UIAControl(
                name="Save",
                control_type="Button",
                automation_id="btn_save",
                class_name="Button",
                bounds={"x": 200, "y": 200, "w": 100, "h": 30},
                is_enabled=True,
                is_visible=True,
                children=[],
            ),
            UIAControl(
                name="Search Box",
                control_type="Edit",
                automation_id="txt_search",
                class_name="Edit",
                bounds={"x": 200, "y": 250, "w": 300, "h": 30},
                is_enabled=True,
                is_visible=True,
                children=[],
            ),
        ]

    def _find_control_and_wrapper(
        self,
        window_title: str,
        control_name: Optional[str] = None,
        automation_id: Optional[str] = None,
        control_type: Optional[str] = None,
    ) -> Tuple[Optional[UIAControl], Optional[Any]]:
        pairs = self._inspect_with_wrappers(window_title)
        # Prefer visible & enabled controls first
        pairs.sort(key=lambda pair: (not pair[0].is_visible, not pair[0].is_enabled))

        for model, wrapper in pairs:
            if control_name and control_name.lower() not in model.name.lower():
                continue
            if automation_id and automation_id != model.automation_id:
                continue
            if control_type and control_type.lower() != model.control_type.lower():
                continue
            return model, wrapper
        return None, None

    def find_control(
        self,
        window_title: str,
        control_name: Optional[str] = None,
        automation_id: Optional[str] = None,
        control_type: Optional[str] = None,
    ) -> Optional[UIAControl]:
        model, _ = self._find_control_and_wrapper(window_title, control_name, automation_id, control_type)
        return model

    def highlight_control(self, control: UIAControl, wrapper: Any = None) -> bool:
        if self.mock_mode or wrapper is None:
            logger.info(f"Highlight control coordinates: {control.name} at {control.bounds}")
            return True
        try:
            if hasattr(wrapper, "draw_outline"):
                wrapper.draw_outline(colour="green", thickness=2)
            return True
        except Exception as e:
            logger.warning(f"Outline draw skipped ({e}), returning bounds for overlay")
            return True

    def click_control(self, control: UIAControl, wrapper: Any = None) -> bool:
        if self.mock_mode:
            logger.info(f"Mock click: {control.name}")
            return True
        if wrapper is None:
            return False
        try:
            if hasattr(wrapper, "invoke"):
                wrapper.invoke()
            else:
                wrapper.click_input()
            return True
        except Exception as e:
            logger.error(f"Error clicking control {control.name}: {e}")
            return False

    def type_text(self, control: UIAControl, text: str, wrapper: Any = None) -> bool:
        if self.mock_mode:
            logger.info(f"Mock type '{text}' into: {control.name}")
            return True
        if wrapper is None:
            return False
        try:
            wrapper.set_focus()
            wrapper.type_keys(text, with_spaces=True, set_foreground=True)
            return True
        except Exception as e:
            logger.error(f"Error typing text into {control.name}: {e}")
            return False

    def execute_action(
        self,
        window_title_regex: str,
        action: str,
        control_name: Optional[str] = None,
        text: Optional[str] = None,
    ) -> UIAResult:
        """Execute a UIA action: inspect, highlight, click, type."""
        window = self.find_window(window_title_regex)
        if not window:
            return UIAResult(
                matched_control=None,
                bounds={},
                executed=False,
                error=f"Window not found: {window_title_regex}",
            )

        window_bounds = self.get_window_bounds(window)

        if action == "inspect":
            controls = self.inspect_window(window_title_regex)
            return UIAResult(
                matched_control=f"{len(controls)} controls found",
                bounds=window_bounds,
                executed=True,
                control_info={"controls": [asdict(c) for c in controls[:25]]},
            )

        control, wrapper = self._find_control_and_wrapper(window_title_regex, control_name=control_name)
        if not control:
            return UIAResult(
                matched_control=None,
                bounds=window_bounds,
                executed=False,
                error=f"Control not found: {control_name}",
            )

        if action == "highlight":
            success = self.highlight_control(control, wrapper)
            return UIAResult(
                matched_control=control.name,
                bounds=control.bounds,
                executed=success,
                control_info=asdict(control),
            )

        if action == "click":
            success = self.click_control(control, wrapper)
            return UIAResult(
                matched_control=control.name,
                bounds=control.bounds,
                executed=success,
                control_info=asdict(control),
                error=None if success else f"Failed to click control: {control.name}",
            )

        if action == "type":
            if not text:
                return UIAResult(
                    matched_control=control.name,
                    bounds=control.bounds,
                    executed=False,
                    error="No text provided for type action",
                )
            success = self.type_text(control, text, wrapper)
            return UIAResult(
                matched_control=control.name,
                bounds=control.bounds,
                executed=success,
                control_info=asdict(control),
                error=None if success else f"Failed to type into control: {control.name}",
            )

        return UIAResult(
            matched_control=None,
            bounds={},
            executed=False,
            error=f"Unknown action: {action}",
        )

    def list_windows(self) -> List[Dict[str, Any]]:
        if self.mock_mode or self._desktop is None:
            return [
                {"title": "Mock Excel", "pid": 1234, "bounds": {"x": 0, "y": 0, "w": 1000, "h": 800}},
                {"title": "Mock File Explorer", "pid": 5678, "bounds": {"x": 100, "y": 100, "w": 800, "h": 600}},
            ]

        windows: List[Dict[str, Any]] = []
        try:
            for w in self._desktop.windows():
                if w.is_visible() and w.window_text():
                    rect = w.rectangle()
                    windows.append({
                        "title": w.window_text(),
                        "pid": w.process_id(),
                        "bounds": {
                            "x": int(rect.left),
                            "y": int(rect.top),
                            "w": int(rect.width()),
                            "h": int(rect.height()),
                        },
                    })
        except Exception as e:
            logger.error(f"Error listing windows: {e}")
        return windows


def create_uia_driver(mock_mode: Optional[bool] = None) -> UIADriver:
    return UIADriver(mock_mode=mock_mode)
