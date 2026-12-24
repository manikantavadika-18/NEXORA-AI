"""Gemini API client wrapper for MANII AI (Phase 1).

Handles:
- Secure API client initialization (never prints or logs API keys)
- Multi-turn conversation context with a memory-friendly turn limit
- User input validation
- Clear, beginner-friendly error handling for API and network failures
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx
from google import genai
from google.genai import errors, types

from app.brain.prompts import build_system_prompt
from app.config import Settings

logger = logging.getLogger(__name__)

# Guardrail against accidentally pasting huge blobs into a free-tier prompt.
MAX_INPUT_CHARS = 8000

# Retry transient server spikes (500/502/503/504) briefly before failing.
_RETRYABLE_STATUS_CODES = {500, 502, 503, 504}
_MAX_SERVER_RETRIES = 2
_RETRY_DELAY_SECONDS = 1.5

# If Google Search Grounding hits quota/billing block (429/403), skip retrying
# the grounded tool endpoint for 5 minutes and use free live web search fallback.
_GROUNDING_COOLDOWN_SECONDS = 300.0


class BrainError(Exception):
    """Base exception for user-facing AI Brain errors."""


class MissingApiKeyError(BrainError):
    """Raised when GEMINI_API_KEY is missing or still set to a placeholder."""


class ModelResponseError(BrainError):
    """Raised when Gemini returns an empty or unusable response."""


def sanitize_error_message(message: str, api_key: str) -> str:
    """Remove any accidental occurrence of the API key from an error string."""
    cleaned = message.strip()
    if api_key and api_key in cleaned:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    return cleaned


def friendly_api_error(exc: Exception, model: str, api_key: str = "") -> str:
    """Convert SDK or network exceptions into clear, helpful messages."""
    raw = sanitize_error_message(str(exc), api_key)
    lowered = raw.lower()

    if isinstance(exc, errors.APIError):
        status_code = getattr(exc, "code", None)
        if status_code == 400 and ("api key" in lowered or "api_key" in lowered):
            return (
                "Gemini rejected your API key (400). Please check GEMINI_API_KEY in your .env file "
                "and make sure there are no extra quotes or spaces."
            )
        if status_code in (401, 403):
            return (
                f"Authentication or permission error ({status_code}). Verify that your "
                "GEMINI_API_KEY in .env is valid and active."
            )
        if status_code == 404:
            return (
                f"Model '{model}' was not found (404). Update GEMINI_MODEL in your .env file "
                "(for example: gemini-3.5-flash-lite or gemini-2.5-flash)."
            )
        if status_code == 429:
            return (
                "Gemini rate limit or free-tier quota reached (429). Please wait a short moment "
                "and try again."
            )
        if status_code in (500, 502, 503, 504):
            return (
                f"Gemini service is temporarily unavailable ({status_code}). "
                "Please try again in a few seconds."
            )
        return f"Gemini API error ({status_code}): {raw or 'Request failed.'}"

    if isinstance(exc, (httpx.ConnectError, httpx.NetworkError, ConnectionError)):
        return (
            "Could not reach Gemini servers. Please check your internet connection and try again. "
            "(Local commands like /help, /status, and /reset still work offline.)"
        )

    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        return "The request to Gemini timed out. Please try again."

    if isinstance(exc, OSError):
        return (
            "A network or system error occurred while contacting Gemini. "
            "Please check your internet connection and try again."
        )

    return f"Unexpected AI Brain error: {raw or exc.__class__.__name__}"


def extract_grounding_sources(response: Any) -> list[dict[str, str]]:
    """Extract safe source titles and URLs from Gemini Google Search grounding metadata."""
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return []

    grounding_metadata = getattr(candidates[0], "grounding_metadata", None)
    if grounding_metadata is None:
        return []

    chunks = getattr(grounding_metadata, "grounding_chunks", None) or []
    sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for chunk in chunks:
        web = getattr(chunk, "web", None)
        if web is None:
            continue
        url = (getattr(web, "uri", None) or "").strip()
        title = (getattr(web, "title", None) or "").strip()
        lowered = url.lower()
        if not url or not (lowered.startswith("https://") or lowered.startswith("http://")):
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)
        sources.append(
            {
                "title": title or url,
                "url": url,
                "snippet": "",
                "source": title or "Google Search",
                "published": "",
            }
        )
    return sources


class ManiiBrain:
    """Conversational AI Brain backed by Google Gemini."""

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.settings = settings
        self.system_prompt = build_system_prompt(settings.assistant_name)
        self._history: list[types.Content] = []
        self._owns_client = client is None
        self._grounding_blocked_until: float = 0.0

        if client is not None:
            self._client = client
        else:
            if not settings.has_valid_api_key():
                raise MissingApiKeyError(
                    "GEMINI_API_KEY is not configured yet.\n"
                    "1. Get a free API key from https://aistudio.google.com/apikey\n"
                    "2. Open the .env file in this project folder\n"
                    "3. Replace 'your_gemini_api_key_here' with your real key\n"
                    "4. Restart NEXORA AI"
                )
            self._client = genai.Client(
                api_key=settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=30000),
            )

    @property
    def turn_count(self) -> int:
        """Number of completed user/assistant exchanges in the current session."""
        return len(self._history) // 2

    def reset_conversation(self) -> None:
        """Clear the in-memory conversation history."""
        self._history.clear()
        logger.debug("Conversation history cleared.")

    def _build_config(self, use_google_search: bool = False) -> types.GenerateContentConfig:
        """Create the Gemini request configuration from current settings."""
        kwargs: dict[str, Any] = {
            "system_instruction": self.system_prompt,
            "temperature": self.settings.gemini_temperature,
            "max_output_tokens": self.settings.gemini_max_output_tokens,
        }
        if use_google_search:
            kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
        return types.GenerateContentConfig(**kwargs)

    def _trim_history(self) -> None:
        """Keep only the most recent N turns to save RAM and API tokens."""
        max_messages = self.settings.gemini_max_history_turns * 2
        if len(self._history) > max_messages:
            self._history = self._history[-max_messages:]

    def ask_with_grounding(
        self,
        user_message: str,
        fallback_search_fn: Any | None = None,
        grounding_prompt_builder: Any | None = None,
    ) -> tuple[str, list[dict[str, str]], str]:
        """Answer a current-information question using official Google Search Grounding.

        1. First invokes the official Google GenAI SDK with
           `types.Tool(google_search=types.GoogleSearch())` and extracts
           `grounding_metadata.grounding_chunks` source URLs.
        2. If this API key returns a quota/billing/permission block (429/403) or
           does not support the grounding tool, falls back cleanly to
           `fallback_search_fn` (real live web search results + grounded prompt)
           without failing the user's request.

        Returns:
            Tuple of `(reply_text, sources, search_method)` where `search_method`
            is `"google_search_grounding"`, `"live_web_search"`, or `"none"`.
        """
        cleaned_message = self._validate_message(user_message)
        now = time.monotonic()

        # Step 1: Attempt official Google Search Grounding via google-genai SDK.
        if now >= self._grounding_blocked_until:
            user_content = types.Content(
                role="user",
                parts=[types.Part.from_text(text=cleaned_message)],
            )
            contents = [*self._history, user_content]
            try:
                response = self._client.models.generate_content(
                    model=self.settings.gemini_model,
                    contents=contents,
                    config=self._build_config(use_google_search=True),
                )
                reply_text = (getattr(response, "text", None) or "").strip()
                if reply_text:
                    sources = extract_grounding_sources(response)
                    self._record_turn(cleaned_message, reply_text)
                    return reply_text, sources, "google_search_grounding"
            except Exception as exc:
                status_code = getattr(exc, "code", None)
                if isinstance(exc, errors.APIError) and status_code in (400, 403, 404, 429):
                    logger.info(
                        "Google Search Grounding unavailable on current key/model (%s); "
                        "using live web search fallback.",
                        status_code,
                    )
                    if status_code in (403, 429):
                        self._grounding_blocked_until = now + _GROUNDING_COOLDOWN_SECONDS
                else:
                    logger.warning("Google Search Grounding error; trying fallback: %s", exc)

        # Step 2: Free live web search fallback (Google News RSS + python.org + DDG IA).
        if fallback_search_fn is not None and grounding_prompt_builder is not None:
            results = fallback_search_fn(cleaned_message, max_results=5)
            if results:
                grounded_prompt = grounding_prompt_builder(cleaned_message, results)
                reply_text = self._send_plain(
                    prompt_text=grounded_prompt,
                    history_user_text=cleaned_message,
                )
                sources = [item.to_dict() for item in results]
                return reply_text, sources, "live_web_search"

        # Step 3: No search results available — fall back to standard Gemini reply.
        reply_text = self._send_plain(
            prompt_text=cleaned_message,
            history_user_text=cleaned_message,
        )
        return reply_text, [], "none"

    def _validate_message(self, user_message: str) -> str:
        if not isinstance(user_message, str):
            raise ValueError("Message must be text.")
        cleaned_message = user_message.strip()
        if not cleaned_message:
            raise ValueError("Please enter a non-empty message.")
        if len(cleaned_message) > MAX_INPUT_CHARS:
            raise ValueError(
                f"Message is too long ({len(cleaned_message)} characters). "
                f"Please keep it under {MAX_INPUT_CHARS} characters."
            )
        return cleaned_message

    def _record_turn(self, user_text: str, model_text: str) -> None:
        self._history.extend(
            [
                types.Content(role="user", parts=[types.Part.from_text(text=user_text)]),
                types.Content(role="model", parts=[types.Part.from_text(text=model_text)]),
            ]
        )
        self._trim_history()

    def _send_plain(self, prompt_text: str, history_user_text: str) -> str:
        user_content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=prompt_text)],
        )
        contents = [*self._history, user_content]

        logger.debug(
            "Sending message to model=%s (history_turns=%d, chars=%d)",
            self.settings.gemini_model,
            self.turn_count,
            len(prompt_text),
        )

        response = None
        for attempt in range(_MAX_SERVER_RETRIES + 1):
            try:
                response = self._client.models.generate_content(
                    model=self.settings.gemini_model,
                    contents=contents,
                    config=self._build_config(use_google_search=False),
                )
                break
            except Exception as exc:
                status_code = getattr(exc, "code", None)
                is_retryable = (
                    isinstance(exc, errors.APIError)
                    and status_code in _RETRYABLE_STATUS_CODES
                )
                if is_retryable and attempt < _MAX_SERVER_RETRIES:
                    logger.info(
                        "Temporary Gemini error (%s). Retrying (%d/%d)...",
                        status_code,
                        attempt + 1,
                        _MAX_SERVER_RETRIES,
                    )
                    time.sleep(_RETRY_DELAY_SECONDS)
                    continue

                message = friendly_api_error(
                    exc,
                    model=self.settings.gemini_model,
                    api_key=self.settings.gemini_api_key,
                )
                logger.warning("Gemini request failed: %s", message)
                raise BrainError(message) from None

        reply_text = (getattr(response, "text", None) or "").strip()
        if not reply_text:
            raise ModelResponseError(
                "Gemini returned an empty response. Please try rephrasing your message."
            )

        self._record_turn(history_user_text, reply_text)
        return reply_text

    def ask(self, user_message: str, extra_context: str | None = None) -> str:
        """Send a normal message to Gemini and return the assistant's reply.

        If `extra_context` is supplied (for example, retrieved SQLite memories),
        it is included in the API prompt while keeping only the clean user text
        in conversation history.
        """
        cleaned_message = self._validate_message(user_message)
        prompt_text = cleaned_message
        if extra_context and extra_context.strip():
            prompt_text = f"{extra_context.strip()}\n\nUser Question: {cleaned_message}"
        return self._send_plain(prompt_text=prompt_text, history_user_text=cleaned_message)

    def close(self) -> None:
        """Close the underlying Gemini client if owned by this instance."""
        if self._owns_client and hasattr(self._client, "close"):
            try:
                self._client.close()
            except Exception:
                logger.debug("Ignoring error while closing Gemini client.", exc_info=True)

    def __enter__(self) -> "ManiiBrain":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()
