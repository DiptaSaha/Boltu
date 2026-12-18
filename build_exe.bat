@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [Boltu] Virtual environment not found. Create .venv and install requirements-dev.txt first.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" scripts\build_release.py
if %errorlevel% neq 0 (
    echo [Boltu] Build failed!
    pause
    exit /b %errorlevel%
)

echo [Boltu] Installer ready: %~dp0dist\BoltuSetup.exe
pause
