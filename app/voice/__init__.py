"""Voice assistant module for MANII AI (Phase 2)."""

from app.voice.listener import (
    MicrophoneNotFoundError,
    MicrophonePermissionError,
    SpeechNetworkError,
    SpeechNotUnderstoodError,
    SpeechTimeoutError,
    VoiceError,
    VoiceListener,
    compute_rms,
    list_input_devices,
)
from app.voice.speaker import SpeakerError, VoiceSpeaker, clean_text_for_speech
from app.voice.voice_session import VoiceSession

__all__ = [
    "MicrophoneNotFoundError",
    "MicrophonePermissionError",
    "SpeakerError",
    "SpeechNetworkError",
    "SpeechNotUnderstoodError",
    "SpeechTimeoutError",
    "VoiceError",
    "VoiceListener",
    "VoiceSession",
    "VoiceSpeaker",
    "clean_text_for_speech",
    "compute_rms",
    "list_input_devices",
]
