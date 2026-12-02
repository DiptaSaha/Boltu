"""Modern Boltu Studio dashboard for live testing, model management, and security settings."""

from __future__ import annotations

from pathlib import Path

import pyperclip
from PySide6 import QtCore, QtGui, QtWidgets

from boltu.core.config import (
    BnToEnStrategy,
    BoltuConfig,
    DevicePreference,
    ToneMode,
    TriggerMode,
    WhisperModelName,
)
from boltu.core.device import HardwareProfile
from boltu.core.security import ALLOWED_WHISPER_MODELS
from boltu.engines.nllb_translator import is_nllb_model_cached
from boltu.engines.whisper_asr import is_whisper_model_cached
from boltu.ui.assets import load_app_icon, load_logo_pixmap


class BoltuStudioWindow(QtWidgets.QMainWindow):
    """Main desktop control center for Boltu."""

    dictate_requested = QtCore.Signal(str)
    stop_requested = QtCore.Signal()
    toggle_hud_requested = QtCore.Signal()
    download_models_requested = QtCore.Signal()
    config_saved = QtCore.Signal(object)

    def __init__(self, config: BoltuConfig, hardware: HardwareProfile) -> None:
        super().__init__()
        self._config = config
        self._hardware = hardware
        self._is_recording = False
        self._history: list[tuple[str, str, str]] = []

        self.setWindowTitle("Boltu — Offline Bangla ↔ English Voice Bridge")
        self.setWindowIcon(load_app_icon())
        self.resize(860, 620)
        self.setMinimumSize(760, 540)

        root = QtWidgets.QWidget(objectName="DashboardRoot")
        self.setCentralWidget(root)
        main_layout = QtWidgets.QVBoxLayout(root)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        main_layout.addWidget(self._build_header())

        self._tabs = QtWidgets.QTabWidget()
        self._tabs.addTab(self._build_studio_tab(), "Voice Studio")
        self._tabs.addTab(self._build_models_tab(), "Hardware & Models")
        self._tabs.addTab(self._build_settings_tab(), "Hotkeys & Security")
        main_layout.addWidget(self._tabs)

        self.refresh_model_status()

    def _build_header(self) -> QtWidgets.QFrame:
        header = QtWidgets.QFrame(objectName="HeaderBar")
        layout = QtWidgets.QHBoxLayout(header)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        logo_lbl = QtWidgets.QLabel()
        logo_pix = load_logo_pixmap(42)
        if not logo_pix.isNull():
            logo_lbl.setPixmap(logo_pix)
            layout.addWidget(logo_lbl)

        title_col = QtWidgets.QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QtWidgets.QLabel("Boltu", objectName="TitleLabel")
        sub_lbl = QtWidgets.QLabel(
            "Offline-first Bangla ↔ English Voice Bridge for Slack, WhatsApp & Email",
            objectName="SubtitleLabel",
        )
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)
        layout.addLayout(title_col)
        layout.addStretch()

        self._hw_badge = QtWidgets.QLabel(f"Backend: {self._hardware.badge_text}", objectName="PillBadge")
        self._privacy_badge = QtWidgets.QLabel("🔒 RAM-Only Audio", objectName="PillBadge")
        self._hud_btn = QtWidgets.QPushButton("Floating HUD")
        self._hud_btn.clicked.connect(self.toggle_hud_requested.emit)

        layout.addWidget(self._hw_badge)
        layout.addWidget(self._privacy_badge)
        layout.addWidget(self._hud_btn)
        return header

    def _build_studio_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setSpacing(12)

        # Action bar
        controls = QtWidgets.QHBoxLayout()
        self._btn_bn_en = QtWidgets.QPushButton("🎤 Speak বাংলা → English", objectName="PrimaryBnEn")
        self._btn_en_bn = QtWidgets.QPushButton("🎤 Speak English → বাংলা", objectName="PrimaryEnBn")
        self._btn_stop = QtWidgets.QPushButton("■ Stop & Translate", objectName="DangerBtn")
        self._btn_stop.setEnabled(False)

        self._btn_bn_en.clicked.connect(lambda: self.dictate_requested.emit("bn_to_en"))
        self._btn_en_bn.clicked.connect(lambda: self.dictate_requested.emit("en_to_bn"))
        self._btn_stop.clicked.connect(self.stop_requested.emit)

        controls.addWidget(self._btn_bn_en)
        controls.addWidget(self._btn_en_bn)
        controls.addWidget(self._btn_stop)
        layout.addLayout(controls)

        self._studio_status = QtWidgets.QLabel("Ready — use a button above or press your global hotkey anywhere.", objectName="SubtitleLabel")
        layout.addWidget(self._studio_status)

        # Side-by-side Transcript + Translation cards
        panels = QtWidgets.QHBoxLayout()
        panels.setSpacing(12)

        src_card = QtWidgets.QFrame(objectName="GlassCard")
        src_layout = QtWidgets.QVBoxLayout(src_card)
        src_layout.addWidget(QtWidgets.QLabel("Heard (Original Voice Transcript)"))
        self._source_box = QtWidgets.QPlainTextEdit()
        self._source_box.setReadOnly(True)
        self._source_box.setPlaceholderText("What Whisper heard will appear here...")
        src_layout.addWidget(self._source_box)

        out_card = QtWidgets.QFrame(objectName="GlassCard")
        out_layout = QtWidgets.QVBoxLayout(out_card)
        out_hdr = QtWidgets.QHBoxLayout()
        out_hdr.addWidget(QtWidgets.QLabel("Translated Output (Auto-Pasted)"))
        out_hdr.addStretch()
        self._latency_lbl = QtWidgets.QLabel("", objectName="SubtitleLabel")
        copy_btn = QtWidgets.QPushButton("Copy")
        copy_btn.clicked.connect(self._copy_current_output)
        out_hdr.addWidget(self._latency_lbl)
        out_hdr.addWidget(copy_btn)
        out_layout.addLayout(out_hdr)

        self._output_box = QtWidgets.QPlainTextEdit()
        self._output_box.setReadOnly(True)
        self._output_box.setPlaceholderText("Translated English or Bangla text will appear here...")
        out_layout.addWidget(self._output_box)

        panels.addWidget(src_card)
        panels.addWidget(out_card)
        layout.addLayout(panels, stretch=3)

        # RAM-only Session History
        hist_hdr = QtWidgets.QHBoxLayout()
        hist_hdr.addWidget(QtWidgets.QLabel("Session History (RAM-Only — wiped automatically on exit)"))
        hist_hdr.addStretch()
        clear_btn = QtWidgets.QPushButton("Clear")
        clear_btn.clicked.connect(self._clear_history)
        hist_hdr.addWidget(clear_btn)
        layout.addLayout(hist_hdr)

        self._history_list = QtWidgets.QListWidget()
        self._history_list.itemDoubleClicked.connect(self._copy_history_item)
        layout.addWidget(self._history_list, stretch=2)
        return tab

    def _build_models_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setSpacing(12)

        hw_card = QtWidgets.QFrame(objectName="GlassCard")
        hw_layout = QtWidgets.QFormLayout(hw_card)
        cuda_txt = f"Yes ({self._hardware.cuda_device_count} device)" if self._hardware.cuda_available else "No (using optimized CPU int8)"
        hw_layout.addRow("Detected NVIDIA CUDA:", QtWidgets.QLabel(cuda_txt))
        hw_layout.addRow("Active Compute Backend:", QtWidgets.QLabel(self._hardware.badge_text))
        hw_layout.addRow("CPU Inference Threads:", QtWidgets.QLabel(str(self._hardware.cpu_threads)))
        layout.addWidget(hw_card)

        model_card = QtWidgets.QFrame(objectName="GlassCard")
        form = QtWidgets.QFormLayout(model_card)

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

        self._offline_chk = QtWidgets.QCheckBox("Strict Offline Lock (block all model downloads / network calls)")
        self._offline_chk.setChecked(self._config.offline_only)

        self._cache_status_lbl = QtWidgets.QLabel("Checking model cache...")
        self._download_btn = QtWidgets.QPushButton("Download / Verify Offline Models", objectName="PrimaryBnEn")
        self._download_btn.clicked.connect(self.download_models_requested.emit)

        form.addRow("Whisper Model:", self._whisper_combo)
        form.addRow("Device Preference:", self._device_combo)
        form.addRow("Bangla → English Mode:", self._strategy_combo)
        form.addRow("", self._offline_chk)
        form.addRow("Local Cache Status:", self._cache_status_lbl)
        form.addRow("", self._download_btn)
        layout.addWidget(model_card)
        layout.addStretch()
        return tab

    def _build_settings_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setSpacing(12)

        card = QtWidgets.QFrame(objectName="GlassCard")
        form = QtWidgets.QFormLayout(card)

        self._hk_bn_en = QtWidgets.QLineEdit(self._config.hotkey_bn_to_en)
        self._hk_en_bn = QtWidgets.QLineEdit(self._config.hotkey_en_to_bn)

        self._trigger_combo = QtWidgets.QComboBox()
        self._trigger_combo.addItems(["toggle", "push_to_talk"])
        self._trigger_combo.setCurrentText(self._config.trigger_mode)

        self._tone_combo = QtWidgets.QComboBox()
        self._tone_combo.addItems(["auto", "general", "slack", "whatsapp", "email"])
        self._tone_combo.setCurrentText(self._config.tone_mode)

        self._max_sec_spin = QtWidgets.QSpinBox()
        self._max_sec_spin.setRange(5, 120)
        self._max_sec_spin.setValue(self._config.max_recording_seconds)

        self._autopaste_chk = QtWidgets.QCheckBox("Auto-paste translated text into active app (Ctrl+V)")
        self._autopaste_chk.setChecked(self._config.auto_paste)

        self._restore_cb_chk = QtWidgets.QCheckBox("Restore previous clipboard contents after pasting")
        self._restore_cb_chk.setChecked(self._config.restore_clipboard)

        form.addRow("Bangla → English Hotkey:", self._hk_bn_en)
        form.addRow("English → Bangla Hotkey:", self._hk_en_bn)
        form.addRow("Trigger Mode:", self._trigger_combo)
        form.addRow("Tone Formatting:", self._tone_combo)
        form.addRow("Max Recording (sec):", self._max_sec_spin)
        form.addRow("", self._autopaste_chk)
        form.addRow("", self._restore_cb_chk)
        layout.addWidget(card)

        sec_note = QtWidgets.QLabel(
            "Security & Privacy: Audio stays strictly in RAM (zero .wav files written to disk). "
            "Control characters are stripped before clipboard paste, and only allowlisted Hugging Face models are permitted."
        )
        sec_note.setWordWrap(True)
        sec_note.setObjectName("SubtitleLabel")
        layout.addWidget(sec_note)

        save_row = QtWidgets.QHBoxLayout()
        save_row.addStretch()
        save_btn = QtWidgets.QPushButton("Save & Apply Settings", objectName="PrimaryBnEn")
        save_btn.clicked.connect(self._emit_saved_config)
        save_row.addWidget(save_btn)
        layout.addLayout(save_row)
        layout.addStretch()
        return tab

    def _emit_saved_config(self) -> None:
        try:
            updated = BoltuConfig(
                whisper_model=self._whisper_combo.currentText(),  # type: ignore[arg-type]
                nllb_repo=self._config.nllb_repo,
                device_preference=self._device_combo.currentText(),  # type: ignore[arg-type]
                compute_type=self._config.compute_type,
                default_direction=self._config.default_direction,
                bn_to_en_strategy=self._strategy_combo.currentText(),  # type: ignore[arg-type]
                hotkey_bn_to_en=self._hk_bn_en.text(),
                hotkey_en_to_bn=self._hk_en_bn.text(),
                trigger_mode=self._trigger_combo.currentText(),  # type: ignore[arg-type]
                tone_mode=self._tone_combo.currentText(),  # type: ignore[arg-type]
                offline_only=self._offline_chk.isChecked(),
                auto_paste=self._autopaste_chk.isChecked(),
                restore_clipboard=self._restore_cb_chk.isChecked(),
                save_history_to_disk=False,
                max_recording_seconds=self._max_sec_spin.value(),
                cpu_threads=self._config.cpu_threads,
                models_dir=self._config.models_dir,
            )
            self._config = updated
            self.config_saved.emit(updated)
            self.refresh_model_status()
            QtWidgets.QMessageBox.information(self, "Boltu", "Settings validated and applied!")
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid Settings", str(exc))

    def set_recording_state(self, recording: bool, status_message: str) -> None:
        self._is_recording = recording
        self._btn_bn_en.setEnabled(not recording)
        self._btn_en_bn.setEnabled(not recording)
        self._btn_stop.setEnabled(recording)
        self._studio_status.setText(status_message)

    def set_hardware(self, hardware: HardwareProfile) -> None:
        self._hardware = hardware
        self._hw_badge.setText(f"Backend: {hardware.badge_text}")

    def show_translation(self, source: str, output: str, direction: str, elapsed_ms: int) -> None:
        self._source_box.setPlainText(source)
        self._output_box.setPlainText(output)
        self._latency_lbl.setText(f"{elapsed_ms} ms")
        if output:
            tag = "BN→EN" if direction == "bn_to_en" else "EN→BN"
            self._history.insert(0, (tag, source, output))
            self._history = self._history[:30]
            self._history_list.insertItem(0, f"[{tag}] {output}")
            while self._history_list.count() > 30:
                self._history_list.takeItem(self._history_list.count() - 1)

    def refresh_model_status(self) -> None:
        models_dir = Path(self._config.models_dir)
        whisper_ok = is_whisper_model_cached(self._whisper_combo.currentText(), models_dir)
        nllb_ok = is_nllb_model_cached(self._config.nllb_repo, models_dir)
        w_txt = "Cached" if whisper_ok else "Not Downloaded"
        n_txt = "Cached" if nllb_ok else "Not Downloaded"
        self._cache_status_lbl.setText(f"Whisper ({self._whisper_combo.currentText()}): {w_txt}  |  NLLB (EN↔BN): {n_txt}")

    def set_download_busy(self, busy: bool, status_text: str | None = None) -> None:
        self._download_btn.setEnabled(not busy)
        if status_text is not None:
            self._cache_status_lbl.setText(status_text)

    def _copy_current_output(self) -> None:
        text = self._output_box.toPlainText().strip()
        if text:
            pyperclip.copy(text)

    def _copy_history_item(self, item: QtWidgets.QListWidgetItem) -> None:
        row = self._history_list.row(item)
        if 0 <= row < len(self._history):
            pyperclip.copy(self._history[row][2])
            self._studio_status.setText("Copied selected history entry to clipboard.")

    def _clear_history(self) -> None:
        self._history.clear()
        self._history_list.clear()
