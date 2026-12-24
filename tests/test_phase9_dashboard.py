"""Phase 9 tests for MANII AI Advanced Dashboard & Professional UI/UX.

Verifies:
- Real SQLite dashboard aggregation (zero fake/dummy numbers)
- Honest empty/unavailable states & flags (`hours_tracked=False`, `conversations_persisted=False`)
- In-session recent conversation logging & reset clearing
- Global search across memories, tasks, schedules, reminders, notes, expenses, study, career & automations
- Frontend HTML serves all 13 sidebar items, Home Dashboard, Voice Assistant stage, Quick Actions, Global Search, and Theme controls
- Light & Dark theme CSS definitions and zero API key leakage
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import create_app
from app.automation import AutomationEngine, AutomationStore
from app.brain import ManiiBrain
from app.career import CareerManager, CareerStore
from app.config import PROJECT_ROOT, Settings
from app.memory import MemoryManager, MemoryStore
from app.study import StudyManager, StudyStore
from app.tasks import DailyLifeManager, DailyLifeStore
from app.voice import VoiceSpeaker


class _MockListener:
    language = "en-US"

    def check_microphone(self) -> tuple[bool, str]:
        return True, "Mic ready"


class _MockGemini:
    def __init__(self) -> None:
        self.models = SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(text="Phase 9 test reply", candidates=[])
        )

    def close(self) -> None:
        pass


class Phase9DashboardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.secret = "AIzaSySecretTestValue99999"
        self.mem_db = root / "mem.db"
        self.life_db = root / "life.db"
        self.study_db = root / "study.db"

        self.mem_store = MemoryStore(self.mem_db)
        self.life_store = DailyLifeStore(self.life_db)
        self.study_store = StudyStore(self.study_db)
        self.career_store = CareerStore(self.study_db)
        self.auto_store = AutomationStore(self.life_db, timezone_name="Asia/Kolkata")
        self.engine = AutomationEngine(
            self.auto_store,
            life_store=self.life_store,
            study_store=self.study_store,
            career_store=self.career_store,
            approved_base_dir=root / "data",
        )
        self.settings = Settings(
            gemini_api_key=self.secret,
            memory_db_path=self.mem_db,
            life_db_path=self.life_db,
            study_db_path=self.study_db,
            app_timezone="Asia/Kolkata",
        )
        self.brain = ManiiBrain(self.settings, client=_MockGemini())
        self.app = create_app(
            settings=self.settings,
            brain=self.brain,
            listener=_MockListener(),
            speaker=VoiceSpeaker(enabled=False),
            memory_manager=MemoryManager(self.mem_store),
            life_manager=DailyLifeManager(self.life_store),
            study_manager=StudyManager(self.study_store),
            career_manager=CareerManager(self.career_store),
            automation_engine=self.engine,
        )

    def tearDown(self) -> None:
        self.engine.stop()
        self._tmp.cleanup()

    def test_empty_dashboard_has_zero_fake_data(self) -> None:
        with TestClient(self.app) as client:
            res = client.get("/api/dashboard/overview")
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["tasks"]["total"], 0)
            self.assertEqual(data["tasks"]["completed"], 0)
            self.assertEqual(data["reminders"]["active_count"], 0)
            self.assertEqual(data["memories_count"], 0)
            self.assertEqual(data["automation"]["total_count"], 0)
            self.assertEqual(data["recent_conversations"], [])
            self.assertFalse(data["study"]["hours_tracked"])
            self.assertFalse(data["conversations_persisted"])
            self.assertNotIn(self.secret, str(data))

    def test_dashboard_real_counts_conversations_and_global_search(self) -> None:
        self.mem_store.save_memory("I love building LangGraph agents", category="Projects")
        t1 = self.life_store.add_task("Revise LangGraph routing", priority="high")
        self.life_store.add_task("Done task", priority="low")
        self.life_store.update_task(t1.id + 1, completed=True)
        self.life_store.add_note("LangGraph Notes", "StateGraph nodes and edges", "Study")
        self.life_store.add_reminder("Practise LangGraph", "2027-01-01 20:00", "daily")
        self.life_store.add_schedule("LangGraph Lab", "2027-01-01", "10:00")
        self.life_store.add_expense(150.0, "Study", description="LangGraph course book")
        self.study_store.add_study_plan("Agentic AI", "LangGraph Workflows")
        self.career_store.add_job("Acme AI", "LangGraph Engineer", status="Applied")
        self.career_store.add_project("MANII AI", technologies="Python, LangGraph")
        self.auto_store.create_automation(
            name="LangGraph Daily Check",
            trigger_type="daily",
            schedule_value="20:00",
            action_config={"action": "reminder_alert", "message": "Study"},
        )

        with TestClient(self.app) as client:
            # Verify dashboard reflects real data
            ov = client.get("/api/dashboard/overview").json()
            self.assertEqual(ov["tasks"]["total"], 2)
            self.assertEqual(ov["tasks"]["completed"], 1)
            self.assertEqual(ov["tasks"]["pending"], 1)
            self.assertEqual(ov["reminders"]["active_count"], 1)
            self.assertEqual(ov["memories_count"], 1)
            self.assertEqual(ov["notes_count"], 1)
            self.assertEqual(ov["automation"]["active_count"], 1)
            self.assertEqual(ov["career"]["jobs_count"], 1)
            self.assertEqual(ov["career"]["projects_count"], 1)

            # Conversation recording & reset clearing
            chat_res = client.post("/api/chat", json={"message": "Hello Phase 9", "use_web_search": False})
            self.assertEqual(chat_res.status_code, 200)
            ov2 = client.get("/api/dashboard/overview").json()
            self.assertGreaterEqual(len(ov2["recent_conversations"]), 2)

            client.post("/api/reset")
            ov3 = client.get("/api/dashboard/overview").json()
            self.assertEqual(ov3["recent_conversations"], [])

            # Short search query returns empty
            self.assertEqual(client.get("/api/search/global?q=a").json()["count"], 0)

            # Global search finds records across all real modules without leaking key
            sr = client.get("/api/search/global?q=LangGraph")
            self.assertEqual(sr.status_code, 200)
            sdata = sr.json()
            modules = {item["module"] for item in sdata["results"]}
            for expected in ("Memory", "Tasks", "Calendar", "Reminders", "Notes", "Expenses", "Study", "Career", "Automation"):
                self.assertIn(expected, modules)
            self.assertNotIn(self.secret, str(sdata))

            # Status reports Phase 9 and never exposes secret
            st = client.get("/api/status").json()
            self.assertEqual(st["phase"], "Phase 9 + Advanced Dashboard")
            self.assertNotIn(self.secret, str(st))

    def test_frontend_assets_and_13_sidebar_items(self) -> None:
        html = (PROJECT_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        css = (PROJECT_ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
        js = (PROJECT_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

        self.assertIn("styles.css?v=11", html)
        self.assertIn("app.js?v=11", html)
        for view in (
            "home", "chat", "voice", "memory", "tasks", "calendar",
            "reminders", "notes", "expenses", "study", "career", "automation", "settings",
        ):
            self.assertIn(f'data-view="{view}"', html)
        for element_id in (
            "view-home", "view-voice", "globalSearchInput", "themeToggleBtn",
            "dashQuickDrawer", "dashTaskDonut", "dashStudyChart", "dashStudyEmpty",
            "dashActivityTabs", "setTheme", "setStartView", "setNotifEnabled", "setWebDefault",
        ):
            self.assertIn(f'id="{element_id}"', html)
        self.assertIn('[data-theme="light"]', css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("loadDashboard", js)
        self.assertIn("renderRecentActivityFeed", js)
        self.assertIn("/api/search/global", js)


if __name__ == "__main__":
    unittest.main()
