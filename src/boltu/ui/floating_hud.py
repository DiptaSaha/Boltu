"""Sleek compact-to-expanded floating capsule HUD with live waveform visualizer."""

from __future__ import annotations

import math

from PySide6 import QtCore, QtGui, QtWidgets

from boltu.core.config import DIRECTION_SHORT_LABELS, DirectionMode
from boltu.ui.assets import load_logo_pixmap
from boltu.ui.theme import DIRECTION_COLORS, PALETTE


class FloatingHUD(QtWidgets.QWidget):
    """Compact bottom dock pill that expands smoothly while speaking/translating."""

    stop_requested = QtCore.Signal()
    direction_toggled = QtCore.Signal()
    open_studio_requested = QtCore.Signal()

    _COMPACT_SIZE = QtCore.QSize(188, 36)
    _EXPANDED_SIZE = QtCore.QSize(372, 54)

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

        self._logo_pixmap = load_logo_pixmap(20)
        self._state: str = "ready"  # ready | listening | translating | done | error
        self._direction: DirectionMode = "bn_to_en"
        self._engine_badge: str = "Google"
        self._tone_label: str = "Desktop"
        self._status_text: str = "Ready"
        self._always_visible: bool = True
        self._target_bars: list[float] = [0.1] * 16
        self._display_bars: list[float] = [0.1] * 16
        self._phase: float = 0.0
        self._drag_pos: QtCore.QPoint | None = None
        self._user_moved: bool = False

        self.setFixedSize(self._COMPACT_SIZE)
        self._position_bottom_center()

        self._anim_timer = QtCore.QTimer(self)
        self._anim_timer.setInterval(30)
        self._anim_timer.timeout.connect(self._tick_animation)
        self._anim_timer.start()

        self._auto_collapse_timer = QtCore.QTimer(self)
        self._auto_collapse_timer.setSingleShot(True)
        self._auto_collapse_timer.timeout.connect(self._collapse_to_ready)

    def _position_bottom_center(self) -> None:
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        x = geo.x() + (geo.width() - self.width()) // 2
        y = geo.y() + geo.height() - self.height() - 18
        self.move(x, y)

    def _resize_centered(self, target_size: QtCore.QSize) -> None:
        if self.size() == target_size:
            return
        old_center_x = self.x() + self.width() // 2
        old_bottom_y = self.y() + self.height()
        self.setFixedSize(target_size)
        if self._user_moved:
            self.move(old_center_x - target_size.width() // 2, old_bottom_y - target_size.height())
        else:
            self._position_bottom_center()

    def set_always_visible(self, always_visible: bool) -> None:
        self._always_visible = always_visible
        if always_visible and not self.isVisible():
            self.show()
        elif not always_visible and self._state == "ready":
            self.hide()

    def set_metadata(self, direction: DirectionMode, engine_badge: str, tone_label: str) -> None:
        self._direction = direction
        self._engine_badge = engine_badge
        self._tone_label = tone_label
        self.update()

    def update_levels(self, bars: list[float]) -> None:
        if len(bars) == 16:
            self._target_bars = bars

    def set_state(self, state: str, message: str = "", auto_hide_ms: int = 0) -> None:
        self._state = state
        self._status_text = message or state.capitalize()
        self._auto_collapse_timer.stop()

        if state == "ready":
            self._resize_centered(self._COMPACT_SIZE)
            if self._always_visible:
                self.show()
            else:
                self.hide()
        else:
            self._resize_centered(self._EXPANDED_SIZE)
            if not self.isVisible():
                self.show()
            if auto_hide_ms > 0:
                self._auto_collapse_timer.start(auto_hide_ms)
        self.update()

    def _collapse_to_ready(self) -> None:
        if self._state in ("done", "error"):
            self.set_state("ready", "Ready")

    def _tick_animation(self) -> None:
        self._phase += 0.24
        changed = False
        for i in range(16):
            if self._state == "listening":
                target = max(0.10, self._target_bars[i])
            elif self._state == "translating":
                target = 0.25 + 0.40 * (0.5 + 0.5 * math.sin(self._phase + i * 0.42))
            else:
                target = 0.10
            diff = target - self._display_bars[i]
            if abs(diff) > 0.005:
                self._display_bars[i] += diff * 0.40
                changed = True
        if changed or self._state == "translating":
            self.update()

    def _accent_color(self) -> QtGui.QColor:
        if self._state == "error":
            return QtGui.QColor(PALETTE["accent_danger"])
        if self._state == "translating":
            return QtGui.QColor(PALETTE["accent_warn"])
        return QtGui.QColor(DIRECTION_COLORS.get(self._direction, PALETTE["accent_bn_en"]))

    def _direction_rect(self) -> QtCore.QRect:
        if self._state == "ready":
            return QtCore.QRect(38, 6, 84, 24)
        return QtCore.QRect(42, 11, 74, 32)

    def _action_rect(self) -> QtCore.QRect:
        if self._state == "ready":
            return QtCore.QRect(self.width() - 32, 6, 24, 24)
        return QtCore.QRect(self.width() - 40, 12, 30, 30)

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        accent = self._accent_color()
        radius = self.height() / 2.0 - 2.0
        outer = QtCore.QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)

        # Dark obsidian capsule body
        painter.setBrush(QtGui.QColor(15, 15, 19, 245))
        border_color = accent if self._state in ("listening", "translating") else QtGui.QColor(48, 48, 58)
        painter.setPen(QtGui.QPen(border_color, 1.4))
        painter.drawRoundedRect(outer, radius, radius)

        if self._state == "ready":
            self._paint_compact(painter, accent)
        else:
            self._paint_expanded(painter, accent)

    def _paint_compact(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        if not self._logo_pixmap.isNull():
            painter.drawPixmap(11, 8, self._logo_pixmap)

        dir_rect = self._direction_rect()
        fill = QtGui.QColor(accent)
        fill.setAlpha(35)
        painter.setBrush(fill)
        painter.setPen(QtGui.QPen(accent, 0.9))
        painter.drawRoundedRect(dir_rect, 11, 11)

        painter.setFont(QtGui.QFont("Segoe UI", 8, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#F4F4F5"))
        painter.drawText(dir_rect, QtCore.Qt.AlignmentFlag.AlignCenter, DIRECTION_SHORT_LABELS[self._direction])

        # Mini ready dot + open studio icon
        painter.setBrush(accent)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.drawEllipse(131, 14, 8, 8)

        act_rect = self._action_rect()
        painter.setFont(QtGui.QFont("Segoe UI", 9))
        painter.setPen(QtGui.QColor("#A1A1AA"))
        painter.drawText(act_rect, QtCore.Qt.AlignmentFlag.AlignCenter, "⌘")

    def _paint_expanded(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        if not self._logo_pixmap.isNull():
            painter.drawPixmap(13, 17, self._logo_pixmap)

        dir_rect = self._direction_rect()
        fill = QtGui.QColor(accent)
        fill.setAlpha(42)
        painter.setBrush(fill)
        painter.setPen(QtGui.QPen(accent, 1.0))
        painter.drawRoundedRect(dir_rect, 14, 14)

        painter.setFont(QtGui.QFont("Segoe UI", 8, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#FAFAFA"))
        painter.drawText(dir_rect, QtCore.Qt.AlignmentFlag.AlignCenter, DIRECTION_SHORT_LABELS[self._direction])

        if self._state in ("listening", "translating"):
            wave_x = 128
            bar_w = 3.5
            gap = 2.5
            center_y = self.height() / 2.0
            for idx, level in enumerate(self._display_bars):
                bar_h = max(4.0, level * 28.0)
                bx = wave_x + idx * (bar_w + gap)
                by = center_y - bar_h / 2.0
                painter.setBrush(QtGui.QColor("#FFFFFF") if self._state == "listening" else accent)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QtCore.QRectF(bx, by, bar_w, bar_h), 1.8, 1.8)

            meta_rect = QtCore.QRect(230, 8, 96, 38)
            painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.DemiBold))
            painter.setPen(QtGui.QColor("#FAFAFA"))
            lbl = "Listening" if self._state == "listening" else "Translating"
            painter.drawText(meta_rect.adjusted(0, 1, 0, -16), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, lbl)
            painter.setFont(QtGui.QFont("Segoe UI", 7))
            painter.setPen(QtGui.QColor("#A1A1AA"))
            painter.drawText(meta_rect.adjusted(0, 18, 0, 0), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{self._tone_label} • {self._engine_badge}")
        else:
            msg_rect = QtCore.QRect(126, 8, 200, 38)
            painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.DemiBold))
            painter.setPen(QtGui.QColor("#FAFAFA"))
            prefix = "✓ " if self._state == "done" else "! "
            elided = painter.fontMetrics().elidedText(prefix + self._status_text, QtCore.Qt.TextElideMode.ElideRight, msg_rect.width())
            painter.drawText(msg_rect.adjusted(0, 0, 0, -14), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, elided)
            painter.setFont(QtGui.QFont("Segoe UI", 7))
            painter.setPen(QtGui.QColor("#A1A1AA"))
            painter.drawText(msg_rect.adjusted(0, 18, 0, 0), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{self._tone_label} • {self._engine_badge}")

        act_rect = self._action_rect()
        painter.setBrush(QtGui.QColor(38, 38, 46))
        painter.setPen(QtGui.QPen(QtGui.QColor(64, 64, 78), 1.0))
        painter.drawEllipse(act_rect)
        painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#FAFAFA"))
        painter.drawText(act_rect, QtCore.Qt.AlignmentFlag.AlignCenter, "■" if self._state == "listening" else "⌘")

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
            self._user_moved = True
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, _event: QtGui.QMouseEvent) -> None:
        self._drag_pos = None
