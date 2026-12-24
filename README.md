# NEXORA AI v1.0.0 – Your Intelligent AI Companion

**THINK • LEARN • AUTOMATE**

NEXORA AI is a Personal AI Assistant / Agentic AI Platform built with Python, **Google Gemini API**, **LangGraph**, **FastAPI**, and **SQLite**. It uses a **hybrid architecture** (local computer + cloud AI) optimized for an **8 GB RAM Windows laptop**—no heavy local LLMs required.

> **Documentation:** [INSTALLATION.md](INSTALLATION.md) · [USER_GUIDE.md](USER_GUIDE.md) · [SECURITY.md](SECURITY.md) · [TEST_REPORT.md](TEST_REPORT.md)

---

## Architecture

```text
USER
  ↓
VOICE / TEXT INTERFACE  (Phase 1: Text CLI; Phase 2: Voice + Text)
  ↓
SPEECH-TO-TEXT          (app/voice/listener.py - sounddevice + SpeechRecognition)
  ↓
NEXORA AI BRAIN          (app/brain/ - Google Gemini API)
  ↓
TEXT-TO-SPEECH          (app/voice/speaker.py - pyttsx3 local Windows voice)
  ↓
[Planned] LANGGRAPH AGENT, MEMORY, TASKS, AUTOMATION & DASHBOARD (Phase 3–9)
```

---

## Project Structure (Phase 1)

```text
MANII-AI/
├── app/
│   ├── __init__.py
│   ├── config.py              # Safe .env loading, validation & secret masking
│   ├── brain/
│   │   ├── __init__.py
│   │   ├── gemini_client.py   # Gemini API wrapper, context, retries & error handling
│   │   └── prompts.py         # System prompt for NEXORA AI
│   ├── voice/
│   │   ├── __init__.py
│   │   ├── listener.py        # Mic detection, noise calibration & STT
│   │   ├── speaker.py         # Local pyttsx3 text-to-speech
│   │   └── voice_session.py   # Continuous voice loop with text fallback
│   ├── agents/
│   │   ├── __init__.py
│   │   └── manii_agent.py     # Phase 4: LangGraph workflow & routing controller
│   ├── voice/                 # Placeholder (Phase 2)
│   ├── memory/
│   │   ├── __init__.py
│   │   ├── store.py           # Phase 3: SQLite CRUD, privacy guard, duplicates
│   │   └── manager.py         # Phase 3: Natural-language save/update/delete/retrieve
│   ├── tools/                 # Placeholder (Phase 4)
│   ├── tasks/
│   │   ├── __init__.py
│   │   ├── store.py           # Phase 5: SQLite tasks, schedules, reminders, notes, expenses
│   │   └── manager.py         # Phase 5: Natural-language commands & due-reminder watcher
│   ├── study/
│   │   ├── __init__.py
│   │   ├── store.py           # Phase 6: SQLite progress, quizzes, coding, interviews, plans
│   │   └── tutor.py           # Phase 6: Interactive tutor, safe AST checker, MCQ & interviews
│   ├── career/
│   │   ├── __init__.py
│   │   ├── store.py           # Phase 7: Career goals, skills, jobs, interviews, projects (shared DB)
│   │   └── manager.py         # Phase 7: Resume, live jobs, skill gap & adaptive interview coach
│   ├── automation/
│   │   ├── __init__.py
│   │   ├── store.py           # Phase 8: SQLite scheduler, crash recovery & audit logs (shared DB)
│   │   └── engine.py          # Phase 8: Workflows, reports, safe file organizer & permissions
│   └── api/                   # Placeholder (Phase 9)
├── frontend/                  # Placeholder (Phase 9)
├── database/                  # Placeholder (Phase 3)
├── data/                      # Local runtime data (gitignored)
├── tests/
│   ├── __init__.py
│   ├── test_phase1.py         # Phase 1 mocked unit tests (offline)
│   └── test_phase2.py         # Phase 2 voice mocked unit tests (offline)
├── .env                       # Your local secrets (gitignored — NEVER commit!)
├── .env.example               # Safe template
├── .gitignore
├── requirements.txt           # Lightweight Phase 1 dependencies
├── main.py                    # Interactive CLI entrypoint
└── README.md
```

---

## Windows Setup Guide

### 1. Activate the Virtual Environment

A lightweight virtual environment (`.venv`) is already configured to reuse the `google-genai` and `python-dotenv` packages installed on your machine (keeping disk and RAM usage minimal).

In PowerShell, run:

```powershell
.\.venv\Scripts\Activate.ps1
```

*(If you ever want a completely isolated `.venv` later, delete `.venv`, run `python -m venv .venv`, activate it, and run `pip install -r requirements.txt`.)*

### 2. Add Your Free Gemini API Key

1. Go to [Google AI Studio](https://aistudio.google.com/apikey) and create a free API key.
2. Open the `.env` file in this folder.
3. Replace `your_gemini_api_key_here` with your real API key:

```env
GEMINI_API_KEY=your_real_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

> **Security Tip:** Never share your `.env` file or push it to GitHub. It is already listed in `.gitignore`.

### 3. Verify Your Configuration Safely

```powershell
python main.py --check
```

This prints your model and setup status **without ever showing your API key**.

### 4. Start Chatting with NEXORA AI (Desktop UI, Voice, or Text)

Modern Desktop-Style UI (recommended):
```powershell
python main.py --ui
```
Opens automatically at `http://127.0.0.1:8000` (localhost only). Use `--port 8080` to change the port or `--no-browser` to skip auto-opening.

Text mode (terminal):
```powershell
python main.py
```

Voice check (tests microphone detection & speaker TTS without calling Gemini):
```powershell
python main.py --voice-check
```

Voice mode (continuous voice conversation):
```powershell
python main.py --voice
```

Or send a single message:

```powershell
python main.py --once "Explain Python lists with a simple example."
```

#### Built-in CLI Commands (work offline too)

| Command | Action |
|---|---|
| `/voice` | Switch into continuous voice conversation mode (keeps chat context) |
| `/help` | Show available commands |
| `/status` | Show model, voice settings, API key status, and turns used |
| `/reset` | Clear the current conversation context |
| `/exit` or `/quit` | Exit NEXORA AI |

#### Spoken Voice Commands (inside voice mode)

- **Exit:** `"exit"`, `"quit"`, `"stop"`, `"stop listening"`, `"goodbye"`, `"bye"` (or press `Ctrl+C`)
- **Reset context:** `"reset conversation"`, `"clear chat"`, `"start over"`
- **Switch back to text:** type `/text` when prompted (or automatically if no microphone is found)

> **Why `sounddevice` instead of `PyAudio`?** On Python 3.14 Windows, `PyAudio` has no prebuilt wheel and requires C++ Build Tools to compile. `sounddevice` ships a lightweight prebuilt wheel with PortAudio bundled, keeping setup simple and RAM usage low.

---

## Switching AI Models

Change `GEMINI_MODEL` in `.env`—no Python code changes required:

- `gemini-3.5-flash-lite` (default – ultra-lightweight, fast, free tier)
- `gemini-2.5-flash`
- `gemini-3.6-flash`
- `gemini-flash-latest` (tracks the latest Flash model; may occasionally return `503` during high demand)

---

## Running Unit Tests

All Phase 1 unit tests use mocked Gemini responses (no internet or API key required):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Troubleshooting

- **API key rejected (400/401/403):** Confirm `GEMINI_API_KEY` in `.env` has no extra spaces or quotes.
- **Model not found (404):** Try updating `GEMINI_MODEL` in `.env` (for example `gemini-flash-latest` or `gemini-2.5-flash`).
- **Rate limit (429):** Free-tier requests have per-minute/per-day limits. Wait a short moment and retry.
- **No internet:** Gemini reasoning needs internet access. Local CLI commands (`/help`, `/status`, `/reset`, `/exit`) continue to work offline.

---

## Development Roadmap

- [x] **Phase 1** – Foundation and AI Brain (text chat, `.env` security, error handling, unit tests)
- [x] **Phase 2** – Voice Assistant (microphone, speech-to-text, `pyttsx3` text-to-speech, text fallback)
- [x] **Phase 3** – Memory System (SQLite persistent storage, categories, confirmation-protected delete, UI Manager)
- [x] **Phase 4** – Agentic AI (LangGraph workflow + approved safe tools with permission checks)
- [x] **Phase 5** – Daily Life Manager (tasks, calendar, reminders, notes, expenses, daily summary)
- [x] **Phase 6** – Study Assistant (9 subjects, tutor, MCQ quizzes, safe coding tutor, mock interviews, planner)
- [x] **Phase 7** – Career Assistant (readiness dashboard, resume review, live job search, skill gap, adaptive interviews, projects)
- [x] **Phase 8** – Automation Engine (timezone-aware scheduler, workflows, reports, safe file organizer, notifications & audit logs)
- [x] **Phase 9** – Advanced Dashboard & Professional UI/UX (Home Dashboard, 13-item collapsible sidebar, Voice stage, analytics charts, global search, quick actions, dark/light themes)
- [x] **Phase 10** – Testing, Security, Diagnostics, Backup/Restore, Documentation & Windows Deployment (`v1.0.0`)
