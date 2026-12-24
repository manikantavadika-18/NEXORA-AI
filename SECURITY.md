# NEXORA AI v1.0.0 — Security & Privacy Policy

## 1. Secrets & Credentials
- API keys live **exclusively** in `.env` (excluded by `.gitignore`).
- `.env.example` contains placeholder values only.
- Frontend HTML/CSS/JS **never** receives or stores `GEMINI_API_KEY`.
- `Settings.__repr__`, `safe_summary()`, `/api/status`, and `/api/diagnostics` only expose `<configured>` or `<not configured>`.
- `SecretRedactingFilter` automatically scrubs API keys (`AIza...`, `sk-...`, `Bearer ...`, `api_key=...`) from console and rotating log files (`logs/manii_ai.log`, 1 MB × 3 backups).

## 2. Database & File Safety
- All SQLite queries use **parameterized SQL** (`?` placeholders) — zero f-string SQL injection vectors.
- Databases stay local inside `database/` (`manii_memory.db`, `manii_life.db`, `manii_study.db`) and are ignored by `.gitignore`.
- Atomic backups use `sqlite3.Connection.backup()` with `PRAGMA integrity_check` verification before restoration; pre-restore safety copies are created automatically.
- Resume uploads are capped at **5 MB** and processed locally with no publishing.
- File Organizer is strictly sandboxed inside `data/` with path-traversal rejection (`..`), SHA-256 duplicate detection, dry-run preview by default, explicit `approved=true` confirmation before moving, and zero automatic deletion.

## 3. Execution Boundaries & 3-Tier Automation Permissions
- **Localhost only:** FastAPI binds strictly to `127.0.0.1`.
- **HTTP Security Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and strict `Content-Security-Policy` (`default-src 'self'`).
- **No XSS:** Frontend uses DOM `textContent` / `createElement` (`innerHTML` count: **0**).
- **No arbitrary execution:** No `os.system`, no `subprocess`, no `eval`/`exec` on user or Gemini output. Calculator uses Python `ast`; Coding Tutor uses static AST inspection only.
- **3-Tier Automation Policy:**
  - `safe`: local SQLite reports, summaries, read-only file previews, scheduled reminder alerts.
  - `confirm`: moving/organizing files (`approved=true` required), external actions.
  - `prohibited`: shell commands, arbitrary code, permanent deletion, purchases, financial transactions (`403` blocked at both API creation and runtime execution).
- **Confirmation guards:** All `DELETE` API endpoints require `?confirmed=true`; sensitive chat requests stop at the LangGraph `permission_gate`.

## 4. Reporting & Static Audit Result
- Static scan across `app/` and `frontend/`: **0 hardcoded secrets**, **0 `innerHTML` uses**, **0 SQL f-strings**, **0 unsafe `eval`/`exec`/`subprocess`/`os.system` calls**.
- Never share `.env`, `database/*.db`, or `data/backups/` publicly.
