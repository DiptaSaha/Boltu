"""Modern charcoal-sidebar Boltu Studio matching sleek voice-assistant UX."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pyperclip
from PySide6 import QtCore, QtGui, QtWidgets

from boltu import __author__, __github_url__, __repo_url__, __version__

from boltu.core.config import (
    DIRECTION_LABELS,
    DIRECTION_ORDER,
    DIRECTION_SHORT_LABELS,
    BoltuConfig,
    DirectionMode,
)
from boltu.core.device import HardwareProfile
from boltu.core.security import ALLOWED_WHISPER_MODELS
from boltu.engines.nllb_translator import is_nllb_model_cached
from boltu.engines.whisper_asr import is_whisper_model_cached
from boltu.system.hotkeys import HOTKEY_PRESETS, format_friendly_hotkey
from boltu.system.installer import is_frozen_exe, is_installed_on_pc
from boltu.ui.assets import load_app_icon, load_logo_pixmap
from boltu.ui.hotkey_recorder import HotkeyRecorderField


class BoltuStudioWindow(QtWidgets.QMainWindow):
    """Sleek sidebar-driven Studio with 4 modes, dictation feed, and engine/hotkey controls."""

    direction_changed = QtCore.Signal(str)
    dictate_requested = QtCore.Signal(str)
    stop_requested = QtCore.Signal()
    toggle_hud_requested = QtCore.Signal()
    download_models_requested = QtCore.Signal()
    install_pc_requested = QtCore.Signal()
    uninstall_pc_requested = QtCore.Signal()
    reset_hud_pos_requested = QtCore.Signal()
    check_updates_requested = QtCore.Signal()
    install_update_requested = QtCore.Signal()
    hotkey_capture_toggled = QtCore.Signal(bool)
    config_saved = QtCore.Signal(object)

    def __init__(self, config: BoltuConfig, hardware: HardwareProfile) -> None:
        super().__init__()
        self._config = config
        self._hardware = hardware
        self._active_direction: DirectionMode = config.default_direction
        self._total_words = 0
        self._latencies: list[int] = []
        self._dictation_rows: list[tuple[str, str, str, str]] = []

        self.setWindowTitle("Boltu — Bangla ↔ English Voice Studio")
        self.setWindowIcon(load_app_icon())
        self.resize(1080, 680)
        self.setMinimumSize(940, 580)

        root = QtWidgets.QWidget(objectName="MainCanvas")
        self.setCentralWidget(root)
        shell = QtWidgets.QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        shell.addWidget(self._build_sidebar())

        right_wrap = QtWidgets.QWidget(objectName="MainCanvas")
        right_layout = QtWidgets.QVBoxLayout(right_wrap)
        right_layout.setContentsMargins(24, 20, 24, 20)
        right_layout.setSpacing(16)
        right_layout.addLayout(self._build_top_bar())

        self._pages = QtWidgets.QStackedWidget()
        self._pages.addWidget(self._build_home_page())
        self._pages.addWidget(self._build_style_page())
        self._pages.addWidget(self._build_engine_page())
        self._pages.addWidget(self._build_hotkeys_page())
        self._pages.addWidget(self._build_creator_page())
        right_layout.addWidget(self._pages)

        shell.addWidget(right_wrap, stretch=1)
        self._sync_mode_pills(self._active_direction)
        self.refresh_model_status()

    def _build_sidebar(self) -> QtWidgets.QFrame:
        sidebar = QtWidgets.QFrame(objectName="Sidebar")
        sidebar.setFixedWidth(218)
        layout = QtWidgets.QVBoxLayout(sidebar)
        layout.setContentsMargins(14, 18, 14, 16)
        layout.setSpacing(8)

        # Brand header
        brand_row = QtWidgets.QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QtWidgets.QLabel()
        pix = load_logo_pixmap(30)
        if not pix.isNull():
            logo.setPixmap(pix)
            brand_row.addWidget(logo)
        title = QtWidgets.QLabel("Boltu")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        ver = QtWidgets.QLabel(f"v{__version__}", objectName="BadgePill")
        brand_row.addWidget(title)
        brand_row.addStretch()
        brand_row.addWidget(ver)
        layout.addLayout(brand_row)
        layout.addSpacing(12)

        # Nav group
        self._nav_group = QtWidgets.QButtonGroup(self)
        self._nav_group.setExclusive(True)
        nav_items = [
            ("🏠  Home", 0),
            ("🎨  Style && Tone", 1),
            ("⚡  Engine && Models", 2),
            ("⌨️  Hotkeys && PC Setup", 3),
            ("👤  Creator && About", 4),
        ]
        for idx, (label, page_idx) in enumerate(nav_items):
            btn = QtWidgets.QPushButton(label, objectName="NavBtn")
            btn.setCheckable(True)
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda _=False, p=page_idx: self._pages.setCurrentIndex(p))
            self._nav_group.addButton(btn, page_idx)
            layout.addWidget(btn)

        layout.addStretch()

        # Highlighted Author card inside left sidebar
        author_card = QtWidgets.QFrame(objectName="ChecklistCard")
        author_card.setStyleSheet(
            "QFrame#ChecklistCard { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, "
            "stop:0 #1D1830, stop:1 #121820); border: 1px solid #3A315A; border-radius: 12px; }"
        )
        a_lay = QtWidgets.QVBoxLayout(author_card)
        a_lay.setContentsMargins(12, 10, 12, 10)
        a_lay.setSpacing(4)
        a_lay.addWidget(QtWidgets.QLabel("CREATED BY", objectName="SectionTitle"))
        name_lbl = QtWidgets.QLabel(__author__)
        name_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF;")
        git_btn = QtWidgets.QPushButton("github.com/DiptaSaha ↗", objectName="GhostBtn")
        git_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        git_btn.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(__github_url__)))
        a_lay.addWidget(name_lbl)
        a_lay.addWidget(git_btn)
        layout.addWidget(author_card)
        layout.addSpacing(4)

        # Bottom dark status checklist card (mirrors reference layout)
        chk_card = QtWidgets.QFrame(objectName="ChecklistCard")
        chk_layout = QtWidgets.QVBoxLayout(chk_card)
        chk_layout.setContentsMargins(12, 12, 12, 12)
        chk_layout.setSpacing(6)
        chk_layout.addWidget(QtWidgets.QLabel("ACTIVE SETUP", objectName="SectionTitle"))
        self._side_engine_lbl = QtWidgets.QLabel(f"✓ {self._engine_label(self._config.engine_mode)}", objectName="MutedLabel")
        self._side_hotkey_lbl = QtWidgets.QLabel(f"✓ Hold {format_friendly_hotkey(self._config.hotkey_primary)}", objectName="MutedLabel")
        self._side_privacy_lbl = QtWidgets.QLabel("✓ RAM-Only Audio", objectName="MutedLabel")
        chk_layout.addWidget(self._side_engine_lbl)
        chk_layout.addWidget(self._side_hotkey_lbl)
        chk_layout.addWidget(self._side_privacy_lbl)
        layout.addWidget(chk_card)
        return sidebar

    def _build_top_bar(self) -> QtWidgets.QHBoxLayout:
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(6)

        welcome = QtWidgets.QLabel("Studio", objectName="PageTitle")
        top.addWidget(welcome)
        top.addSpacing(6)

        self._mode_group = QtWidgets.QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_buttons: dict[DirectionMode, QtWidgets.QPushButton] = {}
        for d in DIRECTION_ORDER:
            pill = QtWidgets.QPushButton(DIRECTION_LABELS[d], objectName="ModePill")
            pill.setCheckable(True)
            pill.setSizePolicy(QtWidgets.QSizePolicy.Policy.Minimum, QtWidgets.QSizePolicy.Policy.Fixed)
            pill.clicked.connect(lambda _=False, mode=d: self._on_mode_clicked(mode))
            self._mode_group.addButton(pill)
            self._mode_buttons[d] = pill
            top.addWidget(pill)

        top.addStretch(1)
        self._update_top_btn = QtWidgets.QPushButton("⬆ Update Available", objectName="PrimaryAction")
        self._update_top_btn.setVisible(False)
        self._update_top_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Minimum, QtWidgets.QSizePolicy.Policy.Fixed)
        self._update_top_btn.clicked.connect(self.install_update_requested.emit)
        self._engine_pill = QtWidgets.QLabel(self._engine_label(self._config.engine_mode), objectName="BadgePill")
        self._engine_pill.setSizePolicy(QtWidgets.QSizePolicy.Policy.Minimum, QtWidgets.QSizePolicy.Policy.Fixed)
        dock_btn = QtWidgets.QPushButton("Floating Dock")
        dock_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Minimum, QtWidgets.QSizePolicy.Policy.Fixed)
        dock_btn.clicked.connect(self.toggle_hud_requested.emit)
        top.addWidget(self._update_top_btn)
        top.addWidget(self._engine_pill)
        top.addWidget(dock_btn)
        return top

    def _build_home_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        cols = QtWidgets.QHBoxLayout(page)
        cols.setContentsMargins(0, 4, 0, 0)
        cols.setSpacing(18)

        # Left main feed column
        main_col = QtWidgets.QVBoxLayout()
        main_col.setSpacing(14)

        hero = QtWidgets.QFrame(objectName="HeroBanner")
        hero_layout = QtWidgets.QHBoxLayout(hero)
        hero_layout.setContentsMargins(20, 16, 20, 16)
        hero_text = QtWidgets.QVBoxLayout()
        hero_text.setSpacing(4)
        self._hero_title = QtWidgets.QLabel(
            f"Hold {format_friendly_hotkey(self._config.hotkey_primary)} anywhere to speak"
        )
        self._hero_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #FFFFFF;")
        self._hero_sub = QtWidgets.QLabel(
            "Supports Bangla → English, English → Bangla, Bangla → Bangla, and English → English.",
            objectName="MutedLabel",
        )
        hero_text.addWidget(self._hero_title)
        hero_text.addWidget(self._hero_sub)
        hero_layout.addLayout(hero_text)
        hero_layout.addStretch()

        self._btn_test_speak = QtWidgets.QPushButton("🎤 Test Voice", objectName="PrimaryAction")
        self._btn_stop_speak = QtWidgets.QPushButton("■ Stop", objectName="DangerAction")
        self._btn_stop_speak.setVisible(False)
        self._btn_test_speak.clicked.connect(lambda: self.dictate_requested.emit(self._active_direction))
        self._btn_stop_speak.clicked.connect(self.stop_requested.emit)
        hero_layout.addWidget(self._btn_test_speak)
        hero_layout.addWidget(self._btn_stop_speak)
        main_col.addWidget(hero)

        # Latest transcription preview card
        preview_card = QtWidgets.QFrame(objectName="Card")
        prev_layout = QtWidgets.QVBoxLayout(preview_card)
        prev_layout.setContentsMargins(16, 12, 16, 12)
        prev_layout.setSpacing(8)
        prev_hdr = QtWidgets.QHBoxLayout()
        self._home_status = QtWidgets.QLabel("Ready — hold your Push-to-Talk key or click Test Voice.", objectName="MutedLabel")
        self._latency_lbl = QtWidgets.QLabel("", objectName="MutedLabel")
        copy_latest = QtWidgets.QPushButton("Copy Output", objectName="GhostBtn")
        copy_latest.clicked.connect(self._copy_latest_output)
        prev_hdr.addWidget(self._home_status)
        prev_hdr.addStretch()
        prev_hdr.addWidget(self._latency_lbl)
        prev_hdr.addWidget(copy_latest)
        prev_layout.addLayout(prev_hdr)

        boxes = QtWidgets.QHBoxLayout()
        self._source_box = QtWidgets.QPlainTextEdit()
        self._source_box.setReadOnly(True)
        self._source_box.setMaximumHeight(82)
        self._source_box.setPlaceholderText("Heard transcript...")
        self._output_box = QtWidgets.QPlainTextEdit()
        self._output_box.setReadOnly(True)
        self._output_box.setMaximumHeight(82)
        self._output_box.setPlaceholderText("Translated & pasted output...")
        boxes.addWidget(self._source_box)
        boxes.addWidget(self._output_box)
        prev_layout.addLayout(boxes)
        main_col.addWidget(preview_card)

        # Today's dictations feed header
        feed_hdr = QtWidgets.QHBoxLayout()
        feed_hdr.addWidget(QtWidgets.QLabel("TODAY'S DICTATIONS (RAM-ONLY)", objectName="SectionTitle"))
        feed_hdr.addStretch()
        clear_btn = QtWidgets.QPushButton("Clear", objectName="GhostBtn")
        clear_btn.clicked.connect(self._clear_history)
        feed_hdr.addWidget(clear_btn)
        main_col.addLayout(feed_hdr)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        self._feed_container = QtWidgets.QWidget()
        self._feed_layout = QtWidgets.QVBoxLayout(self._feed_container)
        self._feed_layout.setContentsMargins(0, 0, 4, 0)
        self._feed_layout.setSpacing(8)
        self._empty_feed_lbl = QtWidgets.QLabel(
            f"No dictations yet in this session. Hold {format_friendly_hotkey(self._config.hotkey_primary)} (or click Test Voice) and speak!",
            objectName="MutedLabel",
        )
        self._feed_layout.addWidget(self._empty_feed_lbl)
        self._feed_layout.addStretch()
        scroll.setWidget(self._feed_container)
        main_col.addWidget(scroll, stretch=1)

        cols.addLayout(main_col, stretch=1)

        # Right stats column
        stats_col = QtWidgets.QVBoxLayout()
        stats_col.setSpacing(12)

        stats_card = QtWidgets.QFrame(objectName="Card")
        s_lay = QtWidgets.QVBoxLayout(stats_card)
        s_lay.setContentsMargins(16, 16, 16, 16)
        s_lay.setSpacing(10)
        self._stat_words = QtWidgets.QLabel("0 words", objectName="StatNumber")
        self._stat_speed = QtWidgets.QLabel("-- ms avg", objectName="MutedLabel")
        self._stat_hw = QtWidgets.QLabel(f"Hardware: {self._hardware.badge_text}", objectName="MutedLabel")
        s_lay.addWidget(QtWidgets.QLabel("SESSION STATS", objectName="SectionTitle"))
        s_lay.addWidget(self._stat_words)
        s_lay.addWidget(self._stat_speed)
        s_lay.addWidget(self._stat_hw)
        stats_card.setFixedWidth(235)
        stats_col.addWidget(stats_card)

        hk_card = QtWidgets.QFrame(objectName="Card")
        hk_lay = QtWidgets.QVBoxLayout(hk_card)
        hk_lay.setContentsMargins(16, 16, 16, 16)
        hk_lay.setSpacing(6)
        hk_lay.addWidget(QtWidgets.QLabel("CONTROLS", objectName="SectionTitle"))
        self._right_hk_lbl = QtWidgets.QLabel(f"Speak: Hold {format_friendly_hotkey(self._config.hotkey_primary)}")
        self._right_sw_lbl = QtWidgets.QLabel(f"Switch Mode: {format_friendly_hotkey(self._config.hotkey_switch_mode)}", objectName="MutedLabel")
        hk_tip = QtWidgets.QLabel("Tip: Right Alt sits next to Spacebar and never conflicts with browser tabs.", objectName="MutedLabel")
        hk_tip.setWordWrap(True)
        hk_lay.addWidget(self._right_hk_lbl)
        hk_lay.addWidget(self._right_sw_lbl)
        hk_lay.addWidget(hk_tip)
        hk_card.setFixedWidth(235)
        stats_col.addWidget(hk_card)

        sec_card = QtWidgets.QFrame(objectName="Card")
        sec_lay = QtWidgets.QVBoxLayout(sec_card)
        sec_lay.setContentsMargins(16, 16, 16, 16)
        sec_lay.setSpacing(6)
        sec_lay.addWidget(QtWidgets.QLabel("PRIVACY SHIELD", objectName="SectionTitle"))
        sec_txt = QtWidgets.QLabel(
            "• Zero .wav files on disk\n• Clipboard auto-restore\n• Control-char sanitization\n• Session wiped on exit",
            objectName="MutedLabel",
        )
        sec_lay.addWidget(sec_txt)
        sec_card.setFixedWidth(235)
        stats_col.addWidget(sec_card)
        stats_col.addStretch()

        cols.addLayout(stats_col)
        return page

    def _make_save_row(self, label: str) -> QtWidgets.QHBoxLayout:
        """Build a consistent right-aligned primary Save button row."""
        row = QtWidgets.QHBoxLayout()
        row.addStretch()
        btn = QtWidgets.QPushButton(label, objectName="PrimaryAction")
        btn.clicked.connect(self._emit_saved_config)
        row.addWidget(btn)
        return row

    def _build_style_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setSpacing(14)

        card = QtWidgets.QFrame(objectName="Card")
        form = QtWidgets.QFormLayout(card)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(12)

        self._tone_combo = QtWidgets.QComboBox()
        self._tone_combo.addItems(["auto", "general", "slack", "whatsapp", "email"])
        self._tone_combo.setCurrentText(self._config.tone_mode)

        self._default_dir_combo = QtWidgets.QComboBox()
        for d in DIRECTION_ORDER:
            self._default_dir_combo.addItem(f"{DIRECTION_SHORT_LABELS[d]} ({DIRECTION_LABELS[d]})", d)
        idx = self._default_dir_combo.findData(self._config.default_direction)
        if idx >= 0:
            self._default_dir_combo.setCurrentIndex(idx)

        form.addRow("Default Startup Mode:", self._default_dir_combo)
        form.addRow("App-Aware Tone:", self._tone_combo)
        layout.addWidget(card)

        info = QtWidgets.QFrame(objectName="Card")
        info_lay = QtWidgets.QVBoxLayout(info)
        info_lay.setContentsMargins(18, 16, 18, 16)
        info_lay.addWidget(QtWidgets.QLabel("HOW APP-AWARE TONE WORKS", objectName="SectionTitle"))
        info_lay.addWidget(
            QtWidgets.QLabel(
                "• Slack / Email: Trims hesitant filler prefixes ('um', 'uh', 'basically') and formats clean sentences.\n"
                "• WhatsApp: Natural conversational pacing.\n"
                "• Bangla Outputs (EN → BN / BN → BN): Preserves clean Unicode punctuation (।).",
                objectName="MutedLabel",
            )
        )
        layout.addWidget(info)
        layout.addLayout(self._make_save_row("Save Style Settings"))
        layout.addStretch()
        return page

    def _build_engine_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setSpacing(14)

        card = QtWidgets.QFrame(objectName="Card")
        form = QtWidgets.QFormLayout(card)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(12)

        self._engine_combo = QtWidgets.QComboBox()
        self._engine_combo.addItem("Online Fast — Google Speech + Google Translate (Recommended)", "online_google")
        self._engine_combo.addItem("Offline Local — Faster-Whisper + NLLB-200 (No Internet)", "offline_local")
        e_idx = self._engine_combo.findData(self._config.engine_mode)
        if e_idx >= 0:
            self._engine_combo.setCurrentIndex(e_idx)

        self._whisper_combo = QtWidgets.QComboBox()
        for name in sorted(ALLOWED_WHISPER_MODELS):
            self._whisper_combo.addItem(name)
        self._whisper_combo.setCurrentText(self._config.whisper_model)

        self._device_combo = QtWidgets.QComboBox()
        self._device_combo.addItems(["auto", "cpu", "cuda"])
        self._device_combo.setCurrentText(self._config.device_preference)

        self._strategy_combo = QtWidgets.QComboBox()
        self._strategy_combo.addItems(["whisper_direct", "whisper_plus_nllb"])
        self._strategy_combo.setCurrentText(self._config.bn_to_en_strategy)

        self._offline_chk = QtWidgets.QCheckBox("Strict Offline Lock (block Hugging Face model downloads)")
        self._offline_chk.setChecked(self._config.offline_only)

        self._cache_status_lbl = QtWidgets.QLabel("Checking local cache...", objectName="MutedLabel")
        self._download_btn = QtWidgets.QPushButton("Download / Verify Offline Models")
        self._download_btn.clicked.connect(self.download_models_requested.emit)

        form.addRow("Active Engine:", self._engine_combo)
        form.addRow("Offline Whisper Model:", self._whisper_combo)
        form.addRow("Offline Compute Device:", self._device_combo)
        form.addRow("Offline BN → EN Strategy:", self._strategy_combo)
        form.addRow("", self._offline_chk)
        form.addRow("Offline Cache:", self._cache_status_lbl)
        form.addRow("", self._download_btn)
        layout.addWidget(card)
        layout.addLayout(self._make_save_row("Save & Apply Engine"))
        layout.addStretch()
        return page

    def _build_hotkeys_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setSpacing(14)

        card = QtWidgets.QFrame(objectName="Card")
        form = QtWidgets.QFormLayout(card)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(12)

        self._preset_combo = QtWidgets.QComboBox()
        for label, code in HOTKEY_PRESETS:
            self._preset_combo.addItem(label, code)
        self._preset_combo.addItem("Custom...", "__custom__")
        p_idx = self._preset_combo.findData(self._config.hotkey_primary)
        self._preset_combo.setCurrentIndex(p_idx if p_idx >= 0 else self._preset_combo.count() - 1)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)

        self._hk_primary = HotkeyRecorderField(self._config.hotkey_primary)
        self._hk_switch = HotkeyRecorderField(self._config.hotkey_switch_mode)
        self._hk_primary.recording_toggled.connect(
            lambda active: self._on_recorder_toggled(self._hk_primary, active)
        )
        self._hk_switch.recording_toggled.connect(
            lambda active: self._on_recorder_toggled(self._hk_switch, active)
        )
        self._hk_primary.hotkey_changed.connect(self._on_primary_hotkey_recorded)

        self._trigger_combo = QtWidgets.QComboBox()
        self._trigger_combo.addItems(["push_to_talk", "toggle"])
        self._trigger_combo.setCurrentText(self._config.trigger_mode)

        self._suppress_chk = QtWidgets.QCheckBox("Suppress primary key pass-through (prevents menu focus & app shortcut conflicts)")
        self._suppress_chk.setChecked(self._config.suppress_primary_key)

        self._autopaste_chk = QtWidgets.QCheckBox("Auto-paste output into active app (Ctrl+V)")
        self._autopaste_chk.setChecked(self._config.auto_paste)

        self._restore_cb_chk = QtWidgets.QCheckBox("Restore previous clipboard after pasting")
        self._restore_cb_chk.setChecked(self._config.restore_clipboard)

        self._always_hud_chk = QtWidgets.QCheckBox("Keep slim hover-to-expand Floating Bar visible on screen")
        self._always_hud_chk.setChecked(self._config.always_show_hud)

        self._autostart_chk = QtWidgets.QCheckBox("Start Boltu automatically when Windows turns on (minimized)")
        self._autostart_chk.setChecked(self._config.auto_start_windows)

        self._max_sec_spin = QtWidgets.QSpinBox()
        self._max_sec_spin.setRange(5, 120)
        self._max_sec_spin.setValue(self._config.max_recording_seconds)

        form.addRow("Hotkey Preset:", self._preset_combo)
        form.addRow("Primary Speak Hotkey:", self._hk_primary)
        form.addRow("Cycle Mode Hotkey:", self._hk_switch)
        form.addRow("Trigger Mode:", self._trigger_combo)
        form.addRow("", self._suppress_chk)
        form.addRow("", self._autopaste_chk)
        form.addRow("", self._restore_cb_chk)
        form.addRow("", self._always_hud_chk)
        form.addRow("", self._autostart_chk)
        form.addRow("Max Recording (sec):", self._max_sec_spin)
        layout.addWidget(card)

        pc_card = QtWidgets.QFrame(objectName="Card")
        pc_lay = QtWidgets.QHBoxLayout(pc_card)
        pc_lay.setContentsMargins(18, 14, 18, 14)
        self._pc_install_status = QtWidgets.QLabel(self._pc_status_text(), objectName="MutedLabel")
        self._pc_uninstall_btn = QtWidgets.QPushButton("Uninstall Boltu", objectName="DangerAction")
        self._pc_uninstall_btn.clicked.connect(self.uninstall_pc_requested.emit)
        reset_pos_btn = QtWidgets.QPushButton("Reset Bar Position", objectName="GhostBtn")
        reset_pos_btn.clicked.connect(self.reset_hud_pos_requested.emit)
        pc_lay.addWidget(self._pc_install_status, stretch=1)
        pc_lay.addWidget(reset_pos_btn)
        pc_lay.addWidget(self._pc_uninstall_btn)
        layout.addWidget(pc_card)
        layout.addLayout(self._make_save_row("Save & Apply Settings"))
        layout.addStretch()
        return page

    def _build_creator_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setSpacing(16)

        hero = QtWidgets.QFrame(objectName="HeroBanner")
        h_lay = QtWidgets.QHBoxLayout(hero)
        h_lay.setContentsMargins(24, 22, 24, 22)
        h_lay.setSpacing(18)

        logo = QtWidgets.QLabel()
        pix = load_logo_pixmap(64)
        if not pix.isNull():
            logo.setPixmap(pix)
            h_lay.addWidget(logo)

        text_col = QtWidgets.QVBoxLayout()
        text_col.setSpacing(4)
        badge = QtWidgets.QLabel("PROJECT AUTHOR & MAINTAINER", objectName="SectionTitle")
        author_title = QtWidgets.QLabel(__author__)
        author_title.setStyleSheet("font-size: 22px; font-weight: 800; color: #FFFFFF;")
        tagline = QtWidgets.QLabel(
            f"Creator of Boltu (v{__version__}) — Free, privacy-first Bangla ↔ English voice bridge for everyone.",
            objectName="MutedLabel",
        )
        tagline.setWordWrap(True)
        text_col.addWidget(badge)
        text_col.addWidget(author_title)
        text_col.addWidget(tagline)
        h_lay.addLayout(text_col, stretch=1)
        layout.addWidget(hero)

        links_card = QtWidgets.QFrame(objectName="Card")
        l_lay = QtWidgets.QVBoxLayout(links_card)
        l_lay.setContentsMargins(20, 18, 20, 18)
        l_lay.setSpacing(12)
        l_lay.addWidget(QtWidgets.QLabel("OPEN-SOURCE LINKS", objectName="SectionTitle"))

        gh_row = QtWidgets.QHBoxLayout()
        gh_lbl = QtWidgets.QLabel(f"GitHub Profile:  {__github_url__}")
        gh_btn = QtWidgets.QPushButton("Open GitHub Profile ↗", objectName="PrimaryAction")
        gh_btn.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(__github_url__)))
        gh_row.addWidget(gh_lbl, stretch=1)
        gh_row.addWidget(gh_btn)
        l_lay.addLayout(gh_row)

        repo_row = QtWidgets.QHBoxLayout()
        repo_lbl = QtWidgets.QLabel(f"Boltu Repository:  {__repo_url__}")
        repo_btn = QtWidgets.QPushButton("View Repository & Star ⭐")
        repo_btn.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(__repo_url__)))
        repo_row.addWidget(repo_lbl, stretch=1)
        repo_row.addWidget(repo_btn)
        l_lay.addLayout(repo_row)
        layout.addWidget(links_card)

        upd_card = QtWidgets.QFrame(objectName="Card")
        u_lay = QtWidgets.QHBoxLayout(upd_card)
        u_lay.setContentsMargins(20, 16, 20, 16)
        u_lay.setSpacing(12)
        self._update_status_lbl = QtWidgets.QLabel(
            f"Current Version: v{__version__} — Click Check for Updates to query GitHub Releases.",
            objectName="MutedLabel",
        )
        self._update_status_lbl.setWordWrap(True)
        self._check_update_btn = QtWidgets.QPushButton("Check for Updates")
        self._check_update_btn.clicked.connect(self.check_updates_requested.emit)
        self._apply_update_btn = QtWidgets.QPushButton("Update Now", objectName="PrimaryAction")
        self._apply_update_btn.setVisible(False)
        self._apply_update_btn.clicked.connect(self.install_update_requested.emit)
        u_lay.addWidget(self._update_status_lbl, stretch=1)
        u_lay.addWidget(self._check_update_btn)
        u_lay.addWidget(self._apply_update_btn)
        layout.addWidget(upd_card)

        info_card = QtWidgets.QFrame(objectName="Card")
        i_lay = QtWidgets.QVBoxLayout(info_card)
        i_lay.setContentsMargins(20, 16, 20, 16)
        i_lay.addWidget(QtWidgets.QLabel("ABOUT BOLTU", objectName="SectionTitle"))
        about_lbl = QtWidgets.QLabel(
            "Built to help Bangla & English speakers communicate effortlessly on Slack, WhatsApp, Email, and Desktop "
            "without subscription fees or saving voice recordings to disk. Licensed under MIT.",
            objectName="MutedLabel",
        )
        about_lbl.setWordWrap(True)
        i_lay.addWidget(about_lbl)
        layout.addWidget(info_card)
        layout.addStretch()
        return page

    def _on_preset_changed(self) -> None:
        code = self._preset_combo.currentData()
        if code and code != "__custom__":
            self._hk_primary.set_hotkey(str(code))

    def _on_primary_hotkey_recorded(self, code: str) -> None:
        with QtCore.QSignalBlocker(self._preset_combo):
            idx = self._preset_combo.findData(code)
            self._preset_combo.setCurrentIndex(
                idx if idx >= 0 else self._preset_combo.count() - 1
            )

    def _on_recorder_toggled(self, source: HotkeyRecorderField, active: bool) -> None:
        if active:
            other = self._hk_switch if source is self._hk_primary else self._hk_primary
            if other.is_recording():
                other.cancel_recording()
        self.hotkey_capture_toggled.emit(
            self._hk_primary.is_recording() or self._hk_switch.is_recording()
        )

    def _on_mode_clicked(self, mode: DirectionMode) -> None:
        self._active_direction = mode
        self.direction_changed.emit(mode)

    def _sync_mode_pills(self, mode: DirectionMode) -> None:
        self._active_direction = mode
        btn = self._mode_buttons.get(mode)
        if btn is not None:
            btn.setChecked(True)

    def set_active_direction(self, mode: DirectionMode) -> None:
        self._sync_mode_pills(mode)

    @staticmethod
    def _engine_label(engine_mode: str) -> str:
        return "🌐 Google Fast" if engine_mode == "online_google" else "🔒 Offline Local"

    def _emit_saved_config(self) -> None:
        self._hk_primary.cancel_recording()
        self._hk_switch.cancel_recording()
        try:
            primary_hk = self._hk_primary.value()
            switch_hk = self._hk_switch.value()
            if primary_hk == switch_hk:
                raise ValueError("Primary Speak Hotkey and Cycle Mode Hotkey must be different keys.")
            updated = BoltuConfig(
                engine_mode=self._engine_combo.currentData(),
                whisper_model=self._whisper_combo.currentText(),  # type: ignore[arg-type]
                nllb_repo=self._config.nllb_repo,
                device_preference=self._device_combo.currentText(),  # type: ignore[arg-type]
                compute_type=self._config.compute_type,
                default_direction=self._default_dir_combo.currentData(),
                bn_to_en_strategy=self._strategy_combo.currentText(),  # type: ignore[arg-type]
                hotkey_primary=primary_hk,
                hotkey_switch_mode=switch_hk,
                trigger_mode=self._trigger_combo.currentText(),  # type: ignore[arg-type]
                suppress_primary_key=self._suppress_chk.isChecked(),
                tone_mode=self._tone_combo.currentText(),  # type: ignore[arg-type]
                offline_only=self._offline_chk.isChecked(),
                auto_paste=self._autopaste_chk.isChecked(),
                restore_clipboard=self._restore_cb_chk.isChecked(),
                always_show_hud=self._always_hud_chk.isChecked(),
                hud_x=self._config.hud_x,
                hud_y=self._config.hud_y,
                auto_start_windows=self._autostart_chk.isChecked(),
                prompted_pc_install=self._config.prompted_pc_install,
                save_history_to_disk=False,
                max_recording_seconds=self._max_sec_spin.value(),
                cpu_threads=self._config.cpu_threads,
                models_dir=self._config.models_dir,
            )
            self._config = updated
            self._refresh_badges_from_config(updated)
            self.config_saved.emit(updated)
            self.refresh_model_status()
            QtWidgets.QMessageBox.information(self, "Boltu", "Settings saved and applied!")
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid Settings", str(exc))

    def _refresh_badges_from_config(self, cfg: BoltuConfig) -> None:
        eng_lbl = self._engine_label(cfg.engine_mode)
        hk_lbl = format_friendly_hotkey(cfg.hotkey_primary)
        sw_lbl = format_friendly_hotkey(cfg.hotkey_switch_mode)
        self._engine_pill.setText(eng_lbl)
        self._side_engine_lbl.setText(f"✓ {eng_lbl}")
        self._side_hotkey_lbl.setText(f"✓ Hold {hk_lbl}")
        self._hero_title.setText(f"Hold {hk_lbl} anywhere to speak")
        self._right_hk_lbl.setText(f"Speak: Hold {hk_lbl}")
        self._right_sw_lbl.setText(f"Switch Mode: {sw_lbl}")

    @staticmethod
    def _pc_status_text() -> str:
        if is_installed_on_pc():
            return "PC Setup: Installed (Start Menu + Programs\\Boltu)"
        if is_frozen_exe():
            return "PC Setup: Running portable — click Install to save permanently on PC"
        return "PC Setup: Running from Python source"

    def set_update_state(self, status_text: str, available_version: str | None = None, busy: bool = False) -> None:
        self._update_status_lbl.setText(status_text)
        self._check_update_btn.setEnabled(not busy)
        if available_version:
            self._update_top_btn.setText(f"⬆ Update v{available_version}")
            self._update_top_btn.setVisible(True)
            self._apply_update_btn.setText(f"Update to v{available_version}")
            self._apply_update_btn.setVisible(True)
        else:
            self._update_top_btn.setVisible(False)
            self._apply_update_btn.setVisible(False)

    def refresh_pc_status(self) -> None:
        self._pc_install_status.setText(self._pc_status_text())
        self._pc_uninstall_btn.setVisible(is_installed_on_pc())
        self._pc_uninstall_btn.setEnabled(is_installed_on_pc())

    def set_recording_state(self, recording: bool, status_message: str) -> None:
        self._btn_test_speak.setVisible(not recording)
        self._btn_stop_speak.setVisible(recording)
        self._home_status.setText(status_message)

    def set_hardware(self, hardware: HardwareProfile) -> None:
        self._hardware = hardware
        self._stat_hw.setText(f"Hardware: {hardware.badge_text}")

    def show_translation(self, source: str, output: str, direction: DirectionMode, elapsed_ms: int) -> None:
        self._source_box.setPlainText(source)
        self._output_box.setPlainText(output)
        self._latency_lbl.setText(f"{elapsed_ms} ms")

        if not output:
            return

        self._total_words += len(output.split())
        self._latencies.append(elapsed_ms)
        avg_ms = sum(self._latencies) // len(self._latencies)
        self._stat_words.setText(f"{self._total_words} words")
        self._stat_speed.setText(f"{avg_ms} ms avg")

        timestamp = datetime.now().strftime("%I:%M%p").lstrip("0").lower()
        tag = DIRECTION_SHORT_LABELS[direction]
        self._dictation_rows.insert(0, (timestamp, tag, source, output))
        self._dictation_rows = self._dictation_rows[:25]
        self._rebuild_feed()

    def _rebuild_feed(self) -> None:
        while self._feed_layout.count():
            item = self._feed_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if not self._dictation_rows:
            self._empty_feed_lbl = QtWidgets.QLabel(
                f"No dictations yet in this session. Hold {format_friendly_hotkey(self._config.hotkey_primary)} (or click Test Voice) and speak!",
                objectName="MutedLabel",
            )
            self._feed_layout.addWidget(self._empty_feed_lbl)
            self._feed_layout.addStretch()
            return

        for ts, tag, _src, out in self._dictation_rows:
            row = QtWidgets.QFrame(objectName="DictationItem")
            r_lay = QtWidgets.QHBoxLayout(row)
            r_lay.setContentsMargins(14, 10, 14, 10)
            r_lay.setSpacing(12)

            time_lbl = QtWidgets.QLabel(ts, objectName="MutedLabel")
            time_lbl.setFixedWidth(56)
            tag_lbl = QtWidgets.QLabel(tag, objectName="BadgePill")
            txt_lbl = QtWidgets.QLabel(out)
            txt_lbl.setWordWrap(True)
            copy_btn = QtWidgets.QPushButton("Copy", objectName="GhostBtn")
            copy_btn.clicked.connect(lambda _=False, text=out: pyperclip.copy(text))

            r_lay.addWidget(time_lbl)
            r_lay.addWidget(tag_lbl)
            r_lay.addWidget(txt_lbl, stretch=1)
            r_lay.addWidget(copy_btn)
            self._feed_layout.addWidget(row)

        self._feed_layout.addStretch()

    def refresh_model_status(self) -> None:
        models_dir = Path(self._config.models_dir)
        whisper_ok = is_whisper_model_cached(self._whisper_combo.currentText(), models_dir)
        nllb_ok = is_nllb_model_cached(self._config.nllb_repo, models_dir)
        w_txt = "Cached" if whisper_ok else "Not Downloaded"
        n_txt = "Cached" if nllb_ok else "Not Downloaded"
        self._cache_status_lbl.setText(
            f"Whisper ({self._whisper_combo.currentText()}): {w_txt}  |  NLLB (EN↔BN): {n_txt}"
        )

    def set_download_busy(self, busy: bool, status_text: str | None = None) -> None:
        self._download_btn.setEnabled(not busy)
        if status_text is not None:
            self._cache_status_lbl.setText(status_text)

    def _copy_latest_output(self) -> None:
        text = self._output_box.toPlainText().strip()
        if text:
            pyperclip.copy(text)

    def _clear_history(self) -> None:
        self._dictation_rows.clear()
        self._rebuild_feed()
