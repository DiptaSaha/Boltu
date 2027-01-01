"""Global Push-to-Talk & Toggle hotkey manager with Windows Caps Lock / key suppression."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from collections.abc import Callable

from pynput import keyboard

from boltu.core.config import TriggerMode

_LOGGER = logging.getLogger(__name__)

_WM_KEYDOWN = 0x0100
_WM_KEYUP = 0x0101
_WM_SYSKEYDOWN = 0x0104
_WM_SYSKEYUP = 0x0105
_LLKHF_INJECTED = 0x10
_VK_SHIFT = 0x10

HOTKEY_PRESETS: list[tuple[str, str]] = [
    ("Right Alt (Hold — Recommended)", "<alt_r>"),
    ("Right Ctrl (Hold)", "<ctrl_r>"),
    ("F8 Key (Hold)", "<f8>"),
    ("Pause / Break (Hold)", "<pause>"),
    ("Ctrl + Space", "<ctrl>+<space>"),
]

_MODIFIER_ALIASES: dict[str, str] = {
    "ctrl": "<ctrl>",
    "ctrl_l": "<ctrl>",
    "control": "<ctrl>",
    "alt": "<alt>",
    "alt_l": "<alt>",
    "shift": "<shift>",
    "shift_l": "<shift>",
    "shift_r": "<shift>",
    "cmd": "<cmd>",
    "win": "<cmd>",
    "super": "<cmd>",
}

_SINGLE_KEY_VKS: dict[str, int] = {
    "<caps_lock>": 0x14,
    "<alt_r>": 0xA5,
    "<ctrl_r>": 0xA3,
    "<pause>": 0x13,
    "<scroll_lock>": 0x91,
    "<insert>": 0x2D,
    "<home>": 0x24,
    "<end>": 0x23,
    "<page_up>": 0x21,
    "<page_down>": 0x22,
    **{f"<f{i}>": 0x6F + i for i in range(1, 25)},
}

_FRIENDLY_TOKEN_NAMES: dict[str, str] = {
    "<alt_r>": "Right Alt",
    "<ctrl_r>": "Right Ctrl",
    "<caps_lock>": "Caps Lock",
    "<scroll_lock>": "Scroll Lock",
    "<page_up>": "Page Up",
    "<page_down>": "Page Down",
    "<cmd>": "Win",
}


def format_friendly_hotkey(hk: str, platform: str | None = None) -> str:
    """Format a canonical hotkey string like '<ctrl>+<space>' into an OS-aware readable label."""
    plat = platform or sys.platform
    parts = [p.strip() for p in hk.lower().split("+") if p.strip()]
    if not parts:
        return hk
    os_overrides: dict[str, str] = {}
    if plat == "darwin":
        os_overrides = {"<alt_r>": "Right Option", "<alt>": "Option", "<cmd>": "Cmd"}
    elif plat.startswith("linux"):
        os_overrides = {"<cmd>": "Super"}

    formatted: list[str] = []
    for part in parts:
        if part in os_overrides:
            formatted.append(os_overrides[part])
        elif part in _FRIENDLY_TOKEN_NAMES:
            formatted.append(_FRIENDLY_TOKEN_NAMES[part])
        else:
            formatted.append(part.strip("<>").replace("_", " ").title())
    return " + ".join(formatted)


def parse_hotkey_combo(combo: str) -> frozenset[str]:
    """Parse a hotkey specification like '<caps_lock>' or '<ctrl>+<space>'."""
    tokens: set[str] = set()
    for raw_part in combo.lower().split("+"):
        part = raw_part.strip()
        if not part:
            continue
        stripped = part.strip("<>")
        if stripped in _MODIFIER_ALIASES:
            tokens.add(_MODIFIER_ALIASES[stripped])
        elif part.startswith("<") and part.endswith(">"):
            tokens.add(part)
        elif len(stripped) == 1:
            tokens.add(stripped)
        else:
            tokens.add(f"<{stripped}>")
    if not tokens:
        raise ValueError(f"Empty hotkey combination: '{combo}'.")
    return frozenset(tokens)


def resolve_single_vk(combo: frozenset[str]) -> int | None:
    """Return Windows virtual-key code if combo is a dedicated single key."""
    if len(combo) != 1:
        return None
    token = next(iter(combo))
    return _SINGLE_KEY_VKS.get(token)


def normalize_pynput_key(key: keyboard.Key | keyboard.KeyCode | None) -> str | None:
    """Normalize a pynput key event into the canonical token format."""
    if key is None:
        return None
    if isinstance(key, keyboard.Key):
        name = (key.name or "").lower()
        if name in _MODIFIER_ALIASES:
            return _MODIFIER_ALIASES[name]
        return f"<{name}>" if name else None
    if isinstance(key, keyboard.KeyCode):
        if key.char:
            code = ord(key.char)
            if 1 <= code <= 26:
                return chr(ord("a") + code - 1)
            return key.char.lower()
        if key.vk is not None:
            if 65 <= key.vk <= 90:
                return chr(key.vk).lower()
            if 48 <= key.vk <= 57:
                return chr(key.vk)
            if 112 <= key.vk <= 123:
                return f"<f{key.vk - 111}>"
    return None


def _is_shift_pressed_win32() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(_VK_SHIFT) & 0x8000)
    except Exception:
        return False


class HotkeyManager:
    """Listens globally for primary Push-to-Talk/Toggle and mode-switch hotkeys."""

    def __init__(
        self,
        hotkey_primary: str,
        hotkey_switch_mode: str,
        trigger_mode: TriggerMode,
        suppress_primary: bool,
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
        on_switch_mode: Callable[[], None],
    ) -> None:
        self._trigger_mode: TriggerMode = trigger_mode
        self._suppress_primary = suppress_primary
        self._on_start = on_start
        self._on_stop = on_stop
        self._on_switch_mode = on_switch_mode

        self._lock = threading.Lock()
        self._pressed: set[str] = set()
        self._is_active = False
        self._ptt_held = False
        self._toggle_latch = False
        self._switch_latch = False
        self._paused: bool = False
        self._listener: keyboard.Listener | None = None

        self._primary_combo = parse_hotkey_combo(hotkey_primary)
        self._switch_combo = parse_hotkey_combo(hotkey_switch_mode)
        self._primary_vk = resolve_single_vk(self._primary_combo) if sys.platform == "win32" else None
        self._switch_vk = resolve_single_vk(self._switch_combo) if sys.platform == "win32" else None

    def update_config(
        self,
        hotkey_primary: str,
        hotkey_switch_mode: str,
        trigger_mode: TriggerMode,
        suppress_primary: bool,
    ) -> None:
        with self._lock:
            self._primary_combo = parse_hotkey_combo(hotkey_primary)
            self._switch_combo = parse_hotkey_combo(hotkey_switch_mode)
            self._primary_vk = resolve_single_vk(self._primary_combo) if sys.platform == "win32" else None
            self._switch_vk = resolve_single_vk(self._switch_combo) if sys.platform == "win32" else None
            self._trigger_mode = trigger_mode
            self._suppress_primary = suppress_primary
            self._pressed.clear()
            self._is_active = False
            self._ptt_held = False
            self._toggle_latch = False
            self._switch_latch = False

    @property
    def is_paused(self) -> bool:
        """Return True when global hotkey processing is temporarily paused."""
        with self._lock:
            return self._paused

    def set_paused(self, paused: bool) -> None:
        """Temporarily pause/resume hotkey matching (e.g. while recording a new hotkey)."""
        with self._lock:
            self._paused = paused
            self._pressed.clear()
            self._is_active = False
            self._ptt_held = False
            self._toggle_latch = False
            self._switch_latch = False

    def sync_idle_state(self) -> None:
        """Reset active state when recording stops from UI or timeout."""
        with self._lock:
            self._is_active = False
            self._ptt_held = False
            self._toggle_latch = False

    def start(self) -> None:
        with self._lock:
            if self._listener is not None:
                return
            kwargs: dict[str, object] = {
                "on_press": self._handle_press,
                "on_release": self._handle_release,
            }
            if sys.platform == "win32":
                kwargs["win32_event_filter"] = self._win32_event_filter
            self._listener = keyboard.Listener(**kwargs)  # type: ignore[arg-type]
            self._listener.daemon = True
            self._listener.start()

    def stop(self) -> None:
        with self._lock:
            listener = self._listener
            self._listener = None
            self._pressed.clear()
        if listener is not None:
            try:
                listener.stop()
            except Exception as exc:
                _LOGGER.debug("Ignoring hotkey listener stop error: %s", exc)

    def _win32_event_filter(self, msg: int, data: object) -> bool:
        vk = getattr(data, "vkCode", None)
        flags = getattr(data, "flags", 0)
        if vk is None or (flags & _LLKHF_INJECTED):
            return True

        is_down = msg in (_WM_KEYDOWN, _WM_SYSKEYDOWN)
        is_up = msg in (_WM_KEYUP, _WM_SYSKEYUP)
        if not (is_down or is_up):
            return True

        action: str | None = None
        should_suppress = False

        with self._lock:
            if self._paused:
                return True
            if self._primary_vk is not None and vk == self._primary_vk:
                should_suppress = self._suppress_primary
                if is_down:
                    action = self._on_primary_down_locked()
                else:
                    action = self._on_primary_up_locked()
            elif self._switch_vk is not None and vk == self._switch_vk:
                should_suppress = self._suppress_primary
                if is_down and not self._switch_latch:
                    self._switch_latch = True
                    action = "switch"
                elif is_up:
                    self._switch_latch = False

        if action == "start":
            self._on_start()
        elif action == "stop":
            self._on_stop()
        elif action == "switch":
            self._on_switch_mode()

        if should_suppress and self._listener is not None:
            self._listener.suppress_event()
        return True

    def _on_primary_down_locked(self) -> str | None:
        if self._trigger_mode == "push_to_talk":
            if not self._ptt_held:
                self._ptt_held = True
                self._is_active = True
                return "start"
            return None
        if not self._toggle_latch:
            self._toggle_latch = True
            if not self._is_active:
                self._is_active = True
                return "start"
            self._is_active = False
            return "stop"
        return None

    def _on_primary_up_locked(self) -> str | None:
        if self._trigger_mode == "push_to_talk":
            if self._ptt_held:
                self._ptt_held = False
                self._is_active = False
                return "stop"
            return None
        self._toggle_latch = False
        return None

    def _handle_press(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        token = normalize_pynput_key(key)
        if not token:
            return

        action: str | None = None
        with self._lock:
            if self._paused:
                return
            self._pressed.add(token)
            if self._primary_vk is None and self._primary_combo.issubset(self._pressed):
                action = self._on_primary_down_locked()
            elif self._switch_vk is None and self._switch_combo.issubset(self._pressed):
                if not self._switch_latch:
                    self._switch_latch = True
                    action = "switch"

        if action == "start":
            self._on_start()
        elif action == "stop":
            self._on_stop()
        elif action == "switch":
            self._on_switch_mode()

    def _handle_release(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        token = normalize_pynput_key(key)
        if not token:
            return

        action: str | None = None
        with self._lock:
            if self._paused:
                return
            self._pressed.discard(token)
            if self._primary_vk is None and not self._primary_combo.issubset(self._pressed):
                action = self._on_primary_up_locked()
            if self._switch_vk is None and not self._switch_combo.issubset(self._pressed):
                self._switch_latch = False

        if action == "stop":
            self._on_stop()
