"""Single source of truth for building slim Boltu (--onedir), BoltuSetup.exe, and SHA256SUMS.txt."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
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

# Relative paths inside dist/Boltu/_internal that are unused on Windows 2D Qt + Google/Whisper.
PRUNE_DIRS: tuple[str, ...] = (
    "speech_recognition/pocketsphinx-data",
    "PySide6/translations",
    "onnxruntime/transformers",
    "onnxruntime/quantization",
    "PIL",
)

PRUNE_FILES: tuple[str, ...] = (
    "speech_recognition/flac-linux-x86",
    "speech_recognition/flac-linux-x86_64",
    "speech_recognition/flac-mac",
    "PySide6/opengl32sw.dll",
)


def _run(cmd: list[str]) -> None:
    print(f"[build] Running: {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=str(ROOT), check=True)


def generate_icon() -> Path:
    """Generate multi-resolution Windows .ico from bundled 256px PNG logo."""
    from PIL import Image

    png_path = ASSETS_DIR / "boltu-logo-256.png"
    ico_path = ASSETS_DIR / "boltu.ico"
    img = Image.open(png_path).convert("RGBA")
    img.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return ico_path


def _exclude_flags(extra: tuple[str, ...] = ()) -> list[str]:
    flags: list[str] = []
    for mod in (*COMMON_EXCLUDES, *extra):
        flags.extend(["--exclude-module", mod])
    return flags


def prune_bundle(internal_dir: Path) -> None:
    """Remove unused non-Windows binaries, PocketSphinx weights, and software OpenGL bloat."""
    reclaimed = 0
    for rel in PRUNE_DIRS:
        target = internal_dir / rel
        if target.is_dir():
            reclaimed += sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
            shutil.rmtree(target, ignore_errors=True)
    for rel in PRUNE_FILES:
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


def write_sha256sums(installer_path: Path) -> Path:
    """Generate SHA256SUMS.txt alongside BoltuSetup.exe for the auto-updater."""
    hasher = hashlib.sha256()
    with installer_path.open("rb") as fh:
        while chunk := fh.read(65536):
            hasher.update(chunk)
    digest = hasher.hexdigest().lower()
    sums_path = installer_path.parent / "SHA256SUMS.txt"
    sums_path.write_text(f"{digest}  {installer_path.name}", encoding="ascii")
    print(f"[build] SHA-256: {digest}  {installer_path.name}", flush=True)
    return sums_path


def main() -> int:
    pyinstaller = [sys.executable, "-m", "PyInstaller"]
    ico_path = generate_icon()

    for folder in (DIST_DIR, BUILD_DIR):
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)

    # Stage 1: Fast-launch Boltu (--onedir)
    _run(
        [
            *pyinstaller,
            "--noconfirm",
            "--clean",
            "--onedir",
            "--windowed",
            "--name",
            "Boltu",
            "--icon",
            str(ico_path),
            "--paths",
            str(SRC_DIR),
            "--add-data",
            f"{ASSETS_DIR};boltu\\assets",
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
            "--hidden-import",
            "pynput.keyboard._win32",
            "--hidden-import",
            "pynput.mouse._win32",
            "--hidden-import",
            "audioop",
            "--hidden-import",
            "aifc",
            "--hidden-import",
            "chunk",
            *_exclude_flags(("onnxruntime.transformers", "onnxruntime.quantization")),
            "--distpath",
            str(DIST_DIR),
            "--workpath",
            str(BUILD_DIR),
            "--specpath",
            str(ROOT),
            str(SRC_DIR / "boltu" / "__main__.py"),
        ]
    )

    prune_bundle(DIST_DIR / "Boltu" / "_internal")

    # Stage 2: Max-compression payload zip
    payload_zip = DIST_DIR / "Boltu.zip"
    zip_bundle(DIST_DIR / "Boltu", payload_zip)

    # Stage 3: Standalone BoltuSetup.exe installer wizard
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
            str(ico_path),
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
    write_sha256sums(installer_exe)
    print(
        f"[build] Done! {installer_exe} ({installer_exe.stat().st_size / (1024 * 1024):.1f} MB)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
