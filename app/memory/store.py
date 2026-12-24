"""Persistent SQLite storage for MANII AI personal memories (Phase 3).

Uses Python's built-in `sqlite3` module with parameterized queries only.
Lightweight for 8 GB RAM laptops and stores all data locally on disk.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)

MEMORY_CATEGORIES: tuple[str, ...] = (
    "Personal preferences",
    "Career goals",
    "Education",
    "Projects",
    "Skills",
    "Learning progress",
    "Important notes",
)

_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Career goals", ("goal", "career", "dream job", "become", "placement", "role", "engineer", "developer", "interview")),
    ("Projects", ("project", "building", "app", "repo", "github", "nexora ai", "manii ai", "portfolio")),
    ("Education", ("college", "university", "degree", "btech", "b.tech", "semester", "course", "studying at", "branch", "cgpa", "exam")),
    ("Learning progress", ("completed", "finished", "learned", "learning", "phase", "module", "chapter", "progress", "practicing")),
    ("Skills", ("skill", "skills", "proficient", "comfortable with", "experience in", "python", "java", "sql", "dsa", "ml", "genai")),
    ("Personal preferences", ("prefer", "preference", "favorite", "favourite", "like", "dislike", "timezone", "language", "style", "tone", "name is")),
)

_SENSITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(password|passwd|pwd|passcode|pin\s+code|otp|cvv|secret\s+key)\b", re.IGNORECASE),
    re.compile(r"\bapi[_\s-]*key\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bsk-[0-9A-Za-z\-_]{16,}\b"),
    re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
)

_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "did", "do", "does",
    "for", "from", "have", "i", "in", "is", "it", "me", "my", "of", "on",
    "or", "our", "please", "remember", "saved", "tell", "that", "the",
    "this", "to", "what", "which", "who", "with", "you", "your", "about",
    "memory", "memories",
}

_MAX_MEMORY_CHARS = 500


class MemoryStoreError(Exception):
    """Raised when SQLite memory storage fails."""


class SensitiveMemoryError(ValueError):
    """Raised when the user tries to save passwords, API keys, or sensitive data."""


@dataclass(frozen=True)
class MemoryRecord:
    """Represents a single saved personal memory row."""

    id: int
    category: str
    memory_content: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower().rstrip(".!?")


def _extract_keywords(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) > 1 and w not in _STOP_WORDS}


def contains_sensitive_data(text: str) -> bool:
    """Return True if text appears to contain passwords, API keys, or card/SSN numbers."""
    return any(pattern.search(text or "") for pattern in _SENSITIVE_PATTERNS)


def validate_category(category: str | None) -> str:
    """Validate category against supported list, falling back to Important notes."""
    if not category:
        return "Important notes"
    cleaned = category.strip().lower()
    for official in MEMORY_CATEGORIES:
        if official.lower() == cleaned:
            return official
    # Allow short fuzzy labels like "career", "project", "preference", "note"
    for official in MEMORY_CATEGORIES:
        if cleaned in official.lower():
            return official
    return "Important notes"


def infer_category(text: str) -> str:
    """Guess the most fitting memory category from natural phrasing."""
    lowered = (text or "").lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return category
    return "Important notes"


class MemoryStore:
    """Thread-safe SQLite CRUD store for explicit personal memories."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn: sqlite3.Connection | None = None
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.db_path), timeout=5.0)
            conn.row_factory = sqlite3.Row
        except (sqlite3.Error, OSError) as exc:
            logger.error("SQLite connection failed: %s", exc)
            raise MemoryStoreError(
                "Could not open the local memory database. Check folder permissions."
            ) from exc

        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS memories (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        category TEXT NOT NULL,
                        memory_content TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.commit()
        except sqlite3.Error as exc:
            logger.error("SQLite schema init failed: %s", exc)
            raise MemoryStoreError(
                "Could not initialize the personal memory table in SQLite."
            ) from exc

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            id=int(row["id"]),
            category=str(row["category"]),
            memory_content=str(row["memory_content"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    @staticmethod
    def _validate_content(content: str) -> str:
        cleaned = re.sub(r"\s+", " ", (content or "").strip())
        if not cleaned:
            raise ValueError("Memory content cannot be empty.")
        if len(cleaned) > _MAX_MEMORY_CHARS:
            raise ValueError(f"Memory is too long. Please keep it under {_MAX_MEMORY_CHARS} characters.")
        if contains_sensitive_data(cleaned):
            raise SensitiveMemoryError(
                "For your security, I cannot store passwords, API keys, OTPs, "
                "or sensitive financial/ID information in memory."
            )
        return cleaned

    def save_memory(
        self,
        content: str,
        category: str | None = None,
    ) -> tuple[MemoryRecord, str]:
        """Save a new memory unless an identical one already exists.

        Returns `(record, status)` where `status` is `"saved"` or `"already_exists"`.
        """
        cleaned = self._validate_content(content)
        resolved_category = validate_category(category) if category else infer_category(cleaned)
        normalized_new = _normalize_text(cleaned)

        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT id, category, memory_content, created_at, updated_at FROM memories"
                ).fetchall()
                for row in rows:
                    if _normalize_text(str(row["memory_content"])) == normalized_new:
                        return self._row_to_record(row), "already_exists"

                now = _utc_now_iso()
                cursor = conn.execute(
                    """
                    INSERT INTO memories (category, memory_content, created_at, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (resolved_category, cleaned, now, now),
                )
                conn.commit()
                new_id = int(cursor.lastrowid)
                saved = conn.execute(
                    "SELECT id, category, memory_content, created_at, updated_at "
                    "FROM memories WHERE id = ?",
                    (new_id,),
                ).fetchone()
                return self._row_to_record(saved), "saved"
        except sqlite3.Error as exc:
            logger.error("SQLite insert failed: %s", exc)
            raise MemoryStoreError("Failed to save memory to the local database.") from exc

    def list_memories(self, category: str | None = None) -> list[MemoryRecord]:
        """Return all saved memories (optionally filtered by category)."""
        try:
            with self._connect() as conn:
                if category and category.strip().lower() != "all":
                    resolved = validate_category(category)
                    rows = conn.execute(
                        """
                        SELECT id, category, memory_content, created_at, updated_at
                        FROM memories
                        WHERE category = ?
                        ORDER BY updated_at DESC, id DESC
                        """,
                        (resolved,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT id, category, memory_content, created_at, updated_at
                        FROM memories
                        ORDER BY updated_at DESC, id DESC
                        """
                    ).fetchall()
            return [self._row_to_record(row) for row in rows]
        except sqlite3.Error as exc:
            logger.error("SQLite list failed: %s", exc)
            raise MemoryStoreError("Failed to read memories from the local database.") from exc

    def get_memory(self, memory_id: int) -> MemoryRecord | None:
        """Fetch a single memory by ID."""
        try:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT id, category, memory_content, created_at, updated_at
                    FROM memories WHERE id = ?
                    """,
                    (int(memory_id),),
                ).fetchone()
            return self._row_to_record(row) if row is not None else None
        except sqlite3.Error as exc:
            logger.error("SQLite fetch failed: %s", exc)
            raise MemoryStoreError("Failed to load the requested memory.") from exc

    def update_memory(
        self,
        memory_id: int,
        new_content: str,
        category: str | None = None,
    ) -> MemoryRecord:
        """Update an existing memory row in place."""
        cleaned = self._validate_content(new_content)
        existing = self.get_memory(memory_id)
        if existing is None:
            raise ValueError(f"Memory #{memory_id} was not found.")

        resolved_category = validate_category(category) if category else existing.category
        now = _utc_now_iso()
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE memories
                    SET category = ?, memory_content = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (resolved_category, cleaned, now, int(memory_id)),
                )
                conn.commit()
                updated = conn.execute(
                    """
                    SELECT id, category, memory_content, created_at, updated_at
                    FROM memories WHERE id = ?
                    """,
                    (int(memory_id),),
                ).fetchone()
            return self._row_to_record(updated)
        except sqlite3.Error as exc:
            logger.error("SQLite update failed: %s", exc)
            raise MemoryStoreError("Failed to update memory in the local database.") from exc

    def delete_memory(self, memory_id: int) -> bool:
        """Delete a memory row by ID. Returns True if a row was removed."""
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    "DELETE FROM memories WHERE id = ?",
                    (int(memory_id),),
                )
                conn.commit()
                return cursor.rowcount > 0
        except sqlite3.Error as exc:
            logger.error("SQLite delete failed: %s", exc)
            raise MemoryStoreError("Failed to delete memory from the local database.") from exc

    def count_memories(self) -> int:
        """Return total number of saved memories."""
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT COUNT(*) AS total FROM memories").fetchone()
            return int(row["total"]) if row is not None else 0
        except sqlite3.Error as exc:
            logger.error("SQLite count failed: %s", exc)
            raise MemoryStoreError("Failed to count saved memories.") from exc

    def find_relevant(self, query: str, limit: int = 5) -> list[MemoryRecord]:
        """Retrieve the most relevant saved memories using keyword & category matching."""
        all_memories = self.list_memories()
        if not all_memories:
            return []

        lowered_query = (query or "").lower()
        query_keywords = _extract_keywords(query)

        # Broad personal recall phrases return the most recent saved memories.
        broad_recall = any(
            phrase in lowered_query
            for phrase in (
                "about me",
                "my memories",
                "what do you remember",
                "what did i ask you to remember",
                "my profile",
            )
        )
        if broad_recall:
            return all_memories[:limit]

        # Match explicit category hints inside the user's question.
        inferred_cat = infer_category(query)
        has_category_hint = inferred_cat != "Important notes"

        scored: list[tuple[int, MemoryRecord]] = []
        for record in all_memories:
            score = 0
            rec_keywords = _extract_keywords(record.memory_content)
            cat_keywords = _extract_keywords(record.category)

            overlap = query_keywords & rec_keywords
            cat_overlap = query_keywords & cat_keywords
            score += len(overlap) * 3
            score += len(cat_overlap) * 2
            if has_category_hint and record.category == inferred_cat:
                score += 4

            if score > 0:
                scored.append((score, record))

        scored.sort(key=lambda item: (item[0], item[1].id), reverse=True)
        return [record for _, record in scored[:limit]]

    def check_health(self) -> tuple[bool, str]:
        """Verify the SQLite database is readable."""
        try:
            count = self.count_memories()
            return True, f"SQLite ready ({count} saved memor{'y' if count == 1 else 'ies'})."
        except MemoryStoreError as exc:
            return False, str(exc)
