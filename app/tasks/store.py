"""Persistent SQLite storage for MANII AI Phase 5 – Daily Life Manager.

Tables (all local, parameterized SQL only, explicit close on Windows):
- `tasks`     : title, priority, due_date, completed
- `schedules` : title, schedule_date, start_time, end_time, notes
- `reminders` : message, due_at, recurrence, active, last_notified_at
- `notes`     : title, content, category
- `expenses`  : amount, category, expense_date, description (log only, never pays!)
"""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

TASK_PRIORITIES: tuple[str, ...] = ("low", "medium", "high")
REMINDER_RECURRENCES: tuple[str, ...] = ("none", "daily", "weekly")
NOTE_CATEGORIES: tuple[str, ...] = (
    "General",
    "Study",
    "Work",
    "Project",
    "Personal",
    "Important",
)
EXPENSE_CATEGORIES: tuple[str, ...] = (
    "Food",
    "Transport",
    "Study",
    "Shopping",
    "Bills",
    "Entertainment",
    "Other",
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}$")
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")


class LifeStoreError(Exception):
    """Raised when SQLite Daily Life Manager operations fail."""


@dataclass(frozen=True)
class TaskRecord:
    id: int
    title: str
    priority: str
    due_date: str | None
    completed: bool
    created_at: str
    updated_at: str
    completed_at: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScheduleRecord:
    id: int
    title: str
    schedule_date: str
    start_time: str
    end_time: str | None
    notes: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReminderRecord:
    id: int
    message: str
    due_at: str
    recurrence: str
    active: bool
    last_notified_at: str | None
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class NoteRecord:
    id: int
    title: str
    content: str
    category: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExpenseRecord:
    id: int
    amount: float
    category: str
    expense_date: str
    description: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _today_str() -> str:
    return date.today().strftime("%Y-%m-%d")


def _local_now_minute() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def validate_date(value: str | None, *, allow_empty: bool = False) -> str | None:
    if value is None or str(value).strip() == "":
        if allow_empty:
            return None
        raise ValueError("Date is required (format: YYYY-MM-DD).")
    cleaned = str(value).strip()
    if not _DATE_RE.match(cleaned):
        raise ValueError(f"Invalid date '{cleaned}'. Use YYYY-MM-DD format.")
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date '{cleaned}'.") from exc
    return cleaned


def validate_time(value: str | None, *, allow_empty: bool = False) -> str | None:
    if value is None or str(value).strip() == "":
        if allow_empty:
            return None
        raise ValueError("Time is required (format: HH:MM).")
    cleaned = str(value).strip()
    if not _TIME_RE.match(cleaned):
        raise ValueError(f"Invalid time '{cleaned}'. Use 24-hour HH:MM format.")
    try:
        datetime.strptime(cleaned, "%H:%M")
    except ValueError as exc:
        raise ValueError(f"Invalid time '{cleaned}'.") from exc
    return cleaned


def validate_due_at(value: str) -> str:
    cleaned = str(value or "").strip().replace("T", " ")
    if len(cleaned) == 10:
        cleaned = f"{cleaned} 09:00"
    if len(cleaned) > 16:
        cleaned = cleaned[:16]
    if not _DATETIME_RE.match(cleaned):
        raise ValueError(
            f"Invalid reminder date/time '{value}'. Use YYYY-MM-DD HH:MM."
        )
    try:
        datetime.strptime(cleaned, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ValueError(f"Invalid reminder date/time '{value}'.") from exc
    return cleaned


def validate_priority(value: str | None) -> str:
    cleaned = (value or "medium").strip().lower()
    if cleaned not in TASK_PRIORITIES:
        raise ValueError(f"Priority must be one of: {', '.join(TASK_PRIORITIES)}.")
    return cleaned


def validate_recurrence(value: str | None) -> str:
    cleaned = (value or "none").strip().lower()
    if cleaned not in REMINDER_RECURRENCES:
        raise ValueError(f"Recurrence must be one of: {', '.join(REMINDER_RECURRENCES)}.")
    return cleaned


def validate_amount(value: Any) -> float:
    try:
        amount = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Expense amount must be a valid number.") from exc
    if amount <= 0 or amount > 10_000_000:
        raise ValueError("Expense amount must be greater than 0 and reasonable.")
    return round(amount, 2)


def validate_choice(value: str | None, allowed: tuple[str, ...], default: str) -> str:
    if not value or not value.strip():
        return default
    cleaned = value.strip().lower()
    for item in allowed:
        if item.lower() == cleaned:
            return item
    for item in allowed:
        if cleaned in item.lower():
            return item
    return default


class DailyLifeStore:
    """Thread-safe local SQLite store for tasks, schedules, reminders, notes & expenses."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn: sqlite3.Connection | None = None
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.db_path), timeout=5.0)
            conn.row_factory = sqlite3.Row
        except (sqlite3.Error, OSError) as exc:
            logger.error("DailyLife SQLite connect failed: %s", exc)
            raise LifeStoreError(
                "Could not open the Daily Life SQLite database. Check folder permissions."
            ) from exc

        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tasks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        priority TEXT NOT NULL DEFAULT 'medium',
                        due_date TEXT,
                        completed INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        completed_at TEXT
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schedules (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        schedule_date TEXT NOT NULL,
                        start_time TEXT NOT NULL,
                        end_time TEXT,
                        notes TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS reminders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        message TEXT NOT NULL,
                        due_at TEXT NOT NULL,
                        recurrence TEXT NOT NULL DEFAULT 'none',
                        active INTEGER NOT NULL DEFAULT 1,
                        last_notified_at TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS notes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        content TEXT NOT NULL,
                        category TEXT NOT NULL DEFAULT 'General',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS expenses (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        amount REAL NOT NULL,
                        category TEXT NOT NULL DEFAULT 'Other',
                        expense_date TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
        except sqlite3.Error as exc:
            logger.error("DailyLife schema init failed: %s", exc)
            raise LifeStoreError("Failed to initialize Daily Life database tables.") from exc

    # ---------------- TASKS ----------------
    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> TaskRecord:
        return TaskRecord(
            id=int(row["id"]),
            title=str(row["title"]),
            priority=str(row["priority"]),
            due_date=str(row["due_date"]) if row["due_date"] else None,
            completed=bool(row["completed"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            completed_at=str(row["completed_at"]) if row["completed_at"] else None,
        )

    def add_task(
        self,
        title: str,
        priority: str = "medium",
        due_date: str | None = None,
    ) -> TaskRecord:
        cleaned = (title or "").strip()
        if not cleaned:
            raise ValueError("Task title cannot be empty.")
        if len(cleaned) > 250:
            raise ValueError("Task title must be under 250 characters.")
        prio = validate_priority(priority)
        due = validate_date(due_date, allow_empty=True)
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO tasks (title, priority, due_date, completed, created_at, updated_at)
                    VALUES (?, ?, ?, 0, ?, ?)
                    """,
                    (cleaned, prio, due, now, now),
                )
                row = conn.execute("SELECT * FROM tasks WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return self._row_to_task(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to add task.") from exc

    def list_tasks(self, status: str = "all") -> list[TaskRecord]:
        sql = "SELECT * FROM tasks"
        params: tuple[Any, ...] = ()
        if status == "pending":
            sql += " WHERE completed = 0"
        elif status == "completed":
            sql += " WHERE completed = 1"
        sql += " ORDER BY completed ASC, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, COALESCE(due_date, '9999-12-31') ASC, id DESC"
        try:
            with self._connect() as conn:
                rows = conn.execute(sql, params).fetchall()
            return [self._row_to_task(r) for r in rows]
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to list tasks.") from exc

    def get_task(self, task_id: int) -> TaskRecord | None:
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM tasks WHERE id = ?", (int(task_id),)).fetchone()
            return self._row_to_task(row) if row else None
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to load task.") from exc

    def update_task(
        self,
        task_id: int,
        *,
        title: str | None = None,
        priority: str | None = None,
        due_date: str | None = "__KEEP__",
        completed: bool | None = None,
    ) -> TaskRecord:
        existing = self.get_task(task_id)
        if existing is None:
            raise ValueError(f"Task #{task_id} not found.")
        new_title = existing.title if title is None else title.strip()
        if not new_title:
            raise ValueError("Task title cannot be empty.")
        new_prio = existing.priority if priority is None else validate_priority(priority)
        new_due = existing.due_date if due_date == "__KEEP__" else validate_date(due_date, allow_empty=True)
        new_done = existing.completed if completed is None else bool(completed)
        now = _utc_now_str()
        completed_at = existing.completed_at
        if new_done and not existing.completed:
            completed_at = now
        elif not new_done:
            completed_at = None
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE tasks
                    SET title = ?, priority = ?, due_date = ?, completed = ?, updated_at = ?, completed_at = ?
                    WHERE id = ?
                    """,
                    (new_title, new_prio, new_due, int(new_done), now, completed_at, int(task_id)),
                )
                row = conn.execute("SELECT * FROM tasks WHERE id = ?", (int(task_id),)).fetchone()
            return self._row_to_task(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to update task.") from exc

    def delete_task(self, task_id: int) -> bool:
        try:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM tasks WHERE id = ?", (int(task_id),))
            return cur.rowcount > 0
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to delete task.") from exc

    # ---------------- SCHEDULES ----------------
    @staticmethod
    def _row_to_schedule(row: sqlite3.Row) -> ScheduleRecord:
        return ScheduleRecord(
            id=int(row["id"]),
            title=str(row["title"]),
            schedule_date=str(row["schedule_date"]),
            start_time=str(row["start_time"]),
            end_time=str(row["end_time"]) if row["end_time"] else None,
            notes=str(row["notes"] or ""),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def add_schedule(
        self,
        title: str,
        schedule_date: str,
        start_time: str,
        end_time: str | None = None,
        notes: str = "",
    ) -> ScheduleRecord:
        cleaned = (title or "").strip()
        if not cleaned:
            raise ValueError("Schedule activity title cannot be empty.")
        valid_date = validate_date(schedule_date) or _today_str()
        valid_start = validate_time(start_time) or "09:00"
        valid_end = validate_time(end_time, allow_empty=True)
        if valid_end and valid_end <= valid_start:
            raise ValueError("End time must be after start time.")
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO schedules (title, schedule_date, start_time, end_time, notes, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (cleaned, valid_date, valid_start, valid_end, (notes or "").strip(), now, now),
                )
                row = conn.execute("SELECT * FROM schedules WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return self._row_to_schedule(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to add schedule entry.") from exc

    def list_schedules(self, schedule_date: str | None = None) -> list[ScheduleRecord]:
        try:
            with self._connect() as conn:
                if schedule_date:
                    valid_date = validate_date(schedule_date)
                    rows = conn.execute(
                        "SELECT * FROM schedules WHERE schedule_date = ? ORDER BY start_time ASC, id ASC",
                        (valid_date,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM schedules ORDER BY schedule_date ASC, start_time ASC, id ASC"
                    ).fetchall()
            return [self._row_to_schedule(r) for r in rows]
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to list schedules.") from exc

    def get_schedule(self, schedule_id: int) -> ScheduleRecord | None:
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM schedules WHERE id = ?", (int(schedule_id),)).fetchone()
            return self._row_to_schedule(row) if row else None
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to load schedule entry.") from exc

    def update_schedule(
        self,
        schedule_id: int,
        *,
        title: str | None = None,
        schedule_date: str | None = None,
        start_time: str | None = None,
        end_time: str | None = "__KEEP__",
        notes: str | None = None,
    ) -> ScheduleRecord:
        existing = self.get_schedule(schedule_id)
        if existing is None:
            raise ValueError(f"Schedule #{schedule_id} not found.")
        new_title = existing.title if title is None else title.strip()
        if not new_title:
            raise ValueError("Schedule activity title cannot be empty.")
        new_date = existing.schedule_date if schedule_date is None else (validate_date(schedule_date) or existing.schedule_date)
        new_start = existing.start_time if start_time is None else (validate_time(start_time) or existing.start_time)
        new_end = existing.end_time if end_time == "__KEEP__" else validate_time(end_time, allow_empty=True)
        if new_end and new_end <= new_start:
            raise ValueError("End time must be after start time.")
        new_notes = existing.notes if notes is None else notes.strip()
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE schedules
                    SET title = ?, schedule_date = ?, start_time = ?, end_time = ?, notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_title, new_date, new_start, new_end, new_notes, now, int(schedule_id)),
                )
                row = conn.execute("SELECT * FROM schedules WHERE id = ?", (int(schedule_id),)).fetchone()
            return self._row_to_schedule(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to update schedule entry.") from exc

    def delete_schedule(self, schedule_id: int) -> bool:
        try:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM schedules WHERE id = ?", (int(schedule_id),))
            return cur.rowcount > 0
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to delete schedule entry.") from exc

    # ---------------- REMINDERS ----------------
    @staticmethod
    def _row_to_reminder(row: sqlite3.Row) -> ReminderRecord:
        return ReminderRecord(
            id=int(row["id"]),
            message=str(row["message"]),
            due_at=str(row["due_at"]),
            recurrence=str(row["recurrence"]),
            active=bool(row["active"]),
            last_notified_at=str(row["last_notified_at"]) if row["last_notified_at"] else None,
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def add_reminder(
        self,
        message: str,
        due_at: str,
        recurrence: str = "none",
    ) -> ReminderRecord:
        cleaned = (message or "").strip()
        if not cleaned:
            raise ValueError("Reminder message cannot be empty.")
        valid_due = validate_due_at(due_at)
        valid_rec = validate_recurrence(recurrence)
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO reminders (message, due_at, recurrence, active, created_at, updated_at)
                    VALUES (?, ?, ?, 1, ?, ?)
                    """,
                    (cleaned, valid_due, valid_rec, now, now),
                )
                row = conn.execute("SELECT * FROM reminders WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return self._row_to_reminder(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to add reminder.") from exc

    def list_reminders(self, active_only: bool = False) -> list[ReminderRecord]:
        sql = "SELECT * FROM reminders"
        if active_only:
            sql += " WHERE active = 1"
        sql += " ORDER BY active DESC, due_at ASC, id DESC"
        try:
            with self._connect() as conn:
                rows = conn.execute(sql).fetchall()
            return [self._row_to_reminder(r) for r in rows]
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to list reminders.") from exc

    def get_reminder(self, reminder_id: int) -> ReminderRecord | None:
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),)).fetchone()
            return self._row_to_reminder(row) if row else None
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to load reminder.") from exc

    def update_reminder(
        self,
        reminder_id: int,
        *,
        message: str | None = None,
        due_at: str | None = None,
        recurrence: str | None = None,
        active: bool | None = None,
    ) -> ReminderRecord:
        existing = self.get_reminder(reminder_id)
        if existing is None:
            raise ValueError(f"Reminder #{reminder_id} not found.")
        new_msg = existing.message if message is None else message.strip()
        if not new_msg:
            raise ValueError("Reminder message cannot be empty.")
        new_due = existing.due_at if due_at is None else validate_due_at(due_at)
        new_rec = existing.recurrence if recurrence is None else validate_recurrence(recurrence)
        new_active = existing.active if active is None else bool(active)
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE reminders
                    SET message = ?, due_at = ?, recurrence = ?, active = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_msg, new_due, new_rec, int(new_active), now, int(reminder_id)),
                )
                row = conn.execute("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),)).fetchone()
            return self._row_to_reminder(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to update reminder.") from exc

    def delete_reminder(self, reminder_id: int) -> bool:
        try:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM reminders WHERE id = ?", (int(reminder_id),))
            return cur.rowcount > 0
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to delete reminder.") from exc

    def claim_due_reminders(self, now_str: str | None = None) -> list[ReminderRecord]:
        """Find active due reminders, record notification, and advance recurring ones."""
        current = validate_due_at(now_str) if now_str else _local_now_minute()
        notified_at = _utc_now_str()
        claimed: list[ReminderRecord] = []
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT * FROM reminders WHERE active = 1 AND due_at <= ? ORDER BY due_at ASC",
                    (current,),
                ).fetchall()
                for row in rows:
                    rec = self._row_to_reminder(row)
                    claimed.append(rec)
                    if rec.recurrence == "daily":
                        next_dt = datetime.strptime(rec.due_at, "%Y-%m-%d %H:%M") + timedelta(days=1)
                        conn.execute(
                            "UPDATE reminders SET due_at = ?, last_notified_at = ?, updated_at = ? WHERE id = ?",
                            (next_dt.strftime("%Y-%m-%d %H:%M"), notified_at, notified_at, rec.id),
                        )
                    elif rec.recurrence == "weekly":
                        next_dt = datetime.strptime(rec.due_at, "%Y-%m-%d %H:%M") + timedelta(days=7)
                        conn.execute(
                            "UPDATE reminders SET due_at = ?, last_notified_at = ?, updated_at = ? WHERE id = ?",
                            (next_dt.strftime("%Y-%m-%d %H:%M"), notified_at, notified_at, rec.id),
                        )
                    else:
                        conn.execute(
                            "UPDATE reminders SET active = 0, last_notified_at = ?, updated_at = ? WHERE id = ?",
                            (notified_at, notified_at, rec.id),
                        )
            return claimed
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to check due reminders.") from exc

    # ---------------- NOTES ----------------
    @staticmethod
    def _row_to_note(row: sqlite3.Row) -> NoteRecord:
        return NoteRecord(
            id=int(row["id"]),
            title=str(row["title"]),
            content=str(row["content"]),
            category=str(row["category"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def add_note(self, title: str, content: str, category: str = "General") -> NoteRecord:
        cleaned_title = (title or "").strip()
        cleaned_content = (content or "").strip()
        if not cleaned_title and not cleaned_content:
            raise ValueError("Note content cannot be empty.")
        if not cleaned_title:
            cleaned_title = cleaned_content[:48]
        if not cleaned_content:
            cleaned_content = cleaned_title
        valid_cat = validate_choice(category, NOTE_CATEGORIES, "General")
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO notes (title, content, category, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (cleaned_title, cleaned_content, valid_cat, now, now),
                )
                row = conn.execute("SELECT * FROM notes WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return self._row_to_note(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to save note.") from exc

    def list_notes(self, query: str | None = None, category: str | None = None) -> list[NoteRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if category and category.strip().lower() != "all":
            clauses.append("category = ?")
            params.append(validate_choice(category, NOTE_CATEGORIES, "General"))
        if query and query.strip():
            like = f"%{query.strip()}%"
            clauses.append("(title LIKE ? OR content LIKE ? OR category LIKE ?)")
            params.extend([like, like, like])
        sql = "SELECT * FROM notes"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY updated_at DESC, id DESC"
        try:
            with self._connect() as conn:
                rows = conn.execute(sql, tuple(params)).fetchall()
            return [self._row_to_note(r) for r in rows]
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to list notes.") from exc

    def get_note(self, note_id: int) -> NoteRecord | None:
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM notes WHERE id = ?", (int(note_id),)).fetchone()
            return self._row_to_note(row) if row else None
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to load note.") from exc

    def update_note(
        self,
        note_id: int,
        *,
        title: str | None = None,
        content: str | None = None,
        category: str | None = None,
    ) -> NoteRecord:
        existing = self.get_note(note_id)
        if existing is None:
            raise ValueError(f"Note #{note_id} not found.")
        new_title = existing.title if title is None else title.strip()
        new_content = existing.content if content is None else content.strip()
        if not new_title or not new_content:
            raise ValueError("Note title and content cannot be empty.")
        new_cat = existing.category if category is None else validate_choice(category, NOTE_CATEGORIES, existing.category)
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                conn.execute(
                    "UPDATE notes SET title = ?, content = ?, category = ?, updated_at = ? WHERE id = ?",
                    (new_title, new_content, new_cat, now, int(note_id)),
                )
                row = conn.execute("SELECT * FROM notes WHERE id = ?", (int(note_id),)).fetchone()
            return self._row_to_note(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to update note.") from exc

    def delete_note(self, note_id: int) -> bool:
        try:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM notes WHERE id = ?", (int(note_id),))
            return cur.rowcount > 0
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to delete note.") from exc

    # ---------------- EXPENSES ----------------
    @staticmethod
    def _row_to_expense(row: sqlite3.Row) -> ExpenseRecord:
        return ExpenseRecord(
            id=int(row["id"]),
            amount=float(row["amount"]),
            category=str(row["category"]),
            expense_date=str(row["expense_date"]),
            description=str(row["description"] or ""),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def add_expense(
        self,
        amount: float,
        category: str = "Other",
        expense_date: str | None = None,
        description: str = "",
    ) -> ExpenseRecord:
        valid_amt = validate_amount(amount)
        valid_cat = validate_choice(category, EXPENSE_CATEGORIES, "Other")
        valid_date = validate_date(expense_date) if expense_date else _today_str()
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO expenses (amount, category, expense_date, description, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (valid_amt, valid_cat, valid_date, (description or "").strip(), now, now),
                )
                row = conn.execute("SELECT * FROM expenses WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return self._row_to_expense(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to record expense.") from exc

    def list_expenses(self, month: str | None = None) -> list[ExpenseRecord]:
        try:
            with self._connect() as conn:
                if month and re.match(r"^\d{4}-\d{2}$", month.strip()):
                    rows = conn.execute(
                        "SELECT * FROM expenses WHERE expense_date LIKE ? ORDER BY expense_date DESC, id DESC",
                        (f"{month.strip()}%",),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM expenses ORDER BY expense_date DESC, id DESC"
                    ).fetchall()
            return [self._row_to_expense(r) for r in rows]
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to list expenses.") from exc

    def get_expense(self, expense_id: int) -> ExpenseRecord | None:
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM expenses WHERE id = ?", (int(expense_id),)).fetchone()
            return self._row_to_expense(row) if row else None
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to load expense.") from exc

    def update_expense(
        self,
        expense_id: int,
        *,
        amount: float | None = None,
        category: str | None = None,
        expense_date: str | None = None,
        description: str | None = None,
    ) -> ExpenseRecord:
        existing = self.get_expense(expense_id)
        if existing is None:
            raise ValueError(f"Expense #{expense_id} not found.")
        new_amt = existing.amount if amount is None else validate_amount(amount)
        new_cat = existing.category if category is None else validate_choice(category, EXPENSE_CATEGORIES, existing.category)
        new_date = existing.expense_date if expense_date is None else (validate_date(expense_date) or existing.expense_date)
        new_desc = existing.description if description is None else description.strip()
        now = _utc_now_str()
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE expenses
                    SET amount = ?, category = ?, expense_date = ?, description = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_amt, new_cat, new_date, new_desc, now, int(expense_id)),
                )
                row = conn.execute("SELECT * FROM expenses WHERE id = ?", (int(expense_id),)).fetchone()
            return self._row_to_expense(row)
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to update expense.") from exc

    def delete_expense(self, expense_id: int) -> bool:
        try:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM expenses WHERE id = ?", (int(expense_id),))
            return cur.rowcount > 0
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to delete expense.") from exc

    def get_expense_totals(self, target_date: str | None = None) -> dict[str, Any]:
        day = validate_date(target_date) if target_date else _today_str()
        month = day[:7]
        try:
            with self._connect() as conn:
                daily_row = conn.execute(
                    "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE expense_date = ?",
                    (day,),
                ).fetchone()
                monthly_row = conn.execute(
                    "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE expense_date LIKE ?",
                    (f"{month}%",),
                ).fetchone()
                cat_rows = conn.execute(
                    """
                    SELECT category, COALESCE(SUM(amount), 0) AS total
                    FROM expenses
                    WHERE expense_date LIKE ?
                    GROUP BY category
                    ORDER BY total DESC
                    """,
                    (f"{month}%",),
                ).fetchall()
            return {
                "date": day,
                "month": month,
                "daily_total": round(float(daily_row["total"]), 2),
                "monthly_total": round(float(monthly_row["total"]), 2),
                "by_category": [
                    {"category": str(r["category"]), "total": round(float(r["total"]), 2)}
                    for r in cat_rows
                ],
            }
        except sqlite3.Error as exc:
            raise LifeStoreError("Failed to compute expense totals.") from exc

    # ---------------- DAILY SUMMARY ----------------
    def build_daily_summary(self, target_date: str | None = None) -> dict[str, Any]:
        day = validate_date(target_date) if target_date else _today_str()
        all_tasks = self.list_tasks()
        completed_today = [
            t.to_dict()
            for t in all_tasks
            if t.completed and (t.completed_at or "").startswith(day)
        ]
        pending_tasks = [t.to_dict() for t in all_tasks if not t.completed]
        today_schedule = [s.to_dict() for s in self.list_schedules(schedule_date=day)]
        upcoming_reminders = [r.to_dict() for r in self.list_reminders(active_only=True)[:6]]
        expense_totals = self.get_expense_totals(target_date=day)
        all_notes = self.list_notes()
        important_notes = [n.to_dict() for n in all_notes if n.category == "Important"][:5]
        if not important_notes:
            important_notes = [n.to_dict() for n in all_notes[:5]]

        return {
            "date": day,
            "completed_today": completed_today,
            "pending_tasks": pending_tasks,
            "today_schedule": today_schedule,
            "upcoming_reminders": upcoming_reminders,
            "expenses": expense_totals,
            "important_notes": important_notes,
        }

    def check_health(self) -> tuple[bool, str]:
        try:
            pending = len(self.list_tasks(status="pending"))
            reminders = len(self.list_reminders(active_only=True))
            return True, f"Daily Life DB ready ({pending} pending task(s), {reminders} active reminder(s))."
        except LifeStoreError as exc:
            return False, str(exc)
