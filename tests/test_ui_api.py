"""Unit tests for MANII AI's FastAPI Desktop UI backend.

Uses FastAPI's TestClient with mocked Gemini, microphone, and TTS services
so tests run instantaneously offline without exposing secrets or calling APIs.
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
from app.memory import MemoryManager, MemoryStore
from app.voice import SpeechTimeoutError, VoiceSpeaker


class _FakeGeminiClient:
    def __init__(self, replies: list[str]):
        self._replies = list(replies)
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, *, model: str, contents: list, config: object):
        text = self._replies.pop(0) if self._replies else "Mock reply"
        return SimpleNamespace(text=text)

    def close(self) -> None:
        pass


class _FakeListener:
    def __init__(self, mic_ok: bool = True, outcome: object = "Hello voice"):
        self.mic_ok = mic_ok
        self.outcome = outcome
        self.language = "en-US"

    def check_microphone(self) -> tuple[bool, str]:
        return (
            self.mic_ok,
            "Microphone detected." if self.mic_ok else "No microphone found.",
        )

    def listen(self) -> str:
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return str(self.outcome)


class _FakeTTSEngine:
    def __init__(self):
        self.spoken: list[str] = []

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


class DesktopUIApiTests(unittest.TestCase):
    def _build_client(self, replies=None, mic_ok=True, listen_outcome="Hello voice", brain=None):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        mem_path = Path(self._tmp.name) / "ui_test.db"
        settings = Settings(
            gemini_api_key="super-secret-ui-key-123",
            gemini_model="gemini-3.5-flash-lite",
            assistant_name="NEXORA AI",
            memory_db_path=mem_path,
        )
        resolved_brain = brain if brain is not None else ManiiBrain(
            settings,
            client=_FakeGeminiClient(replies or ["Hi from MANII!"]),
        )
        engine = _FakeTTSEngine()
        speaker = VoiceSpeaker(engine_factory=lambda: engine)
        listener = _FakeListener(mic_ok=mic_ok, outcome=listen_outcome)
        app = create_app(
            settings=settings,
            brain=resolved_brain,
            listener=listener,
            speaker=speaker,
            memory_manager=MemoryManager(MemoryStore(mem_path)),
        )
        return TestClient(app), engine

    def test_index_and_static_assets_serve(self) -> None:
        client, _ = self._build_client()
        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("NEXORA AI", home.text)
        self.assertIn("Your Intelligent AI Companion", home.text)
        self.assertIn("THINK • LEARN • AUTOMATE", home.text)
        self.assertIn("nexora-favicon.svg", home.text)
        self.assertIn("nexora-logo.svg", home.text)

        css = client.get("/static/styles.css")
        self.assertEqual(css.status_code, 200)
        js = client.get("/static/app.js")
        self.assertEqual(js.status_code, 200)

    def test_status_never_leaks_api_key(self) -> None:
        client, _ = self._build_client()
        res = client.get("/api/status")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["ai_ready"])
        self.assertTrue(body["mic_ready"])
        self.assertEqual(body["api_key_status"], "<configured>")
        self.assertNotIn("super-secret-ui-key-123", res.text)

    def test_chat_and_reset_reuse_shared_brain(self) -> None:
        client, _ = self._build_client(replies=["First answer", "Second answer"])
        r1 = client.post("/api/chat", json={"message": "Hi", "speak": False})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["reply"], "First answer")
        self.assertEqual(r1.json()["turns_used"], 1)

        r2 = client.post("/api/chat", json={"message": "Follow up", "speak": False})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["turns_used"], 2)

        reset = client.post("/api/reset")
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(reset.json()["turns_used"], 0)

    def test_voice_listen_success_and_timeout(self) -> None:
        client, _ = self._build_client(listen_outcome="Explain Python")
        res = client.post("/api/voice/listen")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["transcript"], "Explain Python")

        timeout_client, _ = self._build_client(
            listen_outcome=SpeechTimeoutError("No speech detected.")
        )
        timeout_res = timeout_client.post("/api/voice/listen")
        self.assertEqual(timeout_res.status_code, 408)
        self.assertIn("No speech", timeout_res.json()["detail"])

    def test_voice_settings_update(self) -> None:
        client, _ = self._build_client()
        res = client.post(
            "/api/settings/voice",
            json={"voice_enabled": False, "voice_rate": 190, "voice_language": "en-IN"},
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertFalse(body["voice_enabled"])
        self.assertEqual(body["voice_rate"], 190)
        self.assertEqual(body["voice_language"], "en-IN")


if __name__ == "__main__":
    unittest.main()
