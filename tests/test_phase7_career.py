"""Phase 7 tests for MANII AI Career & Placement Assistant.

Covers career goals, resume assistance & upload extraction, job tracking,
live job search with citations & timestamp, skill gap analyzer, adaptive
Technical & HR mock interviews, project portfolio & README drafting,
voice/text command routing, persistence, and confirmation-protected deletes.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.agents import ManiiAgent
from app.api import create_app
from app.brain import ManiiBrain
from app.career import CareerManager, CareerStore, extract_resume_text
from app.config import Settings
from app.memory import MemoryManager, MemoryStore
from app.study import StudyManager, StudyStore
from app.tasks import DailyLifeManager, DailyLifeStore
from app.tools import SearchResult
from app.voice import VoiceSpeaker


class _MockGemini:
    def __init__(self, responses: list[str] | None = None):
        self.responses = list(responses or [])
        self.models = SimpleNamespace(generate_content=self._gen)

    def _gen(self, **kwargs):
        txt = self.responses.pop(0) if self.responses else "Clear feedback. Score: 8/10"
        return SimpleNamespace(text=txt, candidates=[])

    def close(self) -> None:
        pass


class _MockListener:
    language = "en-US"

    def check_microphone(self) -> tuple[bool, str]:
        return True, "Mic ready"


class CareerAssistantTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "shared_study_career.db"
        self.mem_path = Path(self._tmp.name) / "mem.db"
        self.life_path = Path(self._tmp.name) / "life.db"
        self.store = CareerStore(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_goals_jobs_skills_gap_projects_and_persistence(self) -> None:
        g = self.store.add_goal("Land GenAI Internship", "GenAI Engineer", "Google, Microsoft", "2027", 40)
        self.assertEqual(g["progress_pct"], 40)
        g_upd = self.store.update_goal(g["id"], progress_pct=100)
        self.assertEqual(g_upd["status"], "Completed")

        # Job tracker validation & statuses
        j = self.store.add_job("Acme AI", "Intern", status="Applied", application_url="https://example.com/job", deadline="2027-01-15")
        self.assertEqual(j["status"], "Applied")
        self.store.update_job_status(j["id"], "Interview", "Round 1 scheduled")
        with self.assertRaises(ValueError):
            self.store.add_job("Bad", "Role", application_url="javascript:alert(1)")

        # Skill gap analysis
        self.store.upsert_skill("Python", "Technical", 85)
        self.store.upsert_skill("SQL", "Technical", 45)
        gap = self.store.analyze_skill_gap("Python, SQL, Docker")
        self.assertEqual(len(gap["matched_skills"]), 1)  # Python >= 60
        self.assertEqual(len(gap["missing_skills"]), 2)  # SQL < 60, Docker missing

        # Portfolio project & milestone
        p = self.store.add_project("MANII AI", github_url="https://github.com/u/manii", technologies="Python, FastAPI", status="In Progress")
        self.assertEqual(p["name"], "MANII AI")
        ms = self.store.add_milestone("Technical", "Finish DSA trees", "2027-01-10")
        self.store.toggle_milestone(ms["id"], True)

        # Restart persistence (shared SQLite file!)
        reopened = CareerStore(self.db_path)
        ov = reopened.get_dashboard_overview()
        self.assertEqual(len(ov["goals"]), 1)
        self.assertEqual(len(ov["jobs"]), 1)
        self.assertEqual(len(ov["projects"]), 1)
        self.assertGreater(ov["readiness_pct"], 0)

    def test_resume_assistance_upload_and_live_job_search(self) -> None:
        extracted = extract_resume_text("resume.txt", b"Skills: Python, SQL. Built MANII AI.")
        self.assertIn("Python", extracted)

        brain = ManiiBrain(Settings(gemini_api_key="test-key"), client=_MockGemini(["Strong base. Add deployment details."]))
        mgr = CareerManager(
            self.store,
            brain=brain,
            search_fn=lambda q, max_results=5: [
                SearchResult(title="GenAI Intern Opening", url="https://example.com/intern", source="LinkedIn News")
            ],
        )
        res = mgr.assist_resume(extracted, target_role="GenAI Engineer", mode="ats")
        self.assertIn("Strong base", res["feedback"])
        self.assertIsNotNone(self.store.get_resume_meta())

        jobs = mgr.find_opportunities("GenAI Engineer internships")
        self.assertTrue(jobs["retrieved_at"])
        self.assertEqual(len(jobs["opportunities"]), 1)
        self.assertIn("confirm", jobs["note"].lower())

    def test_adaptive_technical_and_hr_interviews(self) -> None:
        brain = ManiiBrain(
            Settings(gemini_api_key="test-key"),
            client=_MockGemini(
                [
                    "What is a Python decorator?",
                    "Great answer. Score: 9/10",
                    "Tell me about a time you solved a bug.",
                    "Clear STAR response. Score: 8/10",
                ]
            ),
        )
        mgr = CareerManager(self.store, brain=brain)
        tech = mgr.start_interview("Technical", "Python", total_questions=1)
        self.assertEqual(tech["difficulty"], "Beginner")
        done_tech = mgr.answer_interview(tech["session_id"], "A wrapper function.")
        self.assertTrue(done_tech["completed"])
        # After 9/10 score, next Technical interview adapts to Advanced!
        self.assertEqual(self.store.recommended_interview_difficulty("Technical"), "Advanced")

        hr = mgr.start_interview("HR", "Teamwork", total_questions=1)
        done_hr = mgr.answer_interview(hr["session_id"], "I collaborated using Git.")
        self.assertTrue(done_hr["completed"])
        self.assertEqual(len(self.store.list_interviews()), 2)

    def test_voice_commands_agent_routing_and_api_delete_guards(self) -> None:
        settings = Settings(gemini_api_key="test-key", memory_db_path=self.mem_path, life_db_path=self.life_path, study_db_path=self.db_path)
        brain = ManiiBrain(settings, client=_MockGemini(["Explain decorators."]))
        mgr = CareerManager(
            self.store,
            brain=brain,
            search_fn=lambda q, max_results=5: [SearchResult(title="GenAI Intern", url="https://example.com/g", source="News")],
        )
        mem = MemoryManager(MemoryStore(self.mem_path))
        agent = ManiiAgent(brain=brain, memory_manager=mem, career_manager=mgr)

        self.assertEqual(agent.run("MANII AI, show my career progress.").route, "career")
        jobs_cmd = agent.run("Find current GenAI Engineer internships.")
        self.assertEqual(jobs_cmd.route, "career")
        self.assertTrue(jobs_cmd.search_used)
        self.assertEqual(agent.run("Review my resume.").route, "career")
        self.assertEqual(agent.run("Conduct a Python technical interview.").route, "career")

        app = create_app(
            settings=settings,
            brain=brain,
            listener=_MockListener(),
            speaker=VoiceSpeaker(enabled=False),
            memory_manager=mem,
            life_manager=DailyLifeManager(DailyLifeStore(self.life_path)),
            study_manager=StudyManager(StudyStore(self.db_path), brain=brain),
            career_manager=mgr,
        )
        client = TestClient(app)
        g_res = client.post("/api/career/goals", json={"title": "Placement 2027", "progress_pct": 20})
        self.assertEqual(g_res.status_code, 200)
        gid = g_res.json()["goal"]["id"]
        # Delete requires confirmed=true
        self.assertEqual(client.delete(f"/api/career/goals/{gid}").status_code, 400)
        self.assertEqual(client.delete(f"/api/career/goals/{gid}?confirmed=true").status_code, 200)
        # Resume text upload endpoint
        up = client.post(
            "/api/career/resume/upload",
            files={"file": ("resume.txt", b"Python and SQL skills", "text/plain")},
            data={"target_role": "SDE", "mode": "review"},
        )
        self.assertEqual(up.status_code, 200)


if __name__ == "__main__":
    unittest.main()
