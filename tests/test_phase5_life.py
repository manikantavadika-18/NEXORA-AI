"""Phase 5 tests for MANII AI Daily Life Manager (SQLite + Voice + API).

Covers tasks, daily schedules, reminders (one-time & recurring), notes + search,
expenses + daily/monthly totals, daily summary, natural-language commands,
confirmation-required deletion, validation errors, restart persistence, and API.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.agents import ManiiAgent
from app.api import create_app
from app.brain import ManiiBrain
from app.config import Settings
from app.memory import MemoryManager, MemoryStore
from app.tasks import (
    DailyLifeManager,
    DailyLifeStore,
    LifeStoreError,
    ReminderNotifier,
)
from app.voice import VoiceSession, VoiceSpeaker


class _MockGemini:
    def __init__(self):
        self.models = SimpleNamespace(generate_content=self._gen)

    def _gen(self, **kwargs):
        return SimpleNamespace(text="Gemini reply", candidates=[])

    def close(self) -> None:
        pass


class _MockListener:
    language = "en-US"

    def __init__(self, spoken: list[str] | None = None):
        self._spoken = list(spoken or [])

    def check_microphone(self) -> tuple[bool, str]:
        return True, "Mic ready"

    def listen(self) -> str:
        return self._spoken.pop(0) if self._spoken else "exit"


class _SilentSpeakerEngine:
    def __init__(self, log: list[str]):
        self.log = log

    def getProperty(self, name: str):
        return [SimpleNamespace(id="v0")] if name == "voices" else None

    def setProperty(self, name: str, value: object) -> None:
        pass

    def say(self, text: str) -> None:
        self.log.append(text)

    def runAndWait(self) -> None:
        pass

    def stop(self) -> None:
        pass


class DailyLifeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.life_db = Path(self._tmp.name) / "life_test.db"
        self.mem_db = Path(self._tmp.name) / "mem_test.db"
        self.store = DailyLifeStore(self.life_db)
        self.manager = DailyLifeManager(self.store)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_store_crud_validation_and_persistence(self) -> None:
        today = date.today().strftime("%Y-%m-%d")

        # Tasks
        t = self.store.add_task("Study Python", priority="high", due_date=today)
        self.assertEqual(t.priority, "high")
        done = self.store.update_task(t.id, completed=True)
        self.assertTrue(done.completed)

        # Validation errors
        with self.assertRaises(ValueError):
            self.store.add_task("Bad date task", due_date="not-a-date")
        with self.assertRaises(ValueError):
            self.store.add_task("Bad prio", priority="extreme")
        with self.assertRaises(ValueError):
            self.store.add_expense(-50, "Food")
        with self.assertRaises(ValueError):
            self.store.add_schedule("Bad time", today, "18:00", "17:00")

        # Schedule, Notes + search, Expenses + totals
        self.store.add_schedule("DSA Practice", today, "18:00", "19:00")
        self.store.add_note("LangGraph", "Stateful agent graph workflow", "Study")
        self.assertEqual(len(self.store.list_notes(query="LangGraph")), 1)
        self.store.add_expense(100, "Food", expense_date=today, description="Lunch")
        self.store.add_expense(50, "Transport", expense_date=today, description="Bus")
        totals = self.store.get_expense_totals(today)
        self.assertEqual(totals["daily_total"], 150.0)
        self.assertEqual(totals["monthly_total"], 150.0)

        # Restart persistence
        reopened = DailyLifeStore(self.life_db)
        self.assertEqual(len(reopened.list_tasks(status="completed")), 1)
        self.assertEqual(len(reopened.list_schedules(today)), 1)
        self.assertEqual(len(reopened.list_notes()), 1)
        self.assertEqual(reopened.get_expense_totals(today)["daily_total"], 150.0)

    def test_due_reminders_one_time_and_recurring(self) -> None:
        r_once = self.store.add_reminder("One-time ping", "2026-01-01 08:00", recurrence="none")
        r_daily = self.store.add_reminder("Daily water", "2026-01-01 09:00", recurrence="daily")
        notifier = ReminderNotifier(self.store)
        due = notifier.check_now()
        self.assertEqual(len(due), 2)
        self.assertEqual(len(notifier.pop_notifications()), 2)

        self.assertFalse(self.store.get_reminder(r_once.id).active)
        daily_after = self.store.get_reminder(r_daily.id)
        self.assertTrue(daily_after.active)
        self.assertEqual(daily_after.due_at, "2026-01-02 09:00")

    def test_required_natural_language_and_delete_confirmation(self) -> None:
        r1 = self.manager.handle_command("MANII AI, add a task to study Python.")
        self.assertEqual(r1.action, "task_added")

        tomorrow = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
        r2 = self.manager.handle_command("Remind me to complete my project tomorrow.")
        self.assertEqual(r2.action, "reminder_added")
        self.assertIn(tomorrow, r2.reply)

        r3 = self.manager.handle_command("Show my pending tasks.")
        self.assertEqual(r3.action, "tasks_listed")
        self.assertIn("study Python", r3.reply)

        r4 = self.manager.handle_command("Save a note about LangGraph.")
        self.assertEqual(r4.action, "note_added")

        r5 = self.manager.handle_command("Record an expense of 100 rupees for food.")
        self.assertEqual(r5.action, "expense_added")
        self.assertIn("100.00", r5.reply)

        r6 = self.manager.handle_command("Give me today's summary.")
        self.assertEqual(r6.action, "summary")
        self.assertIn("Pending tasks: 1", r6.reply)
        self.assertIn("100.00", r6.reply)

        # Confirmation before delete
        ask_del = self.manager.handle_command("Delete task #1")
        self.assertTrue(ask_del.pending_confirmation)
        self.assertEqual(len(self.store.list_tasks()), 1)
        cancel = self.manager.handle_command("no")
        self.assertEqual(cancel.action, "cancelled")
        self.assertEqual(len(self.store.list_tasks()), 1)

        self.manager.handle_command("Delete task #1")
        confirm = self.manager.handle_command("yes")
        self.assertEqual(confirm.action, "task_deleted")
        self.assertEqual(len(self.store.list_tasks()), 0)

    def test_voice_session_handles_daily_life_commands(self) -> None:
        settings = Settings(gemini_api_key="test-key", memory_db_path=self.mem_db, life_db_path=self.life_db)
        brain = ManiiBrain(settings, client=_MockGemini())
        mem = MemoryManager(MemoryStore(self.mem_db))
        agent = ManiiAgent(brain=brain, memory_manager=mem, life_manager=self.manager)
        spoken: list[str] = []
        session = VoiceSession(
            settings=settings,
            brain=brain,
            listener=_MockListener(
                [
                    "MANII AI, add a task to study Python.",
                    "Record an expense of 100 rupees for food.",
                    "Give me today's summary.",
                    "exit",
                ]
            ),
            speaker=VoiceSpeaker(engine_factory=lambda: _SilentSpeakerEngine(spoken)),
            memory_manager=mem,
            agent=agent,
            output_fn=lambda _: None,
        )
        self.assertEqual(session.run(), "exit")
        self.assertEqual(len(self.store.list_tasks()), 1)
        self.assertEqual(len(self.store.list_expenses()), 1)
        self.assertTrue(any("added task" in line.lower() for line in spoken))

    def test_sqlite_error_is_wrapped_cleanly(self) -> None:
        with self.assertRaises(LifeStoreError):
            DailyLifeStore(Path(self._tmp.name))

    def test_rest_api_endpoints_and_delete_confirmation(self) -> None:
        settings = Settings(gemini_api_key="test-key", memory_db_path=self.mem_db, life_db_path=self.life_db)
        app = create_app(
            settings=settings,
            brain=ManiiBrain(settings, client=_MockGemini()),
            listener=_MockListener(),
            speaker=VoiceSpeaker(enabled=False),
            memory_manager=MemoryManager(MemoryStore(self.mem_db)),
            life_manager=self.manager,
        )
        client = TestClient(app)

        # Task CRUD + confirm delete guard
        t_res = client.post("/api/tasks", json={"title": "Revise SQL", "priority": "high"})
        self.assertEqual(t_res.status_code, 200)
        tid = t_res.json()["task"]["id"]
        self.assertEqual(client.delete(f"/api/tasks/{tid}").status_code, 400)
        self.assertEqual(client.delete(f"/api/tasks/{tid}?confirmed=true").status_code, 200)

        # Note + Expense + Summary
        self.assertEqual(client.post("/api/notes", json={"title": "DB", "content": "Index basics", "category": "Study"}).status_code, 200)
        self.assertEqual(client.post("/api/expenses", json={"amount": 200, "category": "Study", "description": "Book"}).status_code, 200)
        summary = client.get("/api/summary")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.json()["expenses"]["daily_total"], 200.0)


if __name__ == "__main__":
    unittest.main()
