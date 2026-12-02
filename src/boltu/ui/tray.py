"""System tray controller providing quick 4-mode switching and studio access."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from boltu.core.config import DIRECTION_LABELS, DIRECTION_ORDER, DirectionMode
from boltu.ui.assets import create_tray_icon_with_badge


def create_tray_icon(state: str = "idle") -> object:
    """Return bundled-logo tray icon with live state badge."""
    return create_tray_icon_with_badge(state)


class BoltuTray(QtWidgets.QSystemTrayIcon):
    """System tray controller for Boltu."""

    open_studio = QtCore.Signal()
    toggle_hud = QtCore.Signal()
    select_direction = QtCore.Signal(str)
    quit_app = QtCore.Signal()

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(create_tray_icon_with_badge("idle"), parent)
        self.setToolTip("Boltu — Bangla ↔ English Voice Bridge")

        menu = QtWidgets.QMenu()
        act_studio = menu.addAction("Open Boltu Studio")
        act_hud = menu.addAction("Show / Hide Floating Dock")
        menu.addSeparator()

        for mode in DIRECTION_ORDER:
            act = menu.addAction(f"Mode: {DIRECTION_LABELS[mode]}")
            act.triggered.connect(lambda _=False, m=mode: self._emit_mode(m))

        menu.addSeparator()
        act_quit = menu.addAction("Quit Boltu")

        act_studio.triggered.connect(self.open_studio.emit)
        act_hud.triggered.connect(self.toggle_hud.emit)
        act_quit.triggered.connect(self.quit_app.emit)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _emit_mode(self, mode: DirectionMode) -> None:
        self.select_direction.emit(mode)

    def _on_activated(self, reason: QtWidgets.QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
            QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_studio.emit()

    def update_state(self, state: str, tooltip: str) -> None:
        self.setIcon(create_tray_icon_with_badge(state))
        self.setToolTip(tooltip)
