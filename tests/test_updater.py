"""Unit tests for the GitHub Releases auto-updater and SHA-256 verification."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from boltu.system.updater import (
    ALLOWED_RELEASE_PREFIX,
    ReleaseInfo,
    check_for_update,
    compute_file_sha256,
    download_update_installer,
    is_newer_version,
    parse_semver,
    parse_sha256sums,
    validate_release_url,
)


def test_semver_comparison() -> None:
    assert parse_semver("v0.3.0") == (0, 3, 0)
    assert parse_semver("1.2.10") == (1, 2, 10)
    assert is_newer_version("v0.3.1", "0.3.0") is True
    assert is_newer_version("v0.3.0", "0.3.0") is False
    assert is_newer_version("v0.2.9", "0.3.0") is False

    with pytest.raises(ValueError):
        parse_semver("not-a-version")


def test_validate_release_url_blocks_untrusted_origins() -> None:
    good = f"{ALLOWED_RELEASE_PREFIX}v0.3.1/BoltuSetup.exe"
    assert validate_release_url(good) == good

    for bad in (
        "https://evil.com/BoltuSetup.exe",
        "http://github.com/DiptaSaha/Boltu/releases/download/v0.3.1/BoltuSetup.exe",
        "https://github.com/OtherUser/Boltu/releases/download/v0.3.1/BoltuSetup.exe",
    ):
        with pytest.raises(ValueError, match="untrusted update URL"):
            validate_release_url(bad)


def test_parse_sha256sums_and_file_hash(tmp_path: Path) -> None:
    sample = tmp_path / "BoltuSetup.exe"
    sample.write_bytes(b"boltu-installer-payload")
    expected = hashlib.sha256(b"boltu-installer-payload").hexdigest()

    assert compute_file_sha256(sample) == expected
    manifest = f"{expected}  BoltuSetup.exe\n{'0' * 64} *other.zip\n"
    assert parse_sha256sums(manifest, "BoltuSetup.exe") == expected
    assert parse_sha256sums(manifest, "missing.exe") is None


def test_check_for_update_and_verified_download(tmp_path: Path) -> None:
    payload_bytes = b"fake-boltu-setup-binary-v0.4.0"
    expected_sha = hashlib.sha256(payload_bytes).hexdigest()
    setup_url = f"{ALLOWED_RELEASE_PREFIX}v0.4.0/BoltuSetup.exe"
    sums_url = f"{ALLOWED_RELEASE_PREFIX}v0.4.0/SHA256SUMS.txt"

    class _FakeResp:
        def __init__(self, status: int = 200, json_data=None, text: str = "", content: bytes = b"") -> None:
            self.status_code = status
            self._json = json_data
            self.text = text
            self._content = content
            self.headers = {"Content-Length": str(len(content))} if content else {}

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            return self._json

        def iter_content(self, chunk_size: int = 65536):
            del chunk_size
            yield self._content

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class _FakeSession:
        def __init__(self, checksum_override: str | None = None) -> None:
            self._checksum = checksum_override or expected_sha

        def get(self, url: str, headers=None, stream=False, timeout=10.0):
            del headers, stream, timeout
            if "api.github.com" in url:
                return _FakeResp(
                    json_data={
                        "tag_name": "v0.4.0",
                        "body": "Bug fixes and improvements",
                        "html_url": "https://github.com/DiptaSaha/Boltu/releases/tag/v0.4.0",
                        "assets": [
                            {"name": "BoltuSetup.exe", "browser_download_url": setup_url},
                            {"name": "SHA256SUMS.txt", "browser_download_url": sums_url},
                        ],
                    }
                )
            if url == sums_url:
                return _FakeResp(text=f"{self._checksum}  BoltuSetup.exe\n")
            if url == setup_url:
                return _FakeResp(content=payload_bytes)
            return _FakeResp(status=404)

    rel = check_for_update(current_version="0.3.0", session=_FakeSession(), platform="win32")  # type: ignore[arg-type]
    assert isinstance(rel, ReleaseInfo)
    assert rel.version == "0.4.0"

    progress: list[int] = []
    downloaded = download_update_installer(
        rel,
        dest_dir=tmp_path / "updates",
        on_progress=progress.append,
        session=_FakeSession(),  # type: ignore[arg-type]
    )
    assert downloaded.read_bytes() == payload_bytes
    assert progress[-1] == 100

    # Tampered checksum must be rejected and temp file cleaned up.
    bad_session = _FakeSession(checksum_override="f" * 64)
    with pytest.raises(ValueError, match="SHA-256 checksum"):
        download_update_installer(
            rel,
            dest_dir=tmp_path / "bad_updates",
            session=bad_session,  # type: ignore[arg-type]
        )
    assert not (tmp_path / "bad_updates" / "BoltuSetup.exe.part").exists()
