"""Main desktop application orchestrator for Boltu."""

from __future__ import annotations

import ctypes
import sys
import threading
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from boltu.audio.recorder import AudioRecorder
from boltu.core.config import (
    DIRECTION_LABELS,
    DIRECTION_ORDER,
    DIRECTION_SHORT_LABELS,
    BoltuConfig,
    ConfigManager,
    DirectionMode,
    ToneMode,
)
from boltu.core.device import HardwareProfile, resolve_hardware
from boltu.core.security import apply_offline_env
from boltu.engines.base import ASREngine, TranslationResult, TranslatorEngine
from boltu.engines.google_engine import GoogleSpeechASR, GoogleTextTranslator
from boltu.engines.nllb_translator import NLLBTranslator
from boltu.engines.pipeline import BoltuPipeline
from boltu.engines.whisper_asr import FasterWhisperASR
from boltu.system.clipboard import ClipboardInjector
from boltu.system.hotkeys import HotkeyManager
from boltu.system.installer import (
    install_to_pc,
    installed_exe_path,
    is_frozen_exe,
    is_installed_on_pc,
    is_running_from_installed_location,
    set_windows_autostart,
    uninstall_from_pc,
)
from boltu.system.window_context import resolve_context_tone
from boltu.ui.assets import load_app_icon
from boltu.ui.dashboard import BoltuStudioWindow
from boltu.ui.floating_hud import FloatingHUD
from boltu.ui.theme import APP_STYLESHEET
from boltu.ui.tray import BoltuTray


class _SignalBridge(QtCore.QObject):
    """Thread-safe signal bridge from background workers to Qt main thread."""

    levels_updated = QtCore.Signal(list)
    hotkey_start = QtCore.Signal()
    hotkey_stop = QtCore.Signal()
    hotkey_switch_mode = QtCore.Signal()
    auto_stop = QtCore.Signal()
    translation_done = QtCore.Signal(object)
    translation_error = QtCore.Signal(str)
    models_download_done = QtCore.Signal(bool, str)


class BoltuController:
    """Coordinates audio, Google/Offline engines, Push-to-Talk hotkeys, clipboard, and UI."""

    def __init__(self, app: QtWidgets.QApplication, start_minimized: bool = False) -> None:
        self._app = app
        self._start_minimized = start_minimized
        self._app.setQuitOnLastWindowClosed(False)
        self._app.setStyleSheet(APP_STYLESHEET)

        self._config_manager = ConfigManager()
        self._config: BoltuConfig = self._config_manager.load()
        apply_offline_env(self._config.offline_only and self._config.engine_mode == "offline_local")

        self._hardware: HardwareProfile = self._resolve_hw(self._config)
        self._offline_asr, self._offline_translator, self._pipeline = self._build_pipeline(
            self._config, self._hardware
        )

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
        self._hud.set_always_visible(self._config.always_show_hud)
        self._hud.set_saved_position(self._config.hud_x, self._config.hud_y)
        self._hud.set_metadata(
            self._active_direction, self._engine_badge_name(self._config, self._hardware), "Desktop"
        )
        self._studio = BoltuStudioWindow(self._config, self._hardware)
        self._studio.refresh_pc_status()
        self._tray = BoltuTray()

        self._hotkeys = HotkeyManager(
            hotkey_primary=self._config.hotkey_primary,
            hotkey_switch_mode=self._config.hotkey_switch_mode,
            trigger_mode=self._config.trigger_mode,
            suppress_primary=self._config.suppress_primary_key,
            on_start=self._signals.hotkey_start.emit,
            on_stop=self._signals.hotkey_stop.emit,
            on_switch_mode=self._signals.hotkey_switch_mode.emit,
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
    def _engine_badge_name(cfg: BoltuConfig, hw: HardwareProfile) -> str:
        if cfg.engine_mode == "online_google":
            return "Google"
        return hw.badge_text

    @staticmethod
    def _build_pipeline(
        cfg: BoltuConfig,
        hw: HardwareProfile,
    ) -> tuple[FasterWhisperASR, NLLBTranslator, BoltuPipeline]:
        models_dir = Path(cfg.models_dir)
        offline_asr = FasterWhisperASR(
            model_name=cfg.whisper_model,
            hardware=hw,
            models_dir=models_dir,
            offline_only=cfg.offline_only,
        )
        offline_translator = NLLBTranslator(
            repo_id=cfg.nllb_repo,
            hardware=hw,
            models_dir=models_dir,
            offline_only=cfg.offline_only,
        )

        if cfg.engine_mode == "online_google":
            asr: ASREngine = GoogleSpeechASR()
            translator: TranslatorEngine = GoogleTextTranslator()
            pipeline = BoltuPipeline(
                asr=asr,
                translator=translator,
                backend_label="Google (Online)",
                bn_to_en_strategy=cfg.bn_to_en_strategy,
                prefer_translator_for_bn_en=True,
            )
        else:
            pipeline = BoltuPipeline(
                asr=offline_asr,
                translator=offline_translator,
                backend_label=hw.badge_text,
                bn_to_en_strategy=cfg.bn_to_en_strategy,
                prefer_translator_for_bn_en=False,
            )
        return offline_asr, offline_translator, pipeline

    def _wire_signals(self) -> None:
        self._signals.levels_updated.connect(self._hud.update_levels)
        self._signals.hotkey_start.connect(self._start_active_dictation)
        self._signals.hotkey_stop.connect(self.stop_and_translate)
        self._signals.hotkey_switch_mode.connect(self._cycle_direction)
        self._signals.auto_stop.connect(self.stop_and_translate)
        self._signals.translation_done.connect(self._on_translation_done)
        self._signals.translation_error.connect(self._on_translation_error)
        self._signals.models_download_done.connect(self._on_models_download_done)

        self._hud.stop_requested.connect(self.stop_and_translate)
        self._hud.mic_toggle_requested.connect(lambda: self._studio_dictate_toggle(self._active_direction))
        self._hud.direction_toggled.connect(self._cycle_direction)
        self._hud.open_studio_requested.connect(self._show_studio)
        self._hud.position_changed.connect(self._save_hud_position)

        self._studio.direction_changed.connect(self._set_direction)
        self._studio.dictate_requested.connect(self._studio_dictate_toggle)
        self._studio.stop_requested.connect(self.stop_and_translate)
        self._studio.toggle_hud_requested.connect(self._toggle_hud_visibility)
        self._studio.download_models_requested.connect(self.download_models)
        self._studio.install_pc_requested.connect(self._handle_install_to_pc)
        self._studio.uninstall_pc_requested.connect(self._handle_uninstall_from_pc)
        self._studio.reset_hud_pos_requested.connect(self._reset_hud_position)
        self._studio.config_saved.connect(self.apply_config)

        self._tray.open_studio.connect(self._show_studio)
        self._tray.toggle_hud.connect(self._toggle_hud_visibility)
        self._tray.select_direction.connect(self._set_direction)
        self._tray.quit_app.connect(self.shutdown)

        self._app.aboutToQuit.connect(self._cleanup)

    def run(self) -> int:
        self._tray.show()
        self._hotkeys.start()
        if not self._start_minimized:
            self._studio.show()
        if self._config.always_show_hud:
            self._hud.set_state("ready", "Ready")

        if (
            not self._start_minimized
            and is_frozen_exe()
            and not is_running_from_installed_location()
            and not self._config.prompted_pc_install
        ):
            QtCore.QTimer.singleShot(550, self._prompt_install_on_pc)
        return self._app.exec()

    def _save_hud_position(self, x: int, y: int) -> None:
        self._config = self._config.model_copy(update={"hud_x": x, "hud_y": y})
        self._config_manager.save(self._config)

    def _reset_hud_position(self) -> None:
        self._hud.set_saved_position(None, None)
        self._config = self._config.model_copy(update={"hud_x": None, "hud_y": None})
        self._config_manager.save(self._config)

    def _prompt_install_on_pc(self) -> None:
        verb = "Update" if is_installed_on_pc() else "Install"
        answer = QtWidgets.QMessageBox.question(
            self._studio,
            f"{verb} Boltu on this PC?",
            "Boltu is running from a temporary/Downloads folder.\n\n"
            f"Would you like to {verb.lower()} Boltu permanently on your PC "
            "(Start Menu + Desktop shortcut + auto-start quietly on Windows login) "
            "so you don't have to launch it manually each time?",
        )
        self._config = self._config.model_copy(update={"prompted_pc_install": True})
        self._config_manager.save(self._config)
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            self._handle_install_to_pc()

    def _handle_install_to_pc(self) -> None:
        if not is_frozen_exe():
            QtWidgets.QMessageBox.information(
                self._studio,
                "Source Mode",
                "PC installation is available when running the packaged Boltu.exe.",
            )
            return
        try:
            target_exe = install_to_pc(
                create_desktop_shortcut=True,
                enable_autostart=self._config.auto_start_windows,
            )
            self._studio.refresh_pc_status()
            if not is_running_from_installed_location():
                launch = QtWidgets.QMessageBox.question(
                    self._studio,
                    "Boltu Installed!",
                    f"Boltu is now installed at:\n{target_exe}\n\n"
                    "Start Menu & Desktop shortcuts are ready. Launch the installed copy now?",
                )
                if launch == QtWidgets.QMessageBox.StandardButton.Yes:
                    if sys.platform == "win32":
                        ctypes.windll.shell32.ShellExecuteW(
                            None, "open", str(target_exe), None, str(target_exe.parent), 1
                        )
                    self.shutdown()
            else:
                QtWidgets.QMessageBox.information(
                    self._studio,
                    "Boltu Updated",
                    f"Installed copy verified at:\n{target_exe}",
                )
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self._studio, "Install Error", str(exc))

    def _handle_uninstall_from_pc(self) -> None:
        try:
            uninstall_from_pc()
            self._studio.refresh_pc_status()
            QtWidgets.QMessageBox.information(
                self._studio,
                "Boltu Uninstalled",
                "Start Menu/Desktop shortcuts and Windows auto-start have been removed.",
            )
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self._studio, "Uninstall Error", str(exc))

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

    def _set_direction(self, direction: str) -> None:
        if self._recorder.is_recording or self._busy_translating:
            return
        if direction in DIRECTION_ORDER:
            self._active_direction = direction  # type: ignore[assignment]
            self._studio.set_active_direction(self._active_direction)
            self._hud.set_metadata(
                self._active_direction,
                self._engine_badge_name(self._config, self._hardware),
                self._active_app_label,
            )

    def _cycle_direction(self) -> None:
        if self._recorder.is_recording or self._busy_translating:
            return
        idx = DIRECTION_ORDER.index(self._active_direction)
        next_mode = DIRECTION_ORDER[(idx + 1) % len(DIRECTION_ORDER)]
        self._set_direction(next_mode)
        self._hud.set_state("done", f"Mode: {DIRECTION_LABELS[next_mode]}", auto_hide_ms=1300)

    def _studio_dictate_toggle(self, direction: str) -> None:
        if self._recorder.is_recording:
            self.stop_and_translate()
        else:
            if direction in DIRECTION_ORDER:
                self._active_direction = direction  # type: ignore[assignment]
            self._start_active_dictation()

    def _start_active_dictation(self) -> None:
        if self._recorder.is_recording or self._busy_translating:
            return
        self._active_tone, self._active_app_label = resolve_context_tone(self._config.tone_mode)

        try:
            self._recorder.start()
        except Exception as exc:
            self._on_translation_error(f"Microphone error: {exc}")
            return

        label = DIRECTION_LABELS[self._active_direction]
        self._hud.set_metadata(
            self._active_direction,
            self._engine_badge_name(self._config, self._hardware),
            self._active_app_label,
        )
        self._hud.set_state("listening", f"Listening ({label})")
        self._studio.set_recording_state(True, f"Listening ({label}) — release key or click Stop when done...")
        self._tray.update_state("listening", f"Boltu — Listening ({DIRECTION_SHORT_LABELS[self._active_direction]})")

    def stop_and_translate(self) -> None:
        if not self._recorder.is_recording:
            return
        audio = self._recorder.stop()
        self._hotkeys.sync_idle_state()

        if audio.size == 0:
            self._studio.set_recording_state(False, "No clear speech detected — hold the key slightly longer.")
            self._hud.set_state("done", "No speech detected", auto_hide_ms=1600)
            self._tray.update_state("idle", "Boltu — Ready")
            return

        self._busy_translating = True
        self._hud.set_state("translating", "Processing...")
        self._studio.set_recording_state(False, "Processing speech & translation...")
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
            self._studio.set_recording_state(False, "Could not recognize speech — try speaking clearly.")
            self._hud.set_state("done", "No words recognized", auto_hide_ms=1600)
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
        self._hud.set_state("done", injected, auto_hide_ms=2200)

    def _on_translation_error(self, message: str) -> None:
        self._busy_translating = False
        self._hotkeys.sync_idle_state()
        self._tray.update_state("error", f"Boltu Error: {message}")
        self._studio.set_recording_state(False, f"Error: {message}")
        self._hud.set_state("error", message, auto_hide_ms=3200)

    def download_models(self) -> None:
        if self._config.offline_only:
            QtWidgets.QMessageBox.information(
                self._studio,
                "Strict Offline Lock Active",
                "Uncheck 'Strict Offline Lock' and click Save before downloading offline models.",
            )
            return

        self._studio.set_download_busy(True, "Downloading Whisper & NLLB offline models (one-time)...")
        asr = self._offline_asr
        translator = self._offline_translator

        def _worker() -> None:
            try:
                asr.load()
                translator.ensure_downloaded()
                self._signals.models_download_done.emit(True, "Offline models downloaded and ready!")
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
        if is_installed_on_pc():
            set_windows_autostart(updated.auto_start_windows, installed_exe_path())
        apply_offline_env(updated.offline_only and updated.engine_mode == "offline_local")
        self._recorder.set_max_seconds(updated.max_recording_seconds)

        self._hardware = self._resolve_hw(updated)
        self._offline_asr, self._offline_translator, self._pipeline = self._build_pipeline(
            updated, self._hardware
        )
        self._studio.set_hardware(self._hardware)
        self._hud.set_always_visible(updated.always_show_hud)
        self._hud.set_metadata(
            self._active_direction,
            self._engine_badge_name(updated, self._hardware),
            self._active_app_label,
        )
        self._hotkeys.update_config(
            hotkey_primary=updated.hotkey_primary,
            hotkey_switch_mode=updated.hotkey_switch_mode,
            trigger_mode=updated.trigger_mode,
            suppress_primary=updated.suppress_primary_key,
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
    start_minimized = "--minimized" in sys.argv[1:]
    app = QtWidgets.QApplication(sys.argv)
    app.setWindowIcon(load_app_icon())
    controller = BoltuController(app, start_minimized=start_minimized)
    return controller.run()
