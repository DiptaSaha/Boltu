"""Unit tests for the interactive press-to-record hotkey picker and HotkeyManager pause."""

from __future__ import annotations

import os
import sys

import pytest
from pynput import keyboard

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtWidgets

from boltu.system.hotkeys import HotkeyManager, format_friendly_hotkey
from boltu.ui.hotkey_recorder import (
    HotkeyRecorderField,
    build_recorded_combo,
    qt_key_to_boltu_token,
)


def _make_key_event(
    event_type: QtCore.QEvent.Type,
    key: int,
    modifiers: QtCore.Qt.KeyboardModifier = QtCore.Qt.KeyboardModifier.NoModifier,
    native_scancode: int = 0,
    native_vk: int = 0,
) -> QtGui.QKeyEvent:
    return QtGui.QKeyEvent(
        event_type,
        key,
        modifiers,
        native_scancode,
        native_vk,
        0,
    )


def test_format_friendly_hotkey() -> None:
    assert format_friendly_hotkey("<alt_r>", platform="win32") == "Right Alt"
    assert format_friendly_hotkey("<alt_r>", platform="darwin") == "Right Option"
    assert format_friendly_hotkey("<cmd>+<space>", platform="darwin") == "Cmd + Space"
    assert format_friendly_hotkey("<cmd>+<space>", platform="linux") == "Super + Space"
    assert format_friendly_hotkey("<ctrl_r>") == "Right Ctrl"
    assert format_friendly_hotkey("<ctrl>+<space>") == "Ctrl + Space"
    assert format_friendly_hotkey("<f9>") == "F9"


def test_qt_key_to_boltu_token_mappings() -> None:
    # Right Alt via extended scancode 0x138 and VK 0xA5
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Alt), 0xA5, 0x138) == ("<alt_r>", True)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Alt), 0, 0x138) == ("<alt_r>", True)
    # Left Alt
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Alt), 0xA4, 0x38) == ("<alt>", True)
    # Right Ctrl via extended scancode 0x11D and VK 0xA3
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Control), 0xA3, 0x11D) == ("<ctrl_r>", True)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Control), 0, 0x11D) == ("<ctrl_r>", True)
    # Function, letters, digits, Caps Lock, Escape
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_F8), 0x77, 0x42) == ("<f8>", False)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_K), 0x4B, 0) == ("k", False)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_5), 0x35, 0) == ("5", False)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_CapsLock), 0x14, 0) == ("<caps_lock>", False)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Escape), 0x1B, 0) == ("escape", False)


def test_build_recorded_combo_validation() -> None:
    assert build_recorded_combo(set(), "<alt_r>") == "<alt_r>"
    assert build_recorded_combo(set(), "<ctrl_r>") == "<ctrl_r>"
    assert build_recorded_combo(set(), "<f8>") == "<f8>"
    assert build_recorded_combo({"<ctrl>"}, "<space>") == "<ctrl>+<space>"
    assert build_recorded_combo({"<shift>", "<ctrl>"}, "v") == "<ctrl>+<shift>+v"

    for bad_mods, bad_key in (
        (set(), "<caps_lock>"),
        (set(), "a"),
        (set(), "<space>"),
        ({"<shift>"}, "a"),
    ):
        with pytest.raises(ValueError):
            build_recorded_combo(bad_mods, bad_key)


def test_hotkey_recorder_field_interactions() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert app is not None

    field = HotkeyRecorderField("<f8>")
    toggled_events: list[bool] = []
    changed_events: list[str] = []
    field.recording_toggled.connect(toggled_events.append)
    field.hotkey_changed.connect(changed_events.append)

    assert field.value() == "<f8>"
    assert field.is_recording() is False

    # 1. Start recording and press+release Right Alt
    field.start_recording()
    assert field.is_recording() is True
    assert toggled_events[-1] is True

    field.keyPressEvent(
        _make_key_event(
            QtCore.QEvent.Type.KeyPress,
            int(QtCore.Qt.Key.Key_Alt),
            QtCore.Qt.KeyboardModifier.AltModifier,
            native_scancode=0x138,
            native_vk=0xA5,
        )
    )
    field.keyReleaseEvent(
        _make_key_event(
            QtCore.QEvent.Type.KeyRelease,
            int(QtCore.Qt.Key.Key_Alt),
            QtCore.Qt.KeyboardModifier.NoModifier,
            native_scancode=0x138,
            native_vk=0xA5,
        )
    )
    assert field.value() == "<alt_r>"
    assert field.is_recording() is False
    assert changed_events[-1] == "<alt_r>"
    assert toggled_events[-1] is False

    # 2. Record Ctrl + Space combo
    field.start_recording()
    field.keyPressEvent(
        _make_key_event(
            QtCore.QEvent.Type.KeyPress,
            int(QtCore.Qt.Key.Key_Control),
            QtCore.Qt.KeyboardModifier.ControlModifier,
            native_scancode=0x1D,
            native_vk=0xA2,
        )
    )
    field.keyPressEvent(
        _make_key_event(
            QtCore.QEvent.Type.KeyPress,
            int(QtCore.Qt.Key.Key_Space),
            QtCore.Qt.KeyboardModifier.ControlModifier,
            native_scancode=0x39,
            native_vk=0x20,
        )
    )
    assert field.value() == "<ctrl>+<space>"
    assert field.is_recording() is False
    assert changed_events[-1] == "<ctrl>+<space>"

    # 3. Escape cancels without changing existing hotkey
    field.start_recording()
    assert field.is_recording() is True
    field.keyPressEvent(
        _make_key_event(
            QtCore.QEvent.Type.KeyPress,
            int(QtCore.Qt.Key.Key_Escape),
            native_scancode=0x01,
            native_vk=0x1B,
        )
    )
    assert field.is_recording() is False
    assert field.value() == "<ctrl>+<space>"


def test_hotkey_manager_pause_blocks_actions() -> None:
    events: list[str] = []
    mgr = HotkeyManager(
        hotkey_primary="<alt_r>",
        hotkey_switch_mode="<f9>",
        trigger_mode="push_to_talk",
        suppress_primary=True,
        on_start=lambda: events.append("start"),
        on_stop=lambda: events.append("stop"),
        on_switch_mode=lambda: events.append("switch"),
    )

    class _FakeWinData:
        vkCode = 0xA5
        flags = 0

    mgr.set_paused(True)
    assert mgr.is_paused is True
    if sys.platform == "win32":
        mgr._win32_event_filter(0x0100, _FakeWinData())
    else:
        mgr._handle_press(keyboard.Key.alt_r)
    assert events == []

    mgr.set_paused(False)
    assert mgr.is_paused is False
    if sys.platform == "win32":
        mgr._win32_event_filter(0x0100, _FakeWinData())
        mgr._win32_event_filter(0x0101, _FakeWinData())
    else:
        mgr._handle_press(keyboard.Key.alt_r)
        mgr._handle_release(keyboard.Key.alt_r)
    assert events == ["start", "stop"]
