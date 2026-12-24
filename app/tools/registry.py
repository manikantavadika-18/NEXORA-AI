"""Approved tool registry and permission checks for MANII AI (Phase 4).

Security principles:
- Only explicitly registered tools can be invoked.
- Math calculations use Python's `ast` module (NEVER unsafe `eval()`).
- Sensitive actions (deleting files, running shell commands, sending emails,
  making purchases, publishing content) are blocked and require explicit
  human confirmation outside autonomous execution.
- File listing is strictly read-only and sandboxed to the project root.
"""

from __future__ import annotations

import ast
import math
import operator
import os
import platform
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app.config import PROJECT_ROOT

_BINARY_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_SAFE_MATH_FUNCS: dict[str, Callable[[float], float]] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
}

_SENSITIVE_ACTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("delete files", re.compile(r"\b(delete|remove|erase|wipe|rm)\b.*\b(file|files|folder|directory|project)\b", re.IGNORECASE)),
    ("execute terminal commands", re.compile(r"\b(run|execute)\b.*\b(command|terminal|shell|powershell|cmd|bash|script)\b", re.IGNORECASE)),
    ("send emails", re.compile(r"\b(send|email)\b.*\b(email|mail|gmail)\b", re.IGNORECASE)),
    ("make purchases or payments", re.compile(r"\b(buy|purchase|order|pay|checkout)\b.*\b(online|item|product|card|upi|money|\$|₹)\b", re.IGNORECASE)),
    ("publish or push code publicly", re.compile(r"\b(publish|deploy|git\s+push)\b", re.IGNORECASE)),
)


class PermissionDeniedError(PermissionError):
    """Raised when a tool requires explicit permission or is restricted."""


@dataclass(frozen=True)
class ToolSpec:
    """Metadata and callable for a registered MANII AI tool."""

    name: str
    description: str
    permission: str  # "safe" | "confirm" | "restricted"
    handler: Callable[..., Any]

    def safe_info(self) -> dict[str, str]:
        return {
            "name": self.name,
            "description": self.description,
            "permission": self.permission,
        }


def detect_sensitive_action(user_message: str) -> str | None:
    """Return a short action label if the request needs explicit permission."""
    cleaned = (user_message or "").strip()
    if not cleaned:
        return None
    # Allow explicit memory deletion requests to flow through MemoryManager's
    # confirmation flow instead of the file-deletion blocker.
    if re.search(r"\bmemor(y|ies)\b", cleaned, re.IGNORECASE):
        return None
    for label, pattern in _SENSITIVE_ACTION_PATTERNS:
        if pattern.search(cleaned):
            return label
    return None


def _eval_ast_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPS:
        left = _eval_ast_node(node.left)
        right = _eval_ast_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Exponent is too large for safe calculation.")
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ValueError("Division by zero is not allowed.")
        return float(_BINARY_OPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return float(_UNARY_OPS[type(node.op)](_eval_ast_node(node.operand)))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _SAFE_MATH_FUNCS
        and len(node.args) == 1
        and not node.keywords
    ):
        arg = _eval_ast_node(node.args[0])
        return float(_SAFE_MATH_FUNCS[node.func.id](arg))
    raise ValueError("Unsupported mathematical expression.")


def safe_calculate(expression: str) -> str:
    """Safely evaluate a basic arithmetic expression using AST parsing."""
    cleaned = (expression or "").strip()
    cleaned = cleaned.replace("×", "*").replace("÷", "/").replace("^", "**")
    if not cleaned or len(cleaned) > 120:
        raise ValueError("Please provide a short arithmetic expression.")
    tree = ast.parse(cleaned, mode="eval")
    result = _eval_ast_node(tree)
    if math.isfinite(result) and result.is_integer():
        return str(int(result))
    return f"{result:.6g}"


def get_datetime_info() -> str:
    """Return current local date, day of week, and time."""
    now = datetime.now()
    return now.strftime("Today is %A, %d %B %Y. The current local time is %I:%M %p.")


def get_system_info() -> str:
    """Return lightweight read-only system information (no secrets)."""
    return (
        f"OS: {platform.system()} {platform.release()} | "
        f"Python: {platform.python_version()} | "
        f"CPU cores: {os.cpu_count() or 'unknown'}"
    )


def list_project_files(root: Path | None = None) -> str:
    """List top-level files and folders inside the NEXORA AI project (never reads secrets)."""
    base = (root or PROJECT_ROOT).resolve()
    hidden_sensitive = {".env", ".env.local"}
    entries: list[str] = []
    for entry in sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if entry.name in ("__pycache__", ".venv"):
            continue
        suffix = "/" if entry.is_dir() else (" (protected secret file)" if entry.name in hidden_sensitive else "")
        entries.append(f"- {entry.name}{suffix}")
    if not entries:
        return "The project folder is empty."
    return f"Project files in {base.name}:\n" + "\n".join(entries)


class ToolRegistry:
    """Central registry enforcing permission checks before running any tool."""

    def __init__(self, project_root: Path | None = None) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._project_root = project_root or PROJECT_ROOT
        self._register_default_tools()

    def _register_default_tools(self) -> None:
        self.register(
            ToolSpec(
                name="datetime_info",
                description="Get current local date, day, and time.",
                permission="safe",
                handler=get_datetime_info,
            )
        )
        self.register(
            ToolSpec(
                name="calculator",
                description="Safely evaluate arithmetic expressions (AST-based, no eval).",
                permission="safe",
                handler=safe_calculate,
            )
        )
        self.register(
            ToolSpec(
                name="system_info",
                description="Show basic OS, Python version, and CPU count.",
                permission="safe",
                handler=get_system_info,
            )
        )
        self.register(
            ToolSpec(
                name="workspace_list",
                description="List top-level files and folders in the project workspace (read-only).",
                permission="safe",
                handler=lambda: list_project_files(self._project_root),
            )
        )

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def list_tools(self) -> list[dict[str, str]]:
        return [spec.safe_info() for spec in self._tools.values()]

    def execute(self, name: str, *args: Any, approved: bool = False, **kwargs: Any) -> Any:
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' is not registered.")
        spec = self._tools[name]
        if spec.permission == "restricted":
            raise PermissionDeniedError(
                f"Tool '{name}' is restricted and cannot run autonomously."
            )
        if spec.permission == "confirm" and not approved:
            raise PermissionDeniedError(
                f"Tool '{name}' requires explicit user confirmation before running."
            )
        return spec.handler(*args, **kwargs)
