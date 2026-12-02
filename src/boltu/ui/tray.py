"""Custom vector system tray icon and menu for Boltu."""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from boltu.ui.theme import PALETTE


def create_tray_icon(state: str = "idle") -> QtGui.QIcon:
    """Render a crisp vector tray icon without requiring external .ico binaries."""
    pixmap = QtGui.QPixmap(64, 64)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

    color_hex = {
        "idle": PALETTE["accent_bn_en"],
        "listening": "#06B6D4",
        "translating": PALETTE["accent_warn"],
        "error": PALETTE["accent_danger"],
    }.get(state, PALETTE["accent_bn_en"])

    painter.setBrush(QtGui.QColor("#0F172A"))
    painter.setPen(QtGui.QPen(QtGui.QColor(color_hex), 4))
    painter.drawEllipse(4, 4, 56, 56)

    # Stylized sound bars representing Boltu voice bridge
    painter.setBrush(QtGui.QColor(color_hex))
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    bars = [(18, 24, 6, 16), (29, 16, 6, 32), (40, 22, 6, 20)]
    for x, y, w, h in bars:
        painter.drawRoundedRect(x, y, w, h, 3, 3)

    painter.end()
    return QtGui.QIcon(pixmap)


class BoltuTray(QtWidgets.QSystemTrayIcon):
    """System tray controller providing one-click dictation and studio access."""

    open_studio = QtCore.Signal()
    toggle_hud = QtCore.Signal()
    dictate_bn_en = QtCore.Signal()
    dictate_en_bn = QtCore.Signal()
    quit_app = QtCore.Signal()

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(create_tray_icon("idle"), parent)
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
        self.setIcon(create_tray_icon(state))
        self.setToolTip(tooltip)
