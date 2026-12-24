"""Persistent SQLite storage for MANII AI Phase 8 – Automation Engine.

Reuses the existing SQLite database file (`database/manii_life.db`) to avoid
creating extra databases. Supports Asia/Kolkata (default) timezone-aware
scheduling, duplicate-run locking, crash recovery, and audit logging.
"""

from __future__ import annotations

import calendar
import json
import logging
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

DEFAULT_TIMEZONE = "Asia/Kolkata"
TRIGGER_TYPES: tuple[str, ...] = ("once", "daily", "weekly", "monthly")
AUTOMATION_TYPES: tuple[str, ...] = ("scheduled", "workflow")

_WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}

_SECRET_SCRUB_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{10,}|sk-[0-9A-Za-z\-_]{10,})")


class AutomationStoreError(Exception):
    """Raised when SQLite automation storage fails."""


def scrub_secrets(text: str) -> str:
    """Ensure API keys never enter automation logs."""
    return _SECRET_SCRUB_RE.sub("[REDACTED]", text or "")


def get_zone(tz_name: str = DEFAULT_TIMEZONE) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name or DEFAULT_TIMEZONE)
    except Exception:
        return ZoneInfo(DEFAULT_TIMEZONE)


def now_local(tz_name: str = DEFAULT_TIMEZONE) -> datetime:
    return datetime.now(get_zone(tz_name))


def _format_dt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M")


def _parse_hhmm(raw: str, default: tuple[int, int] = (9, 0)) -> tuple[int, int]:
    m = re.search(r"(\d{1,2}):(\d{2})", raw or "")
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return h, mi
    return default


def compute_next_run(
    trigger_type: str,
    schedule_value: str,
    tz_name: str = DEFAULT_TIMEZONE,
    reference: datetime | None = None,
) -> str | None:
    """Calculate the next execution timestamp (`YYYY-MM-DD HH:MM`) in local timezone."""
    tz = get_zone(tz_name)
    now = reference.astimezone(tz) if reference else datetime.now(tz)
    t_type = (trigger_type or "daily").strip().lower()
    val = (schedule_value or "").strip()

    if t_type == "once":
        cleaned = val.replace("T", " ")[:16]
        if len(cleaned) == 10:
            cleaned = f"{cleaned} 09:00"
        dt = datetime.strptime(cleaned, "%Y-%m-%d %H:%M").replace(tzinfo=tz)
        return _format_dt(dt)

    hour, minute = _parse_hhmm(val, (9, 0))

    if t_type == "daily":
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return _format_dt(candidate)

    if t_type == "weekly":
        target_wd = 6  # default Sunday
        lowered = val.lower()
        for name, wd in _WEEKDAYS.items():
            if name in lowered:
                target_wd = wd
                break
        days_ahead = (target_wd - now.weekday()) % 7
        candidate = (now + timedelta(days=days_ahead)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        if candidate <= now:
            candidate += timedelta(days=7)
        return _format_dt(candidate)

    if t_type == "monthly":
        m_day = re.match(r"^\s*(\d{1,2})\b", val)
        day_num = max(1, min(31, int(m_day.group(1)))) if m_day else 1
        last_day = calendar.monthrange(now.year, now.month)[1]
        candidate = now.replace(
            day=min(day_num, last_day), hour=hour, minute=minute, second=0, microsecond=0
        )
        if candidate <= now:
            year = now.year + (1 if now.month == 12 else 0)
            month = 1 if now.month == 12 else now.month + 1
            next_last = calendar.monthrange(year, month)[1]
            candidate = candidate.replace(year=year, month=month, day=min(day_num, next_last))
        return _format_dt(candidate)

    raise ValueError(f"Unsupported trigger_type '{trigger_type}'. Use once, daily, weekly, or monthly.")


class AutomationStore:
    """Thread-safe SQLite store for scheduled automations, workflows & audit logs."""

    def __init__(self, db_path: Path, timezone_name: str = DEFAULT_TIMEZONE) -> None:
        self.db_path = Path(db_path)
        self.timezone_name = timezone_name or DEFAULT_TIMEZONE
        self._init_db()
        self.recover_stale_running_jobs()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn: sqlite3.Connection | None = None
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.db_path), timeout=5.0)
            conn.row_factory = sqlite3.Row
        except (sqlite3.Error, OSError) as exc:
            logger.error("Automation SQLite connect failed: %s", exc)
            raise AutomationStoreError("Could not open the Automation SQLite database.") from exc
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
                    CREATE TABLE IF NOT EXISTS automations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        automation_type TEXT NOT NULL DEFAULT 'scheduled',
                        trigger_type TEXT NOT NULL,
                        schedule_value TEXT NOT NULL,
                        action_config_json TEXT NOT NULL,
                        enabled INTEGER NOT NULL DEFAULT 1,
                        running INTEGER NOT NULL DEFAULT 0,
                        last_run_at TEXT,
                        next_run_at TEXT,
                        last_status TEXT NOT NULL DEFAULT 'never',
                        last_error TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS automation_logs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        automation_id INTEGER,
                        automation_name TEXT NOT NULL,
                        action_type TEXT NOT NULL,
                        permission_level TEXT NOT NULL DEFAULT 'safe',
                        status TEXT NOT NULL,
                        output_summary TEXT NOT NULL DEFAULT '',
                        error_message TEXT NOT NULL DEFAULT '',
                        executed_at TEXT NOT NULL
                    )
                    """
                )
        except sqlite3.Error as exc:
            raise AutomationStoreError("Failed to initialize Automation tables.") from exc

    def recover_stale_running_jobs(self) -> int:
        """Reset any jobs stuck in `running=1` after an unexpected crash/restart."""
        now = _format_dt(now_local(self.timezone_name))
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE automations SET running = 0, updated_at = ? WHERE running = 1",
                (now,),
            )
            return cur.rowcount

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["enabled"] = bool(d["enabled"])
        d["running"] = bool(d["running"])
        try:
            d["action_config"] = json.loads(d.pop("action_config_json") or "{}")
        except json.JSONDecodeError:
            d["action_config"] = {}
        return d

    def create_automation(
        self,
        name: str,
        trigger_type: str,
        schedule_value: str,
        action_config: dict[str, Any],
        *,
        automation_type: str = "scheduled",
        enabled: bool = True,
        next_run_override: str | None = None,
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Automation name cannot be empty.")
        t_type = trigger_type.strip().lower()
        if t_type not in TRIGGER_TYPES:
            raise ValueError(f"Trigger type must be one of: {', '.join(TRIGGER_TYPES)}.")
        a_type = automation_type.strip().lower()
        if a_type not in AUTOMATION_TYPES:
            a_type = "scheduled"

        next_run = next_run_override or compute_next_run(t_type, schedule_value, self.timezone_name)
        now = _format_dt(now_local(self.timezone_name))
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO automations
                    (name, automation_type, trigger_type, schedule_value, action_config_json, enabled, running, next_run_at, last_status, last_error, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'never', '', ?, ?)
                """,
                (clean_name, a_type, t_type, schedule_value.strip(), json.dumps(action_config), int(enabled), next_run, now, now),
            )
            row = conn.execute("SELECT * FROM automations WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return self._row_to_dict(row)

    def list_automations(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM automations ORDER BY enabled DESC, COALESCE(next_run_at, '9999-12-31') ASC, id DESC").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_automation(self, automation_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM automations WHERE id = ?", (int(automation_id),)).fetchone()
        return self._row_to_dict(row) if row else None

    def update_automation(
        self,
        automation_id: int,
        *,
        name: str | None = None,
        trigger_type: str | None = None,
        schedule_value: str | None = None,
        action_config: dict[str, Any] | None = None,
        enabled: bool | None = None,
    ) -> dict[str, Any]:
        existing = self.get_automation(automation_id)
        if existing is None:
            raise ValueError(f"Automation #{automation_id} not found.")
        new_name = existing["name"] if name is None else name.strip()
        if not new_name:
            raise ValueError("Automation name cannot be empty.")
        new_trigger = existing["trigger_type"] if trigger_type is None else trigger_type.strip().lower()
        new_sched = existing["schedule_value"] if schedule_value is None else schedule_value.strip()
        new_cfg = existing["action_config"] if action_config is None else action_config
        new_enabled = existing["enabled"] if enabled is None else bool(enabled)
        new_next = compute_next_run(new_trigger, new_sched, self.timezone_name) if new_enabled else existing["next_run_at"]
        now = _format_dt(now_local(self.timezone_name))
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE automations
                SET name = ?, trigger_type = ?, schedule_value = ?, action_config_json = ?, enabled = ?, next_run_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_name, new_trigger, new_sched, json.dumps(new_cfg), int(new_enabled), new_next, now, int(automation_id)),
            )
            row = conn.execute("SELECT * FROM automations WHERE id = ?", (int(automation_id),)).fetchone()
        return self._row_to_dict(row)

    def delete_automation(self, automation_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM automations WHERE id = ?", (int(automation_id),)).rowcount > 0

    def try_claim_due(self, now_str: str | None = None) -> list[dict[str, Any]]:
        """Atomically mark due enabled idle jobs as `running=1` to prevent duplicate execution."""
        current = now_str or _format_dt(now_local(self.timezone_name))
        claimed: list[dict[str, Any]] = []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id FROM automations WHERE enabled = 1 AND running = 0 AND next_run_at IS NOT NULL AND next_run_at <= ?",
                (current,),
            ).fetchall()
            for r in rows:
                aid = int(r["id"])
                upd = conn.execute(
                    "UPDATE automations SET running = 1 WHERE id = ? AND running = 0 AND enabled = 1",
                    (aid,),
                )
                if upd.rowcount == 1:
                    job = conn.execute("SELECT * FROM automations WHERE id = ?", (aid,)).fetchone()
                    claimed.append(self._row_to_dict(job))
        return claimed

    def mark_finished(
        self,
        automation_id: int,
        status: str,
        error_message: str = "",
        advance_schedule: bool = True,
    ) -> dict[str, Any] | None:
        existing = self.get_automation(automation_id)
        if existing is None:
            return None
        now_dt = now_local(self.timezone_name)
        now_str = _format_dt(now_dt)
        next_run = existing["next_run_at"]
        new_enabled = existing["enabled"]
        if advance_schedule:
            if existing["trigger_type"] == "once":
                new_enabled = False
                next_run = None
            else:
                next_run = compute_next_run(
                    existing["trigger_type"],
                    existing["schedule_value"],
                    self.timezone_name,
                    reference=now_dt,
                )
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE automations
                SET running = 0, enabled = ?, last_run_at = ?, next_run_at = ?, last_status = ?, last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (int(new_enabled), now_str, next_run, status, scrub_secrets(error_message)[:400], now_str, int(automation_id)),
            )
            row = conn.execute("SELECT * FROM automations WHERE id = ?", (int(automation_id),)).fetchone()
        return self._row_to_dict(row) if row else None

    def add_log(
        self,
        automation_id: int | None,
        automation_name: str,
        action_type: str,
        permission_level: str,
        status: str,
        output_summary: str = "",
        error_message: str = "",
    ) -> dict[str, Any]:
        now = _format_dt(now_local(self.timezone_name))
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO automation_logs
                    (automation_id, automation_name, action_type, permission_level, status, output_summary, error_message, executed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    automation_id,
                    automation_name,
                    action_type,
                    permission_level,
                    status,
                    scrub_secrets(output_summary)[:1000],
                    scrub_secrets(error_message)[:400],
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM automation_logs WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return dict(row)

    def list_logs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM automation_logs ORDER BY id DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [dict(r) for r in rows]

    def check_health(self) -> tuple[bool, str]:
        try:
            jobs = self.list_automations()
            active = sum(1 for j in jobs if j["enabled"])
            return True, f"Automation DB ready ({active} active / {len(jobs)} total, {self.timezone_name})."
        except AutomationStoreError as exc:
            return False, str(exc)
