"""Privacy-safe clipboard paste injector with optional previous-clipboard restore."""

from __future__ import annotations

import logging
import sys
import threading
import time

import pyperclip
from pynput.keyboard import Controller, Key

from boltu.core.security import sanitize_injected_text

_LOGGER = logging.getLogger(__name__)


def paste_modifier_key(platform: str | None = None) -> Key:
    """Return Cmd on macOS and Ctrl on Windows/Linux for clipboard paste injection."""
    plat = platform or sys.platform
    return Key.cmd if plat == "darwin" else Key.ctrl


class ClipboardInjector:
    """Safely copies sanitized text and triggers Ctrl+V / Cmd+V without clobbering user clipboard."""

    def __init__(self, restore_delay_sec: float = 0.45) -> None:
        self._keyboard = Controller()
        self._restore_delay_sec = restore_delay_sec

    def inject_text(
        self,
        text: str,
        auto_paste: bool = True,
        restore_clipboard: bool = True,
    ) -> str:
        """Sanitize text, copy to clipboard, optionally paste, and restore prior text."""
        safe_text = sanitize_injected_text(text)
        if not safe_text:
            return ""

        previous_text: str | None = None
        if restore_clipboard and auto_paste:
            try:
                existing = pyperclip.paste()
                if isinstance(existing, str):
                    previous_text = existing
            except Exception:
                previous_text = None

        pyperclip.copy(safe_text)

        if auto_paste:
            time.sleep(0.06)
            with self._keyboard.pressed(paste_modifier_key()):
                self._keyboard.press("v")
                self._keyboard.release("v")

            if restore_clipboard and previous_text is not None:
                timer = threading.Timer(
                    self._restore_delay_sec,
                    self._restore_if_unchanged,
                    args=(safe_text, previous_text),
                )
                timer.daemon = True
                timer.start()

        return safe_text

    @staticmethod
    def _restore_if_unchanged(injected_text: str, previous_text: str) -> None:
        try:
            current = pyperclip.paste()
            if current == injected_text:
                pyperclip.copy(previous_text)
        except Exception as exc:
            _LOGGER.debug("Clipboard restore skipped: %s", exc)
