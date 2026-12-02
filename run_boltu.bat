@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [Boltu] Virtual environment not found. Run setup first.
    pause
    exit /b 1
)
set PYTHONPATH=%~dp0src
".venv\Scripts\pythonw.exe" -m boltu
