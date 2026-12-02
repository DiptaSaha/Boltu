"""Bundled SVG/PNG/ICO asset loader compatible with both source and PyInstaller runs."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6 import QtCore, QtGui

from boltu.ui.theme import PALETTE


def assets_dir() -> Path:
    """Return the resolved assets directory in both dev and frozen (.exe) modes."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "boltu" / "assets"
        if bundled.exists():
            return bundled
    return Path(__file__).resolve().parent.parent / "assets"


def get_asset_path(filename: str) -> Path:
    """Return full path to a bundled asset file."""
    return assets_dir() / filename


def load_logo_pixmap(size: int = 44) -> QtGui.QPixmap:
    """Load the Boltu PNG logo scaled smoothly to `size x size`."""
    png_path = get_asset_path("boltu-logo-256.png")
    if png_path.is_file():
        pixmap = QtGui.QPixmap(str(png_path))
        if not pixmap.isNull():
            return pixmap.scaled(
                size,
                size,
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
    return QtGui.QPixmap()


def load_app_icon() -> QtGui.QIcon:
    """Load the main application window icon from bundled PNG/ICO."""
    for name in ("boltu-logo-256.png", "boltu.ico"):
        path = get_asset_path(name)
        if path.is_file():
            icon = QtGui.QIcon(str(path))
            if not icon.isNull():
                return icon
    return create_tray_icon_with_badge("idle")


def create_tray_icon_with_badge(state: str = "idle") -> QtGui.QIcon:
    """Render the Boltu logo with a live state dot for the Windows system tray."""
    canvas = QtGui.QPixmap(64, 64)
    canvas.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(canvas)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

    base = load_logo_pixmap(58)
    if not base.isNull():
        painter.drawPixmap(3, 3, base)
    else:
        painter.setBrush(QtGui.QColor("#0F172A"))
        painter.setPen(QtGui.QPen(QtGui.QColor(PALETTE["accent_bn_en"]), 4))
        painter.drawEllipse(4, 4, 56, 56)

    dot_color = {
        "idle": PALETTE["accent_bn_en"],
        "listening": "#06B6D4",
        "translating": PALETTE["accent_warn"],
        "error": PALETTE["accent_danger"],
    }.get(state, PALETTE["accent_bn_en"])

    # Status dot in bottom-right corner with dark halo for contrast
    painter.setBrush(QtGui.QColor("#0A0E17"))
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.drawEllipse(41, 41, 21, 21)

    painter.setBrush(QtGui.QColor(dot_color))
    painter.drawEllipse(44, 44, 15, 15)

    painter.end()
    return QtGui.QIcon(canvas)
