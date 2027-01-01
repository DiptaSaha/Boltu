"""Cross-platform PC installation, shortcuts, uninstall registration, and system auto-start."""

from __future__ import annotations

import ctypes
import logging
import os
import plistlib
import shutil
import stat
import sys
import time
import uuid
import zipfile
from collections.abc import Callable
from ctypes import (
    POINTER,
    Structure,
    byref,
    c_int,
    c_long,
    c_size_t,
    c_ubyte,
    c_uint,
    c_ulong,
    c_void_p,
    c_wchar_p,
    cast,
    wintypes,
)
from ctypes.wintypes import DWORD, WORD
from pathlib import Path

from boltu import __app_name__, __author__, __version__
from boltu.core.security import validate_safe_subpath

_LOGGER = logging.getLogger(__name__)

_RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_UNINSTALL_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Boltu"
_REG_VALUE_NAME = "Boltu"


class _GUID(Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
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


def launch_windows_executable(exe_path: Path, arguments: str = "") -> None:
    """Launch a local Windows executable cleanly via ShellExecuteW (no shell=True)."""
    if sys.platform != "win32":
        return
    resolved = exe_path.resolve()
    ctypes.windll.shell32.ShellExecuteW(
        None,
        "open",
        str(resolved),
        arguments or None,
        str(resolved.parent),
        1,
    )


def installed_dir(platform: str | None = None) -> Path:
    """Return per-user install folder on Windows, macOS, or Linux."""
    plat = platform or sys.platform
    if plat == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
        return base / "Programs" / "Boltu"
    if plat == "darwin":
        return Path.home() / "Applications" / "Boltu.app"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data) if xdg_data else (Path.home() / ".local" / "share")
    return base / "boltu" / "app"


def installed_exe_path(platform: str | None = None) -> Path:
    """Return canonical installed executable path for the target OS."""
    plat = platform or sys.platform
    root = installed_dir(plat)
    if plat == "win32":
        return root / "Boltu.exe"
    if plat == "darwin":
        return root / "Contents" / "MacOS" / "Boltu"
    return root / "Boltu"


def start_menu_folder() -> Path:
    """Return Windows Start Menu folder for Boltu shortcuts."""
    app_data = os.environ.get("APPDATA")
    base = Path(app_data) if app_data else (Path.home() / "AppData" / "Roaming")
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Boltu"


def start_menu_shortcut_path() -> Path:
    """Return Windows Start Menu launch shortcut path."""
    return start_menu_folder() / "Boltu.lnk"


def start_menu_uninstall_shortcut_path() -> Path:
    """Return Windows Start Menu uninstall shortcut path."""
    return start_menu_folder() / "Uninstall Boltu.lnk"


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


def _linux_autostart_file() -> Path:
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else (Path.home() / ".config")
    return base / "autostart" / "boltu.desktop"


def _macos_launch_agent_file() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "com.diptasaha.boltu.plist"


def set_windows_autostart(enabled: bool, exe_path: Path | None = None) -> None:
    """Enable or disable Boltu auto-start on system sign-in (Windows, Linux, and macOS)."""
    target = exe_path or installed_exe_path()

    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                command = f'"{target}" --minimized'
                winreg.SetValueEx(key, _REG_VALUE_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, _REG_VALUE_NAME)
                except FileNotFoundError:
                    _LOGGER.debug("Windows autostart registry value already absent.")
        return

    if sys.platform == "darwin":
        plist_path = _macos_launch_agent_file()
        if enabled:
            plist_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "Label": "com.diptasaha.boltu",
                "ProgramArguments": [str(target), "--minimized"],
                "RunAtLoad": True,
                "KeepAlive": False,
            }
            plist_path.write_bytes(plistlib.dumps(payload))
        elif plist_path.exists():
            plist_path.unlink(missing_ok=True)
        return

    desktop_file = _linux_autostart_file()
    if enabled:
        desktop_file.parent.mkdir(parents=True, exist_ok=True)
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Boltu\n"
            "Comment=Bangla <-> English Voice Bridge\n"
            f'Exec="{target}" --minimized\n'
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )
        desktop_file.write_text(content, encoding="utf-8")
    elif desktop_file.exists():
        desktop_file.unlink(missing_ok=True)


def is_windows_autostart_enabled() -> bool:
    """Return True if Boltu is registered for system sign-in auto-start."""
    if sys.platform == "win32":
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

    if sys.platform == "darwin":
        return _macos_launch_agent_file().is_file()

    return _linux_autostart_file().is_file()


def _directory_size_kb(folder: Path) -> int:
    total = 0
    if folder.is_dir():
        for entry in folder.rglob("*"):
            if entry.is_file():
                total += entry.stat().st_size
    return max(1, int(total // 1024))


def register_windows_uninstaller(exe_path: Path) -> None:
    """Register Boltu in Windows Settings -> Apps -> Installed Apps."""
    if sys.platform != "win32":
        return
    import winreg

    size_kb = _directory_size_kb(exe_path.parent)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _UNINSTALL_REG_PATH) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, __app_name__)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, __version__)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, __author__)
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(exe_path))
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(exe_path.parent))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{exe_path}" --uninstall')
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def unregister_windows_uninstaller() -> None:
    """Remove Boltu from Windows Installed Apps registry."""
    if sys.platform != "win32":
        return
    import winreg

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _UNINSTALL_REG_PATH)
    except FileNotFoundError:
        pass


def safe_extract_archive(
    archive_path: Path,
    target_dir: Path,
    on_progress: Callable[[int], None] | None = None,
) -> None:
    """Safely extract a zip payload to target_dir with strict ZipSlip path validation."""
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as zf:
        members = zf.infolist()
        total = max(1, len(members))
        for idx, member in enumerate(members, start=1):
            dest = validate_safe_subpath(target_dir, target_dir / member.filename)
            if member.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src, dest.open("wb") as out:
                    shutil.copyfileobj(src, out)
            if on_progress is not None:
                on_progress(int((idx / total) * 100))


def finalize_installation(
    target_dir: Path,
    create_desktop_shortcut: bool = True,
    enable_autostart: bool = True,
) -> Path:
    """Create shortcuts, Installed Apps registry entry, and startup entry for target_dir."""
    target_exe = target_dir / "Boltu.exe"
    if not target_exe.is_file():
        raise FileNotFoundError(f"Boltu.exe missing inside '{target_dir}'.")

    create_windows_shortcut(
        shortcut_path=start_menu_shortcut_path(),
        target_path=target_exe,
        working_dir=target_dir,
        icon_path=target_exe,
    )
    create_windows_shortcut(
        shortcut_path=start_menu_uninstall_shortcut_path(),
        target_path=target_exe,
        arguments="--uninstall",
        working_dir=target_dir,
        description="Uninstall Boltu from this PC",
        icon_path=target_exe,
    )
    if create_desktop_shortcut:
        create_windows_shortcut(
            shortcut_path=desktop_shortcut_path(),
            target_path=target_exe,
            working_dir=target_dir,
            icon_path=target_exe,
        )

    register_windows_uninstaller(target_exe)
    set_windows_autostart(enable_autostart, target_exe)
    return target_exe


class _PROCESSENTRY32W(Structure):
    _fields_ = [
        ("dwSize", DWORD),
        ("cntUsage", DWORD),
        ("th32ProcessID", DWORD),
        ("th32DefaultHeapID", c_size_t),
        ("th32ModuleID", DWORD),
        ("cntThreads", DWORD),
        ("th32ParentProcessID", DWORD),
        ("pcPriClassBase", c_long),
        ("dwFlags", DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def wait_and_stop_processes_in_dir(target_dir: Path, timeout_seconds: float = 4.0) -> None:
    """Wait for any running process inside ``target_dir`` to exit, terminating stragglers."""
    if sys.platform != "win32":
        return
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return
    kernel32 = windll.kernel32
    kernel32.CreateToolhelp32Snapshot.argtypes = [DWORD, DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, POINTER(_PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, POINTER(_PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [DWORD, wintypes.BOOL, DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, DWORD, c_wchar_p, POINTER(DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, DWORD]
    kernel32.WaitForSingleObject.restype = DWORD
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, c_uint]
    kernel32.TerminateProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    th32cs_snapprocess = 0x00000002
    process_access = 0x1000 | 0x00100000 | 0x0001  # QUERY_LIMITED_INFORMATION | SYNCHRONIZE | TERMINATE
    wait_object_0 = 0x00000000
    invalid_handle = wintypes.HANDLE(-1).value

    norm_target = os.path.normcase(os.path.abspath(str(target_dir)))
    target_prefix = norm_target.rstrip("\\/") + os.sep
    current_pid = os.getpid()

    snap = kernel32.CreateToolhelp32Snapshot(th32cs_snapprocess, 0)
    if not snap or snap == invalid_handle:
        return

    matched_handles: list[int] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        has_entry = bool(kernel32.Process32FirstW(snap, byref(entry)))
        while has_entry:
            pid = int(entry.th32ProcessID)
            if pid not in (0, current_pid):
                handle = kernel32.OpenProcess(process_access, False, pid)
                if handle and handle != invalid_handle:
                    buf = ctypes.create_unicode_buffer(1024)
                    size = DWORD(len(buf))
                    if kernel32.QueryFullProcessImageNameW(handle, 0, buf, byref(size)):
                        norm_exe = os.path.normcase(os.path.abspath(buf.value))
                        if norm_exe.startswith(target_prefix) or norm_exe == norm_target:
                            matched_handles.append(handle)
                        else:
                            kernel32.CloseHandle(handle)
                    else:
                        kernel32.CloseHandle(handle)
            has_entry = bool(kernel32.Process32NextW(snap, byref(entry)))
    finally:
        kernel32.CloseHandle(snap)

    if not matched_handles:
        return

    deadline = time.monotonic() + max(0.2, timeout_seconds)
    try:
        for handle in matched_handles:
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            if remaining_ms > 0:
                kernel32.WaitForSingleObject(handle, remaining_ms)
            if kernel32.WaitForSingleObject(handle, 0) != wait_object_0:
                _LOGGER.info("Force-terminating lingering process inside %s", target_dir)
                kernel32.TerminateProcess(handle, 1)
                kernel32.WaitForSingleObject(handle, 3000)
    finally:
        for handle in matched_handles:
            kernel32.CloseHandle(handle)


def _clear_readonly_and_retry(func: Callable[[str], None], path: str, _exc: BaseException) -> None:
    """Clear read-only file flags on Windows and retry removal."""
    try:
        os.chmod(path, stat.S_IWRITE)
    except OSError as chmod_err:
        _LOGGER.debug("Could not clear read-only flag on %s: %s", path, chmod_err)
    func(path)


def _rmtree_with_retries(path: Path, attempts: int = 8, delay_seconds: float = 0.25) -> None:
    """Delete ``path`` recursively, retrying transient Windows file-lock errors."""
    last_err: OSError | None = None
    for attempt in range(attempts):
        if not path.exists():
            return
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=_clear_readonly_and_retry)
            else:
                shutil.rmtree(path, onerror=_clear_readonly_and_retry)
            return
        except OSError as err:
            last_err = err
            if attempt + 1 < attempts:
                time.sleep(delay_seconds)
    if last_err is not None:
        _LOGGER.warning("Could not fully remove %s (%s)", path, last_err)


def _deploy_staging_to_target(
    staging_dir: Path,
    target_dir: Path,
    replace_fn: Callable[[Path, Path], None] = os.replace,
) -> None:
    """Atomically promote ``staging_dir`` to ``target_dir``, falling back to copytree on WinError 5."""
    if target_dir.exists():
        _rmtree_with_retries(target_dir, attempts=6, delay_seconds=0.25)

    last_err: OSError | None = None
    for attempt in range(6):
        try:
            replace_fn(staging_dir, target_dir)
            return
        except OSError as err:
            last_err = err
            if target_dir.exists():
                _rmtree_with_retries(target_dir, attempts=2, delay_seconds=0.2)
            if attempt + 1 < 6:
                time.sleep(0.3)

    _LOGGER.warning("Direct staging rename failed (%s); falling back to copytree merge.", last_err)
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(staging_dir, target_dir, dirs_exist_ok=True)
    _rmtree_with_retries(staging_dir, attempts=4, delay_seconds=0.2)


def install_from_archive(
    archive_path: Path,
    create_desktop_shortcut: bool = True,
    enable_autostart: bool = True,
    on_progress: Callable[[int], None] | None = None,
) -> Path:
    """Cleanly install or upgrade Boltu in Programs\\Boltu from a packaged zip payload."""
    target_dir = installed_dir()
    staging_dir = target_dir.parent / "Boltu_staging"
    if staging_dir.exists():
        _rmtree_with_retries(staging_dir, attempts=4, delay_seconds=0.2)

    safe_extract_archive(archive_path, staging_dir, on_progress=on_progress)
    wait_and_stop_processes_in_dir(target_dir, timeout_seconds=4.0)
    _deploy_staging_to_target(staging_dir, target_dir)

    return finalize_installation(
        target_dir=target_dir,
        create_desktop_shortcut=create_desktop_shortcut,
        enable_autostart=enable_autostart,
    )


def _schedule_self_delete(target_dir: Path) -> None:
    """Delete installed Programs\\Boltu folder shortly after process exit."""
    if sys.platform != "win32":
        return
    expected = installed_dir().resolve()
    if target_dir.resolve() != expected:
        return
    args = f'/c ping 127.0.0.1 -n 3 > nul & rmdir /s /q "{expected}"'
    ctypes.windll.shell32.ShellExecuteW(None, "open", "cmd.exe", args, None, 0)


def uninstall_from_pc(schedule_running_delete: bool = True) -> None:
    """Remove startup entry, Installed Apps registration, shortcuts, and installed folder."""
    set_windows_autostart(False)
    unregister_windows_uninstaller()

    for lnk in (
        start_menu_shortcut_path(),
        start_menu_uninstall_shortcut_path(),
        desktop_shortcut_path(),
    ):
        try:
            if lnk.exists():
                lnk.unlink()
        except Exception as exc:
            _LOGGER.debug("Failed removing shortcut %s: %s", lnk, exc)

    menu_dir = start_menu_folder()
    try:
        if menu_dir.exists() and not any(menu_dir.iterdir()):
            menu_dir.rmdir()
    except Exception as exc:
        _LOGGER.debug("Failed removing Start Menu folder %s: %s", menu_dir, exc)

    install_root = installed_dir()
    if install_root.exists():
        if is_running_from_installed_location():
            if schedule_running_delete:
                _schedule_self_delete(install_root)
        else:
            shutil.rmtree(install_root, ignore_errors=True)
