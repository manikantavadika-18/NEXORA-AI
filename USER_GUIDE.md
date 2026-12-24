# NEXORA AI v1.0.0 — User Guide

NEXORA AI runs locally on **http://127.0.0.1:8000** with 13 sidebar sections backed by your local SQLite databases and Google Gemini API.

## Quick Keyboard Shortcuts
- **`Ctrl + K`** — Jump to AI Chat input
- **`Ctrl + Shift + K`** — Focus Global Search across all modules
- **`Enter`** / **`Shift + Enter`** — Send message / new line
- **`Ctrl + F5`** — Hard-refresh browser after updates

## Sidebar Modules

1. **Home Dashboard** — Live clock (`Asia/Kolkata`), real KPI cards, Task Completion donut chart, 7-day Study Sessions bar chart (with exact `Completed ÷ Curriculum Topics` formula), Career & Automation health bars, Quick Action drawer (`+ Task`, `+ Note`, `+ Reminder`), and unified **Recent Activity & Conversations** (`All` / `Chat` / `Automation` / `Study`).
2. **AI Chat** — Multi-turn Gemini chat with typing indicator, optional live web search (globe toggle, default ON), source citations, voice playback (`Speak`), and LangGraph tool routing.
3. **Voice Assistant** — Dedicated animated orb + 9-bar waveform, explicit `Idle` / `Listening` / `Processing` / `Speaking` pills, microphone button, live transcript mirror, and text fallback (`Send & Speak`).
4. **Personal Memory** — SQLite memory (`manii_memory.db`) across 7 categories. Say/type *"Remember that..."*, *"Show my saved memories"*, *"Update..."*, or *"Delete..."* (confirmation required). Never saves passwords or API keys.
5. **Tasks** — Priority (`high`/`medium`/`low`), due dates, completion toggle, and confirmation-protected delete.
6. **Calendar** — Daily time-blocked schedule items.
7. **Reminders** — One-time, daily, and weekly reminder alerts while NEXORA AI is running.
8. **Notes** — Categorized notes with live keyword search.
9. **Expense Tracker** — Log spending with daily & monthly totals (never executes real payments).
10. **Study Assistant** — 9 subjects (108 topics), AI Tutor, MCQ Quiz engine (no-repeat tracking), safe static Python/Java Coding Tutor (never runs arbitrary code), Mock Interviews, and Study Planner with spaced revision.
11. **Career Assistant** — Placement readiness score, Goals & Milestones, Resume Assistant (`.txt`/`.md`/`.pdf` upload up to 5 MB), Job Tracker + live opportunity search with sources, Skill Gap Analyzer, adaptive Technical/HR/Company mock interviews, and Project Portfolio + README drafting.
12. **Automation Center** — Timezone-aware scheduler (`once`/`daily`/`weekly`/`monthly`, `Asia/Kolkata`), multi-step workflows, offline SQLite reports, safe `data/` File Organizer (dry-run preview + SHA-256 duplicates + explicit confirm move), and secret-scrubbed execution audit logs.
13. **Settings** — Dark Navy / Clean Light theme switcher, Default Startup View, Notification toggle, Web Search default, Voice controls, and safe masked AI configuration.

## Useful Voice & Chat Commands
- *"Remember that my goal is to become a GenAI Engineer."*
- *"Add a task to study Python loops."*
- *"Remind me every day at 8 PM to practise Python."*
- *"Create a daily study automation."*
- *"Generate my weekly report every Sunday."*
- *"Pause my study workflow."* / *"Resume my daily routine."*
- *"Show my scheduled automations."*
- *"Find current GenAI Engineer internships."*
- *"Teach me Python functions."*

## Backups & Diagnostics
- Create atomic SQLite backups into `data/backups/`:
  ```powershell
  .\.venv\Scripts\python.exe main.py --backup
  ```
- Print safe system diagnostics (never prints API keys):
  ```powershell
  .\.venv\Scripts\python.exe main.py --diagnose
  ```
