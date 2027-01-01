"""Interactive press-to-record hotkey picker widget and Qt-to-Boltu key mapper."""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from boltu.system.hotkeys import format_friendly_hotkey, parse_hotkey_combo

SOLO_MODIFIER_TOKENS: frozenset[str] = frozenset({"<alt_r>", "<ctrl_r>"})

SOLO_ALLOWED_TOKENS: frozenset[str] = frozenset(
    {
        "<alt_r>",
        "<ctrl_r>",
        "<pause>",
        "<scroll_lock>",
        "<insert>",
        "<home>",
        "<end>",
        "<page_up>",
        "<page_down>",
        *(f"<f{i}>" for i in range(1, 25)),
    }
)

_RESERVED_KEYS: frozenset[str] = frozenset({"<caps_lock>"})
_CANCEL_KEYS: frozenset[str] = frozenset({"escape"})
COMBO_MODIFIER_ORDER: tuple[str, ...] = ("<ctrl>", "<alt>", "<shift>", "<cmd>")

_SPECIAL_QT_KEYS: dict[int, str] = {
    int(QtCore.Qt.Key.Key_Space): "<space>",
    int(QtCore.Qt.Key.Key_Pause): "<pause>",
    int(QtCore.Qt.Key.Key_ScrollLock): "<scroll_lock>",
    int(QtCore.Qt.Key.Key_Insert): "<insert>",
    int(QtCore.Qt.Key.Key_Home): "<home>",
    int(QtCore.Qt.Key.Key_End): "<end>",
    int(QtCore.Qt.Key.Key_PageUp): "<page_up>",
    int(QtCore.Qt.Key.Key_PageDown): "<page_down>",
}


def qt_key_to_boltu_token(
    key: int,
    native_vk: int = 0,
    native_scancode: int = 0,
) -> tuple[str | None, bool]:
    """Map a Qt key event (with Windows VK/scancode hints) to (boltu_token, is_modifier)."""
    if key == int(QtCore.Qt.Key.Key_Escape):
        return ("escape", False)

    if key == int(QtCore.Qt.Key.Key_CapsLock) or native_vk == 0x14:
        return ("<caps_lock>", False)

    # Modifier keys (distinguish Right Alt/Option & Right Ctrl across Windows, macOS, and Linux X11)
    if (
        native_vk in (0xA5, 0xFFEA)
        or key == int(QtCore.Qt.Key.Key_AltGr)
        or (key == int(QtCore.Qt.Key.Key_Alt) and ((native_scancode & 0x0100) != 0 or native_vk == 0x3D))
    ):
        return ("<alt_r>", True)

    if native_vk == 0xA4 or key == int(QtCore.Qt.Key.Key_Alt):
        return ("<alt>", True)

    if native_vk in (0xA3, 0xFFE4) or (
        key == int(QtCore.Qt.Key.Key_Control) and ((native_scancode & 0x0100) != 0 or native_vk == 0x3E)
    ):
        return ("<ctrl_r>", True)

    if native_vk == 0xA2 or key == int(QtCore.Qt.Key.Key_Control):
        return ("<ctrl>", True)

    if key == int(QtCore.Qt.Key.Key_Shift) or native_vk in (0x10, 0xA0, 0xA1):
        return ("<shift>", True)

    if (
        key
        in (
            int(QtCore.Qt.Key.Key_Meta),
            int(QtCore.Qt.Key.Key_Super_L),
            int(QtCore.Qt.Key.Key_Super_R),
        )
        or native_vk in (0x5B, 0x5C)
    ):
        return ("<cmd>", True)

    # Function keys F1..F24
    f1 = int(QtCore.Qt.Key.Key_F1)
    f24 = int(QtCore.Qt.Key.Key_F24)
    if f1 <= key <= f24:
        return (f"<f{key - f1 + 1}>", False)

    if key in _SPECIAL_QT_KEYS:
        return (_SPECIAL_QT_KEYS[key], False)

    # Alphanumeric A..Z and 0..9
    key_a = int(QtCore.Qt.Key.Key_A)
    key_z = int(QtCore.Qt.Key.Key_Z)
    if key_a <= key <= key_z:
        return (chr(ord("a") + (key - key_a)), False)

    key_0 = int(QtCore.Qt.Key.Key_0)
    key_9 = int(QtCore.Qt.Key.Key_9)
    if key_0 <= key <= key_9:
        return (chr(ord("0") + (key - key_0)), False)

    # Fallback to Windows virtual key codes for letters/digits when layouts differ
    if 65 <= native_vk <= 90:
        return (chr(native_vk).lower(), False)
    if 48 <= native_vk <= 57:
        return (chr(native_vk), False)

    return (None, False)


def build_recorded_combo(held_modifiers: set[str], main_key: str) -> str:
    """Validate and normalize a held modifier set + primary key into a Boltu hotkey string."""
    if main_key in _RESERVED_KEYS:
        raise ValueError("Caps Lock is reserved — use Right Alt, Right Ctrl, or F1–F12.")

    normalized_mods: set[str] = set()
    for mod in held_modifiers:
        if mod == "<ctrl_r>":
            normalized_mods.add("<ctrl>")
        elif mod == "<alt_r>":
            normalized_mods.add("<alt>")
        else:
            normalized_mods.add(mod)

    ordered_mods = [m for m in COMBO_MODIFIER_ORDER if m in normalized_mods]
    if ordered_mods:
        if ordered_mods == ["<shift>"] and main_key not in SOLO_ALLOWED_TOKENS:
            raise ValueError("Include Ctrl, Alt, or Win when binding letter/number/Space keys.")
        combo = "+".join([*ordered_mods, main_key])
        parse_hotkey_combo(combo)
        return combo

    if main_key not in SOLO_ALLOWED_TOKENS:
        raise ValueError(
            "Hold Ctrl or Alt for typing keys, or press Right Alt / Right Ctrl / F1–F12."
        )
    parse_hotkey_combo(main_key)
    return main_key


class HotkeyRecorderField(QtWidgets.QWidget):
    """Read-only hotkey display paired with an interactive 'Record Key' button."""

    hotkey_changed = QtCore.Signal(str)
    recording_toggled = QtCore.Signal(bool)

    def __init__(
        self,
        initial_hotkey: str,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

        self._value: str = initial_hotkey.strip().lower()
        self._recording: bool = False
        self._held_modifiers: set[str] = set()
        self._solo_candidate: str | None = None

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._display = QtWidgets.QLineEdit()
        self._display.setReadOnly(True)
        self._display.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)

        self._record_btn = QtWidgets.QPushButton("🎹 Record Key")
        self._record_btn.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self._record_btn.setFixedWidth(124)
        self._record_btn.clicked.connect(self._toggle_recording)

        layout.addWidget(self._display, stretch=1)
        layout.addWidget(self._record_btn)
        self._sync_idle_display()

    def value(self) -> str:
        """Return the current canonical hotkey string."""
        return self._value

    def set_hotkey(self, hotkey: str, emit_signal: bool = False) -> None:
        """Set the stored hotkey string and optionally emit hotkey_changed."""
        cleaned = hotkey.strip().lower()
        if not cleaned:
            return
        changed = cleaned != self._value
        self._value = cleaned
        if not self._recording:
            self._sync_idle_display()
        if emit_signal and changed:
            self.hotkey_changed.emit(self._value)

    def is_recording(self) -> bool:
        """Return True while actively listening for a key press."""
        return self._recording

    def start_recording(self) -> None:
        """Enter interactive key-capture mode."""
        if self._recording:
            return
        self._recording = True
        self._held_modifiers.clear()
        self._solo_candidate = None
        self._display.setText("Press any key or combo... (Esc to cancel)")
        self._display.setStyleSheet(
            "border: 1px solid #7B5CFF; color: #FFFFFF; background-color: #1D1830;"
        )
        self._record_btn.setText("✕ Cancel")
        self.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
        self.recording_toggled.emit(True)

    def cancel_recording(self) -> None:
        """Abort key capture and restore previous hotkey display."""
        if not self._recording:
            return
        self._recording = False
        self._held_modifiers.clear()
        self._solo_candidate = None
        self._sync_idle_display()
        self.recording_toggled.emit(False)

    def _toggle_recording(self) -> None:
        if self._recording:
            self.cancel_recording()
        else:
            self.start_recording()

    def _sync_idle_display(self) -> None:
        self._display.setStyleSheet("")
        self._display.setText(f"{format_friendly_hotkey(self._value)}  ({self._value})")
        self._record_btn.setText("🎹 Record Key")

    def _finish_recording(self, combo: str) -> None:
        changed = combo != self._value
        self._value = combo
        self._recording = False
        self._held_modifiers.clear()
        self._solo_candidate = None
        self._sync_idle_display()
        self.recording_toggled.emit(False)
        if changed:
            self.hotkey_changed.emit(combo)

    def _update_preview(self) -> None:
        if not self._held_modifiers:
            self._display.setText("Press any key or combo... (Esc to cancel)")
            return
        ordered = [m for m in COMBO_MODIFIER_ORDER if m in self._held_modifiers]
        extras = [m for m in self._held_modifiers if m not in COMBO_MODIFIER_ORDER]
        preview = " + ".join(format_friendly_hotkey(tok) for tok in [*ordered, *extras])
        self._display.setText(f"Holding {preview} ...")

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if not self._recording:
            super().keyPressEvent(event)
            return

        event.accept()
        if event.isAutoRepeat():
            return

        captured_key, is_mod = qt_key_to_boltu_token(
            int(event.key()),
            int(event.nativeVirtualKey()),
            int(event.nativeScanCode()),
        )
        if captured_key is None:
            return

        if captured_key in _CANCEL_KEYS and not self._held_modifiers:
            self.cancel_recording()
            return

        if is_mod:
            self._held_modifiers.add(captured_key)
            if len(self._held_modifiers) == 1 and captured_key in SOLO_MODIFIER_TOKENS:
                self._solo_candidate = captured_key
            else:
                self._solo_candidate = None
            self._update_preview()
            return

        self._solo_candidate = None
        try:
            combo = build_recorded_combo(self._held_modifiers, captured_key)
            self._finish_recording(combo)
        except ValueError as exc:
            self._held_modifiers.clear()
            self._display.setText(str(exc))

    def keyReleaseEvent(self, event: QtGui.QKeyEvent) -> None:
        if not self._recording:
            super().keyReleaseEvent(event)
            return

        event.accept()
        if event.isAutoRepeat():
            return

        captured_key, is_mod = qt_key_to_boltu_token(
            int(event.key()),
            int(event.nativeVirtualKey()),
            int(event.nativeScanCode()),
        )
        if captured_key is None:
            return

        if is_mod and captured_key == self._solo_candidate:
            try:
                combo = build_recorded_combo(set(), captured_key)
                self._finish_recording(combo)
            except ValueError as exc:
                self._held_modifiers.clear()
                self._solo_candidate = None
                self._display.setText(str(exc))
            return

        self._held_modifiers.discard(captured_key)
        if self._recording:
            self._update_preview()

    def focusOutEvent(self, event: QtGui.QFocusEvent) -> None:
        if self._recording:
            new_focus = QtWidgets.QApplication.focusWidget()
            if new_focus not in (self._record_btn, self._display):
                self.cancel_recording()
        super().focusOutEvent(event)

    def hideEvent(self, event: QtGui.QHideEvent) -> None:
        if self._recording:
            self.cancel_recording()
        super().hideEvent(event)
