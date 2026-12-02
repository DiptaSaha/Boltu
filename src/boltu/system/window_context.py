"""Detect active foreground application title for app-aware tone selection."""

from __future__ import annotations

import ctypes
import sys

from boltu.core.config import ToneMode

_APP_TONE_RULES: tuple[tuple[tuple[str, ...], ToneMode, str], ...] = (
    (("slack",), "slack", "Slack"),
    (("whatsapp",), "whatsapp", "WhatsApp"),
    (("gmail", "outlook", "thunderbird", "proton mail", "mail -"), "email", "Email"),
)


def get_foreground_window_title() -> str:
    """Return the active window title on Windows without spawning external processes."""
    if sys.platform != "win32":
        return ""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value or ""
    except Exception:
        return ""


def resolve_context_tone(configured_tone: ToneMode, window_title: str | None = None) -> tuple[ToneMode, str]:
    """Resolve effective tone and friendly app label from config or active window."""
    if configured_tone != "auto":
        return configured_tone, configured_tone.capitalize()

    title = (window_title if window_title is not None else get_foreground_window_title()).lower()
    for keywords, tone, label in _APP_TONE_RULES:
        if any(kw in title for kw in keywords):
            return tone, label
    return "general", "Desktop"
