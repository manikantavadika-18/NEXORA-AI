"""Phase 8 unit & API tests for MANII AI Automation Engine.

Covers all 10 required areas offline using temporary SQLite DBs & data folders:
1. One-time scheduled tasks
2. Daily recurring tasks
3. Weekly recurring tasks (+ monthly next-run calculation in Asia/Kolkata)
4. Multi-step workflow execution (+ timeout & error handling)
5. Workflow pause and resume
6. SQLite report generation (daily, weekly study, pending tasks, career prep)
7. Safe file organization preview, SHA-256 duplicates, traversal block & confirm-move
8. Local notification queue delivery
9. Restart persistence, stale `running=1` crash recovery & duplicate claim guard
10. 3-tier permission checks, secret scrubbing, REST API & ManiiAgent voice/text routing
"""

from __future__ import annotations

import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.agents import ManiiAgent
from app.api import create_app
from app.automation import (
    AutomationEngine,
    AutomationStore,
    classify_action_permission,
    compute_next_run,
    scrub_secrets,
)
from app.brain import ManiiBrain
from app.career import CareerManager, CareerStore
from app.config import Settings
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
            generate_content=lambda **kwargs: SimpleNamespace(text="Mock reply", candidates=[])
        )

    def close(self) -> None:
        pass


class AutomationEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.life_db = self.root / "life.db"
        self.study_db = self.root / "study.db"
        self.mem_db = self.root / "mem.db"
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()

        self.life_store = DailyLifeStore(self.life_db)
        self.study_store = StudyStore(self.study_db)
        self.career_store = CareerStore(self.study_db)
        self.auto_store = AutomationStore(self.life_db, timezone_name="Asia/Kolkata")
        self.engine = AutomationEngine(
            self.auto_store,
            life_store=self.life_store,
            study_store=self.study_store,
            career_store=self.career_store,
            approved_base_dir=self.data_dir,
            job_timeout_seconds=1.5,
        )

    def tearDown(self) -> None:
        self.engine.stop()
        self._tmp.cleanup()

    def test_1_one_time_scheduled_task(self) -> None:
        job = self.auto_store.create_automation(
            name="One-time ping",
            trigger_type="once",
            schedule_value="2026-01-01 09:00",
            action_config={"action": "reminder_alert", "message": "Submit lab record"},
            next_run_override="2026-01-01 09:00",
        )
        results = self.engine.run_due_jobs(now_str="2026-01-01 09:05")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], "success")
        updated = self.auto_store.get_automation(job["id"])
        self.assertFalse(updated["enabled"])
        self.assertIsNone(updated["next_run_at"])

    def test_2_and_3_daily_weekly_monthly_scheduling_ist(self) -> None:
        ist = ZoneInfo("Asia/Kolkata")
        ref = datetime(2026, 12, 24, 14, 0, tzinfo=ist)  # Thursday

        # Daily later today -> same day
        self.assertEqual(compute_next_run("daily", "20:00", "Asia/Kolkata", ref), "2026-12-24 20:00")
        # Daily already passed -> next day
        self.assertEqual(compute_next_run("daily", "09:00", "Asia/Kolkata", ref), "2026-12-25 09:00")
        # Weekly Sunday 18:00 -> 2026-12-27
        self.assertEqual(compute_next_run("weekly", "Sunday 18:00", "Asia/Kolkata", ref), "2026-12-27 18:00")
        # Monthly 1st -> next month
        self.assertEqual(compute_next_run("monthly", "1 08:30", "Asia/Kolkata", ref), "2027-01-01 08:30")

        # Execute daily due job and confirm it stays enabled & advances
        daily = self.auto_store.create_automation(
            name="Daily Check",
            trigger_type="daily",
            schedule_value="20:00",
            action_config={"action": "reminder_alert", "message": "Practice Python"},
            next_run_override="2026-01-01 20:00",
        )
        res = self.engine.run_due_jobs(now_str="2026-01-01 20:01")
        self.assertEqual(len(res), 1)
        refreshed = self.auto_store.get_automation(daily["id"])
        self.assertTrue(refreshed["enabled"])
        self.assertIsNotNone(refreshed["next_run_at"])

    def test_4_workflow_execution_and_timeout_handling(self) -> None:
        self.life_store.add_task("Revise SQL joins", priority="high")
        self.study_store.add_study_plan("Python", "Decorators")

        wf = self.auto_store.create_automation(
            name="Daily Study Workflow",
            automation_type="workflow",
            trigger_type="daily",
            schedule_value="09:00",
            action_config={
                "steps": [
                    {"action": "daily_study_workflow"},
                    {"action": "pending_tasks_summary"},
                ]
            },
        )
        res = self.engine.execute_automation(wf, advance_schedule=False)
        self.assertEqual(res["status"], "success")
        self.assertIn("Study plans pending: 1", res["output"])
        self.assertIn("Revise SQL joins", res["output"])

        # Timeout test
        def _slow_step(_step):
            time.sleep(2.2)
            return "too late"

        timeout_job = self.auto_store.create_automation(
            name="Slow Job",
            trigger_type="once",
            schedule_value="2026-12-31 10:00",
            action_config={"action": "daily_report"},
        )
        with patch.object(self.engine, "_execute_step", side_effect=_slow_step):
            t_res = self.engine.execute_automation(timeout_job, advance_schedule=False)
        self.assertEqual(t_res["status"], "failed")
        self.assertIn("Timed out", t_res["error"])

    def test_5_pause_and_resume_workflow(self) -> None:
        wf = self.auto_store.create_automation(
            name="Study Routine",
            automation_type="workflow",
            trigger_type="daily",
            schedule_value="08:00",
            action_config={"action": "daily_study_workflow"},
            next_run_override="2026-01-01 08:00",
        )
        self.auto_store.update_automation(wf["id"], enabled=False)
        # Should NOT run while paused
        self.assertEqual(self.engine.run_due_jobs(now_str="2026-01-01 09:00"), [])

        # Resume and confirm enabled with recalculated next run
        resumed = self.auto_store.update_automation(wf["id"], enabled=True)
        self.assertTrue(resumed["enabled"])
        self.assertIsNotNone(resumed["next_run_at"])

    def test_6_report_generation(self) -> None:
        self.life_store.add_task("Build LangGraph agent", priority="high")
        self.life_store.add_expense(120.0, "Food", description="Lunch")
        self.career_store.upsert_skill("Python", "Technical", 80)

        daily = self.engine.generate_report("daily_productivity")
        self.assertIn("Daily Productivity Report", daily["summary"])
        self.assertIn("120.00", daily["summary"])

        weekly = self.engine.generate_report("weekly_study")
        self.assertIn("Weekly Study & Learning Report", weekly["summary"])

        pending = self.engine.generate_report("pending_tasks")
        self.assertIn("Build LangGraph agent", pending["summary"])

        career = self.engine.generate_report("career_preparation")
        self.assertIn("Career Preparation Summary", career["summary"])
        self.assertIn("Skills tracked: 1", career["summary"])

    def test_7_safe_file_organization_preview_duplicates_and_confirm(self) -> None:
        (self.data_dir / "notes.txt").write_text("hello world", encoding="utf-8")
        (self.data_dir / "notes_copy.txt").write_text("hello world", encoding="utf-8")
        (self.data_dir / "script.py").write_text("print(1)", encoding="utf-8")

        preview = self.engine.preview_file_organization("")
        self.assertTrue(preview["dry_run"])
        self.assertEqual(preview["file_count"], 3)
        self.assertEqual(len(preview["duplicates"]), 1)
        self.assertEqual(sorted(preview["duplicates"][0]), ["notes.txt", "notes_copy.txt"])
        # Original files untouched in preview mode
        self.assertTrue((self.data_dir / "notes.txt").exists())

        # Path traversal blocked
        with self.assertRaises(PermissionError):
            self.engine.preview_file_organization("../app")

        # Moving without approval blocked
        with self.assertRaises(PermissionError):
            self.engine.apply_file_organization("", approved=False)
        self.assertTrue((self.data_dir / "script.py").exists())

        # Moving with explicit approval succeeds without deleting any file
        moved = self.engine.apply_file_organization("", approved=True)
        self.assertEqual(moved["moved_count"], 3)
        self.assertTrue((self.data_dir / "Documents" / "notes.txt").exists())
        self.assertTrue((self.data_dir / "Documents" / "notes_copy.txt").exists())
        self.assertTrue((self.data_dir / "Code" / "script.py").exists())

    def test_8_notification_delivery(self) -> None:
        self.engine.push_notification("Test Alert", "Reminder fired", "info")
        first = self.engine.pop_notifications()
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["title"], "Test Alert")
        # Queue cleared after pop
        self.assertEqual(self.engine.pop_notifications(), [])

    def test_9_restart_persistence_crash_recovery_and_duplicate_lock(self) -> None:
        job = self.auto_store.create_automation(
            name="Persistent Job",
            trigger_type="daily",
            schedule_value="09:00",
            action_config={"action": "daily_report"},
            next_run_override="2026-01-01 09:00",
        )
        # Simulate atomic claim before crash (leaves running=1)
        claimed_1 = self.auto_store.try_claim_due(now_str="2026-01-01 09:05")
        self.assertEqual(len(claimed_1), 1)
        # Duplicate claim while running=1 returns empty
        claimed_2 = self.auto_store.try_claim_due(now_str="2026-01-01 09:05")
        self.assertEqual(claimed_2, [])

        # Simulate application restart -> AutomationStore recovers stale running=1 jobs
        reopened = AutomationStore(self.life_db, timezone_name="Asia/Kolkata")
        recovered = reopened.get_automation(job["id"])
        self.assertFalse(recovered["running"])
        # Can be claimed cleanly again
        self.assertEqual(len(reopened.try_claim_due(now_str="2026-01-01 09:05")), 1)

    def test_10_permissions_secret_scrub_agent_routing_and_api(self) -> None:
        # 3-tier classification
        self.assertEqual(classify_action_permission("daily_report"), "safe")
        self.assertEqual(classify_action_permission("file_organize_apply"), "confirm")
        self.assertEqual(classify_action_permission("shell_command"), "prohibited")
        self.assertEqual(classify_action_permission("financial_transaction"), "prohibited")
        self.assertEqual(classify_action_permission("permanent_delete"), "prohibited")

        # Secret scrubbing
        fake_key = "AIzaSyD-1234567890abcdef"
        self.assertNotIn(fake_key, scrub_secrets(f"Failed with key {fake_key}"))

        # Prohibited action blocked inside engine execution
        bad_job = self.auto_store.create_automation(
            name="Bad Job",
            trigger_type="once",
            schedule_value="2026-12-30 10:00",
            action_config={"action": "shell_command", "cmd": "rm -rf /"},
        )
        blocked_res = self.engine.execute_automation(bad_job, advance_schedule=False)
        self.assertEqual(blocked_res["status"], "blocked")

        # Natural-language voice/text command routing via ManiiAgent
        brain = ManiiBrain(Settings(gemini_api_key="test-key"), client=_MockGemini())
        life_mgr = DailyLifeManager(self.life_store)
        agent = ManiiAgent(
            brain=brain,
            memory_manager=MemoryManager(MemoryStore(self.mem_db)),
            life_manager=life_mgr,
            study_manager=StudyManager(StudyStore(self.study_db)),
            career_manager=CareerManager(self.career_store),
            automation_engine=self.engine,
        )

        r1 = agent.run("MANII AI, create a daily study automation.")
        self.assertEqual(r1.route, "automation")
        r2 = agent.run("Remind me every day at 8 PM to practise Python.")
        self.assertEqual(r2.route, "automation")
        self.assertIn("20:00", r2.reply)
        r3 = agent.run("Generate my weekly report every Sunday.")
        self.assertEqual(r3.route, "automation")
        r4 = agent.run("Show my scheduled automations.")
        self.assertIn("Daily Study Workflow", r4.reply)
        r5 = agent.run("Pause my study workflow.")
        self.assertIn("Paused", r5.reply)
        r6 = agent.run("Resume my daily routine.")
        self.assertIn("Resumed", r6.reply)

        # REST API verification
        settings = Settings(
            gemini_api_key="test-key",
            memory_db_path=self.mem_db,
            life_db_path=self.life_db,
            study_db_path=self.study_db,
            app_timezone="Asia/Kolkata",
        )
        app = create_app(
            settings=settings,
            brain=brain,
            listener=_MockListener(),
            speaker=VoiceSpeaker(enabled=False),
            memory_manager=MemoryManager(MemoryStore(self.mem_db)),
            life_manager=life_mgr,
            study_manager=StudyManager(StudyStore(self.study_db)),
            career_manager=CareerManager(self.career_store),
            automation_engine=self.engine,
        )
        with TestClient(app) as client:
            st = client.get("/api/status").json()
            self.assertEqual(st["phase"], "Phase 9 + Advanced Dashboard")
            self.assertTrue(st["automation_ready"])
            self.assertEqual(st["timezone"], "Asia/Kolkata")

            # Prohibited action rejected at creation time
            bad_resp = client.post(
                "/api/automation/jobs",
                json={
                    "name": "Hack",
                    "trigger_type": "once",
                    "schedule_value": "2026-12-30 10:00",
                    "action_config": {"action": "shell_command"},
                },
            )
            self.assertEqual(bad_resp.status_code, 403)

            # Safe file preview + unapproved apply blocked
            self.assertEqual(client.post("/api/automation/files/preview", json={"folder": ""}).status_code, 200)
            self.assertEqual(client.post("/api/automation/files/apply", json={"folder": "", "approved": False}).status_code, 403)

            # Create, toggle, run, delete-requires-confirm
            created = client.post(
                "/api/automation/jobs",
                json={
                    "name": "API Report Job",
                    "trigger_type": "daily",
                    "schedule_value": "19:30",
                    "action_config": {"action": "daily_report"},
                },
            )
            self.assertEqual(created.status_code, 200)
            jid = created.json()["job"]["id"]
            self.assertEqual(client.post(f"/api/automation/jobs/{jid}/run").json()["status"], "success")
            self.assertFalse(client.post(f"/api/automation/jobs/{jid}/toggle", json={"enabled": False}).json()["job"]["enabled"])
            self.assertEqual(client.delete(f"/api/automation/jobs/{jid}").status_code, 400)
            self.assertEqual(client.delete(f"/api/automation/jobs/{jid}?confirmed=true").status_code, 200)


if __name__ == "__main__":
    unittest.main()
