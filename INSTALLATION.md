# NEXORA AI v1.0.0 — Installation & Deployment Guide (Windows)

Optimized for **Windows 10/11** laptops with **8 GB RAM** (no heavy local LLMs required).

## Prerequisites

- **Python 3.11+** (tested on **Python 3.14.5** 64-bit)
- Working microphone & speakers (optional — text mode works without them)
- Free **Google Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey)
- Internet connection for Gemini AI reasoning, speech-to-text, and web search (local tasks, memory, notes, reports, and backups continue to work offline)

## 1. Create / Activate Virtual Environment

```powershell
python -m venv .venv --system-site-packages
.\.venv\Scripts\Activate.ps1
```

Install lightweight dependencies:

```powershell
.\.venv\Scripts\pip install -r requirements.txt
```

> **Note:** `sounddevice` is used instead of `PyAudio` because Python 3.14 on Windows has no prebuilt `PyAudio` wheel.

## 2. Configure Environment Secrets

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set your real API key (never commit `.env` to Git):

```env
GEMINI_API_KEY=your_real_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
APP_TIMEZONE=Asia/Kolkata
```

## 3. Verify Installation

```powershell
.\.venv\Scripts\python.exe main.py --check
.\.venv\Scripts\python.exe main.py --diagnose
.\.venv\Scripts\python.exe main.py --voice-check
```

## 4. Launch & Shutdown

### Easiest (Double-Click or Terminal)
```powershell
.\start_nexora.bat
```
or:
```powershell
.\.venv\Scripts\python.exe main.py --ui
```

Open **http://127.0.0.1:8000** in your browser.

### Other Modes
- Terminal chat: `.\.venv\Scripts\python.exe main.py`
- Continuous voice mode: `.\.venv\Scripts\python.exe main.py --voice`
- Atomic SQLite backup: `.\.venv\Scripts\python.exe main.py --backup`

### Clean Shutdown
Press **`Ctrl + C`** inside the terminal window running NEXORA AI (stops FastAPI, reminder watcher, and automation scheduler cleanly).

## 5. Optional: Build a Windows Executable (PyInstaller)

Do **NOT** bundle `.env` or `database/*.db` inside the executable.

```powershell
.\.venv\Scripts\pip install pyinstaller
.\.venv\Scripts\pyinstaller --name NEXORA-AI --onedir --add-data "frontend;frontend" main.py
```

Place `.env` beside `dist\NEXORA-AI\NEXORA-AI.exe` when running, and keep your `database\` folder separate so your data persists safely across upgrades.

## 6. Troubleshooting

| Issue | Solution |
|---|---|
| `GEMINI_API_KEY not configured` | Copy `.env.example` to `.env` and paste your real key with no quotes/spaces. |
| `429 RESOURCE_EXHAUSTED` | Free-tier rate limit reached. Wait a moment; web search automatically falls back to free live search. |
| `404 Model not found` | Update `GEMINI_MODEL` in `.env` (e.g., `gemini-3.5-flash-lite`). |
| Voice input unavailable | Check Windows Privacy → Microphone permissions and run `python main.py --voice-check`. |
| Stale UI after update | Press **`Ctrl + F5`** in your browser to clear cached static assets. |
| Port `8000` already in use | Launch on another port: `python main.py --ui --port 8080`. |
