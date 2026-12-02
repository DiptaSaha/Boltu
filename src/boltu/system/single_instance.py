"""Single-instance guard combining Windows Named Mutex with Qt QLocalServer IPC."""

from __future__ import annotations

import ctypes
import sys
import time
from collections.abc import Callable

from PySide6 import QtCore, QtNetwork

_IPC_SERVER_NAME = "BoltuDesktopVoiceBridgeIPC"
_WIN32_MUTEX_NAME = "Local\\BoltuDesktopVoiceBridgeMutex"
_ERROR_ALREADY_EXISTS = 183


def send_instance_command(command: str, timeout_ms: int = 800) -> bool:
    """Send a control command ('SHOW' or 'QUIT') to an already-running Boltu instance."""
    socket = QtNetwork.QLocalSocket()
    socket.connectToServer(_IPC_SERVER_NAME)
    if not socket.waitForConnected(timeout_ms):
        return False
    try:
        socket.write(command.encode("utf-8"))
        socket.flush()
        socket.waitForBytesWritten(300)
        return True
    finally:
        socket.disconnectFromServer()


def stop_existing_instance(wait_seconds: float = 3.0) -> None:
    """Ask any running Boltu instance to exit cleanly and wait until IPC clears."""
    if not send_instance_command("QUIT"):
        return
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        probe = QtNetwork.QLocalSocket()
        probe.connectToServer(_IPC_SERVER_NAME)
        if not probe.waitForConnected(150):
            return
        probe.disconnectFromServer()
        time.sleep(0.15)


class SingleInstanceServer(QtCore.QObject):
    """Enforces one active Boltu process using a kernel mutex + IPC listener."""

    def __init__(
        self,
        on_show: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        mutex_name: str = _WIN32_MUTEX_NAME,
        ipc_name: str = _IPC_SERVER_NAME,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_show = on_show
        self._on_quit = on_quit
        self._mutex_name = mutex_name
        self._ipc_name = ipc_name
        self._mutex_handle: int | None = None
        self._server = QtNetwork.QLocalServer(self)
        self._server.newConnection.connect(self._handle_connection)

    def set_callbacks(self, on_show: Callable[[], None], on_quit: Callable[[], None]) -> None:
        """Bind controller callbacks once the UI has been constructed."""
        self._on_show = on_show
        self._on_quit = on_quit

    def acquire(self) -> bool:
        """Acquire kernel mutex and start IPC server; returns False if already running."""
        if sys.platform == "win32":
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            handle = kernel32.CreateMutexW(None, False, self._mutex_name)
            err = ctypes.get_last_error()
            if not handle:
                return False
            if err == _ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                return False
            self._mutex_handle = int(handle)
        else:
            if send_instance_command("PING", timeout_ms=250):
                return False

        QtNetwork.QLocalServer.removeServer(self._ipc_name)
        return self._server.listen(self._ipc_name)

    def release(self) -> None:
        try:
            self._server.close()
        finally:
            QtNetwork.QLocalServer.removeServer(self._ipc_name)
            if sys.platform == "win32" and self._mutex_handle is not None:
                ctypes.windll.kernel32.CloseHandle(self._mutex_handle)
                self._mutex_handle = None

    def _handle_connection(self) -> None:
        while self._server.hasPendingConnections():
            client = self._server.nextPendingConnection()
            if client is None:
                continue
            if client.waitForReadyRead(300):
                cmd = bytes(client.readAll()).decode("utf-8", errors="ignore").strip().upper()
                if cmd == "SHOW" and self._on_show is not None:
                    self._on_show()
                elif cmd == "QUIT" and self._on_quit is not None:
                    self._on_quit()
            client.disconnectFromServer()
            client.deleteLater()
