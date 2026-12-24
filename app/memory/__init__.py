"""Personal SQLite memory module for MANII AI (Phase 3)."""

from app.memory.manager import (
    MemoryCommandResult,
    MemoryManager,
    format_memories_list,
    format_memory_context,
)
from app.memory.store import (
    MEMORY_CATEGORIES,
    MemoryRecord,
    MemoryStore,
    MemoryStoreError,
    SensitiveMemoryError,
    contains_sensitive_data,
    infer_category,
    validate_category,
)

__all__ = [
    "MEMORY_CATEGORIES",
    "MemoryCommandResult",
    "MemoryManager",
    "MemoryRecord",
    "MemoryStore",
    "MemoryStoreError",
    "SensitiveMemoryError",
    "contains_sensitive_data",
    "format_memories_list",
    "format_memory_context",
    "infer_category",
    "validate_category",
]
