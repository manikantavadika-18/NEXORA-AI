"""Phase 1 unit tests for MANII AI.

All tests run locally using mocked Gemini responses so they do not
require internet access or consume API quota.

Run with:
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from google.genai import errors

from app.brain import BrainError, ManiiBrain, MissingApiKeyError, ModelResponseError
from app.brain.gemini_client import MAX_INPUT_CHARS
from app.brain.prompts import build_system_prompt
from app.config import ConfigError, Settings, load_settings
from main import format_status_text, handle_local_command


class FakeModelsAPI:
    """Simple mock for `client.models.generate_content`."""

    def __init__(
        self,
        responses: list[str] | None = None,
        error: Exception | None = None,
        errors_sequence: list[Exception] | None = None,
    ):
        self.responses = list(responses or [])
        self.error = error
        self.errors_sequence = list(errors_sequence or [])
        self.calls: list[dict[str, object]] = []

    def generate_content(self, *, model: str, contents: list, config: object):
        self.calls.append({"model": model, "contents": list(contents), "config": config})
        if self.errors_sequence:
            raise self.errors_sequence.pop(0)
        if self.error is not None:
            raise self.error
        text = self.responses.pop(0) if self.responses else "Mock reply"
        return SimpleNamespace(text=text)


class FakeClient:
    """Minimal mock for `google.genai.Client`."""

    def __init__(
        self,
        responses: list[str] | None = None,
        error: Exception | None = None,
        errors_sequence: list[Exception] | None = None,
    ):
        self.models = FakeModelsAPI(
            responses=responses,
            error=error,
            errors_sequence=errors_sequence,
        )
        self.closed = False

    def close(self) -> None:
        self.closed = True


class ConfigTests(unittest.TestCase):
    def test_placeholder_and_missing_keys_are_rejected(self) -> None:
        for bad_key in ("", "   ", "your_gemini_api_key_here", "YOUR_KEY_123"):
            settings = Settings(gemini_api_key=bad_key)
            self.assertFalse(settings.has_valid_api_key())
            self.assertEqual(settings.masked_api_key(), "<not configured>")

    def test_real_key_is_never_exposed_in_repr_or_summary(self) -> None:
        secret = "test-secret-value-98765"
        settings = Settings(gemini_api_key=secret)
        self.assertTrue(settings.has_valid_api_key())
        self.assertNotIn(secret, repr(settings))
        self.assertNotIn(secret, str(settings.safe_summary()))
        self.assertNotIn(secret, format_status_text(settings))

    def test_load_settings_from_temp_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            env_file = Path(tmp_dir) / ".env"
            env_file.write_text(
                "GEMINI_API_KEY=demo-key-value\n"
                "GEMINI_MODEL=gemini-3.6-flash\n"
                "GEMINI_TEMPERATURE=0.4\n"
                "GEMINI_MAX_OUTPUT_TOKENS=512\n"
                "GEMINI_MAX_HISTORY_TURNS=5\n"
                "ASSISTANT_NAME=MANII Test\n"
                "LOG_LEVEL=debug\n",
                encoding="utf-8",
            )
            env_keys = [
                "GEMINI_API_KEY",
                "GEMINI_MODEL",
                "GEMINI_TEMPERATURE",
                "GEMINI_MAX_OUTPUT_TOKENS",
                "GEMINI_MAX_HISTORY_TURNS",
                "ASSISTANT_NAME",
                "LOG_LEVEL",
            ]
            clean_env = {k: v for k, v in os.environ.items() if k not in env_keys}
            with patch.dict(os.environ, clean_env, clear=True):
                settings = load_settings(env_path=env_file, override=True)

            self.assertEqual(settings.gemini_model, "gemini-3.6-flash")
            self.assertEqual(settings.gemini_temperature, 0.4)
            self.assertEqual(settings.gemini_max_output_tokens, 512)
            self.assertEqual(settings.gemini_max_history_turns, 5)
            self.assertEqual(settings.assistant_name, "MANII Test")
            self.assertEqual(settings.log_level, "DEBUG")

    def test_invalid_env_values_raise_config_error(self) -> None:
        with patch.dict(os.environ, {"GEMINI_TEMPERATURE": "5.0"}, clear=False):
            with self.assertRaises(ConfigError):
                load_settings(env_path=Path("nonexistent.env"))

        with patch.dict(os.environ, {"LOG_LEVEL": "LOUD"}, clear=False):
            with self.assertRaises(ConfigError):
                load_settings(env_path=Path("nonexistent.env"))


class BrainTests(unittest.TestCase):
    def _make_settings(self, max_turns: int = 3) -> Settings:
        return Settings(
            gemini_api_key="fake-secret-key-for-testing",
            gemini_model="gemini-flash-latest",
            gemini_temperature=0.5,
            gemini_max_output_tokens=256,
            gemini_max_history_turns=max_turns,
            assistant_name="MANII AI",
        )

    def test_prompt_contains_assistant_name(self) -> None:
        prompt = build_system_prompt("MANII AI")
        self.assertIn("MANII AI", prompt)
        self.assertIn("Phase 9", prompt)

    def test_missing_api_key_raises_friendly_error(self) -> None:
        settings = Settings(gemini_api_key="your_gemini_api_key_here")
        with self.assertRaises(MissingApiKeyError) as ctx:
            ManiiBrain(settings)
        self.assertIn("aistudio.google.com", str(ctx.exception))

    def test_input_validation_rejects_empty_and_oversized_messages(self) -> None:
        brain = ManiiBrain(self._make_settings(), client=FakeClient())
        with self.assertRaises(ValueError):
            brain.ask("   ")
        with self.assertRaises(ValueError):
            brain.ask("a" * (MAX_INPUT_CHARS + 1))
        self.assertEqual(brain.turn_count, 0)

    def test_multi_turn_context_trimming_and_reset(self) -> None:
        fake_client = FakeClient(responses=["Reply 1", "Reply 2", "Reply 3"])
        brain = ManiiBrain(self._make_settings(max_turns=2), client=fake_client)

        self.assertEqual(brain.ask("Hello 1"), "Reply 1")
        self.assertEqual(brain.ask("Hello 2"), "Reply 2")
        self.assertEqual(brain.turn_count, 2)
        # Second call should carry turn 1 user+model + turn 2 user = 3 items
        self.assertEqual(len(fake_client.models.calls[1]["contents"]), 3)

        self.assertEqual(brain.ask("Hello 3"), "Reply 3")
        # Trimmed to last 2 turns
        self.assertEqual(brain.turn_count, 2)

        brain.reset_conversation()
        self.assertEqual(brain.turn_count, 0)

    def test_empty_model_response_does_not_corrupt_history(self) -> None:
        fake_client = FakeClient(responses=["   "])
        brain = ManiiBrain(self._make_settings(), client=fake_client)
        with self.assertRaises(ModelResponseError):
            brain.ask("Hello?")
        self.assertEqual(brain.turn_count, 0)

    def test_api_error_translation_and_secret_redaction(self) -> None:
        secret = "fake-secret-key-for-testing"
        api_err = errors.APIError(
            429,
            {"error": {"message": f"Quota hit for {secret}"}},
        )
        fake_client = FakeClient(error=api_err)
        brain = ManiiBrain(self._make_settings(), client=fake_client)
        with self.assertRaises(BrainError) as ctx:
            brain.ask("Test rate limit")
        self.assertIn("429", str(ctx.exception))
        self.assertNotIn(secret, str(ctx.exception))
        self.assertEqual(brain.turn_count, 0)

    def test_model_not_found_error_guides_env_update(self) -> None:
        api_err = errors.APIError(404, {"error": {"message": "Model not found"}})
        brain = ManiiBrain(self._make_settings(), client=FakeClient(error=api_err))
        with self.assertRaises(BrainError) as ctx:
            brain.ask("Hi")
        self.assertIn("GEMINI_MODEL", str(ctx.exception))

    def test_network_error_returns_offline_friendly_message(self) -> None:
        brain = ManiiBrain(
            self._make_settings(),
            client=FakeClient(error=httpx.ConnectError("No internet")),
        )
        with self.assertRaises(BrainError) as ctx:
            brain.ask("Hi")
        self.assertIn("internet", str(ctx.exception).lower())
        self.assertEqual(brain.turn_count, 0)

    def test_transient_503_retries_and_succeeds(self) -> None:
        transient_error = errors.APIError(503, {"error": {"message": "Unavailable"}})
        fake_client = FakeClient(
            responses=["Recovered reply"],
            errors_sequence=[transient_error],
        )
        brain = ManiiBrain(self._make_settings(), client=fake_client)
        with patch("app.brain.gemini_client.time.sleep"):
            reply = brain.ask("Hello after spike")
        self.assertEqual(reply, "Recovered reply")
        self.assertEqual(len(fake_client.models.calls), 2)
        self.assertEqual(brain.turn_count, 1)


class CLICommandTests(unittest.TestCase):
    def test_local_commands(self) -> None:
        settings = Settings(gemini_api_key="super-secret-value")
        brain = ManiiBrain(settings, client=FakeClient(responses=["Hi!"]))
        brain.ask("Hello")

        handled, should_exit, msg = handle_local_command("/help", settings, brain)
        self.assertTrue(handled)
        self.assertFalse(should_exit)
        self.assertIn("/reset", msg or "")

        handled, should_exit, msg = handle_local_command("/status", settings, brain)
        self.assertTrue(handled)
        self.assertFalse(should_exit)
        self.assertIn("Turns Used  : 1", msg or "")
        self.assertNotIn("super-secret-value", msg or "")

        handled, should_exit, msg = handle_local_command("/reset", settings, brain)
        self.assertTrue(handled)
        self.assertFalse(should_exit)
        self.assertEqual(brain.turn_count, 0)

        handled, should_exit, _ = handle_local_command("/exit", settings, brain)
        self.assertTrue(handled)
        self.assertTrue(should_exit)


if __name__ == "__main__":
    unittest.main()
