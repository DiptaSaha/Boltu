"""Windows PC installation, Start Menu/Desktop shortcuts, and auto-startup manager."""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import sys
import uuid
from ctypes import POINTER, Structure, byref, c_int, c_long, c_ubyte, c_ulong, c_void_p, c_wchar_p, cast
from ctypes.wintypes import DWORD, WORD
from pathlib import Path

_LOGGER = logging.getLogger(__name__)

_RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_REG_VALUE_NAME = "Boltu"


class _GUID(Structure):
    _fields_ = [
        ("Data1", DWORD),
        ("Data2", WORD),
        ("Data3", WORD),
        ("Data4", c_ubyte * 8),
    ]


def _guid_from_str(value: str) -> _GUID:
    return _GUID.from_buffer_copy(uuid.UUID(value).bytes_le)


_CLSID_SHELL_LINK = _guid_from_str("{00021401-0000-0000-C000-000000000046}")
_IID_ISHELL_LINK_W = _guid_from_str("{000214F9-0000-0000-C000-000000000046}")
_IID_IPERSIST_FILE = _guid_from_str("{0000010B-0000-0000-C000-000000000046}")


def is_frozen_exe() -> bool:
    """Return True when running from a PyInstaller-packaged .exe."""
    return bool(getattr(sys, "frozen", False))


def installed_dir() -> Path:
    """Return per-user install folder under LocalAppData\\Programs\\Boltu."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    return base / "Programs" / "Boltu"


def installed_exe_path() -> Path:
    """Return canonical installed executable path."""
    return installed_dir() / "Boltu.exe"


def start_menu_shortcut_path() -> Path:
    """Return Windows Start Menu Programs shortcut path."""
    app_data = os.environ.get("APPDATA")
    base = Path(app_data) if app_data else (Path.home() / "AppData" / "Roaming")
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Boltu.lnk"


def desktop_shortcut_path() -> Path:
    """Return user Desktop shortcut path."""
    return Path.home() / "Desktop" / "Boltu.lnk"


def is_installed_on_pc() -> bool:
    """Check whether Boltu.exe is installed in the standard Programs folder."""
    return installed_exe_path().is_file()


def is_running_from_installed_location() -> bool:
    """Return True if current executable is already running from the install directory."""
    if not is_frozen_exe():
        return False
    try:
        return Path(sys.executable).resolve() == installed_exe_path().resolve()
    except Exception:
        return False


def create_windows_shortcut(
    shortcut_path: Path,
    target_path: Path,
    arguments: str = "",
    working_dir: Path | None = None,
    description: str = "Boltu — Bangla <-> English Voice Bridge",
    icon_path: Path | None = None,
) -> None:
    """Create a Windows .lnk shortcut using native COM IShellLinkW (no subprocesses)."""
    if sys.platform != "win32":
        return

    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    shell_link = c_void_p()
    persist_file = c_void_p()

    hr = ole32.CoCreateInstance(
        byref(_CLSID_SHELL_LINK),
        None,
        1,
        byref(_IID_ISHELL_LINK_W),
        byref(shell_link),
    )
    if hr != 0:
        raise OSError(f"CoCreateInstance IShellLinkW failed: {hr:#x}")

    try:
        vtbl = cast(shell_link, POINTER(POINTER(c_void_p))).contents
        qi = ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(_GUID), POINTER(c_void_p))(vtbl[0])
        release_sl = ctypes.WINFUNCTYPE(c_ulong, c_void_p)(vtbl[2])
        set_desc = ctypes.WINFUNCTYPE(c_long, c_void_p, c_wchar_p)(vtbl[7])
        set_workdir = ctypes.WINFUNCTYPE(c_long, c_void_p, c_wchar_p)(vtbl[9])
        set_args = ctypes.WINFUNCTYPE(c_long, c_void_p, c_wchar_p)(vtbl[11])
        set_icon = ctypes.WINFUNCTYPE(c_long, c_void_p, c_wchar_p, c_int)(vtbl[17])
        set_path = ctypes.WINFUNCTYPE(c_long, c_void_p, c_wchar_p)(vtbl[20])

        set_path(shell_link, str(target_path))
        if arguments:
            set_args(shell_link, arguments)
        if working_dir is not None:
            set_workdir(shell_link, str(working_dir))
        if description:
            set_desc(shell_link, description)
        if icon_path is not None:
            set_icon(shell_link, str(icon_path), 0)

        hr_qi = qi(shell_link, byref(_IID_IPERSIST_FILE), byref(persist_file))
        if hr_qi != 0:
            raise OSError(f"QueryInterface IPersistFile failed: {hr_qi:#x}")

        pf_vtbl = cast(persist_file, POINTER(POINTER(c_void_p))).contents
        release_pf = ctypes.WINFUNCTYPE(c_ulong, c_void_p)(pf_vtbl[2])
        save_pf = ctypes.WINFUNCTYPE(c_long, c_void_p, c_wchar_p, c_int)(pf_vtbl[6])
        try:
            hr_save = save_pf(persist_file, str(shortcut_path), 1)
            if hr_save != 0:
                raise OSError(f"IPersistFile.Save failed: {hr_save:#x}")
        finally:
            release_pf(persist_file)
    finally:
        release_sl(shell_link)


def set_windows_autostart(enabled: bool, exe_path: Path | None = None) -> None:
    """Enable or disable Boltu auto-start on Windows sign-in via HKCU Run."""
    if sys.platform != "win32":
        return
    import winreg

    target = exe_path or installed_exe_path()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            command = f'"{target}" --minimized'
            winreg.SetValueEx(key, _REG_VALUE_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, _REG_VALUE_NAME)
            except FileNotFoundError:
                pass


def is_windows_autostart_enabled() -> bool:
    """Return True if Boltu is registered in HKCU Windows startup."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, _REG_VALUE_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except Exception as exc:
        _LOGGER.debug("Startup registry query failed: %s", exc)
        return False


def install_to_pc(
    create_desktop_shortcut: bool = True,
    enable_autostart: bool = True,
) -> Path:
    """Copy Boltu.exe into Programs\\Boltu, create shortcuts, and register auto-start."""
    if not is_frozen_exe():
        raise RuntimeError("PC installation is only available from the packaged Boltu.exe.")

    source_exe = Path(sys.executable).resolve()
    target_dir = installed_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    target_exe = installed_exe_path()

    if source_exe != target_exe.resolve():
        tmp_exe = target_dir / "Boltu.exe.tmp"
        shutil.copy2(source_exe, tmp_exe)
        os.replace(tmp_exe, target_exe)

    create_windows_shortcut(
        shortcut_path=start_menu_shortcut_path(),
        target_path=target_exe,
        working_dir=target_dir,
        icon_path=target_exe,
    )
    if create_desktop_shortcut:
        create_windows_shortcut(
            shortcut_path=desktop_shortcut_path(),
            target_path=target_exe,
            working_dir=target_dir,
            icon_path=target_exe,
        )

    set_windows_autostart(enable_autostart, target_exe)
    return target_exe


def uninstall_from_pc() -> None:
    """Remove startup entry, shortcuts, and installed executable when unlocked."""
    set_windows_autostart(False)
    for lnk in (start_menu_shortcut_path(), desktop_shortcut_path()):
        try:
            if lnk.exists():
                lnk.unlink()
        except Exception as exc:
            _LOGGER.debug("Failed removing shortcut %s: %s", lnk, exc)

    exe = installed_exe_path()
    if exe.exists() and not is_running_from_installed_location():
        try:
            exe.unlink()
            if installed_dir().exists() and not any(installed_dir().iterdir()):
                installed_dir().rmdir()
        except Exception as exc:
            _LOGGER.debug("Failed removing installed exe %s: %s", exe, exc)
