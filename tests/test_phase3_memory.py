"""Phase 3 tests for MANII AI's SQLite Personal Memory System.

Covers all required conversation flows, restart persistence, voice memory
save/retrieve, duplicate prevention, sensitive data blocking, SQLite error
handling, and REST API CRUD (including confirmation-required deletion).
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import create_app
from app.brain import ManiiBrain
from app.config import Settings
from app.memory import (
    MemoryManager,
    MemoryStore,
    MemoryStoreError,
    SensitiveMemoryError,
)
from app.voice import VoiceSession, VoiceSpeaker


class _RecordingGeminiClient:
    def __init__(self, replies: list[str] | None = None):
        self.replies = list(replies or ["Your career goal is to become a GenAI Engineer."])
        self.seen_prompts: list[str] = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, *, model: str, contents: list, config: object):
        self.seen_prompts.append(contents[-1].parts[0].text)
        text = self.replies.pop(0) if self.replies else "OK"
        return SimpleNamespace(text=text)

    def close(self) -> None:
        pass


class _FakeVoiceListener:
    language = "en-US"

    def __init__(self, spoken_inputs: list[str] | None = None):
        self.spoken_inputs = list(spoken_inputs or [])

    def check_microphone(self) -> tuple[bool, str]:
        return True, "Mic ready"

    def listen(self) -> str:
        if not self.spoken_inputs:
            return "exit"
        return self.spoken_inputs.pop(0)


class _SilentEngine:
    def __init__(self, spoken: list[str]):
        self.spoken = spoken

    def getProperty(self, name: str):
        return [SimpleNamespace(id="v0")] if name == "voices" else None

    def setProperty(self, name: str, value: object) -> None:
        pass

    def say(self, text: str) -> None:
        self.spoken.append(text)

    def runAndWait(self) -> None:
        pass

    def stop(self) -> None:
        pass


class MemorySystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_memory.db"
        self.store = MemoryStore(self.db_path)
        self.manager = MemoryManager(self.store)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_required_conversation_flows_end_to_end(self) -> None:
        # 1. Save career goal
        r1 = self.manager.handle_command("Remember that my goal is to become a GenAI Engineer.")
        self.assertIsNotNone(r1)
        self.assertEqual(r1.action, "saved")
        self.assertEqual(r1.record.category, "Career goals")

        # 2. Retrieve career goal context for Gemini
        r2_cmd = self.manager.handle_command("What is my career goal?")
        self.assertIsNone(r2_cmd)  # Goes to Gemini with memory context!
        ctx, matched = self.manager.get_context_for_query("What is my career goal?")
        self.assertTrue(matched)
        self.assertIn("GenAI Engineer", ctx)

        # 3. Save main project
        r3 = self.manager.handle_command("Remember that my main project is MANII AI.")
        self.assertIsNotNone(r3)
        self.assertEqual(r3.action, "saved")
        self.assertEqual(r3.record.category, "Projects")

        # 4. Show saved memories
        r4 = self.manager.handle_command("Show my saved memories.")
        self.assertIsNotNone(r4)
        self.assertEqual(r4.action, "listed")
        self.assertIn("GenAI Engineer", r4.reply)
        self.assertIn("MANII AI", r4.reply)

        # 5. Update career goal in place (no duplicate!)
        r5 = self.manager.handle_command("Update my career goal to Agentic AI Engineer.")
        self.assertIsNotNone(r5)
        self.assertEqual(r5.action, "updated")
        self.assertIn("Agentic AI Engineer", r5.record.memory_content)
        self.assertEqual(self.store.count_memories(), 2)

        # 6a. Delete project memory -> asks confirmation FIRST
        r6 = self.manager.handle_command("Delete my project memory.")
        self.assertIsNotNone(r6)
        self.assertEqual(r6.action, "confirm_delete")
        self.assertTrue(r6.pending_confirmation)
        self.assertEqual(self.store.count_memories(), 2)

        # 6b. Say 'no' -> keeps memory safely
        r6_no = self.manager.handle_command("no")
        self.assertEqual(r6_no.action, "cancelled")
        self.assertEqual(self.store.count_memories(), 2)

        # 6c. Ask delete again + 'yes' -> deletes cleanly
        self.manager.handle_command("Delete my project memory.")
        r6_yes = self.manager.handle_command("yes")
        self.assertEqual(r6_yes.action, "deleted")
        self.assertEqual(self.store.count_memories(), 1)

    def test_persistence_across_restart(self) -> None:
        self.manager.handle_command("Remember that my goal is to become a GenAI Engineer.")
        # Simulate fresh app restart with brand-new store & manager instances
        restarted_store = MemoryStore(self.db_path)
        restarted_manager = MemoryManager(restarted_store)
        listed = restarted_manager.handle_command("Show my saved memories.")
        self.assertIn("GenAI Engineer", listed.reply)
        self.assertEqual(restarted_store.count_memories(), 1)

    def test_duplicate_prevention(self) -> None:
        r1 = self.manager.handle_command("Remember that my main project is MANII AI.")
        r2 = self.manager.handle_command("remember that my main project is manii ai")
        self.assertEqual(r1.action, "saved")
        self.assertEqual(r2.action, "duplicate")
        self.assertEqual(self.store.count_memories(), 1)

    def test_sensitive_data_is_blocked(self) -> None:
        for secret_text in (
            "my password is SuperSecret123",
            "api_key=AIzaSy123456789012345678901234",
            "my card is 4111-2222-3333-4444",
        ):
            with self.assertRaises(SensitiveMemoryError):
                self.store.save_memory(secret_text)
        res = self.manager.handle_command("Remember that my password is hidden123")
        self.assertEqual(res.action, "error")
        self.assertEqual(self.store.count_memories(), 0)

    def test_sqlite_error_raises_friendly_exception(self) -> None:
        # Passing an existing directory path as DB file triggers sqlite3.OperationalError.
        bad_path = Path(self._tmp.name)
        with self.assertRaises(MemoryStoreError):
            MemoryStore(bad_path)

    def test_voice_based_memory_save_and_retrieval(self) -> None:
        fake_client = _RecordingGeminiClient(
            replies=["Your career goal is to become a GenAI Engineer."]
        )
        settings = Settings(gemini_api_key="secret-test-key", memory_db_path=self.db_path)
        brain = ManiiBrain(settings, client=fake_client)
        spoken: list[str] = []
        speaker = VoiceSpeaker(engine_factory=lambda: _SilentEngine(spoken))
        listener = _FakeVoiceListener(
            spoken_inputs=[
                "Remember that my goal is to become a GenAI Engineer.",
                "What is my career goal?",
                "exit",
            ]
        )
        session = VoiceSession(
            settings=settings,
            brain=brain,
            listener=listener,
            speaker=speaker,
            memory_manager=self.manager,
            output_fn=lambda _: None,
        )
        self.assertEqual(session.run(), "exit")
        self.assertEqual(self.store.count_memories(), 1)
        self.assertIn("GenAI Engineer", fake_client.seen_prompts[0])
        self.assertTrue(any("saved that memory" in line.lower() for line in spoken))

    def test_rest_api_crud_and_delete_confirmation_guard(self) -> None:
        settings = Settings(gemini_api_key="secret-test-key", memory_db_path=self.db_path)
        fake_client = _RecordingGeminiClient(replies=["Your goal is GenAI Engineer."])
        brain = ManiiBrain(settings, client=fake_client)
        app = create_app(
            settings=settings,
            brain=brain,
            listener=_FakeVoiceListener(),
            speaker=VoiceSpeaker(enabled=False),
            memory_manager=self.manager,
        )
        client = TestClient(app)

        # Create via API
        create_res = client.post(
            "/api/memories",
            json={"memory_content": "My goal is to become a GenAI Engineer.", "category": "Career goals"},
        )
        self.assertEqual(create_res.status_code, 200)
        mem_id = create_res.json()["memory"]["id"]

        # Retrieve via /api/chat (memory context injected cleanly, web search NOT used)
        chat_res = client.post(
            "/api/chat",
            json={"message": "What is my career goal?", "speak": False, "use_web_search": True},
        )
        self.assertEqual(chat_res.status_code, 200)
        self.assertTrue(chat_res.json()["memory_used"])
        self.assertFalse(chat_res.json()["search_used"])
        self.assertIn("GenAI Engineer", fake_client.seen_prompts[0])

        # List with category filter
        list_res = client.get("/api/memories?category=Career%20goals")
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.json()["count"], 1)

        # Update
        upd_res = client.put(
            f"/api/memories/{mem_id}",
            json={"memory_content": "My career goal is Agentic AI Engineer.", "category": "Career goals"},
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertIn("Agentic AI Engineer", upd_res.json()["memory"]["memory_content"])

        # Delete without confirmed=true is blocked!
        blocked = client.delete(f"/api/memories/{mem_id}")
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(self.store.count_memories(), 1)

        # Delete with confirmed=true succeeds!
        deleted = client.delete(f"/api/memories/{mem_id}?confirmed=true")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.store.count_memories(), 0)


if __name__ == "__main__":
    unittest.main()
