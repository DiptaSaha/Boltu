"""Custom vector system tray icon and menu for Boltu."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from boltu.ui.assets import create_tray_icon_with_badge


def create_tray_icon(state: str = "idle") -> object:
    """Backward-compatible helper delegating to bundled-logo tray icon renderer."""
    return create_tray_icon_with_badge(state)


class BoltuTray(QtWidgets.QSystemTrayIcon):
    """System tray controller providing one-click dictation and studio access."""

    open_studio = QtCore.Signal()
    toggle_hud = QtCore.Signal()
    dictate_bn_en = QtCore.Signal()
    dictate_en_bn = QtCore.Signal()
    quit_app = QtCore.Signal()

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(create_tray_icon_with_badge("idle"), parent)
        self.setToolTip("Boltu — Offline Bangla ↔ English Voice Translator")

        menu = QtWidgets.QMenu()
        act_studio = menu.addAction("Open Boltu Studio")
        act_hud = menu.addAction("Show / Hide Floating HUD")
        menu.addSeparator()
        act_bn_en = menu.addAction("Speak Bangla → English")
        act_en_bn = menu.addAction("Speak English → Bangla")
        menu.addSeparator()
        act_quit = menu.addAction("Quit Boltu")

        act_studio.triggered.connect(self.open_studio.emit)
        act_hud.triggered.connect(self.toggle_hud.emit)
        act_bn_en.triggered.connect(self.dictate_bn_en.emit)
        act_en_bn.triggered.connect(self.dictate_en_bn.emit)
        act_quit.triggered.connect(self.quit_app.emit)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QtWidgets.QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
            QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_studio.emit()

    def update_state(self, state: str, tooltip: str) -> None:
        self.setIcon(create_tray_icon_with_badge(state))
        self.setToolTip(tooltip)
