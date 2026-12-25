"""Microphone capture and speech-to-text using sounddevice + SpeechRecognition (Phase 2).

Uses `sounddevice` (prebuilt PortAudio wheel for Windows / Python 3.14) with
lightweight energy-based noise calibration instead of heavy local AI models.
"""

from __future__ import annotations

import logging
import math
import time
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2  # 16-bit signed PCM
BLOCK_SIZE = 1024  # ~64 ms per chunk at 16 kHz

_CALIBRATION_SECONDS = 0.6
_MIN_SPEECH_RMS = 280.0
_NOISE_MULTIPLIER = 2.4
_SILENCE_STOP_SECONDS = 1.1


class VoiceError(Exception):
    """Base exception for voice input and speech-recognition errors."""


class MicrophoneNotFoundError(VoiceError):
    """Raised when no working microphone/input device is detected."""


class MicrophonePermissionError(VoiceError):
    """Raised when Windows or the audio driver denies microphone access."""


class SpeechTimeoutError(VoiceError):
    """Raised when no speech is detected within the listen timeout."""


class SpeechNotUnderstoodError(VoiceError):
    """Raised when audio was captured but speech could not be transcribed."""


class SpeechNetworkError(VoiceError):
    """Raised when the speech-to-text service cannot be reached."""


def compute_rms(samples: np.ndarray) -> float:
    """Compute root-mean-square loudness of a 16-bit PCM NumPy chunk."""
    if samples.size == 0:
        return 0.0
    float_samples = samples.astype(np.float64)
    return float(math.sqrt(np.mean(float_samples * float_samples)))


def _classify_audio_error(exc: Exception) -> VoiceError:
    """Translate PortAudio / OS audio exceptions into beginner-friendly errors."""
    text = str(exc).lower()
    if any(word in text for word in ("permission", "denied", "access", "privacy")):
        return MicrophonePermissionError(
            "Microphone access was denied. Enable microphone permissions in "
            "Windows Settings -> Privacy & security -> Microphone."
        )
    if any(word in text for word in ("no input", "invalid device", "no default", "not found")):
        return MicrophoneNotFoundError(
            "No microphone was detected. Connect a microphone or check your "
            "Windows sound input settings."
        )
    return VoiceError(f"Could not access the microphone: {exc}")


def _import_voice_libs() -> tuple[Any, Any]:
    """Import SpeechRecognition and sounddevice lazily with helpful errors."""
    try:
        import speech_recognition as sr
    except ImportError as exc:
        raise VoiceError(
            "SpeechRecognition is not installed. Run: pip install SpeechRecognition"
        ) from exc

    try:
        import sounddevice as sd
    except ImportError as exc:
        raise VoiceError(
            "sounddevice is not installed. Run: pip install sounddevice"
        ) from exc

    return sr, sd


def list_input_devices(audio_module: Any | None = None) -> list[dict[str, object]]:
    """Return a list of available microphone input devices."""
    if audio_module is None:
        _, audio_module = _import_voice_libs()

    try:
        devices = audio_module.query_devices()
    except Exception as exc:
        raise _classify_audio_error(exc) from exc

    result: list[dict[str, object]] = []
    for index, info in enumerate(devices):
        max_inputs = int(info.get("max_input_channels", 0))
        if max_inputs > 0:
            result.append(
                {
                    "index": index,
                    "name": str(info.get("name", f"Input Device {index}")),
                    "channels": max_inputs,
                    "default_samplerate": int(float(info.get("default_samplerate", SAMPLE_RATE))),
                }
            )
    return result


class VoiceListener:
    """Captures spoken input from the microphone and converts it to text."""

    def __init__(
        self,
        language: str = "en-US",
        listen_timeout: float = 6.0,
        phrase_time_limit: float = 12.0,
        sample_rate: int = SAMPLE_RATE,
        recognizer: Any | None = None,
        audio_module: Any | None = None,
        sr_module: Any | None = None,
    ) -> None:
        self.language = language
        self.listen_timeout = listen_timeout
        self.phrase_time_limit = phrase_time_limit
        self.sample_rate = sample_rate
        self._recognizer = recognizer
        self._audio_module = audio_module
        self._sr_module = sr_module

    def _ensure_dependencies(self) -> tuple[Any, Any, Any]:
        sr = self._sr_module
        sd = self._audio_module
        if sr is None or sd is None:
            loaded_sr, loaded_sd = _import_voice_libs()
            sr = sr or loaded_sr
            sd = sd or loaded_sd
            self._sr_module = sr
            self._audio_module = sd

        if self._recognizer is None:
            self._recognizer = sr.Recognizer()

        return sr, sd, self._recognizer


    def check_microphone(self) -> tuple[bool, str]:
        """Check whether at least one microphone input device is available."""
        try:
            _, sd, _ = self._ensure_dependencies()
            devices = list_input_devices(audio_module=sd)

            if not devices:
                return False, "No microphone input devices were detected."

            first_name = devices[0]["name"]
            return True, (
                f"Microphone detected: {len(devices)} device(s) "
                f"(first: {first_name})."
            )

        except (VoiceError, OSError, ImportError) as exc:
            return False, f"Microphone unavailable: {exc}"

    def record_audio(
        self,
        timeout: float | None = None,
        phrase_time_limit: float | None = None,
    ) -> Any:
        """Record a single spoken phrase with automatic noise calibration."""
        sr, sd, _ = self._ensure_dependencies()
        max_wait = self.listen_timeout if timeout is None else timeout
        max_phrase = self.phrase_time_limit if phrase_time_limit is None else phrase_time_limit

        devices = list_input_devices(audio_module=sd)
        if not devices:
            raise MicrophoneNotFoundError(
                "No microphone input device detected. Switching to text fallback."
            )

        chunks_per_sec = max(1.0, self.sample_rate / BLOCK_SIZE)
        calibration_blocks = max(1, int(_CALIBRATION_SECONDS * chunks_per_sec))
        silence_blocks_limit = max(2, int(_SILENCE_STOP_SECONDS * chunks_per_sec))

        recorded_chunks: list[np.ndarray] = []
        noise_levels: list[float] = []
        speech_started = False
        trailing_silence_blocks = 0
        threshold = _MIN_SPEECH_RMS

        try:
            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=CHANNELS,
                dtype="int16",
                blocksize=BLOCK_SIZE,
            ) as stream:
                # Step 1: brief ambient-noise calibration for fan / room noise.
                for _ in range(calibration_blocks):
                    data, _ = stream.read(BLOCK_SIZE)
                    noise_levels.append(compute_rms(data))

                ambient_rms = float(np.median(noise_levels)) if noise_levels else 0.0
                threshold = max(ambient_rms * _NOISE_MULTIPLIER, _MIN_SPEECH_RMS)
                logger.debug(
                    "Ambient RMS=%.1f, speech threshold=%.1f", ambient_rms, threshold
                )

                start_wait = time.monotonic()
                speech_start_time: float | None = None

                # Step 2: wait for speech, then record until silence or time limit.
                while True:
                    data, _ = stream.read(BLOCK_SIZE)
                    rms = compute_rms(data)
                    now = time.monotonic()

                    if not speech_started:
                        if rms >= threshold:
                            speech_started = True
                            speech_start_time = now
                            recorded_chunks.append(data.copy())
                            trailing_silence_blocks = 0
                        elif now - start_wait >= max_wait:
                            raise SpeechTimeoutError(
                                "No speech detected before the timeout expired."
                            )
                    else:
                        recorded_chunks.append(data.copy())
                        if rms >= threshold:
                            trailing_silence_blocks = 0
                        else:
                            trailing_silence_blocks += 1

                        if trailing_silence_blocks >= silence_blocks_limit:
                            break
                        if speech_start_time is not None and (now - speech_start_time) >= max_phrase:
                            break
        except VoiceError:
            raise
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            raise _classify_audio_error(exc) from exc

        audio_array = np.concatenate(recorded_chunks, axis=0)
        pcm_bytes = audio_array.astype(np.int16).tobytes()
        return sr.AudioData(pcm_bytes, self.sample_rate, SAMPLE_WIDTH)

    def transcribe(self, audio_data: Any) -> str:
        """Convert captured `AudioData` to text via Google Speech Recognition."""
        sr, _, recognizer = self._ensure_dependencies()
        try:
            text = recognizer.recognize_google(audio_data, language=self.language)
        except sr.UnknownValueError:
            raise SpeechNotUnderstoodError(
                "Sorry, I could not understand that clearly. Try speaking closer to the mic."
            ) from None
        except sr.RequestError as exc:
            raise SpeechNetworkError(
                f"Speech recognition service is unavailable ({exc}). "
                "Check your internet connection or type your message instead."
            ) from None

        cleaned = (text or "").strip()
        if not cleaned:
            raise SpeechNotUnderstoodError(
                "I heard sound, but no words were recognized."
            )
        return cleaned

    def listen(
        self,
        timeout: float | None = None,
        phrase_time_limit: float | None = None,
    ) -> str:
        """Record one spoken utterance and return the transcribed text."""
        audio_data = self.record_audio(
            timeout=timeout,
            phrase_time_limit=phrase_time_limit,
        )
        return self.transcribe(audio_data)
