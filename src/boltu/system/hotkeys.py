"""Global keyboard hotkey manager supporting Toggle and Push-to-Talk modes."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from pynput import keyboard

from boltu.core.config import DirectionMode, TriggerMode

_LOGGER = logging.getLogger(__name__)

_MODIFIER_ALIASES: dict[str, str] = {
    "ctrl": "<ctrl>",
    "ctrl_l": "<ctrl>",
    "ctrl_r": "<ctrl>",
    "control": "<ctrl>",
    "alt": "<alt>",
    "alt_l": "<alt>",
    "alt_r": "<alt>",
    "alt_gr": "<alt>",
    "shift": "<shift>",
    "shift_l": "<shift>",
    "shift_r": "<shift>",
    "cmd": "<cmd>",
    "win": "<cmd>",
    "super": "<cmd>",
}


def parse_hotkey_combo(combo: str) -> frozenset[str]:
    """Parse a hotkey specification like '<ctrl>+<alt>+b' into normalized key tokens."""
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
            # Handle Ctrl+letter ASCII control codes (e.g. \x02 -> 'b').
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


class HotkeyManager:
    """Listens globally for BN->EN and EN->BN hotkeys in Toggle or Push-to-Talk mode."""

    def __init__(
        self,
        hotkey_bn_to_en: str,
        hotkey_en_to_bn: str,
        trigger_mode: TriggerMode,
        on_start: Callable[[DirectionMode], None],
        on_stop: Callable[[], None],
    ) -> None:
        self._bindings: dict[DirectionMode, frozenset[str]] = {
            "bn_to_en": parse_hotkey_combo(hotkey_bn_to_en),
            "en_to_bn": parse_hotkey_combo(hotkey_en_to_bn),
        }
        self._trigger_mode: TriggerMode = trigger_mode
        self._on_start = on_start
        self._on_stop = on_stop

        self._lock = threading.Lock()
        self._pressed: set[str] = set()
        self._active_direction: DirectionMode | None = None
        self._ptt_held = False
        self._toggle_latch = False
        self._listener: keyboard.Listener | None = None

    def update_config(
        self,
        hotkey_bn_to_en: str,
        hotkey_en_to_bn: str,
        trigger_mode: TriggerMode,
    ) -> None:
        with self._lock:
            self._bindings = {
                "bn_to_en": parse_hotkey_combo(hotkey_bn_to_en),
                "en_to_bn": parse_hotkey_combo(hotkey_en_to_bn),
            }
            self._trigger_mode = trigger_mode
            self._pressed.clear()
            self._active_direction = None
            self._ptt_held = False
            self._toggle_latch = False

    def sync_idle_state(self) -> None:
        """Reset active hotkey state when recording stops from UI or timeout."""
        with self._lock:
            self._active_direction = None
            self._ptt_held = False
            self._toggle_latch = False

    def start(self) -> None:
        with self._lock:
            if self._listener is not None:
                return
            self._listener = keyboard.Listener(
                on_press=self._handle_press,
                on_release=self._handle_release,
            )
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

    def _match_direction(self, pressed: set[str]) -> DirectionMode | None:
        for direction, combo in self._bindings.items():
            if combo.issubset(pressed):
                return direction
        return None

    def _handle_press(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        token = normalize_pynput_key(key)
        if not token:
            return

        action: tuple[str, DirectionMode | None] | None = None
        with self._lock:
            self._pressed.add(token)
            matched = self._match_direction(self._pressed)
            if matched is None:
                return

            if self._trigger_mode == "push_to_talk":
                if not self._ptt_held:
                    self._ptt_held = True
                    self._active_direction = matched
                    action = ("start", matched)
            else:
                if not self._toggle_latch:
                    self._toggle_latch = True
                    if self._active_direction is None:
                        self._active_direction = matched
                        action = ("start", matched)
                    else:
                        self._active_direction = None
                        action = ("stop", None)

        if action is not None:
            kind, direction = action
            if kind == "start" and direction is not None:
                self._on_start(direction)
            elif kind == "stop":
                self._on_stop()

    def _handle_release(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        token = normalize_pynput_key(key)
        if not token:
            return

        should_stop = False
        with self._lock:
            self._pressed.discard(token)
            if self._trigger_mode == "toggle":
                if self._match_direction(self._pressed) is None:
                    self._toggle_latch = False
            elif self._ptt_held and self._active_direction is not None:
                active_combo = self._bindings[self._active_direction]
                if not active_combo.issubset(self._pressed):
                    self._ptt_held = False
                    self._active_direction = None
                    should_stop = True

        if should_stop:
            self._on_stop()
