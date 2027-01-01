"""Single source of truth for building Boltu release packages on Windows, Linux, and macOS."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
ASSETS_DIR = SRC_DIR / "boltu" / "assets"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"

COMMON_EXCLUDES: tuple[str, ...] = (
    "PIL",
    "pytest",
    "bandit",
    "pip_audit",
    "tkinter",
    "unittest",
    "pydoc",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtPdf",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtDBus",
    "PySide6.QtXml",
    "PySide6.QtPrintSupport",
    "PySide6.QtMultimedia",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebChannel",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
)

PRUNE_DIRS: tuple[str, ...] = (
    "speech_recognition/pocketsphinx-data",
    "PySide6/translations",
    "onnxruntime/transformers",
    "onnxruntime/quantization",
    "PIL",
)


def _prune_files_for_platform() -> tuple[str, ...]:
    """Only prune non-target OS binaries so each platform keeps its own flac binary."""
    if sys.platform == "win32":
        return (
            "speech_recognition/flac-linux-x86",
            "speech_recognition/flac-linux-x86_64",
            "speech_recognition/flac-mac",
            "PySide6/opengl32sw.dll",
        )
    if sys.platform == "darwin":
        return (
            "speech_recognition/flac-win32.exe",
            "speech_recognition/flac-linux-x86",
            "speech_recognition/flac-linux-x86_64",
        )
    return (
        "speech_recognition/flac-win32.exe",
        "speech_recognition/flac-mac",
    )


def _pynput_hidden_imports() -> tuple[str, ...]:
    if sys.platform == "win32":
        return ("pynput.keyboard._win32", "pynput.mouse._win32")
    if sys.platform == "darwin":
        return ("pynput.keyboard._darwin", "pynput.mouse._darwin")
    return ("pynput.keyboard._xorg", "pynput.mouse._xorg")


def _run(cmd: list[str]) -> None:
    print(f"[build] Running: {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=str(ROOT), check=True)


def generate_icon() -> Path:
    """Generate platform-appropriate app icon (.ico on Windows, .icns on macOS, .png on Linux)."""
    png_path = ASSETS_DIR / "boltu-logo-256.png"
    if sys.platform == "win32":
        from PIL import Image

        ico_path = ASSETS_DIR / "boltu.ico"
        img = Image.open(png_path).convert("RGBA")
        img.save(
            ico_path,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
        return ico_path

    if sys.platform == "darwin":
        from PIL import Image

        icns_path = ASSETS_DIR / "boltu.icns"
        img = Image.open(png_path).convert("RGBA")
        img.save(icns_path, format="ICNS")
        return icns_path

    return png_path


def _exclude_flags(extra: tuple[str, ...] = ()) -> list[str]:
    flags: list[str] = []
    for mod in (*COMMON_EXCLUDES, *extra):
        flags.extend(["--exclude-module", mod])
    return flags


def prune_bundle(internal_dir: Path) -> None:
    """Remove unused foreign-OS binaries, PocketSphinx weights, and software OpenGL bloat."""
    if not internal_dir.is_dir():
        return
    reclaimed = 0
    for rel in PRUNE_DIRS:
        target = internal_dir / rel
        if target.is_dir():
            reclaimed += sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
            shutil.rmtree(target, ignore_errors=True)
    for rel in _prune_files_for_platform():
        target = internal_dir / rel
        if target.is_file():
            reclaimed += target.stat().st_size
            target.unlink(missing_ok=True)
    print(f"[build] Pruned {reclaimed / (1024 * 1024):.1f} MB of unused bundle bloat.", flush=True)


def zip_bundle(source_dir: Path, zip_path: Path) -> None:
    """Compress dist/Boltu into Boltu.zip with maximum deflate compression."""
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for file_path in sorted(source_dir.rglob("*")):
            if file_path.is_file():
                arcname = file_path.relative_to(source_dir).as_posix()
                zf.write(file_path, arcname)
    print(f"[build] Created {zip_path.name} ({zip_path.stat().st_size / (1024 * 1024):.1f} MB).", flush=True)


def write_sha256sums(artifact_path: Path, platform_tag: str) -> Path:
    """Generate SHA256SUMS-<platform>.txt (and SHA256SUMS.txt) alongside the release artifact."""
    hasher = hashlib.sha256()
    with artifact_path.open("rb") as fh:
        while chunk := fh.read(65536):
            hasher.update(chunk)
    digest = hasher.hexdigest().lower()
    line = f"{digest}  {artifact_path.name}\n"

    platform_sums = artifact_path.parent / f"SHA256SUMS-{platform_tag}.txt"
    platform_sums.write_text(line, encoding="ascii")
    (artifact_path.parent / "SHA256SUMS.txt").write_text(line, encoding="ascii")
    print(f"[build] SHA-256: {digest}  {artifact_path.name}", flush=True)
    return platform_sums


def _build_base_app(pyinstaller: list[str], icon_path: Path) -> None:
    """Stage 1: Build fast-launch Boltu (--onedir) for the current OS."""
    data_sep = os.pathsep
    hidden_flags: list[str] = []
    for mod in (*_pynput_hidden_imports(), "audioop", "aifc", "chunk"):
        hidden_flags.extend(["--hidden-import", mod])

    cmd = [
        *pyinstaller,
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "Boltu",
        "--icon",
        str(icon_path),
        "--paths",
        str(SRC_DIR),
        "--add-data",
        f"{ASSETS_DIR}{data_sep}boltu/assets",
        "--collect-all",
        "faster_whisper",
        "--collect-all",
        "ctranslate2",
        "--collect-all",
        "sounddevice",
        "--collect-all",
        "tokenizers",
        "--collect-all",
        "onnxruntime",
        "--collect-all",
        "speech_recognition",
        *hidden_flags,
        *_exclude_flags(("onnxruntime.transformers", "onnxruntime.quantization")),
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR),
        "--specpath",
        str(ROOT),
        str(SRC_DIR / "boltu" / "__main__.py"),
    ]
    if sys.platform == "darwin":
        cmd.extend(["--osx-bundle-identifier", "com.diptasaha.boltu"])
    _run(cmd)


def _package_windows(pyinstaller: list[str], icon_path: Path) -> Path:
    prune_bundle(DIST_DIR / "Boltu" / "_internal")
    payload_zip = DIST_DIR / "Boltu.zip"
    zip_bundle(DIST_DIR / "Boltu", payload_zip)

    _run(
        [
            *pyinstaller,
            "--noconfirm",
            "--clean",
            "--onefile",
            "--windowed",
            "--name",
            "BoltuSetup",
            "--icon",
            str(icon_path),
            "--paths",
            str(SRC_DIR),
            "--add-data",
            f"{ASSETS_DIR};boltu\\assets",
            "--add-data",
            f"{payload_zip};payload",
            *_exclude_flags(
                (
                    "numpy",
                    "ctranslate2",
                    "faster_whisper",
                    "onnxruntime",
                    "av",
                    "speech_recognition",
                )
            ),
            "--distpath",
            str(DIST_DIR),
            "--workpath",
            str(BUILD_DIR),
            "--specpath",
            str(ROOT),
            str(SRC_DIR / "boltu" / "setup_wizard.py"),
        ]
    )
    installer_exe = DIST_DIR / "BoltuSetup.exe"
    write_sha256sums(installer_exe, "windows")
    return installer_exe


def _package_linux() -> Path:
    bundle_dir = DIST_DIR / "Boltu"
    prune_bundle(bundle_dir / "_internal")

    install_sh = bundle_dir / "install.sh"
    install_sh.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\n'
        'INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/boltu/app"\n'
        'DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"\n'
        'mkdir -p "$INSTALL_DIR" "$DESKTOP_DIR"\n'
        'rm -rf "$INSTALL_DIR"\n'
        'cp -a "$SCRIPT_DIR" "$INSTALL_DIR"\n'
        'cat > "$DESKTOP_DIR/boltu.desktop" <<EOF\n'
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Boltu\n"
        "Comment=Bangla <-> English Voice Bridge\n"
        'Exec="$INSTALL_DIR/Boltu"\n'
        'Icon=$INSTALL_DIR/_internal/boltu/assets/boltu-logo-256.png\n'
        "Terminal=false\n"
        "Categories=Utility;Audio;\n"
        "EOF\n"
        'chmod +x "$INSTALL_DIR/Boltu"\n'
        'echo "Boltu installed to $INSTALL_DIR. Launch it from your application menu or run: $INSTALL_DIR/Boltu"\n',
        encoding="utf-8",
    )
    install_sh.chmod(install_sh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    archive_path = DIST_DIR / "Boltu-Linux-x86_64.tar.gz"
    with tarfile.open(archive_path, "w:gz", compresslevel=9) as tf:
        tf.add(bundle_dir, arcname="Boltu")
    write_sha256sums(archive_path, "linux")
    return archive_path


def _package_macos() -> Path:
    app_bundle = DIST_DIR / "Boltu.app"
    prune_bundle(app_bundle / "Contents" / "Frameworks")
    prune_bundle(app_bundle / "Contents" / "Resources")

    # Ad-hoc sign so Apple Silicon macOS allows launching after Gatekeeper approval.
    _run(["codesign", "--force", "--deep", "--sign", "-", str(app_bundle)])

    dmg_path = DIST_DIR / "Boltu-macOS.dmg"
    if dmg_path.exists():
        dmg_path.unlink()
    _run(
        [
            "hdiutil",
            "create",
            "-volname",
            "Boltu",
            "-srcfolder",
            str(app_bundle),
            "-ov",
            "-format",
            "UDZO",
            str(dmg_path),
        ]
    )
    write_sha256sums(dmg_path, "macos")
    return dmg_path


def main() -> int:
    pyinstaller = [sys.executable, "-m", "PyInstaller"]
    icon_path = generate_icon()

    for folder in (DIST_DIR, BUILD_DIR):
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)

    _build_base_app(pyinstaller, icon_path)

    if sys.platform == "win32":
        artifact = _package_windows(pyinstaller, icon_path)
    elif sys.platform == "darwin":
        artifact = _package_macos()
    else:
        artifact = _package_linux()

    print(
        f"[build] Done! {artifact} ({artifact.stat().st_size / (1024 * 1024):.1f} MB)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
