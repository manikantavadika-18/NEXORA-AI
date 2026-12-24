"""Phase 2 unit tests for MANII AI Voice Assistant.

All tests run locally with mocked microphone, recognizer, TTS engine,
and Gemini client so they execute quickly without hardware or API usage.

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

import numpy as np

from app.brain import ManiiBrain
from app.config import ConfigError, Settings, load_settings
from app.voice import (
    MicrophoneNotFoundError,
    MicrophonePermissionError,
    SpeechNetworkError,
    SpeechNotUnderstoodError,
    SpeechTimeoutError,
    VoiceListener,
    VoiceSession,
    VoiceSpeaker,
    clean_text_for_speech,
    compute_rms,
    list_input_devices,
)
from main import handle_local_command


class FakeTTSEngine:
    """Mock pyttsx3 engine."""

    def __init__(self, fail_on_say: bool = False):
        self.fail_on_say = fail_on_say
        self.props: dict[str, object] = {"voices": [SimpleNamespace(id="voice-0")]}
        self.spoken: list[str] = []
        self.stopped = False

    def getProperty(self, name: str):
        return self.props.get(name)

    def setProperty(self, name: str, value: object) -> None:
        self.props[name] = value

    def say(self, text: str) -> None:
        if self.fail_on_say:
            raise RuntimeError("Audio driver unavailable")
        self.spoken.append(text)

    def runAndWait(self) -> None:
        pass

    def stop(self) -> None:
        self.stopped = True


class FakeSRModule:
    """Minimal mock for `speech_recognition`."""

    class UnknownValueError(Exception):
        pass

    class RequestError(Exception):
        pass

    class AudioData:
        def __init__(self, frame_data: bytes, sample_rate: int, sample_width: int):
            self.frame_data = frame_data
            self.sample_rate = sample_rate
            self.sample_width = sample_width


class FakeRecognizer:
    def __init__(self, text: str = "hello manii", error: Exception | None = None):
        self.text = text
        self.error = error
        self.calls: list[tuple[object, str]] = []

    def recognize_google(self, audio_data: object, language: str = "en-US") -> str:
        self.calls.append((audio_data, language))
        if self.error is not None:
            raise self.error
        return self.text


class FakeStream:
    """Mock sounddevice InputStream yielding scripted PCM chunks."""

    def __init__(self, chunks: list[np.ndarray], **kwargs):
        self.chunks = list(chunks)
        self.index = 0

    def __enter__(self) -> "FakeStream":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self, frames: int):
        if self.index < len(self.chunks):
            data = self.chunks[self.index]
            self.index += 1
            return data, False
        return np.zeros((frames, 1), dtype=np.int16), False


class FakeAudioModule:
    def __init__(
        self,
        devices: list[dict[str, object]] | None = None,
        chunks: list[np.ndarray] | None = None,
        query_error: Exception | None = None,
        stream_error: Exception | None = None,
    ):
        self._devices = devices if devices is not None else [
            {"name": "Built-in Microphone", "max_input_channels": 1, "default_samplerate": 16000}
        ]
        self._chunks = chunks or []
        self._query_error = query_error
        self._stream_error = stream_error

    def query_devices(self):
        if self._query_error is not None:
            raise self._query_error
        return list(self._devices)

    def InputStream(self, **kwargs):
        if self._stream_error is not None:
            raise self._stream_error
        return FakeStream(self._chunks, **kwargs)


class FakeGeminiClient:
    def __init__(self, replies: list[str]):
        self._replies = list(replies)
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, *, model: str, contents: list, config: object):
        text = self._replies.pop(0) if self._replies else "Default reply"
        return SimpleNamespace(text=text)

    def close(self) -> None:
        pass


class FakeListener:
    def __init__(
        self,
        mic_ok: bool = True,
        mic_msg: str = "Microphone detected: 1 device(s).",
        outcomes: list[object] | None = None,
    ):
        self.mic_ok = mic_ok
        self.mic_msg = mic_msg
        self.outcomes = list(outcomes or [])

    def check_microphone(self) -> tuple[bool, str]:
        return self.mic_ok, self.mic_msg

    def listen(self) -> str:
        if not self.outcomes:
            return "exit"
        item = self.outcomes.pop(0)
        if isinstance(item, BaseException):
            raise item
        return str(item)


class VoiceConfigTests(unittest.TestCase):
    def test_load_voice_settings_from_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            env_file = Path(tmp_dir) / ".env"
            env_file.write_text(
                "GEMINI_API_KEY=demo-key\n"
                "VOICE_ENABLED=false\n"
                "VOICE_LANGUAGE=en-IN\n"
                "VOICE_RATE=190\n"
                "VOICE_VOLUME=0.8\n"
                "VOICE_LISTEN_TIMEOUT=8.0\n"
                "VOICE_PHRASE_TIME_LIMIT=15.0\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                settings = load_settings(env_path=env_file, override=True)
            self.assertFalse(settings.voice_enabled)
            self.assertEqual(settings.voice_language, "en-IN")
            self.assertEqual(settings.voice_rate, 190)
            self.assertEqual(settings.voice_volume, 0.8)
            self.assertEqual(settings.voice_listen_timeout, 8.0)
            self.assertEqual(settings.voice_phrase_time_limit, 15.0)

    def test_invalid_voice_settings_raise_config_error(self) -> None:
        with patch.dict(os.environ, {"VOICE_VOLUME": "1.5"}, clear=False):
            with self.assertRaises(ConfigError):
                load_settings(env_path=Path("nonexistent.env"))

        with patch.dict(os.environ, {"VOICE_ENABLED": "maybe"}, clear=False):
            with self.assertRaises(ConfigError):
                load_settings(env_path=Path("nonexistent.env"))


class SpeakerTests(unittest.TestCase):
    def test_clean_text_for_speech_strips_markdown(self) -> None:
        raw = "# Hello\n- **Bold** item with `x = 1`\n```python\nprint(1)\n```\nhttps://example.com"
        cleaned = clean_text_for_speech(raw)
        self.assertNotIn("**", cleaned)
        self.assertNotIn("```", cleaned)
        self.assertNotIn("`", cleaned)
        self.assertIn("Bold item", cleaned)
        self.assertIn("code example shown on screen", cleaned)
        self.assertIn("link shown on screen", cleaned)

    def test_speaker_speaks_and_checks_availability(self) -> None:
        created: list[FakeTTSEngine] = []

        def factory():
            eng = FakeTTSEngine()
            created.append(eng)
            return eng

        speaker = VoiceSpeaker(rate=180, volume=0.9, engine_factory=factory)
        ok, msg = speaker.check_available()
        self.assertTrue(ok)
        self.assertIn("ready", msg.lower())
        self.assertTrue(speaker.speak("**Hello** there!"))
        self.assertEqual(created[-1].spoken, ["Hello there!"])
        self.assertEqual(created[-1].props["rate"], 180)
        self.assertEqual(created[-1].props["volume"], 0.9)
        self.assertTrue(created[-1].stopped)

    def test_speaker_handles_errors_gracefully(self) -> None:
        speaker = VoiceSpeaker(engine_factory=lambda: FakeTTSEngine(fail_on_say=True))
        self.assertFalse(speaker.speak("Hello"))
        self.assertFalse(speaker.speak("   "))

    def test_long_answer_is_chunked_and_never_interrupted_by_check(self) -> None:
        from app.voice.speaker import split_into_speech_chunks

        long_reply = " ".join(
            [f"Sentence number {i} explains a clear Python concept." for i in range(1, 15)]
        )
        chunks = split_into_speech_chunks(long_reply)
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(len(c) <= 280 for c in chunks))

        created: list[FakeTTSEngine] = []

        def factory():
            eng = FakeTTSEngine()
            created.append(eng)
            return eng

        speaker = VoiceSpeaker(engine_factory=factory)
        self.assertTrue(speaker.speak(long_reply))
        self.assertEqual(len(created[-1].spoken), len(chunks))
        self.assertEqual(" ".join(created[-1].spoken), long_reply)

        # Simulate active speech and ensure check_available() does not touch the engine.
        speaker._speaking = True
        calls_before = len(created)
        ok, msg = speaker.check_available()
        self.assertTrue(ok)
        self.assertIn("speaking", msg.lower())
        self.assertEqual(len(created), calls_before)


class ListenerTests(unittest.TestCase):
    def test_microphone_detection_and_missing_mic(self) -> None:
        ok_listener = VoiceListener(
            audio_module=FakeAudioModule(),
            sr_module=FakeSRModule(),
            recognizer=FakeRecognizer(),
        )
        ok, msg = ok_listener.check_microphone()
        self.assertTrue(ok)
        self.assertIn("Built-in Microphone", msg)
        self.assertEqual(len(list_input_devices(FakeAudioModule())), 1)

        no_mic = VoiceListener(
            audio_module=FakeAudioModule(devices=[]),
            sr_module=FakeSRModule(),
            recognizer=FakeRecognizer(),
        )
        ok, msg = no_mic.check_microphone()
        self.assertFalse(ok)
        self.assertIn("No microphone", msg)

    def test_permission_error_is_classified(self) -> None:
        denied_audio = FakeAudioModule(stream_error=RuntimeError("Permission denied by OS"))
        listener = VoiceListener(
            audio_module=denied_audio,
            sr_module=FakeSRModule(),
            recognizer=FakeRecognizer(),
        )
        with self.assertRaises(MicrophonePermissionError):
            listener.listen()

    def test_record_and_transcribe_speech(self) -> None:
        quiet = np.full((1024, 1), 10, dtype=np.int16)
        loud = np.full((1024, 1), 2000, dtype=np.int16)
        # 9 calibration chunks + 3 loud speech chunks + 20 quiet trailing chunks
        chunks = [quiet] * 9 + [loud] * 3 + [quiet] * 20
        self.assertGreater(compute_rms(loud), compute_rms(quiet))

        recognizer = FakeRecognizer(text="What is Python?")
        listener = VoiceListener(
            language="en-IN",
            listen_timeout=5.0,
            phrase_time_limit=10.0,
            audio_module=FakeAudioModule(chunks=chunks),
            sr_module=FakeSRModule(),
            recognizer=recognizer,
        )
        text = listener.listen()
        self.assertEqual(text, "What is Python?")
        self.assertEqual(recognizer.calls[0][1], "en-IN")

    def test_timeout_unknown_and_network_errors(self) -> None:
        quiet = np.full((1024, 1), 5, dtype=np.int16)
        timeout_listener = VoiceListener(
            listen_timeout=0.0,
            audio_module=FakeAudioModule(chunks=[quiet] * 12),
            sr_module=FakeSRModule(),
            recognizer=FakeRecognizer(),
        )
        with self.assertRaises(SpeechTimeoutError):
            timeout_listener.record_audio(timeout=0.0)

        sr_mod = FakeSRModule()
        fake_audio = sr_mod.AudioData(b"\x00\x00", 16000, 2)

        unknown_listener = VoiceListener(
            sr_module=sr_mod,
            audio_module=FakeAudioModule(),
            recognizer=FakeRecognizer(error=sr_mod.UnknownValueError()),
        )
        with self.assertRaises(SpeechNotUnderstoodError):
            unknown_listener.transcribe(fake_audio)

        net_listener = VoiceListener(
            sr_module=sr_mod,
            audio_module=FakeAudioModule(),
            recognizer=FakeRecognizer(error=sr_mod.RequestError("offline")),
        )
        with self.assertRaises(SpeechNetworkError):
            net_listener.transcribe(fake_audio)


class VoiceSessionTests(unittest.TestCase):
    def _make_settings(self) -> Settings:
        return Settings(gemini_api_key="secret-test-key", assistant_name="MANII AI")

    def test_multiple_voice_turns_and_spoken_exit(self) -> None:
        settings = self._make_settings()
        brain = ManiiBrain(settings, client=FakeGeminiClient(["Hi!", "Python is easy."]))
        spoken_log: list[str] = []
        speaker = VoiceSpeaker(engine_factory=lambda: _RecordingEngine(spoken_log))
        listener = FakeListener(
            outcomes=["Hello", "Tell me about Python", "goodbye"]
        )
        printed: list[str] = []

        session = VoiceSession(
            settings=settings,
            brain=brain,
            listener=listener,
            speaker=speaker,
            output_fn=printed.append,
        )
        result = session.run()
        self.assertEqual(result, "exit")
        self.assertEqual(brain.turn_count, 2)
        self.assertTrue(any("Python is easy." in line for line in spoken_log))

    def test_text_fallback_when_speech_fails(self) -> None:
        settings = self._make_settings()
        brain = ManiiBrain(settings, client=FakeGeminiClient(["Got your typed message!"]))
        spoken_log: list[str] = []
        speaker = VoiceSpeaker(engine_factory=lambda: _RecordingEngine(spoken_log))
        listener = FakeListener(
            outcomes=[SpeechNotUnderstoodError("Could not hear clearly"), "exit"]
        )

        session = VoiceSession(
            settings=settings,
            brain=brain,
            listener=listener,
            speaker=speaker,
            input_fn=lambda _: "typed hello",
            output_fn=lambda _: None,
        )
        result = session.run()
        self.assertEqual(result, "exit")
        self.assertEqual(brain.turn_count, 1)
        self.assertTrue(any("Got your typed message!" in line for line in spoken_log))

    def test_missing_mic_switches_to_text_mode(self) -> None:
        settings = self._make_settings()
        brain = ManiiBrain(settings, client=FakeGeminiClient([]))
        listener = FakeListener(mic_ok=False, mic_msg="No mic found")
        session = VoiceSession(
            settings=settings,
            brain=brain,
            listener=listener,
            speaker=VoiceSpeaker(enabled=False),
            output_fn=lambda _: None,
        )
        self.assertEqual(session.run(), "text")

    def test_keyboard_interrupt_stops_cleanly(self) -> None:
        settings = self._make_settings()
        brain = ManiiBrain(settings, client=FakeGeminiClient([]))
        listener = FakeListener(outcomes=[KeyboardInterrupt()])
        session = VoiceSession(
            settings=settings,
            brain=brain,
            listener=listener,
            speaker=VoiceSpeaker(enabled=False),
            output_fn=lambda _: None,
        )
        self.assertEqual(session.run(), "exit")

    def test_voice_cli_command_and_no_secret_leak(self) -> None:
        settings = Settings(gemini_api_key="top-secret-voice-test-key")
        handled, should_exit, msg = handle_local_command("/voice", settings, None)
        self.assertTrue(handled)
        self.assertFalse(should_exit)
        self.assertEqual(msg, "__START_VOICE__")

        handled, _, status = handle_local_command("/status", settings, None)
        self.assertTrue(handled)
        self.assertIn("Voice TTS", status or "")
        self.assertNotIn("top-secret-voice-test-key", status or "")


class _RecordingEngine(FakeTTSEngine):
    def __init__(self, target_log: list[str]):
        super().__init__()
        self._target_log = target_log

    def say(self, text: str) -> None:
        self._target_log.append(text)


if __name__ == "__main__":
    unittest.main()
