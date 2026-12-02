<div align="center">

<img src="src/boltu/assets/boltu-logo-animated.svg" width="118" alt="Boltu Animated Logo" />

# Boltu

### **4-Mode Bangla ↔ English Voice-to-Text Bridge for Windows (Google Fast + Offline Local)**

Hold **`Right Alt`** anywhere, speak naturally in **Bangla** (or *Banglish*) or **English**, and release to auto-paste crisp text directly into **Slack, WhatsApp, Gmail, Outlook, or any app**!

* **4 Modes Built-In:** `বাংলা → English` | `English → বাংলা` | `বাংলা → বাংলা` | `English → English`
* **Dual Engines (100% Free):** Instant **Google Speech + Google Translate** online mode (zero setup) + **Offline Local (Faster-Whisper + NLLB-200)** for both CPU laptops & NVIDIA GPUs.

[![License: MIT](https://img.shields.io/badge/License-MIT-10B981.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%20--%203.14-3B82F6.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-06B6D4.svg)](#installation)
[![Hardware](https://img.shields.io/badge/Compute-CPU%20(int8)%20%7C%20NVIDIA%20CUDA%20(float16)-8B5CF6.svg)](#hardware--model-guide)
[![Privacy](https://img.shields.io/badge/Privacy-RAM--Only%20Audio%20%7C%20Offline%20Lock-059669.svg)](#security--privacy-architecture)

</div>

---

## ✨ Why Boltu?

Most voice-dictation apps either cost monthly subscriptions, send your private office conversations to external servers, or don't handle **Bangla ↔ English** properly. **Boltu** solves all three:

| Feature | How Boltu Handles It |
| :--- | :--- |
| 🔄 **4-Mode Voice Engine** | `BN → EN`, `EN → BN`, `BN → BN` (Bangla dictation), and `EN → EN` (English dictation) |
| 🌐 **Online Fast + Offline Backup** | **Google Speech + Google Translate** (instant, 0-setup) OR **100% Offline** (`Faster-Whisper` + `NLLB-200`) |
| ⌨️ **Conflict-Free Push-to-Talk** | Hold **`Right Alt`** while speaking (suppressed cleanly so it never triggers app menus or collides with `Caps Lock` / `Ctrl+Alt` shortcuts) |
| ⚡ **Universal Hardware Support** | Offline mode auto-detects **NVIDIA CUDA (`float16`)** and **CPU-only laptops (`int8`)** |
| 🌊 **Slim Hover-to-Expand Bar** | Ultra-compact floating pill when idle; **hover** to reveal controls and **drag anywhere** on screen (position saved automatically) |
| 🖥️ **1-Click PC Install & Auto-Start** | Installs to `%LOCALAPPDATA%\Programs\Boltu`, creates Start Menu & Desktop shortcuts, and launches quietly at Windows startup |
| 🔒 **Zero-Disk Audio & Hygiene** | Microphone audio stays strictly in **RAM** (never saved as `.wav`), strips control chars, and restores clipboard |

---

## 🏗️ System Architecture & Workflow Diagram

```mermaid
flowchart LR
    Mic["🎤 Microphone\n(16kHz Mono Float32)"] --> RAM["🧠 RAM-Only Buffer\n(Silence Trim + Live Waveform)"]
    RAM --> HW{"⚙️ Hardware Resolver"}
    HW -->|"NVIDIA GPU Found"| CUDA["⚡ CUDA (float16)"]
    HW -->|"CPU-Only Laptop"| CPU["🖥️ CPU (int8)"]

    CUDA --> Dir{"🌐 Direction"}
    CPU --> Dir

    Dir -->|"BN → EN"| WhisperEn["🗣️ Faster-Whisper\n(Bangla Speech → English)"]
    Dir -->|"EN → BN"| WhisperSrc["🗣️ Faster-Whisper\n(English Speech → Text)"]
    WhisperSrc --> NLLB["🔁 Offline NLLB-200\n(CTranslate2 EN → BN)"]

    WhisperEn --> Guard["🛡️ Sanitizer & Tone Formatter\n(Slack / WhatsApp / Email)"]
    NLLB --> Guard

    Guard --> Paste["📋 Safe Clipboard + Ctrl+V\n(Auto-Restore Prior Clipboard)"]
```

### Runtime Interaction Flow

```mermaid
sequenceDiagram
    actor User
    participant HK as Global Hotkey
    participant HUD as Floating Waveform HUD
    participant RAM as AudioRecorder (RAM)
    participant AI as Offline Whisper + NLLB
    participant App as Slack / WhatsApp / Email

    User->>HK: Press Ctrl+Alt+B (or Ctrl+Alt+E)
    HK->>RAM: Start capturing 16kHz audio in RAM
    RAM-->>HUD: Stream 16-bar live levels (30fps)
    User->>HK: Press hotkey again (or release in Push-to-Talk)
    HK->>RAM: Stop & trim silence
    RAM->>AI: Process float32 buffer locally
    AI-->>HUD: Return sanitized & tone-polished text
    AI->>App: Save old clipboard -> Copy -> Ctrl+V -> Restore old clipboard
```

---

## 📦 Installation

### Prerequisites

* **OS:** Windows 10 or Windows 11 (64-bit)
* **Python:** Python `3.10` – `3.14` ([python.org](https://www.python.org/downloads/))
* **Git:** ([git-scm.com](https://git-scm.com/))
* *(Optional)* **NVIDIA GPU Users:** Up-to-date NVIDIA drivers + CUDA runtime libraries if you want GPU acceleration (`float16`). CPU-only PCs work out of the box with zero extra drivers.

### Step 1 — Clone the Repository

```powershell
git clone https://github.com/DiptaSaha/Boltu.git
cd Boltu
```

### Step 2 — Create an Isolated Virtual Environment & Install Dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```

> [!TIP]
> If `python` triggers a Windows Store alias on your PC, call your installed Python path directly (for example: `py -3 -m venv .venv`).

### Step 3 — Launch Boltu

Double-click **`run_boltu.bat`** or run from terminal:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m boltu
```

---

## 📖 User Manual (How to Use After Installation)

### 1️⃣ First-Time Offline Model Download (One-Time Setup)

1. When **Boltu Studio** opens, switch to the **`Hardware & Models`** tab.
2. Verify your detected compute backend (`CPU (int8)` or `CUDA (float16)`).
3. Choose your preferred **Whisper Model** (see the guide below).
4. Make sure **`Strict Offline Lock`** is **unchecked** for this first download, then click **`Download / Verify Offline Models`**.
5. Once downloaded, check **`Strict Offline Lock`** and click **`Save & Apply Settings`** in the **`Hotkeys & Security`** tab — Boltu will now run **100% offline** with zero network requests!

---

### 2️⃣ Dictating Into Any App (Slack, WhatsApp, Gmail, Word)

1. Click inside the text box of **Slack**, **WhatsApp**, **Gmail**, or any Windows app.
2. **Hold `Right Alt`** (or your chosen preset like `Right Ctrl` / `F8` / `Pause`) while speaking — release when finished!
   * *Tip:* You can customize presets anytime inside **Hotkeys & Privacy** without touching `Caps Lock` or browser shortcuts.
3. Press **`F9`** (or click a mode pill on the **Floating Dock** or **Boltu Studio**) to switch between all **4 modes**:
   * **`বাংলা → English`** | **`English → বাংলা`** | **`বাংলা → বাংলা`** | **`English → English`**
4. Boltu transcribes & translates in RAM and **automatically pastes** clean text where your cursor is, then restores your previous clipboard!

---

### 3️⃣ Using Boltu Studio, Floating Bar & PC Auto-Start

* **1-Click Permanent PC Install:** When you run `Boltu.exe` from `Downloads`, Boltu prompts to install itself into `%LOCALAPPDATA%\Programs\Boltu\Boltu.exe`, add **Start Menu & Desktop shortcuts**, and enable **Windows Auto-Start (`--minimized`)** so it is always ready when your PC boots.
* **Slim Hover-to-Expand Floating Bar:** Sits discreetly on screen (`78×16 px`). **Hover** over it to reveal the mode switcher, mic button, and Studio shortcut—and **drag it anywhere** on any monitor; Boltu saves your preferred position automatically!
* **System Tray Icon:** Minimized cleanly to the Windows notification area — right-click anytime to open Studio, toggle the Floating Bar, switch modes, or quit.

---

## 🖥️ Hardware & Model Guide

Pick the right Whisper model for your PC's hardware:

| Whisper Model | Best For | CPU-Only Laptop (e.g. Core i5/i7, 16GB RAM) | NVIDIA CUDA GPU (4GB+ VRAM) |
| :--- | :--- | :--- | :--- |
| **`tiny` / `base`** | Ultra-fast testing | ⚡ ~1–2s (basic Bangla accuracy) | ⚡ <0.5s |
| **`small`** *(Default)* | Balanced daily CPU use | ✅ ~2–5s (good Bangla & fast) | ⚡ <0.8s |
| **`medium`** | Higher Bangla accuracy | 🐢 ~6–12s (slower on CPU) | ✅ ~1–2s |
| **`large-v3-turbo`** | Best Bangla/Banglish quality | 🐢 Heavy on CPU | 🚀 ~1.5–2.5s (Recommended for GPU!) |

* **`BN → EN` Strategy:**
  * `whisper_direct` *(default)*: 1-pass Bangla speech → English text (fastest).
  * `whisper_plus_nllb`: 2-pass Bangla transcription → NLLB-200 translation.
* **`EN → BN` Pipeline:** Always uses `Faster-Whisper` (English speech → text) + pinned **`NLLB-200-distilled-600M` (`CTranslate2 int8`)** for accurate offline Bangla output.

---

## 🛡️ Security & Privacy Architecture

Boltu is built from the ground up with defensive engineering practices:

1. **Zero-Disk Audio Capture:** Audio frames are captured into in-memory NumPy arrays and discarded immediately after inference. No `.wav` recordings are ever written to disk.
2. **Pinned Supply-Chain & Model Allowlists:**
   * Only verified Whisper model names and Hugging Face NLLB repositories mapped to **immutable Git commit SHAs** (`revision=...`) are permitted.
   * Arbitrary URLs, path traversal (`..`), and unapproved models are rejected at validation time.
3. **No Unsafe Execution or Deserialization:** Zero `shell=True`, zero `eval()`/`exec()`, zero `pickle` loading (uses `CTranslate2`, `safetensors`, and Pydantic-validated JSON).
4. **Input & Clipboard Sanitization:** Strips ASCII control characters (`0x00–0x1F`, `0x7F`, preserving `\n`/`\t`) and enforces bounded lengths before touching the Windows clipboard, then optionally restores the user's previous clipboard.
5. **RAM-Only History by Default:** Session transcripts stay in memory and are wiped when Boltu closes.
6. **Automated CI Security Gates:** Every push runs `pytest`, `bandit` (SAST), and `pip-audit` (CVE vulnerability check).

---

## 📦 Building a Standalone Windows `.exe`

Anyone can package **Boltu** into a single portable Windows executable (`dist\Boltu.exe`) with the bundled icon and assets.

### Option A — One-Click Build Script (Recommended)

```powershell
.\.venv\Scripts\activate
pip install -r requirements-dev.txt
.\build_exe.bat
```

### Option B — Manual PyInstaller Build

```powershell
.\.venv\Scripts\activate
pip install -r requirements-dev.txt

python -c "from PIL import Image; img = Image.open('src/boltu/assets/boltu-logo-256.png').convert('RGBA'); img.save('src/boltu/assets/boltu.ico', format='ICO', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"

pyinstaller --noconfirm --clean --onefile --windowed `
  --name Boltu `
  --icon src\boltu\assets\boltu.ico `
  --paths src `
  --add-data "src\boltu\assets;boltu\assets" `
  --collect-all faster_whisper `
  --collect-all ctranslate2 `
  --collect-all sounddevice `
  --collect-all tokenizers `
  --collect-all onnxruntime `
  --hidden-import pynput.keyboard._win32 `
  --hidden-import pynput.mouse._win32 `
  src\boltu\__main__.py
```

### How the `.exe` Works

1. **Zero Python Needed:** `dist\Boltu.exe` bundles Python, PySide6 UI, `faster-whisper`, `ctranslate2`, audio drivers, and the custom SVG/PNG/ICO brand assets into a single portable executable.
2. **First-Run Model Setup:** To keep `Boltu.exe` lightweight (~143 MB instead of several gigabytes), AI models are **not** embedded inside the `.exe`. On first launch, open **`Hardware & Models`**, click **`Download / Verify Offline Models`**, and they are saved locally in `%LOCALAPPDATA%\Boltu\models`.
3. **Offline Forever After:** Enable **`Strict Offline Lock`** and click **`Save & Apply Settings`**. Moving `Boltu.exe` anywhere on your PC keeps your settings and cached models intact.

---

## 🧪 Running Tests & Security Scans Locally

```powershell
pip install -r requirements-dev.txt
$env:PYTHONPATH = "src"
pytest tests
bandit -r src
pip-audit -r requirements.txt
```

---

## 🗺️ Roadmap

* [x] Offline bi-directional `Bangla ↔ English` voice bridge (`Faster-Whisper` + `CTranslate2 NLLB-200`)
* [x] Automatic `NVIDIA CUDA (float16)` & `CPU (int8)` hardware resolution
* [x] Floating animated waveform HUD, app-aware tones, & RAM-only privacy
* [ ] Optional user-supplied Cloud API plug-in (`Groq` / `Gemini` via OS Keyring) implementing [`BaseCloudProvider`](src/boltu/engines/cloud_stub.py)
* [ ] Prebuilt signed Windows `.exe` installer via GitHub Releases

---

## 📄 License

Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for details.
