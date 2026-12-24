"""Continuous voice conversation loop reusing the existing ManiiBrain (Phase 2)."""

from __future__ import annotations

import logging
from typing import Callable

from app.agents import ManiiAgent
from app.brain import BrainError, ManiiBrain
from app.config import Settings
from app.memory import MemoryManager
from app.voice.listener import (
    MicrophoneNotFoundError,
    MicrophonePermissionError,
    SpeechNetworkError,
    SpeechNotUnderstoodError,
    SpeechTimeoutError,
    VoiceError,
    VoiceListener,
)
from app.voice.speaker import VoiceSpeaker

logger = logging.getLogger(__name__)

_SPOKEN_EXIT_PHRASES = {
    "exit",
    "quit",
    "stop",
    "stop listening",
    "goodbye",
    "bye",
    "bye nexora",
    "exit nexora",
    "bye manii",
    "exit manii",
}

_SPOKEN_RESET_PHRASES = {
    "reset conversation",
    "clear conversation",
    "clear chat",
    "start over",
}


def _normalize_phrase(text: str) -> str:
    """Lowercase and strip basic trailing punctuation for command matching."""
    return text.strip().lower().rstrip(".!?,")


class VoiceSession:
    """Manages continuous voice turns with graceful text fallback."""

    def __init__(
        self,
        settings: Settings,
        brain: ManiiBrain,
        listener: VoiceListener | None = None,
        speaker: VoiceSpeaker | None = None,
        memory_manager: MemoryManager | None = None,
        agent: ManiiAgent | None = None,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
    ) -> None:
        self.settings = settings
        self.brain = brain
        self.memory_manager = memory_manager
        self.agent = agent or ManiiAgent(brain=brain, memory_manager=memory_manager)
        self.listener = listener or VoiceListener(
            language=settings.voice_language,
            listen_timeout=settings.voice_listen_timeout,
            phrase_time_limit=settings.voice_phrase_time_limit,
        )
        self.speaker = speaker or VoiceSpeaker(
            rate=settings.voice_rate,
            volume=settings.voice_volume,
            enabled=settings.voice_enabled,
        )
        self._input = input_fn
        self._output = output_fn

    def _say(self, text: str) -> None:
        """Display and speak a reply."""
        self._output(f"\n{self.settings.assistant_name}: {text}\n")
        self.speaker.speak(text)

    def _prompt_fallback(self, reason: str) -> str | None:
        """Offer text input when microphone listening or recognition fails.

        Returns:
            - A user message string to send to Gemini
            - `""` (empty string) to retry voice listening
            - `None` to leave voice mode (caller handles `/exit` vs `/text`)
        """
        self._output(f"[Voice Notice] {reason}")
        try:
            typed = self._input(
                "Type a message (Enter to retry voice, /text for text mode, /exit to quit): "
            )
        except (KeyboardInterrupt, EOFError):
            return "/exit"
        return typed.strip()

    def run(self) -> str:
        """Run the continuous voice conversation loop.

        Returns:
            "exit" if the user asked to quit the program, or
            "text" if the user asked to switch back to text mode.
        """
        self._output("\n=========================================")
        self._output(f"  {self.settings.assistant_name} - Voice Mode (Phase 2)")
        self._output(f"  Language : {self.settings.voice_language}")
        self._output("  Say 'exit', 'stop', or press Ctrl+C to stop")
        self._output("=========================================\n")

        mic_ok, mic_status = self.listener.check_microphone()
        if not mic_ok:
            self._output(f"[Voice Notice] {mic_status}")
            self._output("Switching cleanly to text fallback mode.\n")
            return "text"

        tts_ok, tts_status = self.speaker.check_available()
        if not tts_ok:
            self._output(f"[Speaker Notice] {tts_status} (Replies will still print on screen.)\n")
        else:
            self._output(f"{mic_status}")
            self._output(f"{tts_status}\n")

        self._say("Voice mode is ready. How can I help you?")

        while True:
            user_text: str | None = None
            try:
                self._output("Listening... (Speak now, or press Ctrl+C to stop)")
                user_text = self.listener.listen()
                self._output(f"You (voice): {user_text}")
            except KeyboardInterrupt:
                self._output(f"\nStopping voice mode. Goodbye from {self.settings.assistant_name}.")
                return "exit"
            except (MicrophoneNotFoundError, MicrophonePermissionError) as exc:
                self._output(f"[Voice Error] {exc}")
                self._output("Returning to text mode so you can keep chatting.\n")
                return "text"
            except (SpeechTimeoutError, SpeechNotUnderstoodError, SpeechNetworkError, VoiceError) as exc:
                fallback = self._prompt_fallback(str(exc))
                if fallback == "":
                    continue
                user_text = fallback

            if not user_text:
                continue

            normalized = _normalize_phrase(user_text)
            if normalized in ("/text", "text mode", "switch to text"):
                self._output("Switching back to text chat mode.\n")
                return "text"

            if normalized in ("/exit", "/quit") or normalized in _SPOKEN_EXIT_PHRASES:
                self._say(f"Goodbye! Talk to you soon from {self.settings.assistant_name}.")
                return "exit"

            if normalized == "/reset" or normalized in _SPOKEN_RESET_PHRASES:
                self.brain.reset_conversation()
                if self.memory_manager is not None:
                    self.memory_manager.clear_pending()
                self._say("Conversation context cleared. What would you like to talk about?")
                continue

            try:
                agent_res = self.agent.run(user_text, use_web_search=True)
                self._say(agent_res.reply)
            except (ValueError, BrainError) as exc:
                self._output(f"\n[Notice] {exc}\n")
                self.speaker.speak(str(exc))
            except KeyboardInterrupt:
                self._output(f"\nStopping voice mode. Goodbye from {self.settings.assistant_name}.")
                return "exit"
