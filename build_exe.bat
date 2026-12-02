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

echo [Boltu] Stage 1: Building fast-launch Boltu (--onedir)...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --onedir --windowed ^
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
    echo [Boltu] Stage 1 build failed!
    pause
    exit /b %errorlevel%
)

echo [Boltu] Stage 2: Compressing payload for BoltuSetup.exe...
".venv\Scripts\python.exe" -c "import shutil; shutil.make_archive('dist/Boltu', 'zip', 'dist/Boltu')"

echo [Boltu] Stage 3: Building standalone BoltuSetup.exe installer wizard...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --windowed ^
  --name BoltuSetup ^
  --icon "src\boltu\assets\boltu.ico" ^
  --paths src ^
  --add-data "src\boltu\assets;boltu\assets" ^
  --add-data "dist\Boltu.zip;payload" ^
  src\boltu\setup_wizard.py

if %errorlevel% neq 0 (
    echo [Boltu] Stage 3 setup build failed!
    pause
    exit /b %errorlevel%
)

echo [Boltu] Build complete! Installer ready at: %~dp0dist\BoltuSetup.exe
pause
