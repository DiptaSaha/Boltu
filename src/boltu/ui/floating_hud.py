"""Floating glass HUD pill with live 16-bar audio waveform."""

from __future__ import annotations

import math

from PySide6 import QtCore, QtGui, QtWidgets

from boltu.core.config import DirectionMode
from boltu.ui.assets import load_logo_pixmap
from boltu.ui.theme import PALETTE


class FloatingHUD(QtWidgets.QWidget):
    """Always-on-top, non-focus-stealing floating pill for live dictation feedback."""

    stop_requested = QtCore.Signal()
    direction_toggled = QtCore.Signal()
    open_studio_requested = QtCore.Signal()

    def __init__(self) -> None:
        super().__init__(
            None,
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(442, 62)

        self._logo_pixmap = load_logo_pixmap(28)

        self._state: str = "ready"  # ready | listening | translating | done | error
        self._direction: DirectionMode = "bn_to_en"
        self._hardware_badge: str = "CPU"
        self._tone_label: str = "Auto"
        self._status_text: str = "Ready"
        self._target_bars: list[float] = [0.08] * 16
        self._display_bars: list[float] = [0.08] * 16
        self._phase: float = 0.0
        self._drag_pos: QtCore.QPoint | None = None

        self._anim_timer = QtCore.QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._tick_animation)
        self._anim_timer.start()

        self._auto_hide_timer = QtCore.QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._on_auto_hide)

        self._position_bottom_center()

    def _position_bottom_center(self) -> None:
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        x = geo.x() + (geo.width() - self.width()) // 2
        y = geo.y() + geo.height() - self.height() - 28
        self.move(x, y)

    def set_metadata(self, direction: DirectionMode, hardware_badge: str, tone_label: str) -> None:
        self._direction = direction
        self._hardware_badge = hardware_badge
        self._tone_label = tone_label
        self.update()

    def update_levels(self, bars: list[float]) -> None:
        if len(bars) == 16:
            self._target_bars = bars

    def set_state(self, state: str, message: str = "", auto_hide_ms: int = 0) -> None:
        self._state = state
        self._status_text = message or state.capitalize()
        self._auto_hide_timer.stop()

        if state in ("listening", "translating"):
            if not self.isVisible():
                self.show()
        elif auto_hide_ms > 0:
            if not self.isVisible():
                self.show()
            self._auto_hide_timer.start(auto_hide_ms)
        self.update()

    def _on_auto_hide(self) -> None:
        if self._state in ("done", "error", "ready"):
            self._state = "ready"
            self._status_text = "Ready"
            self.hide()

    def _tick_animation(self) -> None:
        self._phase += 0.22
        changed = False
        for i in range(16):
            if self._state == "listening":
                target = max(0.08, self._target_bars[i])
            elif self._state == "translating":
                target = 0.22 + 0.35 * (0.5 + 0.5 * math.sin(self._phase + i * 0.45))
            else:
                target = 0.08
            diff = target - self._display_bars[i]
            if abs(diff) > 0.005:
                self._display_bars[i] += diff * 0.38
                changed = True
        if changed or self._state == "translating":
            self.update()

    def _accent_color(self) -> QtGui.QColor:
        if self._state == "error":
            return QtGui.QColor(PALETTE["accent_danger"])
        if self._state == "translating":
            return QtGui.QColor(PALETTE["accent_warn"])
        if self._direction == "en_to_bn":
            return QtGui.QColor(PALETTE["accent_en_bn"])
        return QtGui.QColor(PALETTE["accent_bn_en"])

    def _direction_rect(self) -> QtCore.QRect:
        return QtCore.QRect(46, 13, 82, 36)

    def _action_rect(self) -> QtCore.QRect:
        return QtCore.QRect(self.width() - 44, 15, 32, 32)

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        accent = self._accent_color()
        outer = QtCore.QRectF(2, 2, self.width() - 4, self.height() - 4)

        # Glass dark body
        painter.setBrush(QtGui.QColor(13, 18, 30, 240))
        border_pen = QtGui.QPen(accent if self._state in ("listening", "translating") else QtGui.QColor(46, 61, 90))
        border_pen.setWidthF(1.6)
        painter.setPen(border_pen)
        painter.drawRoundedRect(outer, 28, 28)

        # Bundled Boltu brand mascot icon
        if not self._logo_pixmap.isNull():
            painter.drawPixmap(12, 17, self._logo_pixmap)

        # Direction badge (clickable)
        dir_rect = self._direction_rect()
        dir_fill = QtGui.QColor(accent)
        dir_fill.setAlpha(45)
        painter.setBrush(dir_fill)
        painter.setPen(QtGui.QPen(accent, 1.0))
        painter.drawRoundedRect(dir_rect, 16, 16)

        font = QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QtGui.QColor("#F8FAFC"))
        dir_label = "BN → EN" if self._direction == "bn_to_en" else "EN → BN"
        painter.drawText(dir_rect, QtCore.Qt.AlignmentFlag.AlignCenter, dir_label)

        # Middle area: Live 16-bar waveform or status caption
        wave_x = 138
        wave_w = 112
        if self._state in ("listening", "translating"):
            bar_w = 4
            gap = 3
            center_y = self.height() / 2.0
            for idx, level in enumerate(self._display_bars):
                bar_h = max(4.0, level * 32.0)
                bx = wave_x + idx * (bar_w + gap)
                by = center_y - bar_h / 2.0
                painter.setBrush(accent)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QtCore.QRectF(bx, by, bar_w, bar_h), 2.0, 2.0)

            meta_rect = QtCore.QRect(wave_x + wave_w + 8, 10, 128, 42)
            painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.DemiBold))
            painter.setPen(QtGui.QColor("#F1F5F9"))
            top_text = "Listening..." if self._state == "listening" else "Translating..."
            painter.drawText(meta_rect.adjusted(0, 2, 0, -18), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, top_text)
            painter.setFont(QtGui.QFont("Segoe UI", 8))
            painter.setPen(QtGui.QColor("#94A3B8"))
            painter.drawText(meta_rect.adjusted(0, 20, 0, 0), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{self._tone_label} • {self._hardware_badge}")
        else:
            msg_rect = QtCore.QRect(138, 10, 250, 42)
            painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.DemiBold))
            painter.setPen(QtGui.QColor("#E2E8F0"))
            elided = painter.fontMetrics().elidedText(self._status_text, QtCore.Qt.TextElideMode.ElideRight, msg_rect.width())
            painter.drawText(msg_rect.adjusted(0, 0, 0, -16), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, elided)
            painter.setFont(QtGui.QFont("Segoe UI", 8))
            painter.setPen(QtGui.QColor("#94A3B8"))
            painter.drawText(msg_rect.adjusted(0, 20, 0, 0), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, f"🔒 Offline • {self._tone_label} • {self._hardware_badge}")

        # Right action button (Stop while listening, or Open Studio)
        act_rect = self._action_rect()
        painter.setBrush(QtGui.QColor(30, 41, 59, 220))
        painter.setPen(QtGui.QPen(QtGui.QColor(59, 76, 107), 1.0))
        painter.drawEllipse(act_rect)
        painter.setFont(QtGui.QFont("Segoe UI", 10, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#F8FAFC"))
        symbol = "■" if self._state == "listening" else "⚙"
        painter.drawText(act_rect, QtCore.Qt.AlignmentFlag.AlignCenter, symbol)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._direction_rect().contains(pos):
                self.direction_toggled.emit()
                return
            if self._action_rect().contains(pos):
                if self._state == "listening":
                    self.stop_requested.emit()
                else:
                    self.open_studio_requested.emit()
                return
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._drag_pos is not None and (event.buttons() & QtCore.Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, _event: QtGui.QMouseEvent) -> None:
        self._drag_pos = None
