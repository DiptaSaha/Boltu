"""Secure GitHub Releases auto-updater with URL allowlisting and SHA-256 verification."""

from __future__ import annotations

import hashlib
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests

from boltu import __version__
from boltu.core.security import validate_safe_subpath
from boltu.system.installer import launch_windows_executable

GITHUB_OWNER = "DiptaSaha"
GITHUB_REPO = "Boltu"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
ALLOWED_RELEASE_PREFIX = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/"

INSTALLER_ASSET_NAME = "BoltuSetup.exe"
LINUX_ASSET_NAME = "Boltu-Linux-x86_64.tar.gz"
MACOS_ASSET_NAME = "Boltu-macOS.dmg"
CHECKSUMS_ASSET_NAME = "SHA256SUMS.txt"
MAX_DOWNLOAD_BYTES = 500 * 1024 * 1024  # 500 MB safety cap


def platform_installer_asset_name(platform: str | None = None) -> str:
    """Return the official GitHub Release asset filename for the current operating system."""
    plat = platform or sys.platform
    if plat == "win32":
        return INSTALLER_ASSET_NAME
    if plat == "darwin":
        return MACOS_ASSET_NAME
    return LINUX_ASSET_NAME

_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)")
_SHA256_LINE_RE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+)$")


@dataclass(frozen=True)
class ReleaseInfo:
    """Verified metadata for an available GitHub Release."""

    version: str
    tag_name: str
    release_notes: str
    html_url: str
    setup_asset_url: str
    setup_asset_name: str
    checksums_url: str | None = None


def parse_semver(version_str: str) -> tuple[int, int, int]:
    """Parse a semantic version string like 'v0.3.0' or '0.3.0' into (major, minor, patch)."""
    match = _SEMVER_RE.match(version_str.strip())
    if not match:
        raise ValueError(f"Invalid semantic version string: '{version_str}'.")
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def is_newer_version(latest: str, current: str = __version__) -> bool:
    """Return True if `latest` is strictly greater than `current`."""
    return parse_semver(latest) > parse_semver(current)


def validate_release_url(url: str) -> str:
    """Ensure a download URL points strictly to the official Boltu GitHub Releases path."""
    cleaned = url.strip()
    if not cleaned.startswith(ALLOWED_RELEASE_PREFIX):
        raise ValueError(
            f"Blocked untrusted update URL '{cleaned}'. Only official Boltu GitHub Releases are allowed."
        )
    return cleaned


def parse_sha256sums(content: str, filename: str) -> str | None:
    """Extract expected lowercase SHA-256 hex digest for `filename` from SHA256SUMS.txt."""
    target = filename.strip().lower()
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _SHA256_LINE_RE.match(line)
        if not match:
            continue
        digest, name = match.group(1).lower(), Path(match.group(2).strip()).name.lower()
        if name == target:
            return digest
    return None


def compute_file_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming 64 KB chunks."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def check_for_update(
    current_version: str = __version__,
    timeout_sec: float = 8.0,
    session: requests.Session | None = None,
    platform: str | None = None,
) -> ReleaseInfo | None:
    """Query GitHub Releases API and return ReleaseInfo if a newer release is available."""
    client = session or requests.Session()
    response = client.get(
        LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Boltu-Updater/{current_version}",
        },
        timeout=timeout_sec,
    )
    if response.status_code == 404:
        return None
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        return None

    tag_name = str(payload.get("tag_name") or "").strip()
    if not tag_name or not is_newer_version(tag_name, current_version):
        return None

    assets = payload.get("assets")
    if not isinstance(assets, list):
        return None

    expected_asset_name = platform_installer_asset_name(platform)
    setup_url: str | None = None
    checksums_url: str | None = None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        dl_url = str(asset.get("browser_download_url") or "").strip()
        if name == expected_asset_name and dl_url:
            setup_url = validate_release_url(dl_url)
        elif name == CHECKSUMS_ASSET_NAME and dl_url:
            checksums_url = validate_release_url(dl_url)

    if not setup_url:
        return None

    return ReleaseInfo(
        version=tag_name.lstrip("v"),
        tag_name=tag_name,
        release_notes=str(payload.get("body") or "").strip()[:1500],
        html_url=str(payload.get("html_url") or f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"),
        setup_asset_url=setup_url,
        setup_asset_name=expected_asset_name,
        checksums_url=checksums_url,
    )


def download_update_installer(
    release: ReleaseInfo,
    dest_dir: Path,
    on_progress: Callable[[int], None] | None = None,
    timeout_sec: float = 30.0,
    session: requests.Session | None = None,
) -> Path:
    """Download BoltuSetup.exe to dest_dir and verify SHA-256 checksum if provided."""
    url = validate_release_url(release.setup_asset_url)
    dest_dir.mkdir(parents=True, exist_ok=True)
    target_path = validate_safe_subpath(dest_dir, dest_dir / release.setup_asset_name)
    tmp_path = validate_safe_subpath(dest_dir, dest_dir / f"{release.setup_asset_name}.part")

    client = session or requests.Session()
    headers = {"User-Agent": f"Boltu-Updater/{__version__}"}

    expected_sha256: str | None = None
    if release.checksums_url:
        cs_url = validate_release_url(release.checksums_url)
        cs_resp = client.get(cs_url, headers=headers, timeout=10.0)
        cs_resp.raise_for_status()
        expected_sha256 = parse_sha256sums(cs_resp.text, release.setup_asset_name)
        if not expected_sha256:
            raise ValueError(
                f"Checksum entry for '{release.setup_asset_name}' not found in {CHECKSUMS_ASSET_NAME}."
            )

    try:
        with client.get(url, headers=headers, stream=True, timeout=timeout_sec) as resp:
            resp.raise_for_status()
            total_str = resp.headers.get("Content-Length")
            total_bytes = int(total_str) if total_str and total_str.isdigit() else 0
            if total_bytes > MAX_DOWNLOAD_BYTES:
                raise ValueError("Update binary exceeds maximum allowed size.")

            downloaded = 0
            with tmp_path.open("wb") as out:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if downloaded > MAX_DOWNLOAD_BYTES:
                        raise ValueError("Update download exceeded maximum allowed size.")
                    out.write(chunk)
                    if on_progress is not None and total_bytes > 0:
                        on_progress(min(99, int((downloaded / total_bytes) * 100)))

        if expected_sha256 is not None:
            actual_sha256 = compute_file_sha256(tmp_path)
            if actual_sha256 != expected_sha256:
                raise ValueError(
                    "Security check failed: downloaded installer SHA-256 checksum does not match release!"
                )

        os.replace(tmp_path, target_path)
        if on_progress is not None:
            on_progress(100)
        return target_path
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def launch_downloaded_installer(installer_path: Path) -> None:
    """Launch downloaded Windows installer or open the macOS/Linux release package."""
    if sys.platform == "win32":
        launch_windows_executable(installer_path, arguments="--auto-update")
        return
    from PySide6 import QtCore, QtGui

    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(installer_path)))
