"""Phase 6 tests for MANII AI Study & Learning Assistant.

Covers all 9 subjects, progressive lessons, safe Python AST syntax checking,
coding tutor review/debug/assess (no code execution!), MCQ quiz generation &
grading (with repeat avoidance), mock interview session -> final report, study
planner + revision schedule, streak/overview analytics, restart persistence,
voice/text commands, and REST API endpoints.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.agents import ManiiAgent
from app.api import create_app
from app.brain import ManiiBrain
from app.config import Settings
from app.memory import MemoryManager, MemoryStore
from app.study import (
    STUDY_SUBJECTS,
    StudyManager,
    StudyStore,
    resolve_subject,
    safe_python_syntax_check,
)
from app.tasks import DailyLifeManager, DailyLifeStore
from app.voice import VoiceSpeaker


class _FakeStudyGemini:
    def __init__(self, responses: list[str] | None = None):
        self.responses = list(responses or [])
        self.models = SimpleNamespace(generate_content=self._gen)

    def _gen(self, *, model: str, contents: list, config: object):
        text = self.responses.pop(0) if self.responses else "Great lesson on functions!"
        return SimpleNamespace(text=text, candidates=[])

    def close(self) -> None:
        pass


class _FakeListener:
    language = "en-US"

    def check_microphone(self) -> tuple[bool, str]:
        return True, "Mic ready"


class StudyAssistantTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.study_db = Path(self._tmp.name) / "study_test.db"
        self.mem_db = Path(self._tmp.name) / "mem_test.db"
        self.life_db = Path(self._tmp.name) / "life_test.db"
        self.store = StudyStore(self.study_db)
        self.memory = MemoryManager(MemoryStore(self.mem_db))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_subjects_aliases_and_safe_ast_check(self) -> None:
        self.assertEqual(len(STUDY_SUBJECTS), 9)
        self.assertEqual(resolve_subject("genai"), "Generative AI")
        self.assertEqual(resolve_subject("rag"), "Generative AI")
        self.assertEqual(resolve_subject("dsa"), "Data Structures and Algorithms")
        self.assertEqual(resolve_subject("java"), "Core Java")
        self.assertIsNone(safe_python_syntax_check("def add(a, b):\n    return a + b"))
        self.assertIsNotNone(safe_python_syntax_check("def broken(:\n    pass"))

    def test_lesson_coding_review_and_persistence(self) -> None:
        brain = ManiiBrain(
            Settings(gemini_api_key="test-key", study_db_path=self.study_db),
            client=_FakeStudyGemini(
                [
                    "1. Concept Explanation: Functions reuse code.",
                    "Line-by-line review. Score: 8.5/10",
                ]
            ),
        )
        mgr = StudyManager(self.store, brain=brain, memory_manager=self.memory)
        lesson = mgr.teach_topic("Python", "Functions & Scope", "Beginner")
        self.assertEqual(lesson["subject"], "Python Programming")
        self.assertIn("Functions", lesson["lesson"])

        self.store.set_topic_progress("Python Programming", "Functions & Scope", "Beginner", "completed")
        review = mgr.review_code("Python", "def add(a, b): return a + b", mode="assess", problem_title="Add Two")
        self.assertEqual(review["score"], 8.5)
        self.assertIsNone(review["syntax_error"])

        # Restart persistence
        reopened = StudyStore(self.study_db)
        ov = reopened.get_progress_overview()
        self.assertEqual(ov["topics_completed"], 1)
        self.assertEqual(ov["coding_count"], 1)
        self.assertGreaterEqual(ov["streak_days"], 1)

    def test_quiz_generation_grading_and_no_repeat_tracking(self) -> None:
        quiz_json = json.dumps(
            [
                {"question": "What does RAG stand for?", "options": ["A", "B", "C", "D"], "answer_index": 0, "explanation": "Retrieval Augmented Generation."},
                {"question": "What stores embeddings?", "options": ["Vector DB", "CSV", "PNG", "TXT"], "answer_index": 0, "explanation": "Vector databases index embeddings."},
            ]
        )
        brain = ManiiBrain(
            Settings(gemini_api_key="test-key"),
            client=_FakeStudyGemini([quiz_json]),
        )
        mgr = StudyManager(self.store, brain=brain)
        quiz = mgr.generate_quiz("Generative AI", "RAG", "Intermediate", num_questions=2)
        self.assertEqual(len(quiz["questions"]), 2)
        graded = mgr.grade_quiz("Generative AI", "RAG", "Intermediate", quiz["questions"], [0, 1])
        self.assertEqual(graded["score"], 1)
        self.assertEqual(graded["percentage"], 50.0)
        prev = self.store.get_previous_quiz_questions("Generative AI")
        self.assertIn("What does RAG stand for?", prev)

    def test_mock_interview_flow_and_report(self) -> None:
        brain = ManiiBrain(
            Settings(gemini_api_key="test-key"),
            client=_FakeStudyGemini(
                [
                    "What is Retrieval-Augmented Generation?",
                    "Good answer covering retrieval. Score: 8/10",
                    "Why use chunking in RAG?",
                    "Solid explanation. Score: 9/10",
                ]
            ),
        )
        mgr = StudyManager(self.store, brain=brain)
        start = mgr.start_interview("Generative AI", "RAG", total_questions=2)
        self.assertEqual(start["question_number"], 1)

        step1 = mgr.answer_interview(start["session_id"], "It retrieves docs before generation.")
        self.assertFalse(step1["completed"])
        self.assertEqual(step1["score"], 8.0)

        step2 = mgr.answer_interview(start["session_id"], "Chunking fits context limits and improves recall.")
        self.assertTrue(step2["completed"])
        self.assertEqual(step2["final_report"]["avg_score"], 8.5)
        self.assertEqual(self.store.get_progress_overview()["interview_count"], 1)

    def test_study_planner_and_revision_schedule(self) -> None:
        plan = self.store.add_study_plan("Core Java", "OOP Pillars", "2026-12-25", "Master basics")
        self.assertFalse(bool(plan["completed"]))
        self.store.update_study_plan(plan["id"], completed=True)
        rev = self.store.generate_revision_schedule()
        self.assertGreaterEqual(len(rev), 1)
        self.assertTrue(self.store.delete_study_plan(plan["id"]))

    def test_agent_and_rest_api_integration(self) -> None:
        settings = Settings(
            gemini_api_key="test-key",
            memory_db_path=self.mem_db,
            life_db_path=self.life_db,
            study_db_path=self.study_db,
        )
        brain = ManiiBrain(settings, client=_FakeStudyGemini(["Python functions reuse code."]))
        mgr = StudyManager(self.store, brain=brain, memory_manager=self.memory)
        agent = ManiiAgent(brain=brain, memory_manager=self.memory, study_manager=mgr)

        cmd_teach = agent.run("MANII AI, teach me Python functions.")
        self.assertEqual(cmd_teach.route, "study")
        self.assertIn("reuse code", cmd_teach.reply)

        cmd_prog = agent.run("Show my learning progress.")
        self.assertEqual(cmd_prog.route, "study")
        self.assertIn("Learning Progress Summary", cmd_prog.reply)

        app = create_app(
            settings=settings,
            brain=brain,
            listener=_FakeListener(),
            speaker=VoiceSpeaker(enabled=False),
            memory_manager=self.memory,
            life_manager=DailyLifeManager(DailyLifeStore(self.life_db)),
            study_manager=mgr,
        )
        client = TestClient(app)
        ov = client.get("/api/study/overview")
        self.assertEqual(ov.status_code, 200)
        self.assertEqual(len(ov.json()["subjects"]), 9)


if __name__ == "__main__":
    unittest.main()
