"""Offscreen Qt UI smoke tests verifying FloatingHUD, Tray, and Dashboard."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets

from boltu.core.config import BoltuConfig
from boltu.core.device import HardwareProfile
from boltu.ui.dashboard import BoltuStudioWindow
from boltu.ui.floating_hud import FloatingHUD, resolve_dock_edge
from boltu.ui.tray import create_tray_icon


def test_resolve_dock_edge_detects_all_sides() -> None:
    geo = QtCore.QRect(0, 0, 1920, 1080)
    assert resolve_dock_edge(QtCore.QPoint(20, 540), geo) == "left"
    assert resolve_dock_edge(QtCore.QPoint(1890, 540), geo) == "right"
    assert resolve_dock_edge(QtCore.QPoint(960, 20), geo) == "top"
    assert resolve_dock_edge(QtCore.QPoint(960, 1060), geo) == "bottom"
    assert resolve_dock_edge(QtCore.QPoint(960, 540), geo) == "free"


def test_ui_components_construct_cleanly() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert app is not None

    hw = HardwareProfile(
        device="cpu",
        compute_type="int8",
        cuda_available=False,
        cuda_device_count=0,
        cpu_threads=4,
    )
    cfg = BoltuConfig()

    hud = FloatingHUD()
    hud.set_metadata("bn_to_en", hw.badge_text, "Slack")
    hud.set_saved_position(10, 400)
    assert hud.is_vertical is True
    assert hud.width() < hud.height()

    hud.set_saved_position(500, 1060)
    assert hud.is_vertical is False
    assert hud.width() > hud.height()

    hud.update_levels([0.3] * 16)
    hud.set_state("listening", "Listening...")
    hud.set_state("done", "Hello world", auto_hide_ms=0)
    hud.set_state("ready", "Ready")
    hud.close()

    studio = BoltuStudioWindow(cfg, hw)
    assert studio._pages.count() == 5
    studio.show_translation("হ্যালো", "Hello.", "bn_to_en", 120)
    assert studio._output_box.toPlainText() == "Hello."
    studio.close()

    icon = create_tray_icon("idle")
    assert not icon.isNull()
