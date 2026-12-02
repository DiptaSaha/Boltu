"""Tests for ZipSlip-safe archive extraction, installer paths, and single-instance IPC."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from boltu.system.installer import safe_extract_archive
from boltu.system.single_instance import SingleInstanceServer


def test_safe_extract_archive_blocks_zipslip(tmp_path: Path) -> None:
    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../outside.txt", "pwned")

    dest = tmp_path / "out"
    with pytest.raises(ValueError, match="Unsafe path"):
        safe_extract_archive(bad_zip, dest)


def test_safe_extract_archive_extracts_valid_files(tmp_path: Path) -> None:
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("Boltu.exe", "binary")
        zf.writestr("_internal/readme.txt", "ok")

    dest = tmp_path / "app"
    progress_seen: list[int] = []
    safe_extract_archive(good_zip, dest, on_progress=progress_seen.append)
    assert (dest / "Boltu.exe").is_file()
    assert (dest / "_internal" / "readme.txt").read_text(encoding="utf-8") == "ok"
    assert progress_seen[-1] == 100


def test_single_instance_prevents_duplicate_server() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert app is not None

    s1 = SingleInstanceServer(
        on_show=lambda: None,
        on_quit=lambda: None,
        mutex_name="Local\\BoltuTestUnitMutex",
        ipc_name="BoltuTestUnitIPC",
    )
    s2 = SingleInstanceServer(
        on_show=lambda: None,
        on_quit=lambda: None,
        mutex_name="Local\\BoltuTestUnitMutex",
        ipc_name="BoltuTestUnitIPC",
    )
    assert s1.acquire() is True
    try:
        assert s2.acquire() is False
    finally:
        s1.release()
