@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [Boltu] Virtual environment not found. Create .venv and install requirements-dev.txt first.
    pause
    exit /b 1
)

echo [Boltu] Generating multi-size Windows icon from PNG logo...
".venv\Scripts\python.exe" -c "from PIL import Image; img = Image.open('src/boltu/assets/boltu-logo-256.png').convert('RGBA'); img.save('src/boltu/assets/boltu.ico', format='ICO', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"

echo [Boltu] Building standalone Boltu.exe via PyInstaller...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --windowed ^
  --name Boltu ^
  --icon "src\boltu\assets\boltu.ico" ^
  --paths src ^
  --add-data "src\boltu\assets;boltu\assets" ^
  --collect-all faster_whisper ^
  --collect-all ctranslate2 ^
  --collect-all sounddevice ^
  --collect-all tokenizers ^
  --collect-all onnxruntime ^
  --collect-all speech_recognition ^
  --hidden-import pynput.keyboard._win32 ^
  --hidden-import pynput.mouse._win32 ^
  --hidden-import audioop ^
  --hidden-import aifc ^
  --hidden-import chunk ^
  src\boltu\__main__.py

if %errorlevel% neq 0 (
    echo [Boltu] Build failed!
    pause
    exit /b %errorlevel%
)

echo [Boltu] Build complete: %~dp0dist\Boltu.exe
pause
