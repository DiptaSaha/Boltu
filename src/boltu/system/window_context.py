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


def _get_macos_foreground_app() -> str:
    try:
        from AppKit import NSWorkspace  # type: ignore[import-not-found]

        active = NSWorkspace.sharedWorkspace().frontmostApplication()
        return str(active.localizedName() or "") if active is not None else ""
    except Exception:
        return ""


def _get_linux_x11_window_title() -> str:
    try:
        from Xlib import X, display  # type: ignore[import-not-found]

        dpy = display.Display()
        try:
            focus = dpy.get_input_focus().focus
            if not focus or isinstance(focus, int):
                return ""
            wm_name = focus.get_wm_name()
            if wm_name:
                return str(wm_name)
            wm_class = focus.get_wm_class()
            if wm_class:
                return " ".join(str(part) for part in wm_class if part)
            net_wm_name = dpy.intern_atom("_NET_WM_NAME")
            prop = focus.get_full_property(net_wm_name, X.AnyPropertyType)
            if prop and prop.value:
                val = prop.value
                return val.decode("utf-8", errors="ignore") if isinstance(val, bytes) else str(val)
            return ""
        finally:
            dpy.close()
    except Exception:
        return ""


def get_foreground_window_title() -> str:
    """Return the active window title on Windows, macOS, or Linux X11 without spawning subprocesses."""
    if sys.platform == "darwin":
        return _get_macos_foreground_app()
    if sys.platform.startswith("linux"):
        return _get_linux_x11_window_title()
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
