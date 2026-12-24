"""Automation Engine: Scheduler, Multi-step Workflows, Reports & Safe File Organizer (Phase 8).

Security & Reliability:
- Three permission tiers: `safe`, `confirm`, `prohibited`.
- Never executes arbitrary shell commands or Gemini-generated code.
- File organization starts in dry-run preview mode, strictly stays inside approved
  workspace folders (default `data/`), detects SHA-256 duplicates, and never deletes files.
- Execution timeouts protect background jobs; all logs scrub API keys.
- Reuses existing SQLite stores (`DailyLifeStore`, `StudyStore`, `CareerStore`).
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.automation.store import (
    DEFAULT_TIMEZONE,
    AutomationStore,
    AutomationStoreError,
    now_local,
    scrub_secrets,
)
from app.career import CareerStore
from app.config import PROJECT_ROOT
from app.study import StudyStore
from app.tasks import DailyLifeStore

logger = logging.getLogger(__name__)

SAFE_ACTIONS: set[str] = {
    "daily_report",
    "weekly_study_report",
    "pending_tasks_summary",
    "learning_progress_summary",
    "career_summary",
    "daily_study_workflow",
    "reminder_alert",
    "file_preview",
}

CONFIRM_ACTIONS: set[str] = {
    "file_organize_apply",
    "send_email",
    "publish_content",
    "modify_settings",
}

PROHIBITED_ACTIONS: set[str] = {
    "financial_transaction",
    "purchase",
    "permanent_delete",
    "shell_command",
    "arbitrary_code",
}

_FILE_CATEGORIES: dict[str, set[str]] = {
    "Documents": {".pdf", ".docx", ".doc", ".txt", ".md", ".pptx"},
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"},
    "Code": {".py", ".java", ".js", ".ts", ".html", ".css", ".sql"},
    "Data": {".csv", ".json", ".xml", ".xlsx", ".db"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
}

_WAKE_PREFIX_RE = re.compile(r"^(?:hey\s+)?(?:nexora|manii)(?:\s+ai)?[,:\s]+", re.IGNORECASE)
_TIME_12H_RE = re.compile(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.IGNORECASE)
_TIME_24H_RE = re.compile(r"\bat\s+(\d{1,2}):(\d{2})\b", re.IGNORECASE)


@dataclass(frozen=True)
class AutomationCommandResult:
    reply: str
    action: str


def classify_action_permission(action_type: str) -> str:
    """Return 'safe', 'confirm', or 'prohibited' for any requested action."""
    key = (action_type or "").strip().lower()
    if key in SAFE_ACTIONS:
        return "safe"
    if key in CONFIRM_ACTIONS:
        return "confirm"
    return "prohibited"


def _extract_hhmm(text: str, default: str = "09:00") -> str:
    m12 = _TIME_12H_RE.search(text)
    if m12:
        h = int(m12.group(1))
        mi = int(m12.group(2) or 0)
        ampm = m12.group(3).lower()
        if 1 <= h <= 12 and 0 <= mi <= 59:
            if ampm == "pm" and h != 12:
                h += 12
            elif ampm == "am" and h == 12:
                h = 0
            return f"{h:02d}:{mi:02d}"
    m24 = _TIME_24H_RE.search(text)
    if m24:
        h, mi = int(m24.group(1)), int(m24.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f"{h:02d}:{mi:02d}"
    return default


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _category_for_file(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for cat, exts in _FILE_CATEGORIES.items():
        if ext in exts:
            return cat
    return "Other"


class AutomationEngine:
    """Executes approved scheduled jobs, multi-step workflows, reports & file previews."""

    def __init__(
        self,
        store: AutomationStore,
        *,
        life_store: DailyLifeStore | None = None,
        study_store: StudyStore | None = None,
        career_store: CareerStore | None = None,
        approved_base_dir: Path | None = None,
        poll_seconds: float = 20.0,
        job_timeout_seconds: float = 10.0,
    ) -> None:
        self.store = store
        self.life_store = life_store
        self.study_store = study_store
        self.career_store = career_store
        self.approved_base_dir = (approved_base_dir or (PROJECT_ROOT / "data")).resolve()
        self.poll_seconds = max(1.0, float(poll_seconds))
        self.job_timeout_seconds = max(1.0, float(job_timeout_seconds))

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._notif_lock = threading.Lock()
        self._notifications: list[dict[str, Any]] = []

    # ---------------- NOTIFICATIONS ----------------
    def push_notification(self, title: str, message: str, level: str = "info") -> None:
        with self._notif_lock:
            self._notifications.append(
                {
                    "title": title,
                    "message": scrub_secrets(message)[:300],
                    "level": level,
                    "timestamp": now_local(self.store.timezone_name).strftime("%Y-%m-%d %H:%M"),
                }
            )

    def pop_notifications(self) -> list[dict[str, Any]]:
        with self._notif_lock:
            out = list(self._notifications)
            self._notifications.clear()
        return out

    # ---------------- REPORTS (100% offline SQLite!) ----------------
    def generate_report(self, report_type: str = "daily_productivity") -> dict[str, Any]:
        kind = (report_type or "daily_productivity").strip().lower()
        today = now_local(self.store.timezone_name).strftime("%Y-%m-%d")

        if kind in ("daily_productivity", "daily_report"):
            if self.life_store is None:
                return {"type": kind, "title": "Daily Productivity Report", "summary": "Daily Life DB not connected."}
            s = self.life_store.build_daily_summary(today)
            text = (
                f"Daily Productivity Report ({today} | {self.store.timezone_name}):\n"
                f"- Completed tasks today: {len(s['completed_today'])}\n"
                f"- Pending tasks: {len(s['pending_tasks'])}\n"
                f"- Today's schedule items: {len(s['today_schedule'])}\n"
                f"- Upcoming reminders: {len(s['upcoming_reminders'])}\n"
                f"- Expenses today: ₹{s['expenses']['daily_total']:.2f} (month: ₹{s['expenses']['monthly_total']:.2f})"
            )
            return {"type": "daily_productivity", "title": "Daily Productivity Report", "summary": text, "data": s}

        if kind in ("weekly_study", "weekly_study_report", "learning_progress", "learning_progress_summary"):
            if self.study_store is None:
                return {"type": kind, "title": "Weekly Study Report", "summary": "Study DB not connected."}
            ov = self.study_store.get_progress_overview()
            week_total = sum(w["count"] for w in ov["weekly_activity"])
            text = (
                f"Weekly Study & Learning Report ({today}):\n"
                f"- Overall topic progress: {ov['overall_progress_pct']}% ({ov['topics_completed']}/{ov['total_topics']})\n"
                f"- 7-day learning activities: {week_total}\n"
                f"- Quizzes taken: {ov['quiz_count']} (avg {ov['avg_quiz_pct']}%)\n"
                f"- Current streak: {ov['streak_days']} day(s)\n"
                f"- Strengths: {', '.join(ov['strengths']) or 'None yet'}\n"
                f"- Focus areas: {', '.join(ov['weaknesses']) or 'None flagged'}"
            )
            return {"type": kind, "title": "Weekly Study Report", "summary": text, "data": ov}

        if kind in ("pending_tasks", "pending_tasks_summary"):
            if self.life_store is None:
                return {"type": kind, "title": "Pending Tasks Summary", "summary": "Daily Life DB not connected."}
            tasks = self.life_store.list_tasks(status="pending")
            lines = [f"Pending Tasks Summary ({len(tasks)} pending):"]
            for t in tasks[:10]:
                lines.append(f"- [#{t.id} | {t.priority}] {t.title}")
            return {"type": "pending_tasks", "title": "Pending Tasks Summary", "summary": "\n".join(lines)}

        if kind in ("career_preparation", "career_summary"):
            if self.career_store is None:
                return {"type": kind, "title": "Career Preparation Summary", "summary": "Career DB not connected."}
            ov = self.career_store.get_dashboard_overview()
            text = (
                f"Career Preparation Summary ({today}):\n"
                f"- Placement readiness: {ov['readiness_pct']}%\n"
                f"- Skills tracked: {len(ov['skills'])} (avg {ov['avg_skill_pct']}%)\n"
                f"- Active applications: {len(ov['jobs'])}\n"
                f"- Portfolio projects: {len(ov['projects'])}\n"
                f"- Upcoming deadlines: {len(ov['upcoming_deadlines'])}"
            )
            return {"type": "career_preparation", "title": "Career Preparation Summary", "summary": text, "data": ov}

        raise ValueError(f"Unknown report type '{report_type}'.")

    # ---------------- SAFE FILE ORGANIZATION ----------------
    def _resolve_approved_folder(self, relative_folder: str = "") -> Path:
        base = self.approved_base_dir.resolve()
        base.mkdir(parents=True, exist_ok=True)
        rel = (relative_folder or "").strip().replace("\\", "/").lstrip("/")
        if ".." in rel.split("/"):
            raise PermissionError("Path traversal outside approved directories is not allowed.")
        target = (base / rel).resolve() if rel else base
        if target != base and base not in target.parents:
            raise PermissionError("Access denied: folder is outside the approved data/ directory.")
        if not target.exists() or not target.is_dir():
            raise ValueError(f"Approved folder '{rel or 'data'}' does not exist.")
        return target

    def preview_file_organization(self, relative_folder: str = "") -> dict[str, Any]:
        """Dry-run file scan: lists files, detects SHA-256 duplicates, suggests folders."""
        folder = self._resolve_approved_folder(relative_folder)
        files: list[dict[str, Any]] = []
        hash_map: dict[str, list[str]] = {}
        suggested_moves: list[dict[str, str]] = []

        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file() or entry.name == ".gitkeep":
                continue
            file_hash = _file_sha256(entry)
            cat = _category_for_file(entry.name)
            files.append({"name": entry.name, "size_bytes": entry.stat().st_size, "suggested_folder": cat})
            hash_map.setdefault(file_hash, []).append(entry.name)
            suggested_moves.append({"file": entry.name, "destination": f"{cat}/{entry.name}"})

        duplicates = [names for names in hash_map.values() if len(names) > 1]
        self.store.add_log(
            None,
            "File Organization Preview",
            "file_preview",
            "safe",
            "preview",
            output_summary=f"Scanned {len(files)} file(s), {len(duplicates)} duplicate group(s).",
        )
        return {
            "folder": str(folder.relative_to(PROJECT_ROOT)) if PROJECT_ROOT in folder.parents or folder == PROJECT_ROOT else str(folder),
            "file_count": len(files),
            "files": files,
            "duplicates": duplicates,
            "suggested_moves": suggested_moves,
            "dry_run": True,
        }

    def apply_file_organization(self, relative_folder: str = "", approved: bool = False) -> dict[str, Any]:
        """Move files into suggested category folders ONLY after explicit approval."""
        if not approved:
            self.store.add_log(
                None,
                "File Organization Apply",
                "file_organize_apply",
                "confirm",
                "blocked",
                error_message="Explicit user approval required before moving files.",
            )
            raise PermissionError("Explicit confirmation (approved=true) is required before moving files.")

        folder = self._resolve_approved_folder(relative_folder)
        moved: list[dict[str, str]] = []
        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file() or entry.name == ".gitkeep":
                continue
            cat = _category_for_file(entry.name)
            dest_dir = folder / cat
            dest_dir.mkdir(exist_ok=True)
            dest = dest_dir / entry.name
            counter = 1
            while dest.exists():
                dest = dest_dir / f"{entry.stem}_{counter}{entry.suffix}"
                counter += 1
            shutil.move(str(entry), str(dest))
            moved.append({"from": entry.name, "to": f"{cat}/{dest.name}"})

        self.store.add_log(
            None,
            "File Organization Apply",
            "file_organize_apply",
            "confirm",
            "success",
            output_summary=f"Moved {len(moved)} file(s) safely (no files deleted).",
        )
        self.push_notification("Files Organized", f"Moved {len(moved)} file(s) inside approved folder.", "success")
        return {"moved_count": len(moved), "moved": moved}

    # ---------------- WORKFLOW / JOB EXECUTION ----------------
    def _execute_step(self, step: dict[str, Any]) -> str:
        action = str(step.get("action") or "").strip().lower()
        perm = classify_action_permission(action)
        if perm == "prohibited":
            raise PermissionError(f"Action '{action}' is prohibited without explicit authorization.")
        if perm == "confirm" and not step.get("approved", False):
            raise PermissionError(f"Action '{action}' requires explicit confirmation before execution.")

        if action == "daily_report":
            return self.generate_report("daily_productivity")["summary"]
        if action in ("weekly_study_report", "learning_progress_summary"):
            return self.generate_report("weekly_study")["summary"]
        if action == "pending_tasks_summary":
            return self.generate_report("pending_tasks")["summary"]
        if action == "career_summary":
            return self.generate_report("career_preparation")["summary"]
        if action == "reminder_alert":
            msg = str(step.get("message") or "Scheduled NEXORA AI reminder.")
            self.push_notification("Scheduled Reminder", msg, "info")
            return f"Notified: {msg}"
        if action == "file_preview":
            prev = self.preview_file_organization(str(step.get("folder") or ""))
            return f"Previewed {prev['file_count']} file(s), {len(prev['duplicates'])} duplicate group(s)."
        if action == "daily_study_workflow":
            parts: list[str] = []
            if self.study_store is not None:
                plans = [p for p in self.study_store.list_study_plans() if not p["completed"]]
                parts.append(f"1. Study plans pending: {len(plans)}")
            if self.life_store is not None:
                tasks = self.life_store.list_tasks(status="pending")
                parts.append(f"2. Pending tasks: {len(tasks)}")
            if self.study_store is not None:
                parts.append("3. " + self.generate_report("weekly_study")["summary"].splitlines()[0])
            msg = " | ".join(parts) or "Daily study workflow checked."
            self.push_notification("Daily Study Workflow", msg, "success")
            return msg
        raise ValueError(f"Unsupported automation action '{action}'.")

    def execute_automation(self, automation: dict[str, Any], *, advance_schedule: bool = True) -> dict[str, Any]:
        """Run all steps of a scheduled job or workflow with timeout and audit logging."""
        aid = int(automation["id"])
        name = str(automation["name"])
        cfg = automation.get("action_config") or {}
        steps = cfg.get("steps")
        if not isinstance(steps, list) or not steps:
            steps = [cfg]

        outputs: list[str] = []
        primary_action = str(steps[0].get("action") or "daily_report")
        primary_perm = classify_action_permission(primary_action)

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                for step in steps:
                    future = pool.submit(self._execute_step, step)
                    outputs.append(future.result(timeout=self.job_timeout_seconds))
            summary = "\n".join(outputs)
            self.store.add_log(aid, name, primary_action, primary_perm, "success", output_summary=summary)
            updated = self.store.mark_finished(aid, "success", advance_schedule=advance_schedule)
            self.push_notification(f"Completed: {name}", outputs[-1][:140], "success")
            return {"status": "success", "output": summary, "automation": updated}
        except FutureTimeout:
            err = f"Timed out after {self.job_timeout_seconds}s."
            self.store.add_log(aid, name, primary_action, primary_perm, "failed", error_message=err)
            updated = self.store.mark_finished(aid, "failed", error_message=err, advance_schedule=advance_schedule)
            self.push_notification(f"Failed: {name}", err, "error")
            return {"status": "failed", "error": err, "automation": updated}
        except PermissionError as exc:
            err = str(exc)
            self.store.add_log(aid, name, primary_action, "prohibited", "blocked", error_message=err)
            updated = self.store.mark_finished(aid, "failed", error_message=err, advance_schedule=advance_schedule)
            self.push_notification(f"Blocked: {name}", err, "error")
            return {"status": "blocked", "error": err, "automation": updated}
        except Exception as exc:
            err = scrub_secrets(str(exc))
            self.store.add_log(aid, name, primary_action, primary_perm, "failed", error_message=err)
            updated = self.store.mark_finished(aid, "failed", error_message=err, advance_schedule=advance_schedule)
            self.push_notification(f"Failed: {name}", err, "error")
            return {"status": "failed", "error": err, "automation": updated}

    def run_due_jobs(self, now_str: str | None = None) -> list[dict[str, Any]]:
        """Claim and execute any due enabled jobs (atomic lock prevents duplicates)."""
        results: list[dict[str, Any]] = []
        for job in self.store.try_claim_due(now_str=now_str):
            results.append(self.execute_automation(job, advance_schedule=True))
        return results

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_due_jobs()
            except Exception as exc:
                logger.warning("Scheduler loop error: %s", scrub_secrets(str(exc)))
            self._stop_event.wait(self.poll_seconds)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="manii-automation-scheduler"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    # ---------------- VOICE / TEXT COMMANDS ----------------
    def handle_command(self, raw_message: str) -> AutomationCommandResult | None:
        cleaned = _WAKE_PREFIX_RE.sub("", (raw_message or "").strip()).strip()
        lowered = cleaned.lower().rstrip(".!?")

        if re.search(r"\bcreate\s+(?:a\s+)?daily\s+study\s+(?:automation|workflow)\b", lowered):
            job = self.store.create_automation(
                name="Daily Study Workflow",
                trigger_type="daily",
                schedule_value="09:00",
                automation_type="workflow",
                action_config={
                    "steps": [
                        {"action": "daily_study_workflow"},
                        {"action": "pending_tasks_summary"},
                    ]
                },
            )
            return AutomationCommandResult(
                reply=f"Created workflow #{job['id']}: '{job['name']}' (daily at 09:00 {self.store.timezone_name}, next run: {job['next_run_at']}).",
                action="created",
            )

        m_daily = re.match(r"^(?:remind\s+me\s+)?every\s+day\s+(?:at\s+.+?\s+)?(?:to\s+)?(.+)$", cleaned, re.IGNORECASE)
        if m_daily and "every day" in lowered:
            time_str = _extract_hhmm(cleaned, "20:00")
            task_txt = re.sub(r"^(?:remind\s+me\s+)?every\s+day\s*(?:at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?\s*(?:to\s+)?", "", cleaned, flags=re.IGNORECASE).strip(" .")
            job = self.store.create_automation(
                name=f"Daily: {task_txt[:40]}",
                trigger_type="daily",
                schedule_value=time_str,
                action_config={"action": "reminder_alert", "message": task_txt},
            )
            return AutomationCommandResult(
                reply=f"Scheduled daily automation #{job['id']} at {time_str} ({self.store.timezone_name}): '{task_txt}'. Next run: {job['next_run_at']}.",
                action="created",
            )

        if re.search(r"\bweekly\s+report\s+every\s+sunday\b|\bevery\s+sunday\b.*\bweekly\s+report\b", lowered):
            time_str = _extract_hhmm(cleaned, "18:00")
            job = self.store.create_automation(
                name="Weekly Study Report",
                trigger_type="weekly",
                schedule_value=f"Sunday {time_str}",
                action_config={"action": "weekly_study_report"},
            )
            return AutomationCommandResult(
                reply=f"Scheduled weekly report #{job['id']} every Sunday at {time_str} ({self.store.timezone_name}). Next run: {job['next_run_at']}.",
                action="created",
            )

        if re.search(r"\b(show|list|view)\s+(?:my\s+)?(?:scheduled\s+)?automations\b", lowered):
            jobs = self.store.list_automations()
            if not jobs:
                return AutomationCommandResult(reply="No automations scheduled yet.", action="listed")
            lines = [f"Scheduled automations ({len(jobs)} | {self.store.timezone_name}):"]
            for j in jobs:
                state_lbl = "ACTIVE" if j["enabled"] else "PAUSED"
                lines.append(f"- [#{j['id']} | {state_lbl} | {j['trigger_type']}] {j['name']} (next: {j['next_run_at'] or '—'})")
            return AutomationCommandResult(reply="\n".join(lines), action="listed")

        cleaned_nopunct = cleaned.rstrip(".!?").strip()
        m_pause = re.match(r"^(?:pause|disable|stop)\s+(?:my\s+)?(.+?)(?:\s+workflow|\s+automation|\s+routine)?$", cleaned_nopunct, re.IGNORECASE)
        if m_pause and any(w in lowered for w in ("workflow", "automation", "routine")):
            keyword = m_pause.group(1).strip().lower()
            for j in self.store.list_automations():
                if keyword in j["name"].lower() or (keyword in ("daily", "study") and j["enabled"]):
                    self.store.update_automation(j["id"], enabled=False)
                    return AutomationCommandResult(reply=f"Paused automation #{j['id']}: '{j['name']}'.", action="paused")
            return AutomationCommandResult(reply=f"No matching automation found for '{keyword}'.", action="not_found")

        m_resume = re.match(r"^(?:resume|enable|start)\s+(?:my\s+)?(.+?)(?:\s+workflow|\s+automation|\s+routine)?$", cleaned_nopunct, re.IGNORECASE)
        if m_resume and any(w in lowered for w in ("workflow", "automation", "routine")):
            keyword = m_resume.group(1).strip().lower()
            for j in self.store.list_automations():
                if keyword in j["name"].lower() or not j["enabled"]:
                    upd = self.store.update_automation(j["id"], enabled=True)
                    return AutomationCommandResult(reply=f"Resumed automation #{upd['id']}: '{upd['name']}'. Next run: {upd['next_run_at']}.", action="resumed")
            return AutomationCommandResult(reply=f"No paused automation found matching '{keyword}'.", action="not_found")

        if re.search(r"\bpreview\b.*\bfiles?\b|\borganize\s+files\b", lowered):
            prev = self.preview_file_organization("")
            return AutomationCommandResult(
                reply=(
                    f"Dry-run preview for '{prev['folder']}': {prev['file_count']} file(s), "
                    f"{len(prev['duplicates'])} duplicate group(s). Open Automation -> File Organizer "
                    "to review and explicitly confirm any moves."
                ),
                action="file_preview",
            )

        return None
