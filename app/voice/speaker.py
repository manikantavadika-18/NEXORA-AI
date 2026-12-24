"""Local text-to-speech output for MANII AI (Phase 2).

Uses native Windows SAPI5 (`win32com.client.Dispatch('SAPI.SpVoice')`) when
available so concurrent threads and status checks never truncate speech mid-
sentence, with `pyttsx3` fallback and sentence-by-sentence chunking.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from typing import Any, Callable

logger = logging.getLogger(__name__)

_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
_URL_RE = re.compile(r"https?://\S+")
_MARKDOWN_HEADING_RE = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_BULLET_RE = re.compile(r"^\s*[-*•]\s+", re.MULTILINE)
_WHITESPACE_RE = re.compile(r"\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_MAX_CHUNK_CHARS = 280


class SpeakerError(Exception):
    """Raised when local text-to-speech cannot initialize or speak."""


def clean_text_for_speech(text: str) -> str:
    """Remove Markdown formatting so replies sound natural when read aloud."""
    cleaned = _CODE_BLOCK_RE.sub(" (code example shown on screen) ", text)
    cleaned = _INLINE_CODE_RE.sub(r"\1", cleaned)
    cleaned = _URL_RE.sub("link shown on screen", cleaned)
    cleaned = _MARKDOWN_HEADING_RE.sub("", cleaned)
    cleaned = _BULLET_RE.sub("", cleaned)
    cleaned = cleaned.replace("**", "").replace("__", "").replace("*", "")
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    return cleaned


def split_into_speech_chunks(text: str, max_chars: int = _MAX_CHUNK_CHARS) -> list[str]:
    """Split cleaned text into complete sentence chunks so long answers never truncate."""
    if not text:
        return []
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
    if not sentences:
        return [text]

    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            # Break very long single sentences cleanly on word boundaries.
            words = sentence.split()
            part = ""
            for word in words:
                candidate = f"{part} {word}".strip()
                if len(candidate) <= max_chars:
                    part = candidate
                else:
                    if part:
                        chunks.append(part)
                    part = word
            if part:
                chunks.append(part)
            continue

        candidate = f"{current} {sentence}".strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = sentence

    if current:
        chunks.append(current)
    return chunks


def _wpm_to_sapi_rate(rate_wpm: int) -> int:
    """Map ~80..350 WPM roughly to Windows SAPI5 Rate range (-10..10)."""
    # Windows SAPI5 Rate 0 is roughly 175 WPM.
    mapped = round((rate_wpm - 175) / 18)
    return max(-10, min(10, int(mapped)))


def _default_engine_factory() -> Any:
    """Create a fresh pyttsx3 engine instance (fallback or non-Windows)."""
    try:
        import pyttsx3
    except ImportError as exc:
        raise SpeakerError(
            "pyttsx3 is not installed. Run: pip install pyttsx3"
        ) from exc
    return pyttsx3.init()


def _try_windows_sapi_speak(chunks: list[str], rate_wpm: int, volume: float) -> bool:
    """Speak every chunk synchronously via native Windows SAPI5 (`SAPI.SpVoice`).

    Unlike `pyttsx3.init()`, each `SAPI.SpVoice` instance is completely isolated
    and has no shared global cache that can accidentally abort an active utterance.
    """
    if sys.platform != "win32":
        return False

    com_initialized = False
    voice: Any = None
    try:
        import pythoncom  # type: ignore[import-untyped]
        import win32com.client  # type: ignore[import-untyped]

        pythoncom.CoInitialize()
        com_initialized = True
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        voice.Rate = _wpm_to_sapi_rate(rate_wpm)
        voice.Volume = max(0, min(100, int(round(volume * 100))))

        for chunk in chunks:
            # SVSFDefault (0) speaks synchronously until the chunk finishes completely.
            voice.Speak(chunk, 0)
        return True
    except KeyboardInterrupt:
        raise
    except Exception as exc:
        logger.debug("Native SAPI5 failed, falling back to pyttsx3: %s", exc)
        return False
    finally:
        # Release COM proxy references while COM is still initialized on this thread.
        voice = None
        if com_initialized:
            try:
                import pythoncom  # type: ignore[import-untyped]

                pythoncom.CoUninitialize()
            except Exception:
                pass


def _try_windows_sapi_check() -> tuple[bool, str] | None:
    """Safely check Windows SAPI5 voice count without calling stop() on active audio."""
    if sys.platform != "win32":
        return None
    com_initialized = False
    voice: Any = None
    tokens: Any = None
    try:
        import pythoncom  # type: ignore[import-untyped]
        import win32com.client  # type: ignore[import-untyped]

        pythoncom.CoInitialize()
        com_initialized = True
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        tokens = voice.GetVoices()
        count = int(tokens.Count)
        if count <= 0:
            return False, "No local Windows SAPI5 voices found."
        return True, f"Speaker TTS ready ({count} local voice(s) available)."
    except Exception as exc:
        logger.debug("SAPI5 check failed, trying pyttsx3: %s", exc)
        return None
    finally:
        # Release COM proxy references before CoUninitialize() to avoid IUnknown errors.
        tokens = None
        voice = None
        if com_initialized:
            try:
                import pythoncom  # type: ignore[import-untyped]

                pythoncom.CoUninitialize()
            except Exception:
                pass


class VoiceSpeaker:
    """Converts assistant text replies into complete, uninterrupted local speech."""

    def __init__(
        self,
        rate: int = 175,
        volume: float = 1.0,
        enabled: bool = True,
        engine_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.rate = rate
        self.volume = volume
        self.enabled = enabled
        self._custom_engine_factory = engine_factory is not None
        self._engine_factory = engine_factory or _default_engine_factory
        self._lock = threading.Lock()
        self._speaking = False

    @property
    def is_speaking(self) -> bool:
        """True while an utterance is actively playing."""
        return self._speaking

    def check_available(self) -> tuple[bool, str]:
        """Verify local TTS availability without ever interrupting active speech."""
        if not self.enabled:
            return False, "Text-to-speech is disabled (VOICE_ENABLED=false)."

        # Crucial guard: never touch the TTS engine while speaking!
        if self._speaking or self._lock.locked():
            return True, "Speaker TTS active (currently speaking)."

        if not self._custom_engine_factory:
            sapi_result = _try_windows_sapi_check()
            if sapi_result is not None:
                return sapi_result

        engine = None
        try:
            engine = self._engine_factory()
            voices = engine.getProperty("voices") or []
            return True, f"Speaker TTS ready ({len(voices)} local voice(s) available)."
        except Exception as exc:
            return False, f"Text-to-speech unavailable: {exc}"
        finally:
            self._stop_engine(engine)

    def speak(self, text: str) -> bool:
        """Speak the entire text aloud chunk by chunk.

        Returns True if spoken completely, False if skipped or failed.
        """
        if not self.enabled:
            return False

        spoken_text = clean_text_for_speech(text)
        if not spoken_text:
            return False

        chunks = split_into_speech_chunks(spoken_text)

        with self._lock:
            self._speaking = True
            try:
                # Use isolated native Windows SAPI5 first so no cached engine
                # or background status check can cut off speech mid-sentence.
                if not self._custom_engine_factory and sys.platform == "win32":
                    if _try_windows_sapi_speak(chunks, self.rate, self.volume):
                        return True

                engine = None
                try:
                    engine = self._engine_factory()
                    engine.setProperty("rate", self.rate)
                    engine.setProperty("volume", self.volume)
                    for chunk in chunks:
                        engine.say(chunk)
                    engine.runAndWait()
                    return True
                except KeyboardInterrupt:
                    self._stop_engine(engine)
                    raise
                except Exception as exc:
                    logger.warning("Text-to-speech failed: %s", exc)
                    return False
                finally:
                    self._stop_engine(engine)
            finally:
                self._speaking = False

    @staticmethod
    def _stop_engine(engine: Any) -> None:
        if engine is None:
            return
        try:
            engine.stop()
        except Exception:
            pass
