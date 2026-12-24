"""Approved tools and optional live web search for MANII AI."""

from app.tools.registry import (
    PermissionDeniedError,
    ToolRegistry,
    ToolSpec,
    detect_sensitive_action,
    get_datetime_info,
    get_system_info,
    list_project_files,
    safe_calculate,
)
from app.tools.web_search import (
    SearchResult,
    build_grounded_prompt,
    needs_web_search,
    search_web,
)

__all__ = [
    "PermissionDeniedError",
    "SearchResult",
    "ToolRegistry",
    "ToolSpec",
    "build_grounded_prompt",
    "detect_sensitive_action",
    "get_datetime_info",
    "get_system_info",
    "list_project_files",
    "needs_web_search",
    "safe_calculate",
    "search_web",
]
