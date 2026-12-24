"""Configuration loader for NEXORA AI.

Reads environment variables safely from the project's `.env` file,
validates settings, and ensures secrets such as API keys are never
printed in logs or string representations.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"

# Common placeholder values that should not be treated as real API keys.
_PLACEHOLDER_PREFIXES = ("your_", "replace_", "paste_", "insert_")
_PLACEHOLDER_EXACT = {
    "",
    "your_gemini_api_key_here",
    "your-api-key-here",
    "changeme",
    "none",
}

_VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class ConfigError(ValueError):
    """Raised when an environment variable has an invalid value."""


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings for NEXORA AI."""

    gemini_api_key: str = field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_temperature: float = 0.7
    gemini_max_output_tokens: int = 1024
    gemini_max_history_turns: int = 10
    assistant_name: str = "NEXORA AI"
    log_level: str = "INFO"
    # Phase 2: Voice settings
    voice_enabled: bool = True
    voice_language: str = "en-US"
    voice_rate: int = 175
    voice_volume: float = 1.0
    voice_listen_timeout: float = 6.0
    voice_phrase_time_limit: float = 12.0
    # Phase 3: Local SQLite memory database path
    memory_db_path: Path = field(default_factory=lambda: PROJECT_ROOT / "database" / "manii_memory.db")
    # Phase 5: Local SQLite Daily Life Manager database path
    life_db_path: Path = field(default_factory=lambda: PROJECT_ROOT / "database" / "manii_life.db")
    # Phase 6: Local SQLite Study Assistant database path
    study_db_path: Path = field(default_factory=lambda: PROJECT_ROOT / "database" / "manii_study.db")
    # Phase 8: Local timezone for scheduled automations
    app_timezone: str = "Asia/Kolkata"

    def has_valid_api_key(self) -> bool:
        """Return True if a non-placeholder Gemini API key is configured."""
        cleaned = self.gemini_api_key.strip()
        lowered = cleaned.lower()
        if lowered in _PLACEHOLDER_EXACT:
            return False
        if any(lowered.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES):
            return False
        return True

    def masked_api_key(self) -> str:
        """Return a safe status string without revealing any key characters."""
        return "<configured>" if self.has_valid_api_key() else "<not configured>"

    def safe_summary(self) -> dict[str, object]:
        """Return a non-secret summary dictionary safe for logging or display."""
        return {
            "assistant_name": self.assistant_name,
            "gemini_api_key": self.masked_api_key(),
            "gemini_model": self.gemini_model,
            "gemini_temperature": self.gemini_temperature,
            "gemini_max_output_tokens": self.gemini_max_output_tokens,
            "gemini_max_history_turns": self.gemini_max_history_turns,
            "log_level": self.log_level,
            "voice_enabled": self.voice_enabled,
            "voice_language": self.voice_language,
            "voice_rate": self.voice_rate,
            "voice_volume": self.voice_volume,
            "voice_listen_timeout": self.voice_listen_timeout,
            "voice_phrase_time_limit": self.voice_phrase_time_limit,
            "memory_db_name": self.memory_db_path.name,
            "life_db_name": self.life_db_path.name,
            "study_db_name": self.study_db_path.name,
            "app_timezone": self.app_timezone,
        }


def _parse_float(name: str, default: float, min_value: float, max_value: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ConfigError(
            f"Invalid value for {name}: expected a number between {min_value} and {max_value}."
        ) from exc
    if not (min_value <= value <= max_value):
        raise ConfigError(
            f"Invalid value for {name}: {value} is out of range ({min_value} to {max_value})."
        )
    return value


def _parse_int(name: str, default: int, min_value: int, max_value: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ConfigError(
            f"Invalid value for {name}: expected a whole number between {min_value} and {max_value}."
        ) from exc
    if not (min_value <= value <= max_value):
        raise ConfigError(
            f"Invalid value for {name}: {value} is out of range ({min_value} to {max_value})."
        )
    return value


def _parse_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    lowered = raw.strip().lower()
    if lowered in ("true", "1", "yes", "on"):
        return True
    if lowered in ("false", "0", "no", "off"):
        return False
    raise ConfigError(f"Invalid value for {name}: expected true or false.")


def load_settings(env_path: Path | None = None, override: bool = False) -> Settings:
    """Load and validate NEXORA AI settings from `.env` and environment variables.

    Args:
        env_path: Optional custom path to a `.env` file. Defaults to `<project>/.env`.
        override: If True, values from the `.env` file override existing env vars.

    Returns:
        A validated `Settings` instance.
    """
    target_env = env_path if env_path is not None else DEFAULT_ENV_PATH
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=override)

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    assistant_name = os.getenv("ASSISTANT_NAME", "NEXORA AI").strip() or "NEXORA AI"

    raw_log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO"
    if raw_log_level not in _VALID_LOG_LEVELS:
        allowed = ", ".join(sorted(_VALID_LOG_LEVELS))
        raise ConfigError(f"Invalid LOG_LEVEL '{raw_log_level}'. Choose one of: {allowed}.")

    temperature = _parse_float("GEMINI_TEMPERATURE", default=0.7, min_value=0.0, max_value=2.0)
    max_output_tokens = _parse_int("GEMINI_MAX_OUTPUT_TOKENS", default=1024, min_value=64, max_value=8192)
    max_history_turns = _parse_int("GEMINI_MAX_HISTORY_TURNS", default=10, min_value=1, max_value=50)

    voice_enabled = _parse_bool("VOICE_ENABLED", default=True)
    voice_language = os.getenv("VOICE_LANGUAGE", "en-US").strip() or "en-US"
    voice_rate = _parse_int("VOICE_RATE", default=175, min_value=80, max_value=350)
    voice_volume = _parse_float("VOICE_VOLUME", default=1.0, min_value=0.0, max_value=1.0)
    voice_listen_timeout = _parse_float("VOICE_LISTEN_TIMEOUT", default=6.0, min_value=1.0, max_value=30.0)
    voice_phrase_time_limit = _parse_float("VOICE_PHRASE_TIME_LIMIT", default=12.0, min_value=2.0, max_value=60.0)

    raw_db_path = os.getenv("MEMORY_DB_PATH", "").strip()
    if raw_db_path:
        candidate = Path(raw_db_path)
        memory_db_path = candidate if candidate.is_absolute() else PROJECT_ROOT / candidate
    else:
        memory_db_path = PROJECT_ROOT / "database" / "manii_memory.db"

    raw_life_path = os.getenv("LIFE_DB_PATH", "").strip()
    if raw_life_path:
        life_candidate = Path(raw_life_path)
        life_db_path = life_candidate if life_candidate.is_absolute() else PROJECT_ROOT / life_candidate
    else:
        life_db_path = PROJECT_ROOT / "database" / "manii_life.db"

    raw_study_path = os.getenv("STUDY_DB_PATH", "").strip()
    if raw_study_path:
        study_candidate = Path(raw_study_path)
        study_db_path = study_candidate if study_candidate.is_absolute() else PROJECT_ROOT / study_candidate
    else:
        study_db_path = PROJECT_ROOT / "database" / "manii_study.db"

    app_timezone = os.getenv("APP_TIMEZONE", "Asia/Kolkata").strip() or "Asia/Kolkata"

    return Settings(
        gemini_api_key=api_key,
        gemini_model=model,
        gemini_temperature=temperature,
        gemini_max_output_tokens=max_output_tokens,
        gemini_max_history_turns=max_history_turns,
        assistant_name=assistant_name,
        log_level=raw_log_level,
        voice_enabled=voice_enabled,
        voice_language=voice_language,
        voice_rate=voice_rate,
        voice_volume=voice_volume,
        voice_listen_timeout=voice_listen_timeout,
        voice_phrase_time_limit=voice_phrase_time_limit,
        memory_db_path=memory_db_path,
        life_db_path=life_db_path,
        study_db_path=study_db_path,
        app_timezone=app_timezone,
    )


def configure_logging(log_level: str = "INFO", extra_secrets: tuple[str, ...] = ()) -> None:
    """Configure clean application logging with secret redaction & rotating file output."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    # Prevent HTTP/COM libraries from logging noisy internals or request details.
    for noisy_logger in ("httpx", "httpcore", "google_genai", "urllib3", "comtypes"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)
    try:
        from app.diagnostics import SecretRedactingFilter, attach_rotating_file_handler

        filt = SecretRedactingFilter(extra_secrets=extra_secrets)
        for handler in logging.getLogger().handlers:
            handler.addFilter(filt)
        attach_rotating_file_handler(log_level=log_level, extra_secrets=extra_secrets)
    except Exception:
        pass
