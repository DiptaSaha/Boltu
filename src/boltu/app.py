"""Main desktop application orchestrator for Boltu."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from boltu.audio.recorder import AudioRecorder
from boltu.core.config import BoltuConfig, ConfigManager, DirectionMode, ToneMode
from boltu.core.device import HardwareProfile, resolve_hardware
from boltu.core.security import apply_offline_env
from boltu.engines.base import TranslationResult
from boltu.engines.nllb_translator import NLLBTranslator
from boltu.engines.pipeline import BoltuPipeline
from boltu.engines.whisper_asr import FasterWhisperASR
from boltu.system.clipboard import ClipboardInjector
from boltu.system.hotkeys import HotkeyManager
from boltu.system.window_context import resolve_context_tone
from boltu.ui.assets import load_app_icon
from boltu.ui.dashboard import BoltuStudioWindow
from boltu.ui.floating_hud import FloatingHUD
from boltu.ui.theme import APP_STYLESHEET
from boltu.ui.tray import BoltuTray


class _SignalBridge(QtCore.QObject):
    """Thread-safe signal bridge from background workers to Qt main thread."""

    levels_updated = QtCore.Signal(list)
    hotkey_start = QtCore.Signal(str)
    hotkey_stop = QtCore.Signal()
    auto_stop = QtCore.Signal()
    translation_done = QtCore.Signal(object)
    translation_error = QtCore.Signal(str)
    models_download_done = QtCore.Signal(bool, str)


class BoltuController:
    """Coordinates audio, offline AI pipeline, hotkeys, clipboard, and Qt UI."""

    def __init__(self, app: QtWidgets.QApplication) -> None:
        self._app = app
        self._app.setQuitOnLastWindowClosed(False)
        self._app.setStyleSheet(APP_STYLESHEET)

        self._config_manager = ConfigManager()
        self._config: BoltuConfig = self._config_manager.load()
        apply_offline_env(self._config.offline_only)

        self._hardware: HardwareProfile = self._resolve_hw(self._config)
        self._asr, self._translator, self._pipeline = self._build_pipeline(self._config, self._hardware)

        self._signals = _SignalBridge()
        self._clipboard = ClipboardInjector()
        self._recorder = AudioRecorder(
            max_seconds=self._config.max_recording_seconds,
            on_level=self._signals.levels_updated.emit,
            on_auto_stop=self._signals.auto_stop.emit,
        )

        self._active_direction: DirectionMode = self._config.default_direction
        self._active_tone: ToneMode = "general"
        self._active_app_label: str = "Desktop"
        self._busy_translating = False

        self._hud = FloatingHUD()
        self._hud.set_metadata(self._active_direction, self._hardware.badge_text, "Auto")
        self._studio = BoltuStudioWindow(self._config, self._hardware)
        self._tray = BoltuTray()

        self._hotkeys = HotkeyManager(
            hotkey_bn_to_en=self._config.hotkey_bn_to_en,
            hotkey_en_to_bn=self._config.hotkey_en_to_bn,
            trigger_mode=self._config.trigger_mode,
            on_start=lambda d: self._signals.hotkey_start.emit(d),
            on_stop=self._signals.hotkey_stop.emit,
        )

        self._wire_signals()

    @staticmethod
    def _resolve_hw(cfg: BoltuConfig) -> HardwareProfile:
        return resolve_hardware(
            preference=cfg.device_preference,
            compute_override=cfg.compute_type,
            cpu_threads=cfg.cpu_threads,
        )

    @staticmethod
    def _build_pipeline(
        cfg: BoltuConfig,
        hw: HardwareProfile,
    ) -> tuple[FasterWhisperASR, NLLBTranslator, BoltuPipeline]:
        models_dir = Path(cfg.models_dir)
        asr = FasterWhisperASR(
            model_name=cfg.whisper_model,
            hardware=hw,
            models_dir=models_dir,
            offline_only=cfg.offline_only,
        )
        translator = NLLBTranslator(
            repo_id=cfg.nllb_repo,
            hardware=hw,
            models_dir=models_dir,
            offline_only=cfg.offline_only,
        )
        pipeline = BoltuPipeline(
            asr=asr,
            translator=translator,
            backend_label=hw.badge_text,
            bn_to_en_strategy=cfg.bn_to_en_strategy,
        )
        return asr, translator, pipeline

    def _wire_signals(self) -> None:
        self._signals.levels_updated.connect(self._hud.update_levels)
        self._signals.hotkey_start.connect(self.start_dictation)
        self._signals.hotkey_stop.connect(self.stop_and_translate)
        self._signals.auto_stop.connect(self.stop_and_translate)
        self._signals.translation_done.connect(self._on_translation_done)
        self._signals.translation_error.connect(self._on_translation_error)
        self._signals.models_download_done.connect(self._on_models_download_done)

        self._hud.stop_requested.connect(self.stop_and_translate)
        self._hud.direction_toggled.connect(self._toggle_hud_direction)
        self._hud.open_studio_requested.connect(self._show_studio)

        self._studio.dictate_requested.connect(self._studio_dictate_toggle)
        self._studio.stop_requested.connect(self.stop_and_translate)
        self._studio.toggle_hud_requested.connect(self._toggle_hud_visibility)
        self._studio.download_models_requested.connect(self.download_models)
        self._studio.config_saved.connect(self.apply_config)

        self._tray.open_studio.connect(self._show_studio)
        self._tray.toggle_hud.connect(self._toggle_hud_visibility)
        self._tray.dictate_bn_en.connect(lambda: self._studio_dictate_toggle("bn_to_en"))
        self._tray.dictate_en_bn.connect(lambda: self._studio_dictate_toggle("en_to_bn"))
        self._tray.quit_app.connect(self.shutdown)

        self._app.aboutToQuit.connect(self._cleanup)

    def run(self) -> int:
        self._tray.show()
        self._hotkeys.start()
        self._studio.show()
        return self._app.exec()

    def _show_studio(self) -> None:
        self._studio.show()
        self._studio.raise_()
        self._studio.activateWindow()

    def _toggle_hud_visibility(self) -> None:
        if self._hud.isVisible():
            self._hud.hide()
        else:
            self._hud.set_state("ready", "Ready")
            self._hud.show()

    def _toggle_hud_direction(self) -> None:
        if self._recorder.is_recording or self._busy_translating:
            return
        self._active_direction = "en_to_bn" if self._active_direction == "bn_to_en" else "bn_to_en"
        self._hud.set_metadata(self._active_direction, self._hardware.badge_text, self._active_app_label)

    def _studio_dictate_toggle(self, direction: str) -> None:
        if self._recorder.is_recording:
            self.stop_and_translate()
        else:
            self.start_dictation(direction)

    def start_dictation(self, direction: str) -> None:
        if self._recorder.is_recording or self._busy_translating:
            return
        resolved_dir: DirectionMode = "en_to_bn" if direction == "en_to_bn" else "bn_to_en"
        self._active_direction = resolved_dir
        self._active_tone, self._active_app_label = resolve_context_tone(self._config.tone_mode)

        try:
            self._recorder.start()
        except Exception as exc:
            self._on_translation_error(f"Microphone error: {exc}")
            return

        label = "বাংলা → English" if resolved_dir == "bn_to_en" else "English → বাংলা"
        self._hud.set_metadata(resolved_dir, self._hardware.badge_text, self._active_app_label)
        self._hud.set_state("listening", f"Listening ({label})")
        self._studio.set_recording_state(True, f"Listening ({label}) — speak now...")
        self._tray.update_state("listening", f"Boltu — Listening ({label})")

    def stop_and_translate(self) -> None:
        if not self._recorder.is_recording:
            return
        audio = self._recorder.stop()
        self._hotkeys.sync_idle_state()

        if audio.size == 0:
            self._studio.set_recording_state(False, "No speech detected — try speaking closer to the microphone.")
            self._hud.set_state("done", "No speech detected", auto_hide_ms=1800)
            self._tray.update_state("idle", "Boltu — Ready")
            return

        self._busy_translating = True
        self._hud.set_state("translating", "Translating offline...")
        self._studio.set_recording_state(False, "Translating offline in RAM...")
        self._tray.update_state("translating", "Boltu — Translating...")

        direction = self._active_direction
        tone = self._active_tone
        pipeline = self._pipeline

        def _worker() -> None:
            try:
                result = pipeline.process_audio(audio, direction=direction, tone=tone)
                self._signals.translation_done.emit(result)
            except Exception as exc:
                self._signals.translation_error.emit(str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_translation_done(self, result: TranslationResult) -> None:
        self._busy_translating = False
        self._tray.update_state("idle", "Boltu — Ready")

        if not result.translated_text:
            self._studio.set_recording_state(False, "Could not recognize clear speech.")
            self._hud.set_state("done", "No words recognized", auto_hide_ms=1800)
            return

        injected = self._clipboard.inject_text(
            result.translated_text,
            auto_paste=self._config.auto_paste,
            restore_clipboard=self._config.restore_clipboard,
        )
        self._studio.show_translation(
            source=result.source_text,
            output=injected,
            direction=result.direction,
            elapsed_ms=result.elapsed_ms,
        )
        self._studio.set_recording_state(
            False,
            f"Done in {result.elapsed_ms} ms ({'Auto-pasted' if self._config.auto_paste else 'Copied'}).",
        )
        self._hud.set_state("done", injected, auto_hide_ms=2600)

    def _on_translation_error(self, message: str) -> None:
        self._busy_translating = False
        self._hotkeys.sync_idle_state()
        self._tray.update_state("error", f"Boltu Error: {message}")
        self._studio.set_recording_state(False, f"Error: {message}")
        self._hud.set_state("error", message, auto_hide_ms=3500)

    def download_models(self) -> None:
        if self._config.offline_only:
            QtWidgets.QMessageBox.information(
                self._studio,
                "Strict Offline Lock Active",
                "Uncheck 'Strict Offline Lock' in Hardware & Models to download models first.",
            )
            return

        self._studio.set_download_busy(True, "Downloading Whisper & NLLB offline models (this runs once)...")
        asr = self._asr
        translator = self._translator

        def _worker() -> None:
            try:
                asr.load()
                translator.ensure_downloaded()
                self._signals.models_download_done.emit(True, "Models downloaded and ready for 100% offline use!")
            except Exception as exc:
                self._signals.models_download_done.emit(False, f"Download failed: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_models_download_done(self, success: bool, message: str) -> None:
        self._studio.set_download_busy(False)
        self._studio.refresh_model_status()
        if success:
            QtWidgets.QMessageBox.information(self._studio, "Boltu Models Ready", message)
        else:
            QtWidgets.QMessageBox.warning(self._studio, "Model Download Error", message)

    def apply_config(self, updated: BoltuConfig) -> None:
        self._config = updated
        self._config_manager.save(updated)
        apply_offline_env(updated.offline_only)
        self._recorder.set_max_seconds(updated.max_recording_seconds)

        self._hardware = self._resolve_hw(updated)
        self._asr, self._translator, self._pipeline = self._build_pipeline(updated, self._hardware)
        self._studio.set_hardware(self._hardware)
        self._hud.set_metadata(self._active_direction, self._hardware.badge_text, self._active_app_label)
        self._hotkeys.update_config(
            hotkey_bn_to_en=updated.hotkey_bn_to_en,
            hotkey_en_to_bn=updated.hotkey_en_to_bn,
            trigger_mode=updated.trigger_mode,
        )

    def _cleanup(self) -> None:
        self._hotkeys.stop()
        if self._recorder.is_recording:
            self._recorder.stop()
        self._tray.hide()

    def shutdown(self) -> None:
        self._cleanup()
        self._app.quit()


def main() -> int:
    app = QtWidgets.QApplication(sys.argv)
    app.setWindowIcon(load_app_icon())
    controller = BoltuController(app)
    return controller.run()
