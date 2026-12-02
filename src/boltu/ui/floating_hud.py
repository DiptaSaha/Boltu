"""Ultra-slim hover-to-reveal, draggable floating bar with live 16-bar waveform."""

from __future__ import annotations

import math

from PySide6 import QtCore, QtGui, QtWidgets

from boltu.core.config import DIRECTION_SHORT_LABELS, DirectionMode
from boltu.ui.assets import load_logo_pixmap
from boltu.ui.theme import DIRECTION_COLORS, PALETTE


class FloatingHUD(QtWidgets.QWidget):
    """Tiny idle notch bar that expands on hover or voice activity and remembers position."""

    stop_requested = QtCore.Signal()
    mic_toggle_requested = QtCore.Signal()
    direction_toggled = QtCore.Signal()
    open_studio_requested = QtCore.Signal()
    position_changed = QtCore.Signal(int, int)

    _IDLE_SIZE = QtCore.QSize(78, 16)
    _HOVER_SIZE = QtCore.QSize(252, 40)
    _ACTIVE_SIZE = QtCore.QSize(360, 52)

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
        self.setMouseTracking(True)

        self._logo_pixmap = load_logo_pixmap(20)
        self._state: str = "ready"  # ready | listening | translating | done | error
        self._hovered: bool = False
        self._direction: DirectionMode = "bn_to_en"
        self._engine_badge: str = "Google"
        self._tone_label: str = "Desktop"
        self._status_text: str = "Ready"
        self._always_visible: bool = True
        self._target_bars: list[float] = [0.1] * 16
        self._display_bars: list[float] = [0.1] * 16
        self._phase: float = 0.0

        self._anchor_center: QtCore.QPoint | None = None
        self._drag_offset: QtCore.QPoint | None = None
        self._drag_moved: bool = False

        self.setFixedSize(self._IDLE_SIZE)
        self._position_default()

        self._anim_timer = QtCore.QTimer(self)
        self._anim_timer.setInterval(30)
        self._anim_timer.timeout.connect(self._tick_animation)
        self._anim_timer.start()

        self._auto_collapse_timer = QtCore.QTimer(self)
        self._auto_collapse_timer.setSingleShot(True)
        self._auto_collapse_timer.timeout.connect(self._collapse_to_ready)

        self._hover_leave_timer = QtCore.QTimer(self)
        self._hover_leave_timer.setSingleShot(True)
        self._hover_leave_timer.timeout.connect(self._end_hover)

    def _screen_geometry_for_point(self, point: QtCore.QPoint | None = None) -> QtCore.QRect:
        if point is not None:
            screen = QtGui.QGuiApplication.screenAt(point)
            if screen is not None:
                return screen.availableGeometry()
        primary = QtGui.QGuiApplication.primaryScreen()
        return primary.availableGeometry() if primary is not None else QtCore.QRect(0, 0, 1280, 720)

    def _position_default(self) -> None:
        geo = self._screen_geometry_for_point()
        cx = geo.x() + geo.width() // 2
        cy = geo.y() + geo.height() - 16
        self._anchor_center = QtCore.QPoint(cx, cy)
        self._apply_geometry_around_anchor(self._IDLE_SIZE)

    def set_saved_position(self, x: int | None, y: int | None) -> None:
        """Restore saved center anchor position anywhere on any connected display."""
        if x is None or y is None:
            self._position_default()
            return
        pt = QtCore.QPoint(x, y)
        geo = self._screen_geometry_for_point(pt)
        cx = max(geo.left() + 40, min(geo.right() - 40, pt.x()))
        cy = max(geo.top() + 12, min(geo.bottom() - 12, pt.y()))
        self._anchor_center = QtCore.QPoint(cx, cy)
        self._apply_geometry_around_anchor(self._desired_size())

    def _apply_geometry_around_anchor(self, target_size: QtCore.QSize) -> None:
        anchor = self._anchor_center
        if anchor is None:
            self._position_default()
            anchor = self._anchor_center
        if anchor is None:
            return

        geo = self._screen_geometry_for_point(anchor)
        nx = anchor.x() - target_size.width() // 2
        ny = anchor.y() - target_size.height() // 2
        nx = max(geo.left() + 8, min(geo.right() - target_size.width() - 8, nx))
        ny = max(geo.top() + 8, min(geo.bottom() - target_size.height() - 8, ny))
        self.setFixedSize(target_size)
        self.move(nx, ny)

    def _desired_size(self) -> QtCore.QSize:
        if self._state != "ready":
            return self._ACTIVE_SIZE
        if self._hovered:
            return self._HOVER_SIZE
        return self._IDLE_SIZE

    def _sync_size(self) -> None:
        target = self._desired_size()
        if self.size() != target:
            self._apply_geometry_around_anchor(target)
        self.update()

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
            self._sync_size()
            if self._always_visible:
                self.show()
            else:
                self.hide()
        else:
            self._sync_size()
            if not self.isVisible():
                self.show()
            if auto_hide_ms > 0:
                self._auto_collapse_timer.start(auto_hide_ms)

    def _collapse_to_ready(self) -> None:
        if self._state in ("done", "error"):
            self.set_state("ready", "Ready")

    def enterEvent(self, event: QtGui.QEnterEvent) -> None:
        self._hover_leave_timer.stop()
        if not self._hovered:
            self._hovered = True
            self._sync_size()
        super().enterEvent(event)

    def leaveEvent(self, event: QtCore.QEvent) -> None:
        if self._drag_offset is None:
            self._hover_leave_timer.start(340)
        super().leaveEvent(event)

    def _end_hover(self) -> None:
        if self._drag_offset is not None:
            return
        if not self.rect().contains(self.mapFromGlobal(QtGui.QCursor.pos())):
            self._hovered = False
            self._sync_size()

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
        if self._state == "ready" and self._hovered:
            return QtCore.QRect(42, 7, 82, 26)
        if self._state != "ready":
            return QtCore.QRect(42, 10, 74, 32)
        return QtCore.QRect()

    def _mic_rect(self) -> QtCore.QRect:
        if self._state == "ready" and self._hovered:
            return QtCore.QRect(132, 7, 68, 26)
        return QtCore.QRect()

    def _action_rect(self) -> QtCore.QRect:
        if self._state == "ready" and self._hovered:
            return QtCore.QRect(self.width() - 38, 7, 26, 26)
        if self._state != "ready":
            return QtCore.QRect(self.width() - 40, 11, 30, 30)
        return QtCore.QRect()

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        accent = self._accent_color()
        radius = self.height() / 2.0 - 1.5
        outer = QtCore.QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        alpha = 215 if (self._state == "ready" and not self._hovered) else 245
        painter.setBrush(QtGui.QColor(15, 15, 19, alpha))
        border_color = accent if (self._state in ("listening", "translating") or self._hovered) else QtGui.QColor(54, 54, 66)
        painter.setPen(QtGui.QPen(border_color, 1.2))
        painter.drawRoundedRect(outer, radius, radius)

        if self._state == "ready" and not self._hovered:
            self._paint_slim_idle(painter, accent)
        elif self._state == "ready" and self._hovered:
            self._paint_hover_bar(painter, accent)
        else:
            self._paint_active(painter, accent)

    def _paint_slim_idle(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        painter.setBrush(accent)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.drawEllipse(8, 5, 6, 6)

        painter.setFont(QtGui.QFont("Segoe UI", 7, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#D4D4D8"))
        painter.drawText(
            QtCore.QRect(16, 0, self.width() - 22, self.height()),
            QtCore.Qt.AlignmentFlag.AlignCenter,
            DIRECTION_SHORT_LABELS[self._direction],
        )

    def _paint_hover_bar(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        if not self._logo_pixmap.isNull():
            painter.drawPixmap(12, 10, self._logo_pixmap)

        dir_rect = self._direction_rect()
        fill = QtGui.QColor(accent)
        fill.setAlpha(40)
        painter.setBrush(fill)
        painter.setPen(QtGui.QPen(accent, 1.0))
        painter.drawRoundedRect(dir_rect, 12, 12)
        painter.setFont(QtGui.QFont("Segoe UI", 8, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#FAFAFA"))
        painter.drawText(dir_rect, QtCore.Qt.AlignmentFlag.AlignCenter, DIRECTION_SHORT_LABELS[self._direction])

        mic_rect = self._mic_rect()
        painter.setBrush(QtGui.QColor(36, 36, 44))
        painter.setPen(QtGui.QPen(QtGui.QColor(64, 64, 78), 1.0))
        painter.drawRoundedRect(mic_rect, 12, 12)
        painter.setFont(QtGui.QFont("Segoe UI", 8, QtGui.QFont.Weight.DemiBold))
        painter.setPen(QtGui.QColor("#F4F4F5"))
        painter.drawText(mic_rect, QtCore.Qt.AlignmentFlag.AlignCenter, "🎤 Speak")

        act_rect = self._action_rect()
        painter.setBrush(QtGui.QColor(32, 32, 40))
        painter.setPen(QtGui.QPen(QtGui.QColor(58, 58, 70), 1.0))
        painter.drawEllipse(act_rect)
        painter.setFont(QtGui.QFont("Segoe UI", 9))
        painter.setPen(QtGui.QColor("#D4D4D8"))
        painter.drawText(act_rect, QtCore.Qt.AlignmentFlag.AlignCenter, "⌘")

    def _paint_active(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        if not self._logo_pixmap.isNull():
            painter.drawPixmap(13, 16, self._logo_pixmap)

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
            wave_x = 126
            bar_w = 3.5
            gap = 2.5
            center_y = self.height() / 2.0
            for idx, level in enumerate(self._display_bars):
                bar_h = max(4.0, level * 26.0)
                bx = wave_x + idx * (bar_w + gap)
                by = center_y - bar_h / 2.0
                painter.setBrush(QtGui.QColor("#FFFFFF") if self._state == "listening" else accent)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QtCore.QRectF(bx, by, bar_w, bar_h), 1.8, 1.8)

            meta_rect = QtCore.QRect(228, 7, 88, 38)
            painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.DemiBold))
            painter.setPen(QtGui.QColor("#FAFAFA"))
            lbl = "Listening" if self._state == "listening" else "Translating"
            painter.drawText(meta_rect.adjusted(0, 1, 0, -16), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, lbl)
            painter.setFont(QtGui.QFont("Segoe UI", 7))
            painter.setPen(QtGui.QColor("#A1A1AA"))
            painter.drawText(meta_rect.adjusted(0, 18, 0, 0), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{self._tone_label} • {self._engine_badge}")
        else:
            msg_rect = QtCore.QRect(124, 7, 192, 38)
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
            self._drag_moved = False
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            # Keep track of potential click targets on release if not dragged
            self._press_pos = pos

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & QtCore.Qt.MouseButton.LeftButton):
            delta = event.position().toPoint() - getattr(self, "_press_pos", event.position().toPoint())
            if delta.manhattanLength() > 4:
                self._drag_moved = True
                new_top_left = event.globalPosition().toPoint() - self._drag_offset
                self.move(new_top_left)
                self._anchor_center = QtCore.QPoint(
                    new_top_left.x() + self.width() // 2,
                    new_top_left.y() + self.height() // 2,
                )

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            was_dragged = self._drag_moved
            self._drag_offset = None
            self._drag_moved = False
            if was_dragged and self._anchor_center is not None:
                self.position_changed.emit(self._anchor_center.x(), self._anchor_center.y())
                return

            pos = event.position().toPoint()
            if self._direction_rect().contains(pos):
                self.direction_toggled.emit()
            elif self._mic_rect().contains(pos):
                self.mic_toggle_requested.emit()
            elif self._action_rect().contains(pos):
                if self._state == "listening":
                    self.stop_requested.emit()
                else:
                    self.open_studio_requested.emit()
