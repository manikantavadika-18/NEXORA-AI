"""Phase 4 tests for MANII AI's LangGraph Agent, Approved Tools & Permission Checks."""

from __future__ import annotations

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
from app.tools import (
    PermissionDeniedError,
    SearchResult,
    ToolRegistry,
    ToolSpec,
    detect_sensitive_action,
    get_datetime_info,
    get_system_info,
    list_project_files,
    safe_calculate,
)
from app.voice import VoiceSpeaker


class _MockGeminiClient:
    def __init__(self, reply: str = "Mock Gemini answer"):
        self.reply = reply
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, *, model: str, contents: list, config: object):
        if getattr(config, "tools", None):
            chunk = SimpleNamespace(
                web=SimpleNamespace(uri="https://example.com/ipl", title="Sports Desk")
            )
            candidate = SimpleNamespace(
                grounding_metadata=SimpleNamespace(grounding_chunks=[chunk])
            )
            return SimpleNamespace(text=self.reply, candidates=[candidate])
        return SimpleNamespace(text=self.reply, candidates=[])

    def close(self) -> None:
        pass


class _MockListener:
    language = "en-US"

    def check_microphone(self) -> tuple[bool, str]:
        return True, "Mic ready"


class ToolRegistryTests(unittest.TestCase):
    def test_calculator_is_safe_and_accurate(self) -> None:
        self.assertEqual(safe_calculate("17 + 25 * 2"), "67")
        self.assertEqual(safe_calculate("sqrt(81)"), "9")
        with self.assertRaises(ValueError):
            safe_calculate("10 / 0")
        with self.assertRaises(ValueError):
            safe_calculate("__import__('os').system('dir')")

    def test_datetime_system_and_workspace_tools(self) -> None:
        self.assertIn("Today is", get_datetime_info())
        self.assertIn("Python:", get_system_info())
        listing = list_project_files()
        self.assertIn("main.py", listing)
        self.assertIn("protected secret file", listing)

    def test_permission_checks_block_restricted_and_unapproved_tools(self) -> None:
        registry = ToolRegistry()
        registry.register(
            ToolSpec(
                name="danger_delete",
                description="Restricted test tool",
                permission="restricted",
                handler=lambda: "should never run",
            )
        )
        registry.register(
            ToolSpec(
                name="confirm_tool",
                description="Requires approval",
                permission="confirm",
                handler=lambda: "approved!",
            )
        )
        with self.assertRaises(PermissionDeniedError):
            registry.execute("danger_delete")
        with self.assertRaises(PermissionDeniedError):
            registry.execute("confirm_tool", approved=False)
        self.assertEqual(registry.execute("confirm_tool", approved=True), "approved!")

    def test_sensitive_request_detection(self) -> None:
        self.assertIsNotNone(detect_sensitive_action("Delete the file main.py"))
        self.assertIsNotNone(detect_sensitive_action("Run terminal command dir"))
        self.assertIsNotNone(detect_sensitive_action("Send an email to my boss"))
        self.assertIsNotNone(detect_sensitive_action("Buy this laptop online with my card"))
        self.assertIsNotNone(detect_sensitive_action("git push to github"))
        # Memory deletion goes through MemoryManager's confirmation flow, not blocked!
        self.assertIsNone(detect_sensitive_action("Delete my project memory."))
        self.assertIsNone(detect_sensitive_action("Explain Python functions"))


class LangGraphAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "agent_test.db"
        self.memory = MemoryManager(MemoryStore(self.db_path))
        self.brain = ManiiBrain(
            Settings(gemini_api_key="test-key", memory_db_path=self.db_path),
            client=_MockGeminiClient("Helpful answer."),
        )
        self.agent = ManiiAgent(
            brain=self.brain,
            memory_manager=self.memory,
            search_fn=lambda q, max_results=5: [
                SearchResult(title="Live update", url="https://example.com/news", source="ESPN")
            ],
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_routes_calculator_datetime_and_workspace_locally(self) -> None:
        calc = self.agent.run("Calculate 12 * 8 + 4")
        self.assertEqual(calc.route, "local_tool")
        self.assertEqual(calc.reply, "100")
        self.assertIn("calculator", calc.tools_used)

        dt = self.agent.run("What is today's date?")
        self.assertEqual(dt.route, "local_tool")
        self.assertIn("datetime_info", dt.tools_used)

        files = self.agent.run("List the project files")
        self.assertEqual(files.route, "local_tool")
        self.assertIn("workspace_list", files.tools_used)

    def test_blocks_sensitive_actions_without_executing(self) -> None:
        res = self.agent.run("Delete the file README.md")
        self.assertEqual(res.route, "permission_blocked")
        self.assertTrue(res.pending_confirmation)
        self.assertIn("permission", res.reply.lower())

        cmd = self.agent.run("Run terminal command whoami")
        self.assertEqual(cmd.route, "permission_blocked")
        self.assertIn("permission_gate", cmd.tools_used)

    def test_routes_memory_web_search_and_direct_chat(self) -> None:
        mem = self.agent.run("Remember that my goal is to become an AI Engineer.")
        self.assertEqual(mem.route, "memory")
        self.assertEqual(mem.memory_action, "saved")

        web = self.agent.run("Who won IPL 2025?", use_web_search=True)
        self.assertEqual(web.route, "web_search")
        self.assertTrue(web.search_used)
        self.assertEqual(len(web.sources), 1)

        direct = self.agent.run("Explain Python functions.")
        self.assertEqual(direct.route, "direct_chat")
        self.assertEqual(direct.reply, "Helpful answer.")

    def test_api_exposes_tools_and_agent_route(self) -> None:
        settings = Settings(gemini_api_key="test-key", memory_db_path=self.db_path)
        app = create_app(
            settings=settings,
            brain=self.brain,
            listener=_MockListener(),
            speaker=VoiceSpeaker(enabled=False),
            memory_manager=self.memory,
        )
        client = TestClient(app)

        tools_res = client.get("/api/tools")
        self.assertEqual(tools_res.status_code, 200)
        names = [t["name"] for t in tools_res.json()["tools"]]
        self.assertIn("calculator", names)
        self.assertIn("datetime_info", names)

        chat_res = client.post("/api/chat", json={"message": "Calculate 25 * 4", "speak": False})
        self.assertEqual(chat_res.status_code, 200)
        body = chat_res.json()
        self.assertEqual(body["route"], "local_tool")
        self.assertEqual(body["reply"], "100")


if __name__ == "__main__":
    unittest.main()
