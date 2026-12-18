"""Edge-aware, hover-to-reveal, draggable floating bar (horizontal + vertical orientations)."""

from __future__ import annotations

import math
from typing import Literal

from PySide6 import QtCore, QtGui, QtWidgets

from boltu.core.config import DIRECTION_SHORT_LABELS, DirectionMode
from boltu.ui.assets import load_logo_pixmap
from boltu.ui.theme import DIRECTION_COLORS, PALETTE

DockEdge = Literal["top", "bottom", "left", "right", "free"]


def resolve_dock_edge(
    center: QtCore.QPoint,
    screen_geo: QtCore.QRect,
    snap_margin: int = 120,
) -> DockEdge:
    """Determine whether the floating bar should orient vertically (left/right) or horizontally."""
    dist_left = abs(center.x() - screen_geo.left())
    dist_right = abs(screen_geo.right() - center.x())
    dist_top = abs(center.y() - screen_geo.top())
    dist_bottom = abs(screen_geo.bottom() - center.y())

    nearest_edge, min_dist = min(
        (
            ("left", dist_left),
            ("right", dist_right),
            ("top", dist_top),
            ("bottom", dist_bottom),
        ),
        key=lambda item: item[1],
    )
    if min_dist <= snap_margin:
        return nearest_edge  # type: ignore[return-value]
    return "free"


class FloatingHUD(QtWidgets.QWidget):
    """Slim floating bar that auto-aligns horizontally or vertically to the nearest edge."""

    stop_requested = QtCore.Signal()
    mic_toggle_requested = QtCore.Signal()
    direction_toggled = QtCore.Signal()
    open_studio_requested = QtCore.Signal()
    position_changed = QtCore.Signal(int, int)

    _H_IDLE_SIZE = QtCore.QSize(78, 16)
    _H_HOVER_SIZE = QtCore.QSize(252, 40)
    _H_ACTIVE_SIZE = QtCore.QSize(360, 52)

    _V_IDLE_SIZE = QtCore.QSize(16, 76)
    _V_HOVER_SIZE = QtCore.QSize(44, 194)
    _V_ACTIVE_SIZE = QtCore.QSize(50, 256)
    _V_TOAST_SIZE = QtCore.QSize(268, 44)

    _EDGE_PAD = 6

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
        self._dock_edge: DockEdge = "bottom"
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
        self._press_pos: QtCore.QPoint = QtCore.QPoint()
        self._drag_moved: bool = False

        self.setFixedSize(self._H_IDLE_SIZE)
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

    @property
    def is_vertical(self) -> bool:
        return self._dock_edge in ("left", "right") and self._state not in ("done", "error")

    def _screen_geometry_for_point(self, point: QtCore.QPoint | None = None) -> QtCore.QRect:
        if point is not None:
            screen = QtGui.QGuiApplication.screenAt(point)
            if screen is not None:
                return screen.availableGeometry()
        primary = QtGui.QGuiApplication.primaryScreen()
        return primary.availableGeometry() if primary is not None else QtCore.QRect(0, 0, 1280, 720)

    def _position_default(self) -> None:
        geo = self._screen_geometry_for_point()
        self._dock_edge = "bottom"
        self._anchor_center = QtCore.QPoint(geo.x() + geo.width() // 2, geo.bottom() - 14)
        self._apply_geometry_around_anchor(self._H_IDLE_SIZE)

    def set_saved_position(self, x: int | None, y: int | None) -> None:
        """Restore saved center anchor and snap/orient cleanly to nearest edge."""
        if x is None or y is None:
            self._position_default()
            return
        pt = QtCore.QPoint(x, y)
        geo = self._screen_geometry_for_point(pt)
        cx = max(geo.left() + 14, min(geo.right() - 14, pt.x()))
        cy = max(geo.top() + 14, min(geo.bottom() - 14, pt.y()))
        self._anchor_center = QtCore.QPoint(cx, cy)
        self._snap_anchor_to_edge(geo)
        self._apply_geometry_around_anchor(self._desired_size())

    def _snap_anchor_to_edge(self, geo: QtCore.QRect) -> None:
        if self._anchor_center is None:
            return
        edge = resolve_dock_edge(self._anchor_center, geo)
        self._dock_edge = edge
        cx = self._anchor_center.x()
        cy = self._anchor_center.y()
        if edge == "left":
            cx = geo.left() + self._EDGE_PAD + self._V_IDLE_SIZE.width() // 2
        elif edge == "right":
            cx = geo.right() - self._EDGE_PAD - self._V_IDLE_SIZE.width() // 2
        elif edge == "top":
            cy = geo.top() + self._EDGE_PAD + self._H_IDLE_SIZE.height() // 2
        elif edge == "bottom":
            cy = geo.bottom() - self._EDGE_PAD - self._H_IDLE_SIZE.height() // 2
        self._anchor_center = QtCore.QPoint(cx, cy)

    def _apply_geometry_around_anchor(self, target_size: QtCore.QSize) -> None:
        anchor = self._anchor_center
        if anchor is None:
            self._position_default()
            anchor = self._anchor_center
        if anchor is None:
            return

        geo = self._screen_geometry_for_point(anchor)
        if self._dock_edge == "left":
            nx = geo.left() + self._EDGE_PAD
            ny = anchor.y() - target_size.height() // 2
        elif self._dock_edge == "right":
            nx = geo.right() - target_size.width() - self._EDGE_PAD
            ny = anchor.y() - target_size.height() // 2
        elif self._dock_edge == "top":
            nx = anchor.x() - target_size.width() // 2
            ny = geo.top() + self._EDGE_PAD
        elif self._dock_edge == "bottom":
            nx = anchor.x() - target_size.width() // 2
            ny = geo.bottom() - target_size.height() - self._EDGE_PAD
        else:
            nx = anchor.x() - target_size.width() // 2
            ny = anchor.y() - target_size.height() // 2

        nx = max(geo.left() + self._EDGE_PAD, min(geo.right() - target_size.width() - self._EDGE_PAD, nx))
        ny = max(geo.top() + self._EDGE_PAD, min(geo.bottom() - target_size.height() - self._EDGE_PAD, ny))
        self.setFixedSize(target_size)
        self.move(nx, ny)

    def _desired_size(self) -> QtCore.QSize:
        if self._state in ("done", "error"):
            return self._V_TOAST_SIZE if self._dock_edge in ("left", "right") else self._H_ACTIVE_SIZE
        if self._dock_edge in ("left", "right"):
            if self._state != "ready":
                return self._V_ACTIVE_SIZE
            return self._V_HOVER_SIZE if self._hovered else self._V_IDLE_SIZE
        if self._state != "ready":
            return self._H_ACTIVE_SIZE
        return self._H_HOVER_SIZE if self._hovered else self._H_IDLE_SIZE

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
        if self._state == "ready" and not self._hovered:
            return QtCore.QRect()
        if self.is_vertical:
            return QtCore.QRect(6, 40 if self._state == "ready" else 38, self.width() - 12, 42)
        if self._state == "ready":
            return QtCore.QRect(42, 7, 82, 26)
        return QtCore.QRect(42, 10, 74, 32)

    def _mic_rect(self) -> QtCore.QRect:
        if self._state != "ready" or not self._hovered:
            return QtCore.QRect()
        if self.is_vertical:
            return QtCore.QRect(6, 90, self.width() - 12, 54)
        return QtCore.QRect(132, 7, 68, 26)

    def _action_rect(self) -> QtCore.QRect:
        if self._state == "ready" and not self._hovered:
            return QtCore.QRect()
        if self.is_vertical:
            return QtCore.QRect((self.width() - 28) // 2, self.height() - 36, 28, 28)
        if self._state == "ready":
            return QtCore.QRect(self.width() - 38, 7, 26, 26)
        return QtCore.QRect(self.width() - 40, 11, 30, 30)

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        accent = self._accent_color()
        radius = min(self.width(), self.height()) / 2.0 - 1.5
        outer = QtCore.QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        alpha = 215 if (self._state == "ready" and not self._hovered) else 245
        painter.setBrush(QtGui.QColor(15, 15, 19, alpha))
        border_color = accent if (self._state in ("listening", "translating") or self._hovered) else QtGui.QColor(54, 54, 66)
        painter.setPen(QtGui.QPen(border_color, 1.2))
        painter.drawRoundedRect(outer, radius, radius)

        if self.is_vertical:
            if self._state == "ready" and not self._hovered:
                self._paint_vertical_idle(painter, accent)
            elif self._state == "ready":
                self._paint_vertical_hover(painter, accent)
            else:
                self._paint_vertical_active(painter, accent)
        else:
            if self._state == "ready" and not self._hovered:
                self._paint_horizontal_idle(painter, accent)
            elif self._state == "ready":
                self._paint_horizontal_hover(painter, accent)
            else:
                self._paint_horizontal_active(painter, accent)

    def _paint_horizontal_idle(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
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

    def _paint_vertical_idle(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        painter.setBrush(accent)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.drawEllipse(5, 8, 6, 6)

        painter.save()
        painter.translate(self.width() / 2.0, (self.height() + 12) / 2.0)
        painter.rotate(-90 if self._dock_edge == "left" else 90)
        painter.setFont(QtGui.QFont("Segoe UI", 7, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#D4D4D8"))
        painter.drawText(
            QtCore.QRect(-26, -7, 52, 14),
            QtCore.Qt.AlignmentFlag.AlignCenter,
            DIRECTION_SHORT_LABELS[self._direction],
        )
        painter.restore()

    def _paint_horizontal_hover(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        if not self._logo_pixmap.isNull():
            painter.drawPixmap(12, 10, self._logo_pixmap)

        dir_rect = self._direction_rect()
        self._draw_mode_pill(painter, dir_rect, accent, stacked=False)

        mic_rect = self._mic_rect()
        painter.setBrush(QtGui.QColor(36, 36, 44))
        painter.setPen(QtGui.QPen(QtGui.QColor(64, 64, 78), 1.0))
        painter.drawRoundedRect(mic_rect, 12, 12)
        painter.setFont(QtGui.QFont("Segoe UI", 8, QtGui.QFont.Weight.DemiBold))
        painter.setPen(QtGui.QColor("#F4F4F5"))
        painter.drawText(mic_rect, QtCore.Qt.AlignmentFlag.AlignCenter, "🎤 Speak")

        self._draw_action_circle(painter, self._action_rect(), "⌘")

    def _paint_vertical_hover(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        if not self._logo_pixmap.isNull():
            painter.drawPixmap((self.width() - 20) // 2, 11, self._logo_pixmap)

        self._draw_mode_pill(painter, self._direction_rect(), accent, stacked=True)

        mic_rect = self._mic_rect()
        painter.setBrush(QtGui.QColor(36, 36, 44))
        painter.setPen(QtGui.QPen(QtGui.QColor(64, 64, 78), 1.0))
        painter.drawRoundedRect(mic_rect, 12, 12)
        painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.DemiBold))
        painter.setPen(QtGui.QColor("#F4F4F5"))
        painter.drawText(mic_rect, QtCore.Qt.AlignmentFlag.AlignCenter, "🎤\nSay")

        self._draw_action_circle(painter, self._action_rect(), "⌘")

    def _paint_horizontal_active(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        if not self._logo_pixmap.isNull():
            painter.drawPixmap(13, (self.height() - 20) // 2, self._logo_pixmap)

        if self._state in ("listening", "translating"):
            self._draw_mode_pill(painter, self._direction_rect(), accent, stacked=False)
            self._draw_waveform(painter, accent, vertical=False)

            meta_rect = QtCore.QRect(228, 7, 88, 38)
            painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.DemiBold))
            painter.setPen(QtGui.QColor("#FAFAFA"))
            lbl = "Listening" if self._state == "listening" else "Translating"
            painter.drawText(meta_rect.adjusted(0, 1, 0, -16), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, lbl)
            painter.setFont(QtGui.QFont("Segoe UI", 7))
            painter.setPen(QtGui.QColor("#A1A1AA"))
            painter.drawText(meta_rect.adjusted(0, 18, 0, 0), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{self._tone_label} • {self._engine_badge}")
        else:
            msg_x = 42
            msg_rect = QtCore.QRect(msg_x, 4, self.width() - msg_x - 42, self.height() - 8)
            painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.DemiBold))
            painter.setPen(QtGui.QColor("#FAFAFA"))
            prefix = "✓ " if self._state == "done" else "! "
            elided = painter.fontMetrics().elidedText(prefix + self._status_text, QtCore.Qt.TextElideMode.ElideRight, msg_rect.width())
            painter.drawText(msg_rect.adjusted(0, 0, 0, -14), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, elided)
            painter.setFont(QtGui.QFont("Segoe UI", 7))
            painter.setPen(QtGui.QColor("#A1A1AA"))
            painter.drawText(msg_rect.adjusted(0, 16, 0, 0), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{DIRECTION_SHORT_LABELS[self._direction]} • {self._engine_badge}")

        self._draw_action_circle(
            painter,
            QtCore.QRect(self.width() - 38, (self.height() - 28) // 2, 28, 28),
            "■" if self._state == "listening" else "⌘",
        )

    def _paint_vertical_active(self, painter: QtGui.QPainter, accent: QtGui.QColor) -> None:
        if not self._logo_pixmap.isNull():
            painter.drawPixmap((self.width() - 20) // 2, 10, self._logo_pixmap)

        self._draw_mode_pill(painter, self._direction_rect(), accent, stacked=True)
        self._draw_waveform(painter, accent, vertical=True)

        painter.setFont(QtGui.QFont("Segoe UI", 7, QtGui.QFont.Weight.DemiBold))
        painter.setPen(QtGui.QColor("#A1A1AA"))
        short_state = "REC" if self._state == "listening" else "AI..."
        painter.drawText(QtCore.QRect(4, self.height() - 56, self.width() - 8, 16), QtCore.Qt.AlignmentFlag.AlignCenter, short_state)

        self._draw_action_circle(painter, self._action_rect(), "■" if self._state == "listening" else "⌘")

    def _draw_waveform(self, painter: QtGui.QPainter, accent: QtGui.QColor, vertical: bool) -> None:
        """Render the 16-bar equalizer either horizontally or vertically."""
        brush = QtGui.QColor("#FFFFFF") if self._state == "listening" else accent
        painter.setBrush(brush)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        bar_thickness = 3.5
        gap = 2.5
        if vertical:
            center_x = self.width() / 2.0
            for idx, level in enumerate(self._display_bars):
                bar_w = max(6.0, level * 30.0)
                by = 92 + idx * (bar_thickness + gap)
                bx = center_x - bar_w / 2.0
                painter.drawRoundedRect(QtCore.QRectF(bx, by, bar_w, bar_thickness), 1.8, 1.8)
        else:
            center_y = self.height() / 2.0
            for idx, level in enumerate(self._display_bars):
                bar_h = max(4.0, level * 26.0)
                bx = 126 + idx * (bar_thickness + gap)
                by = center_y - bar_h / 2.0
                painter.drawRoundedRect(QtCore.QRectF(bx, by, bar_thickness, bar_h), 1.8, 1.8)

    def _draw_mode_pill(
        self,
        painter: QtGui.QPainter,
        rect: QtCore.QRect,
        accent: QtGui.QColor,
        stacked: bool,
    ) -> None:
        fill = QtGui.QColor(accent)
        fill.setAlpha(40)
        painter.setBrush(fill)
        painter.setPen(QtGui.QPen(accent, 1.0))
        painter.drawRoundedRect(rect, 11, 11)
        painter.setFont(QtGui.QFont("Segoe UI", 8, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#FAFAFA"))
        label = DIRECTION_SHORT_LABELS[self._direction]
        if stacked:
            src, tgt = label.split(" → ")
            label = f"{src}\n↓\n{tgt}"
            painter.setFont(QtGui.QFont("Segoe UI", 7, QtGui.QFont.Weight.Bold))
        painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, label)

    @staticmethod
    def _draw_action_circle(painter: QtGui.QPainter, rect: QtCore.QRect, symbol: str) -> None:
        painter.setBrush(QtGui.QColor(36, 36, 44))
        painter.setPen(QtGui.QPen(QtGui.QColor(60, 60, 74), 1.0))
        painter.drawEllipse(rect)
        painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor("#E4E4E7"))
        painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, symbol)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._drag_moved = False
            self._press_pos = event.position().toPoint()
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & QtCore.Qt.MouseButton.LeftButton):
            delta = event.position().toPoint() - self._press_pos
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
                geo = self._screen_geometry_for_point(self._anchor_center)
                self._snap_anchor_to_edge(geo)
                self._apply_geometry_around_anchor(self._desired_size())
                self.position_changed.emit(self._anchor_center.x(), self._anchor_center.y())
                self.update()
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
