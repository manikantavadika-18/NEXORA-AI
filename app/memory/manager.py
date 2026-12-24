"""Natural-language memory command handler for MANII AI (Phase 3).

Works identically for both typed text messages and spoken voice commands:
- Save:   "Remember that my goal is to become a GenAI Engineer."
- List:   "Show my saved memories."
- Update: "Update my career goal to Agentic AI Engineer."
- Delete: "Delete my project memory." -> asks confirmation ("yes" / "no")
- Retrieve context for Gemini on normal questions like "What is my career goal?"
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from app.memory.store import (
    MemoryRecord,
    MemoryStore,
    MemoryStoreError,
    SensitiveMemoryError,
    infer_category,
)

_SAVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:please\s+)?remember\s+(?:that\s+)?(.+)$", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?save\s+(?:this\s+)?(?:to\s+memory|in\s+memory)\s*[:,-]?\s*(.+)$", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?note\s+that\s+(.+)$", re.IGNORECASE),
)

_LIST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:please\s+)?(?:show|list|view|display|read)\s+(?:all\s+)?(?:my\s+)?(?:saved\s+)?memor(?:y|ies)\b", re.IGNORECASE),
    re.compile(r"^what\s+(?:all\s+)?do\s+you\s+remember(?:\s+about\s+me)?\??$", re.IGNORECASE),
    re.compile(r"^/memor(?:y|ies)$", re.IGNORECASE),
)

_UPDATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:please\s+)?update\s+(?:my\s+)?(.+?)\s+to\s+(.+)$", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?change\s+(?:my\s+)?(.+?)\s+to\s+(.+)$", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?correct\s+(?:my\s+)?(.+?)\s+to\s+(.+)$", re.IGNORECASE),
)

_DELETE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:please\s+)?delete\s+(?:my\s+)?memory\s*#?(\d+)\b", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?delete\s+my\s+(.+?)(?:\s+memory)?$", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?delete\s+(?:the\s+)?(.+?)\s+memory$", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?forget\s+(?:my\s+)?(.+?)(?:\s+memory)?$", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?remove\s+(?:my\s+)?(.+?)\s+memory$", re.IGNORECASE),
)

_CONFIRM_YES = {
    "yes", "y", "yeah", "yep", "confirm", "confirmed", "sure",
    "yes delete", "yes delete it", "delete it", "go ahead", "ok delete",
}
_CONFIRM_NO = {
    "no", "n", "nope", "cancel", "cancelled", "never mind", "nevermind",
    "don't delete", "do not delete", "keep it", "stop",
}


@dataclass(frozen=True)
class MemoryCommandResult:
    """Result when a user message is handled directly as a memory command."""

    reply: str
    action: str  # saved | duplicate | listed | updated | confirm_delete | deleted | cancelled | not_found | error
    pending_confirmation: bool = False
    record: MemoryRecord | None = None


def _clean_phrase(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).strip().rstrip(".")


def _normalize_confirm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower()).rstrip(".!?,")


def format_memories_list(memories: list[MemoryRecord]) -> str:
    """Format saved memories clearly for both screen display and voice reading."""
    if not memories:
        return (
            "You don't have any saved memories yet. "
            "Say or type something like 'Remember that my goal is to become a GenAI Engineer.'"
        )
    lines = [f"Here are your {len(memories)} saved memor{'y' if len(memories) == 1 else 'ies'}:"]
    for item in memories:
        lines.append(f"- [#{item.id} | {item.category}] {item.memory_content}")
    return "\n".join(lines)


def format_memory_context(memories: list[MemoryRecord]) -> str:
    """Format retrieved SQLite memories as grounding context for Gemini."""
    if not memories:
        return ""
    lines = [
        "Relevant personal memories previously saved by the user in local SQLite storage:",
    ]
    for item in memories:
        lines.append(f"- ({item.category}) {item.memory_content}")
    lines.append(
        "Use these saved facts naturally if relevant to answer the user's question accurately. "
        "Do not invent facts that are not listed above."
    )
    return "\n".join(lines)


class MemoryManager:
    """Coordinates explicit memory commands, delete confirmation, and retrieval."""

    def __init__(self, store: MemoryStore) -> None:
        self.store = store
        self._lock = threading.Lock()
        self._pending_delete_id: int | None = None

    def clear_pending(self) -> None:
        with self._lock:
            self._pending_delete_id = None

    def handle_command(self, user_message: str) -> MemoryCommandResult | None:
        """Handle explicit memory commands or pending delete confirmation.

        Returns `MemoryCommandResult` if handled directly, or `None` if the
        message should continue to Gemini (with optional memory retrieval context).
        """
        text = (user_message or "").strip()
        if not text:
            return None

        # 1. Check pending delete confirmation first.
        with self._lock:
            pending_id = self._pending_delete_id
        if pending_id is not None:
            normalized = _normalize_confirm(text)
            if normalized in _CONFIRM_YES:
                with self._lock:
                    self._pending_delete_id = None
                try:
                    existing = self.store.get_memory(pending_id)
                    deleted = self.store.delete_memory(pending_id)
                    if deleted and existing is not None:
                        return MemoryCommandResult(
                            reply=f"Deleted memory #{existing.id} ({existing.category}): '{existing.memory_content}'.",
                            action="deleted",
                            record=existing,
                        )
                    return MemoryCommandResult(
                        reply="That memory was already deleted.",
                        action="not_found",
                    )
                except MemoryStoreError as exc:
                    return MemoryCommandResult(reply=str(exc), action="error")

            if normalized in _CONFIRM_NO:
                with self._lock:
                    self._pending_delete_id = None
                return MemoryCommandResult(
                    reply="Cancelled. Your saved memory was kept safely.",
                    action="cancelled",
                )

            # User moved on to a different request — clear stale confirmation safely.
            with self._lock:
                self._pending_delete_id = None

        # 2. List memories command.
        for pattern in _LIST_PATTERNS:
            if pattern.match(text):
                try:
                    memories = self.store.list_memories()
                    return MemoryCommandResult(
                        reply=format_memories_list(memories),
                        action="listed",
                    )
                except MemoryStoreError as exc:
                    return MemoryCommandResult(reply=str(exc), action="error")

        # 3. Save memory command ("Remember that...").
        for pattern in _SAVE_PATTERNS:
            match = pattern.match(text)
            if match:
                raw_content = _clean_phrase(match.group(1))
                if not raw_content:
                    return MemoryCommandResult(
                        reply="Please tell me what you'd like me to remember.",
                        action="error",
                    )
                # Ensure sentence capitalization for clean storage.
                content = raw_content[0].upper() + raw_content[1:]
                try:
                    record, status = self.store.save_memory(content)
                    if status == "already_exists":
                        return MemoryCommandResult(
                            reply=(
                                f"I already remember that under {record.category} "
                                f"(#{record.id}): '{record.memory_content}'."
                            ),
                            action="duplicate",
                            record=record,
                        )
                    return MemoryCommandResult(
                        reply=(
                            f"Got it! I saved that memory under {record.category} "
                            f"(#{record.id}): '{record.memory_content}'."
                        ),
                        action="saved",
                        record=record,
                    )
                except (SensitiveMemoryError, ValueError, MemoryStoreError) as exc:
                    return MemoryCommandResult(reply=str(exc), action="error")

        # 4. Update memory command ("Update my career goal to ...").
        for pattern in _UPDATE_PATTERNS:
            match = pattern.match(text)
            if match:
                target_phrase = _clean_phrase(match.group(1))
                new_value = _clean_phrase(match.group(2))
                # Only treat as a memory update if we have a matching saved memory
                # or the user explicitly mentioned "memory" / a personal category.
                matches = self.store.find_relevant(target_phrase, limit=3)
                explicit_target = any(
                    word in target_phrase.lower()
                    for word in ("memory", "goal", "project", "preference", "skill", "education", "progress", "note")
                )
                if not matches and not explicit_target:
                    return None
                if not matches:
                    return MemoryCommandResult(
                        reply=(
                            f"I couldn't find a saved memory matching '{target_phrase}'. "
                            "Say 'Show my saved memories' to check what is stored."
                        ),
                        action="not_found",
                    )
                target = matches[0]
                label = re.sub(r"\bmemory\b", "", target_phrase, flags=re.IGNORECASE).strip()
                if label and not new_value.lower().startswith("my "):
                    formatted_new = f"My {label} is {new_value}"
                else:
                    formatted_new = new_value[0].upper() + new_value[1:]
                try:
                    updated = self.store.update_memory(
                        target.id,
                        formatted_new,
                        category=target.category or infer_category(formatted_new),
                    )
                    return MemoryCommandResult(
                        reply=(
                            f"Updated memory #{updated.id} ({updated.category}):\n"
                            f"- Previous: '{target.memory_content}'\n"
                            f"- New: '{updated.memory_content}'"
                        ),
                        action="updated",
                        record=updated,
                    )
                except (SensitiveMemoryError, ValueError, MemoryStoreError) as exc:
                    return MemoryCommandResult(reply=str(exc), action="error")

        # 5. Delete memory command (ALWAYS asks confirmation first!).
        for idx, pattern in enumerate(_DELETE_PATTERNS):
            match = pattern.match(text)
            if not match:
                continue
            target_raw = _clean_phrase(match.group(1))
            if not target_raw:
                continue
            try:
                target_record: MemoryRecord | None = None
                if idx == 0:
                    target_record = self.store.get_memory(int(target_raw))
                else:
                    found = self.store.find_relevant(target_raw, limit=1)
                    target_record = found[0] if found else None

                if target_record is None:
                    return MemoryCommandResult(
                        reply=(
                            f"I couldn't find a saved memory matching '{target_raw}'. "
                            "Say 'Show my saved memories' to see the list."
                        ),
                        action="not_found",
                    )

                with self._lock:
                    self._pending_delete_id = target_record.id
                return MemoryCommandResult(
                    reply=(
                        f"Please confirm deletion of memory #{target_record.id} "
                        f"({target_record.category}): '{target_record.memory_content}'.\n"
                        "Reply 'yes' to delete it, or 'no' to cancel."
                    ),
                    action="confirm_delete",
                    pending_confirmation=True,
                    record=target_record,
                )
            except MemoryStoreError as exc:
                return MemoryCommandResult(reply=str(exc), action="error")

        return None

    def get_context_for_query(self, user_message: str, limit: int = 5) -> tuple[str, list[MemoryRecord]]:
        """Retrieve relevant SQLite memories and return `(context_text, records)`."""
        try:
            relevant = self.store.find_relevant(user_message, limit=limit)
            return format_memory_context(relevant), relevant
        except MemoryStoreError:
            return "", []
