"""Dedicated Windows Setup Wizard for Boltu (BoltuSetup.exe)."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from boltu import __author__, __version__
from boltu.system.installer import install_from_archive, installed_dir
from boltu.system.single_instance import stop_existing_instance
from boltu.ui.assets import load_app_icon, load_logo_pixmap
from boltu.ui.theme import APP_STYLESHEET


def _payload_archive_path() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "payload" / "Boltu.zip"
        if candidate.is_file():
            return candidate
    return Path(__file__).resolve().parent.parent.parent / "dist" / "Boltu.zip"


class _InstallWorker(QtCore.QThread):
    progress = QtCore.Signal(int)
    finished_ok = QtCore.Signal(str)
    failed = QtCore.Signal(str)

    def __init__(self, archive: Path, desktop_shortcut: bool, autostart: bool) -> None:
        super().__init__()
        self._archive = archive
        self._desktop = desktop_shortcut
        self._autostart = autostart

    def run(self) -> None:
        try:
            stop_existing_instance(wait_seconds=3.0)
            exe_path = install_from_archive(
                archive_path=self._archive,
                create_desktop_shortcut=self._desktop,
                enable_autostart=self._autostart,
                on_progress=self.progress.emit,
            )
            self.finished_ok.emit(str(exe_path))
        except Exception as exc:
            self.failed.emit(str(exc))


class BoltuSetupWizard(QtWidgets.QDialog):
    """Sleek dark installer wizard that installs or updates Boltu cleanly into LocalAppData."""

    def __init__(self, auto_update: bool = False) -> None:
        super().__init__()
        self._auto_update = auto_update
        self._installed_exe: Path | None = None
        self._worker: _InstallWorker | None = None

        self.setWindowTitle(f"Boltu {'Updater' if auto_update else 'Setup'} — v{__version__}")
        self.setWindowIcon(load_app_icon())
        self.setFixedSize(490, 380)
        self.setObjectName("MainCanvas")

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 22)
        root.setSpacing(16)

        # Header
        hdr = QtWidgets.QHBoxLayout()
        hdr.setSpacing(14)
        logo = QtWidgets.QLabel()
        pix = load_logo_pixmap(48)
        if not pix.isNull():
            logo.setPixmap(pix)
            hdr.addWidget(logo)

        title_col = QtWidgets.QVBoxLayout()
        title_col.setSpacing(2)
        title = QtWidgets.QLabel(
            f"{'Updating' if auto_update else 'Install'} Boltu v{__version__}",
            objectName="PageTitle",
        )
        sub = QtWidgets.QLabel(f"Bangla ↔ English Voice Bridge • by {__author__}", objectName="MutedLabel")
        title_col.addWidget(title)
        title_col.addWidget(sub)
        hdr.addLayout(title_col)
        hdr.addStretch()
        root.addLayout(hdr)

        # Body card
        card = QtWidgets.QFrame(objectName="Card")
        card_lay = QtWidgets.QVBoxLayout(card)
        card_lay.setContentsMargins(18, 16, 18, 16)
        card_lay.setSpacing(12)

        dest_lbl = QtWidgets.QLabel(f"Install Location:\n{installed_dir()}", objectName="MutedLabel")
        dest_lbl.setWordWrap(True)
        card_lay.addWidget(dest_lbl)

        self._desktop_chk = QtWidgets.QCheckBox("Create Desktop shortcut")
        self._desktop_chk.setChecked(True)
        self._autostart_chk = QtWidgets.QCheckBox("Start Boltu automatically on Windows login (minimized)")
        self._autostart_chk.setChecked(True)
        card_lay.addWidget(self._desktop_chk)
        card_lay.addWidget(self._autostart_chk)

        self._status_lbl = QtWidgets.QLabel("Ready to install. Includes Windows Settings uninstaller.", objectName="MutedLabel")
        self._progress = QtWidgets.QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setVisible(False)
        self._progress.setTextVisible(True)
        self._progress.setStyleSheet(
            "QProgressBar { background:#121216; border:1px solid #2C2C35; border-radius:6px; height:18px; text-align:center; color:#FAFAFA; }"
            "QProgressBar::chunk { background:#7B5CFF; border-radius:5px; }"
        )
        card_lay.addWidget(self._status_lbl)
        card_lay.addWidget(self._progress)
        root.addWidget(card, stretch=1)

        # Footer buttons
        btns = QtWidgets.QHBoxLayout()
        btns.addStretch()
        self._cancel_btn = QtWidgets.QPushButton("Cancel")
        self._cancel_btn.clicked.connect(self.reject)
        self._install_btn = QtWidgets.QPushButton("Install Boltu", objectName="PrimaryAction")
        self._install_btn.clicked.connect(self._start_install)
        self._launch_btn = QtWidgets.QPushButton("Finish && Launch Boltu", objectName="PrimaryAction")
        self._launch_btn.setVisible(False)
        self._launch_btn.clicked.connect(self._launch_and_close)
        btns.addWidget(self._cancel_btn)
        btns.addWidget(self._install_btn)
        btns.addWidget(self._launch_btn)
        root.addLayout(btns)

        if self._auto_update:
            QtCore.QTimer.singleShot(250, self._start_install)

    def _start_install(self) -> None:
        archive = _payload_archive_path()
        if not archive.is_file():
            QtWidgets.QMessageBox.critical(self, "Setup Error", f"Installer payload not found:\n{archive}")
            return

        self._install_btn.setEnabled(False)
        self._cancel_btn.setEnabled(False)
        self._desktop_chk.setEnabled(False)
        self._autostart_chk.setEnabled(False)
        self._progress.setVisible(True)
        self._status_lbl.setText("Installing files, shortcuts, and Windows uninstaller...")

        self._worker = _InstallWorker(
            archive=archive,
            desktop_shortcut=self._desktop_chk.isChecked(),
            autostart=self._autostart_chk.isChecked(),
        )
        self._worker.progress.connect(self._progress.setValue)
        self._worker.finished_ok.connect(self._on_install_done)
        self._worker.failed.connect(self._on_install_failed)
        self._worker.start()

    def _on_install_done(self, exe_path_str: str) -> None:
        self._installed_exe = Path(exe_path_str)
        self._progress.setValue(100)
        self._status_lbl.setText("✓ Installation complete! Boltu is ready.")
        self._install_btn.setVisible(False)
        self._cancel_btn.setText("Close")
        self._cancel_btn.setEnabled(True)
        self._launch_btn.setVisible(True)
        if self._auto_update:
            self._status_lbl.setText("✓ Update installed! Relaunching Boltu...")
            QtCore.QTimer.singleShot(500, self._launch_and_close)

    def _on_install_failed(self, err: str) -> None:
        self._install_btn.setEnabled(True)
        self._cancel_btn.setEnabled(True)
        self._desktop_chk.setEnabled(True)
        self._autostart_chk.setEnabled(True)
        self._status_lbl.setText(f"Failed: {err}")
        QtWidgets.QMessageBox.warning(self, "Install Failed", err)

    def _launch_and_close(self) -> None:
        if self._installed_exe is not None and self._installed_exe.is_file() and sys.platform == "win32":
            ctypes.windll.shell32.ShellExecuteW(
                None,
                "open",
                str(self._installed_exe),
                None,
                str(self._installed_exe.parent),
                1,
            )
        self.accept()


def main() -> int:
    auto_update = "--auto-update" in sys.argv[1:]
    app = QtWidgets.QApplication(sys.argv)
    app.setStyleSheet(APP_STYLESHEET)
    app.setWindowIcon(load_app_icon())
    wizard = BoltuSetupWizard(auto_update=auto_update)
    wizard.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
