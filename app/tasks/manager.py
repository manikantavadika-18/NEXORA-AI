"""Natural-language Daily Life Manager & background reminder watcher (Phase 5).

Supports both typed and spoken commands (optionally prefixed with "MANII AI,"):
- Tasks:     "Add a task to study Python", "Show my pending tasks", "Complete task #1"
- Schedule:  "Schedule DSA practice today at 6 pm", "Show today's schedule"
- Reminders: "Remind me to complete my project tomorrow at 10 am"
- Notes:     "Save a note about LangGraph", "Search notes for LangGraph"
- Expenses:  "Record an expense of 100 rupees for food", "Show my expenses"
- Summary:   "Give me today's summary"
- Safe confirmation required before deleting any record via chat/voice!
"""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from app.tasks.store import (
    DailyLifeStore,
    EXPENSE_CATEGORIES,
    LifeStoreError,
    NOTE_CATEGORIES,
    ReminderRecord,
    validate_choice,
)

logger = logging.getLogger(__name__)

_WAKE_PREFIX_RE = re.compile(r"^(?:hey\s+)?(?:nexora|manii)(?:\s+ai)?[,:\s]+", re.IGNORECASE)
_TIME_12H_RE = re.compile(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.IGNORECASE)
_TIME_24H_RE = re.compile(r"\bat\s+(\d{1,2}):(\d{2})\b", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")

_CONFIRM_YES = {"yes", "y", "yeah", "yep", "confirm", "sure", "yes delete", "delete it", "ok"}
_CONFIRM_NO = {"no", "n", "nope", "cancel", "never mind", "nevermind", "keep it", "stop"}


@dataclass(frozen=True)
class LifeCommandResult:
    """Result when a message is handled by the Daily Life Manager."""

    reply: str
    action: str
    pending_confirmation: bool = False


def _strip_wake_prefix(text: str) -> str:
    return _WAKE_PREFIX_RE.sub("", (text or "").strip()).strip()


def _parse_relative_date(text: str) -> str:
    lowered = text.lower()
    iso = _ISO_DATE_RE.search(text)
    if iso:
        return iso.group(1)
    if "day after tomorrow" in lowered:
        return (date.today() + timedelta(days=2)).strftime("%Y-%m-%d")
    if "tomorrow" in lowered:
        return (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
    return date.today().strftime("%Y-%m-%d")


def _parse_time_str(text: str, default: str = "09:00") -> str:
    m12 = _TIME_12H_RE.search(text)
    if m12:
        hour = int(m12.group(1))
        minute = int(m12.group(2) or 0)
        ampm = m12.group(3).lower()
        if 1 <= hour <= 12 and 0 <= minute <= 59:
            if ampm == "pm" and hour != 12:
                hour += 12
            elif ampm == "am" and hour == 12:
                hour = 0
            return f"{hour:02d}:{minute:02d}"
    m24 = _TIME_24H_RE.search(text)
    if m24:
        hour = int(m24.group(1))
        minute = int(m24.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    return default


def _parse_priority(text: str) -> str:
    lowered = text.lower()
    if any(w in lowered for w in ("high priority", "urgent", "important")):
        return "high"
    if "low priority" in lowered:
        return "low"
    return "medium"


def _strip_time_and_date_phrases(text: str) -> str:
    cleaned = _TIME_12H_RE.sub("", text)
    cleaned = _TIME_24H_RE.sub("", cleaned)
    cleaned = _ISO_DATE_RE.sub("", cleaned)
    cleaned = re.sub(
        r"\b(day after tomorrow|tomorrow|today|every\s+day|daily|every\s+week|weekly|"
        r"high\s+priority|medium\s+priority|low\s+priority)\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.-:")
    return cleaned


def _format_summary_text(summary: dict[str, Any]) -> str:
    exp = summary["expenses"]
    lines = [f"Daily Summary for {summary['date']}:"]
    lines.append(f"- Completed tasks today: {len(summary['completed_today'])}")
    lines.append(f"- Pending tasks: {len(summary['pending_tasks'])}")
    for t in summary["pending_tasks"][:4]:
        lines.append(f"  • [#{t['id']} | {t['priority']}] {t['title']}")
    lines.append(f"- Today's schedule items: {len(summary['today_schedule'])}")
    for s in summary["today_schedule"][:4]:
        lines.append(f"  • {s['start_time']} — {s['title']}")
    lines.append(f"- Upcoming active reminders: {len(summary['upcoming_reminders'])}")
    for r in summary["upcoming_reminders"][:3]:
        lines.append(f"  • {r['due_at']} — {r['message']}")
    lines.append(
        f"- Expenses: ₹{exp['daily_total']:.2f} today | ₹{exp['monthly_total']:.2f} this month ({exp['month']})"
    )
    lines.append(f"- Important / recent notes: {len(summary['important_notes'])}")
    return "\n".join(lines)


class ReminderNotifier:
    """Lightweight daemon thread checking due reminders while NEXORA AI is running."""

    def __init__(self, store: DailyLifeStore, poll_seconds: float = 15.0) -> None:
        self.store = store
        self.poll_seconds = max(1.0, float(poll_seconds))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._queue_lock = threading.Lock()
        self._notifications: list[dict[str, Any]] = []

    def check_now(self) -> list[dict[str, Any]]:
        """Check and queue any due reminders immediately."""
        try:
            due = self.store.claim_due_reminders()
        except LifeStoreError as exc:
            logger.warning("Reminder check skipped: %s", exc)
            return []
        items: list[dict[str, Any]] = []
        for rec in due:
            payload = {
                "id": rec.id,
                "message": rec.message,
                "due_at": rec.due_at,
                "recurrence": rec.recurrence,
                "triggered_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
            items.append(payload)
        if items:
            with self._queue_lock:
                self._notifications.extend(items)
        return items

    def pop_notifications(self) -> list[dict[str, Any]]:
        with self._queue_lock:
            pending = list(self._notifications)
            self._notifications.clear()
        return pending

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self.check_now()
            self._stop_event.wait(self.poll_seconds)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            daemon=True,
            name="manii-reminder-notifier",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


class DailyLifeManager:
    """Coordinates natural-language Daily Life commands with safe delete confirmation."""

    def __init__(self, store: DailyLifeStore) -> None:
        self.store = store
        self._lock = threading.Lock()
        self._pending_delete: tuple[str, int, str] | None = None  # (entity, id, label)

    def has_pending_confirmation(self) -> bool:
        with self._lock:
            return self._pending_delete is not None

    def clear_pending(self) -> None:
        with self._lock:
            self._pending_delete = None

    def handle_command(self, raw_message: str) -> LifeCommandResult | None:
        """Handle explicit Daily Life commands for both text and voice."""
        cleaned = _strip_wake_prefix(raw_message)
        if not cleaned:
            return None
        lowered = cleaned.lower().rstrip(".!?,")

        # 1. Pending delete confirmation first.
        with self._lock:
            pending = self._pending_delete
        if pending is not None:
            entity, record_id, label = pending
            if lowered in _CONFIRM_YES:
                with self._lock:
                    self._pending_delete = None
                return self._execute_delete(entity, record_id, label)
            if lowered in _CONFIRM_NO:
                with self._lock:
                    self._pending_delete = None
                return LifeCommandResult(
                    reply=f"Cancelled. {entity.capitalize()} #{record_id} was kept safely.",
                    action="cancelled",
                )
            with self._lock:
                self._pending_delete = None

        # 2. Daily summary
        if re.search(r"\b(daily\s+summary|today(?:'s)?\s+summary|summary\s+for\s+today)\b", lowered) or lowered == "/summary":
            try:
                return LifeCommandResult(
                    reply=_format_summary_text(self.store.build_daily_summary()),
                    action="summary",
                )
            except LifeStoreError as exc:
                return LifeCommandResult(reply=str(exc), action="error")

        # 3. TASKS
        m_add_task = re.match(r"^(?:please\s+)?(?:add|create|new)\s+(?:a\s+)?task(?:\s+to)?[:\s]+(.+)$", cleaned, re.IGNORECASE)
        if m_add_task:
            raw_title = m_add_task.group(1).strip().rstrip(".")
            priority = _parse_priority(raw_title)
            due_date = _parse_relative_date(raw_title) if any(k in raw_title.lower() for k in ("today", "tomorrow")) or _ISO_DATE_RE.search(raw_title) else None
            title = _strip_time_and_date_phrases(raw_title) or raw_title
            try:
                task = self.store.add_task(title=title, priority=priority, due_date=due_date)
                due_txt = f", due {task.due_date}" if task.due_date else ""
                return LifeCommandResult(
                    reply=f"Added task #{task.id}: '{task.title}' (priority: {task.priority}{due_txt}).",
                    action="task_added",
                )
            except (ValueError, LifeStoreError) as exc:
                return LifeCommandResult(reply=str(exc), action="error")

        if re.search(r"\b(show|list|view|get)\s+(?:all\s+)?(?:my\s+)?pending\s+tasks\b", lowered) or lowered == "/tasks":
            tasks = self.store.list_tasks(status="pending")
            if not tasks:
                return LifeCommandResult(reply="You have no pending tasks right now.", action="tasks_listed")
            lines = [f"You have {len(tasks)} pending task(s):"]
            for t in tasks:
                due_txt = f" | due {t.due_date}" if t.due_date else ""
                lines.append(f"- [#{t.id} | {t.priority}{due_txt}] {t.title}")
            return LifeCommandResult(reply="\n".join(lines), action="tasks_listed")

        if re.search(r"\b(show|list|view|get)\s+(?:all\s+)?(?:my\s+)?completed\s+tasks\b", lowered):
            tasks = self.store.list_tasks(status="completed")
            if not tasks:
                return LifeCommandResult(reply="No completed tasks yet.", action="tasks_listed")
            lines = [f"Completed tasks ({len(tasks)}):"] + [f"- [#{t.id}] {t.title}" for t in tasks]
            return LifeCommandResult(reply="\n".join(lines), action="tasks_listed")

        if re.search(r"\b(show|list|view|get)\s+(?:all\s+)?(?:my\s+)?tasks\b", lowered):
            tasks = self.store.list_tasks()
            if not tasks:
                return LifeCommandResult(reply="You have no tasks saved yet.", action="tasks_listed")
            lines = [f"Your tasks ({len(tasks)}):"]
            for t in tasks:
                mark = "done" if t.completed else "pending"
                lines.append(f"- [#{t.id} | {mark} | {t.priority}] {t.title}")
            return LifeCommandResult(reply="\n".join(lines), action="tasks_listed")

        m_done = re.match(r"^(?:mark\s+)?(?:complete|finish|done)\s+task\s*#?(\d+)|^mark\s+task\s*#?(\d+)\s+(?:as\s+)?(?:completed|done)", cleaned, re.IGNORECASE)
        if m_done:
            task_id = int(m_done.group(1) or m_done.group(2))
            try:
                updated = self.store.update_task(task_id, completed=True)
                return LifeCommandResult(
                    reply=f"Marked task #{updated.id} ('{updated.title}') as completed!",
                    action="task_completed",
                )
            except (ValueError, LifeStoreError) as exc:
                return LifeCommandResult(reply=str(exc), action="error")

        # 4. REMINDERS
        m_rem = re.match(r"^(?:please\s+)?remind\s+me\s+(?:to\s+)?(.+)$", cleaned, re.IGNORECASE)
        if m_rem:
            raw_rem = m_rem.group(1).strip().rstrip(".")
            rec = "daily" if ("every day" in raw_rem.lower() or "daily" in raw_rem.lower()) else ("weekly" if ("every week" in raw_rem.lower() or "weekly" in raw_rem.lower()) else "none")
            due_date = _parse_relative_date(raw_rem)
            due_time = _parse_time_str(raw_rem, default="09:00")
            msg = _strip_time_and_date_phrases(raw_rem) or raw_rem
            try:
                rem = self.store.add_reminder(
                    message=msg,
                    due_at=f"{due_date} {due_time}",
                    recurrence=rec,
                )
                rec_txt = f" ({rem.recurrence})" if rem.recurrence != "none" else ""
                return LifeCommandResult(
                    reply=f"Reminder #{rem.id} set for {rem.due_at}{rec_txt}: '{rem.message}'.",
                    action="reminder_added",
                )
            except (ValueError, LifeStoreError) as exc:
                return LifeCommandResult(reply=str(exc), action="error")

        if re.search(r"\b(show|list|view)\s+(?:my\s+)?(?:upcoming\s+)?reminders\b", lowered):
            rems = self.store.list_reminders(active_only=True)
            if not rems:
                return LifeCommandResult(reply="You have no active reminders.", action="reminders_listed")
            lines = [f"Active reminders ({len(rems)}):"]
            for r in rems:
                rec_txt = f" ({r.recurrence})" if r.recurrence != "none" else ""
                lines.append(f"- [#{r.id}] {r.due_at}{rec_txt} — {r.message}")
            return LifeCommandResult(reply="\n".join(lines), action="reminders_listed")

        # 5. SCHEDULE / CALENDAR
        m_sched = re.match(r"^(?:please\s+)?(?:schedule|add\s+to\s+(?:my\s+)?schedule)[:\s]+(.+)$", cleaned, re.IGNORECASE)
        if m_sched:
            raw_sched = m_sched.group(1).strip().rstrip(".")
            s_date = _parse_relative_date(raw_sched)
            s_time = _parse_time_str(raw_sched, default="10:00")
            title = _strip_time_and_date_phrases(raw_sched) or raw_sched
            try:
                entry = self.store.add_schedule(title=title, schedule_date=s_date, start_time=s_time)
                return LifeCommandResult(
                    reply=f"Scheduled #{entry.id}: '{entry.title}' on {entry.schedule_date} at {entry.start_time}.",
                    action="schedule_added",
                )
            except (ValueError, LifeStoreError) as exc:
                return LifeCommandResult(reply=str(exc), action="error")

        if re.search(r"\b(show|view|list)\s+(?:today(?:'s)?|my)\s+(?:schedule|calendar)\b", lowered):
            today = date.today().strftime("%Y-%m-%d")
            items = self.store.list_schedules(schedule_date=today)
            if not items:
                return LifeCommandResult(reply=f"Nothing scheduled for today ({today}) yet.", action="schedule_listed")
            lines = [f"Today's schedule ({today}):"] + [f"- [#{s.id}] {s.start_time} — {s.title}" for s in items]
            return LifeCommandResult(reply="\n".join(lines), action="schedule_listed")

        # 6. NOTES
        m_note = re.match(r"^(?:please\s+)?(?:save|add|take|create)\s+(?:a\s+)?note(?:\s+(?:about|on))?[:\s]+(.+)$", cleaned, re.IGNORECASE)
        if m_note:
            body = m_note.group(1).strip().rstrip(".")
            cat = "Important" if "important" in body.lower() else ("Study" if any(k in body.lower() for k in ("python", "java", "sql", "dsa", "langgraph", "study")) else "General")
            title = body[:48] if len(body) > 48 else body
            try:
                note = self.store.add_note(title=title, content=body, category=validate_choice(cat, NOTE_CATEGORIES, "General"))
                return LifeCommandResult(
                    reply=f"Saved note #{note.id} ({note.category}): '{note.content}'.",
                    action="note_added",
                )
            except (ValueError, LifeStoreError) as exc:
                return LifeCommandResult(reply=str(exc), action="error")

        m_search_note = re.match(r"^(?:please\s+)?search\s+(?:my\s+)?notes?\s+(?:for|about)\s+(.+)$", cleaned, re.IGNORECASE)
        if m_search_note:
            query = m_search_note.group(1).strip().rstrip("?.")
            notes = self.store.list_notes(query=query)
            if not notes:
                return LifeCommandResult(reply=f"No notes found matching '{query}'.", action="notes_listed")
            lines = [f"Notes matching '{query}' ({len(notes)}):"] + [f"- [#{n.id} | {n.category}] {n.title}: {n.content}" for n in notes]
            return LifeCommandResult(reply="\n".join(lines), action="notes_listed")

        if re.search(r"\b(show|list|view)\s+(?:all\s+)?(?:my\s+)?notes\b", lowered):
            notes = self.store.list_notes()
            if not notes:
                return LifeCommandResult(reply="You have no saved notes yet.", action="notes_listed")
            lines = [f"Your notes ({len(notes)}):"] + [f"- [#{n.id} | {n.category}] {n.title}: {n.content}" for n in notes[:10]]
            return LifeCommandResult(reply="\n".join(lines), action="notes_listed")

        # 7. EXPENSES (log only, never triggers payments!)
        m_exp = re.search(
            r"(?:record|add|log|track|spent)\s+(?:an?\s+)?(?:expense\s+(?:of\s+)?)?(?:₹|rs\.?\s*)?(\d+(?:\.\d{1,2})?)\s*(?:rupees?|rs\.?|inr)?\s*(?:for|on|under)?\s*(.*)",
            cleaned,
            re.IGNORECASE,
        )
        if m_exp and any(w in lowered for w in ("expense", "spent", "rupee", "rs", "inr", "log")):
            amount = float(m_exp.group(1))
            rest = m_exp.group(2).strip(" .,-")
            cat = validate_choice(rest, EXPENSE_CATEGORIES, "Other")
            if cat == "Other":
                for kw, mapped in (
                    ("food", "Food"), ("lunch", "Food"), ("dinner", "Food"), ("coffee", "Food"),
                    ("tea", "Food"), ("snack", "Food"), ("bus", "Transport"), ("auto", "Transport"),
                    ("uber", "Transport"), ("travel", "Transport"), ("book", "Study"),
                    ("course", "Study"), ("bill", "Bills"), ("movie", "Entertainment"),
                ):
                    if kw in rest.lower():
                        cat = mapped
                        break
            try:
                exp = self.store.add_expense(amount=amount, category=cat, description=rest or cat)
                return LifeCommandResult(
                    reply=f"Recorded expense #{exp.id}: ₹{exp.amount:.2f} under {exp.category} on {exp.expense_date}.",
                    action="expense_added",
                )
            except (ValueError, LifeStoreError) as exc:
                return LifeCommandResult(reply=str(exc), action="error")

        if re.search(r"\b(show|list|view)\s+(?:my\s+)?expenses\b|\bhow\s+much\s+did\s+i\s+spend\b|\bmonthly\s+spending\b", lowered):
            totals = self.store.get_expense_totals()
            lines = [
                f"Expense summary ({totals['month']}):",
                f"- Today ({totals['date']}): ₹{totals['daily_total']:.2f}",
                f"- This month: ₹{totals['monthly_total']:.2f}",
            ]
            for cat in totals["by_category"][:5]:
                lines.append(f"  • {cat['category']}: ₹{cat['total']:.2f}")
            return LifeCommandResult(reply="\n".join(lines), action="expenses_listed")

        # 8. SAFE CONFIRMATION BEFORE DELETING RECORDS
        m_del = re.match(r"^(?:please\s+)?delete\s+(?:my\s+)?(task|reminder|note|expense|schedule)\s*#?(\d+)$", cleaned, re.IGNORECASE)
        if m_del:
            entity = m_del.group(1).lower()
            rec_id = int(m_del.group(2))
            label = self._lookup_label(entity, rec_id)
            if label is None:
                return LifeCommandResult(reply=f"{entity.capitalize()} #{rec_id} was not found.", action="not_found")
            with self._lock:
                self._pending_delete = (entity, rec_id, label)
            return LifeCommandResult(
                reply=(
                    f"Please confirm deletion of {entity} #{rec_id}: '{label}'.\n"
                    "Reply 'yes' to delete it, or 'no' to cancel."
                ),
                action="confirm_delete",
                pending_confirmation=True,
            )

        return None

    def _lookup_label(self, entity: str, rec_id: int) -> str | None:
        if entity == "task":
            rec = self.store.get_task(rec_id)
            return rec.title if rec else None
        if entity == "reminder":
            rec = self.store.get_reminder(rec_id)
            return rec.message if rec else None
        if entity == "note":
            rec = self.store.get_note(rec_id)
            return rec.title if rec else None
        if entity == "expense":
            rec = self.store.get_expense(rec_id)
            return f"₹{rec.amount:.2f} ({rec.category})" if rec else None
        if entity == "schedule":
            rec = self.store.get_schedule(rec_id)
            return f"{rec.start_time} {rec.title}" if rec else None
        return None

    def _execute_delete(self, entity: str, rec_id: int, label: str) -> LifeCommandResult:
        try:
            deleted = False
            if entity == "task":
                deleted = self.store.delete_task(rec_id)
            elif entity == "reminder":
                deleted = self.store.delete_reminder(rec_id)
            elif entity == "note":
                deleted = self.store.delete_note(rec_id)
            elif entity == "expense":
                deleted = self.store.delete_expense(rec_id)
            elif entity == "schedule":
                deleted = self.store.delete_schedule(rec_id)
            if deleted:
                return LifeCommandResult(
                    reply=f"Deleted {entity} #{rec_id}: '{label}'.",
                    action=f"{entity}_deleted",
                )
            return LifeCommandResult(reply=f"{entity.capitalize()} #{rec_id} was already deleted.", action="not_found")
        except LifeStoreError as exc:
            return LifeCommandResult(reply=str(exc), action="error")
