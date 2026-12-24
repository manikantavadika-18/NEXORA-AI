"""Unit tests for MANII AI's live web search, query routing, and grounding."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from google.genai import errors

from app.api import create_app
from app.brain import ManiiBrain
from app.brain.gemini_client import extract_grounding_sources
from app.config import Settings
from app.memory import MemoryManager, MemoryStore
from app.tools import SearchResult, build_grounded_prompt, needs_web_search, search_web
from app.voice import VoiceSpeaker

_SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>RCB wins IPL 2025 season - Sports Desk</title>
    <link>https://example.com/ipl-2025</link>
    <pubDate>Thu, 24 Dec 2026 06:00:00 GMT</pubDate>
    <source url="https://example.com">Sports Desk</source>
  </item>
  <item>
    <title>Unsafe javascript link</title>
    <link>javascript:alert(1)</link>
  </item>
</channel></rss>
"""


class _FakeResponse:
    def __init__(self, status_code: int, text: str = "", json_data: dict | None = None):
        self.status_code = status_code
        self.text = text
        self._json = json_data or {}

    def json(self) -> dict:
        return self._json


class _FakeGeminiClient:
    def __init__(self, reply: str = "Grounded answer", grounding_chunks=None, grounded_error=None):
        self.reply = reply
        self.grounding_chunks = grounding_chunks
        self.grounded_error = grounded_error
        self.calls: list[dict] = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, *, model: str, contents: list, config: object):
        tools = getattr(config, "tools", None)
        self.calls.append({"model": model, "contents": contents, "has_tools": bool(tools)})
        if tools and self.grounded_error is not None:
            raise self.grounded_error
        candidate = SimpleNamespace(
            grounding_metadata=(
                SimpleNamespace(grounding_chunks=self.grounding_chunks)
                if self.grounding_chunks is not None
                else None
            )
        )
        return SimpleNamespace(text=self.reply, candidates=[candidate])

    def close(self) -> None:
        pass


class _FakeListener:
    language = "en-US"

    def check_microphone(self) -> tuple[bool, str]:
        return True, "Mic ready"


class WebSearchToolTests(unittest.TestCase):
    def test_query_router_separates_current_info_from_general(self) -> None:
        self.assertTrue(needs_web_search("Who won IPL 2025?"))
        self.assertTrue(needs_web_search("Who is the current Prime Minister of India?"))
        self.assertTrue(needs_web_search("What is the latest stable Python version?"))
        self.assertFalse(needs_web_search("Explain Python functions."))
        self.assertFalse(needs_web_search("What is a linked list?"))

    def test_parses_news_rss_python_org_and_filters_unsafe_urls(self) -> None:
        def fake_get(url: str, **kwargs):
            if "python.org" in url:
                return _FakeResponse(200, text="<a>Download Python 3.15.3</a>")
            if "news.google.com" in url:
                return _FakeResponse(200, text=_SAMPLE_RSS)
            return _FakeResponse(202, json_data={})

        results = search_web("What is the latest stable Python version?", http_get=fake_get)
        self.assertTrue(any(r.source == "python.org" and "3.15.3" in r.title for r in results))
        self.assertTrue(all(r.url.startswith("https://") for r in results))

    def test_network_failure_returns_empty_list(self) -> None:
        def broken_get(url: str, **kwargs):
            raise RuntimeError("No internet")

        self.assertEqual(search_web("latest news", http_get=broken_get), [])

    def test_build_grounded_prompt_overrides_stale_refusal(self) -> None:
        results = [
            SearchResult(
                title="IPL 2025 recap",
                url="https://example.com/recap",
                source="ESPN",
                published="Thu, 24 Dec 2026",
            )
        ]
        prompt = build_grounded_prompt("Who won IPL 2025?", results)
        self.assertIn("Ignore any earlier message", prompt)
        self.assertIn("ESPN", prompt)
        self.assertIn("Who won IPL 2025?", prompt)

    def test_extract_grounding_sources_from_sdk_metadata(self) -> None:
        fake_response = SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    grounding_metadata=SimpleNamespace(
                        grounding_chunks=[
                            SimpleNamespace(
                                web=SimpleNamespace(uri="https://example.com/a", title="Source A")
                            ),
                            SimpleNamespace(
                                web=SimpleNamespace(uri="javascript:bad()", title="Bad")
                            ),
                        ]
                    )
                )
            ]
        )
        sources = extract_grounding_sources(fake_response)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["url"], "https://example.com/a")

    def test_ask_with_grounding_uses_google_search_tool_when_available(self) -> None:
        chunks = [
            SimpleNamespace(web=SimpleNamespace(uri="https://example.com/ipl", title="ESPN"))
        ]
        fake_client = _FakeGeminiClient(reply="Royal Challengers Bengaluru won.", grounding_chunks=chunks)
        brain = ManiiBrain(Settings(gemini_api_key="test-key"), client=fake_client)
        reply, sources, method = brain.ask_with_grounding("Who won IPL 2025?")
        self.assertEqual(method, "google_search_grounding")
        self.assertTrue(fake_client.calls[0]["has_tools"])
        self.assertEqual(len(sources), 1)
        self.assertEqual(reply, "Royal Challengers Bengaluru won.")

    def test_ask_with_grounding_falls_back_on_429_quota(self) -> None:
        quota_error = errors.APIError(429, {"error": {"message": "RESOURCE_EXHAUSTED"}})
        fake_client = _FakeGeminiClient(reply="Grounded via RSS", grounded_error=quota_error)
        brain = ManiiBrain(Settings(gemini_api_key="test-key"), client=fake_client)
        reply, sources, method = brain.ask_with_grounding(
            "Who won IPL 2025?",
            fallback_search_fn=lambda q, max_results=5: [
                SearchResult(title="RCB won", url="https://example.com/rcb", source="Sports Desk")
            ],
            grounding_prompt_builder=build_grounded_prompt,
        )
        self.assertEqual(method, "live_web_search")
        self.assertTrue(fake_client.calls[0]["has_tools"])
        self.assertFalse(fake_client.calls[1]["has_tools"])
        self.assertEqual(len(sources), 1)
        self.assertEqual(reply, "Grounded via RSS")

    def test_api_routes_current_info_to_search_and_general_to_normal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            mem_path = Path(tmp_dir) / "ws_test.db"
            quota_error = errors.APIError(429, {"error": {"message": "RESOURCE_EXHAUSTED"}})
            fake_client = _FakeGeminiClient(reply="Answer text", grounded_error=quota_error)
            settings = Settings(gemini_api_key="test-key-secret", memory_db_path=mem_path)
            brain = ManiiBrain(settings, client=fake_client)
            app = create_app(
                settings=settings,
                brain=brain,
                listener=_FakeListener(),
                speaker=VoiceSpeaker(enabled=False),
                memory_manager=MemoryManager(MemoryStore(mem_path)),
            )
            app.state.manii.search_fn = lambda query, max_results=5: [
                SearchResult(title="Match result", url="https://example.com/ipl", source="ESPN")
            ]

            client = TestClient(app)
            # Current info question -> grounded path
            r1 = client.post(
                "/api/chat",
                json={"message": "Who won IPL 2025?", "speak": False, "use_web_search": True},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertTrue(r1.json()["search_used"])
            self.assertEqual(r1.json()["search_method"], "live_web_search")

            # General question -> normal Gemini workflow (no search)
            r2 = client.post(
                "/api/chat",
                json={"message": "Explain Python functions.", "speak": False, "use_web_search": True},
            )
            self.assertEqual(r2.status_code, 200)
            self.assertFalse(r2.json()["search_used"])
            self.assertEqual(r2.json()["search_method"], "none")


if __name__ == "__main__":
    unittest.main()
