"""Cross-platform behavior tests for Windows, Linux, and macOS."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pynput.keyboard import Key
from PySide6 import QtCore

from boltu.core.config import default_app_data_dir
from boltu.system.clipboard import paste_modifier_key
from boltu.system.installer import installed_dir, installed_exe_path
from boltu.system.updater import (
    ALLOWED_RELEASE_PREFIX,
    INSTALLER_ASSET_NAME,
    LINUX_ASSET_NAME,
    MACOS_ASSET_NAME,
    ReleaseInfo,
    check_for_update,
    platform_installer_asset_name,
)
from boltu.ui.hotkey_recorder import qt_key_to_boltu_token


def test_cross_platform_paths_and_paste_keys() -> None:
    assert paste_modifier_key("win32") == Key.ctrl
    assert paste_modifier_key("linux") == Key.ctrl
    assert paste_modifier_key("darwin") == Key.cmd

    assert default_app_data_dir("win32").name == "Boltu"
    assert default_app_data_dir("darwin").parts[-2:] == ("Application Support", "Boltu")
    assert default_app_data_dir("linux").name == "boltu"

    assert installed_exe_path("win32").name == "Boltu.exe"
    assert installed_dir("darwin").name == "Boltu.app"
    assert installed_exe_path("darwin").parts[-3:] == ("Contents", "MacOS", "Boltu")
    assert installed_exe_path("linux").name == "Boltu"


def test_cross_platform_updater_asset_selection() -> None:
    assert platform_installer_asset_name("win32") == INSTALLER_ASSET_NAME
    assert platform_installer_asset_name("linux") == LINUX_ASSET_NAME
    assert platform_installer_asset_name("darwin") == MACOS_ASSET_NAME

    payload = {
        "tag_name": "v0.4.0",
        "body": "Cross-platform release",
        "html_url": "https://github.com/DiptaSaha/Boltu/releases/tag/v0.4.0",
        "assets": [
            {"name": INSTALLER_ASSET_NAME, "browser_download_url": f"{ALLOWED_RELEASE_PREFIX}v0.4.0/{INSTALLER_ASSET_NAME}"},
            {"name": LINUX_ASSET_NAME, "browser_download_url": f"{ALLOWED_RELEASE_PREFIX}v0.4.0/{LINUX_ASSET_NAME}"},
            {"name": MACOS_ASSET_NAME, "browser_download_url": f"{ALLOWED_RELEASE_PREFIX}v0.4.0/{MACOS_ASSET_NAME}"},
            {"name": "SHA256SUMS.txt", "browser_download_url": f"{ALLOWED_RELEASE_PREFIX}v0.4.0/SHA256SUMS.txt"},
        ],
    }

    class _FakeResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return payload

    class _FakeSession:
        def get(self, *_args: object, **_kwargs: object) -> _FakeResp:
            return _FakeResp()

    for plat, expected_name in (
        ("win32", INSTALLER_ASSET_NAME),
        ("linux", LINUX_ASSET_NAME),
        ("darwin", MACOS_ASSET_NAME),
    ):
        rel = check_for_update(current_version="0.3.3", session=_FakeSession(), platform=plat)  # type: ignore[arg-type]
        assert isinstance(rel, ReleaseInfo)
        assert rel.setup_asset_name == expected_name
        assert rel.setup_asset_url.endswith(expected_name)


def test_macos_and_linux_hotkey_recorder_mappings() -> None:
    # macOS Right Option (0x3D) and Right Control (0x3E)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Alt), 0x3D, 0) == ("<alt_r>", True)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Control), 0x3E, 0) == ("<ctrl_r>", True)
    # Linux X11 Alt_R (0xFFEA) and Control_R (0xFFE4)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Alt), 0xFFEA, 0) == ("<alt_r>", True)
    assert qt_key_to_boltu_token(int(QtCore.Qt.Key.Key_Control), 0xFFE4, 0) == ("<ctrl_r>", True)
