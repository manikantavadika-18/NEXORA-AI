"""LangGraph-powered agent controller for MANII AI (Phase 4).

Orchestrates routing and controlled tool execution over existing modules
without duplicating Gemini API initialization:
- Explicit memory commands      -> MemoryManager (Phase 3 SQLite)
- Sensitive action requests     -> Permission gate (asks approval, never runs!)
- Local safe tools              -> ToolRegistry (datetime, AST calculator, system info, files)
- Current-events / live queries -> Google Search Grounding + live web search fallback
- General conversation          -> Gemini AI Brain (+ relevant saved memory context)
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.automation import AutomationEngine
from app.brain import ManiiBrain
from app.career import CareerManager
from app.memory import MemoryManager
from app.study import StudyManager
from app.tasks import DailyLifeManager
from app.tools import (
    ToolRegistry,
    build_grounded_prompt,
    detect_sensitive_action,
    needs_web_search,
    search_web,
)

logger = logging.getLogger(__name__)

RouteName = Literal[
    "memory",
    "automation",
    "daily_life",
    "career",
    "study",
    "permission_blocked",
    "local_tool",
    "web_search",
    "direct_chat",
]

_DATETIME_RE = re.compile(
    r"\b(what(?:'s|\s+is)\s+(?:the\s+)?(?:current\s+)?(?:time|date|day)|"
    r"current\s+(?:time|date)|today(?:'s)?\s+date|what\s+day\s+is\s+it)\b",
    re.IGNORECASE,
)

_CALC_PREFIX_RE = re.compile(
    r"^(?:calculate|compute|evaluate|solve|what\s+is)\s+(.+)$",
    re.IGNORECASE,
)
_PURE_MATH_RE = re.compile(r"^[0-9\s\+\-\*/%\(\)\.×÷\^]+$")

_SYSTEM_INFO_RE = re.compile(
    r"\b(system\s+info|my\s+os|which\s+python\s+version\s+am\s+i\s+using|"
    r"what\s+python\s+version\s+is\s+installed|cpu\s+cores|laptop\s+info)\b",
    re.IGNORECASE,
)

_WORKSPACE_LIST_RE = re.compile(
    r"\b(list|show)\s+(?:the\s+)?(?:project\s+)?files\b|"
    r"\bwhat\s+files\s+are\s+in\s+(?:this|my|the)\s+project\b",
    re.IGNORECASE,
)


def _extract_math_expression(text: str) -> str | None:
    cleaned = (text or "").strip().rstrip("?!")
    if not cleaned:
        return None
    if _PURE_MATH_RE.match(cleaned) and any(op in cleaned for op in "+-*/%^×÷"):
        return cleaned
    match = _CALC_PREFIX_RE.match(cleaned)
    if match:
        expr = match.group(1).strip().rstrip("?!")
        if _PURE_MATH_RE.match(expr) and any(op in expr for op in "+-*/%^×÷"):
            return expr
    return None


class AgentState(TypedDict, total=False):
    user_message: str
    use_web_search: bool
    route: RouteName
    tool_name: str
    tool_arg: str
    sensitive_label: str
    reply: str
    tools_used: list[str]
    sources: list[dict[str, str]]
    search_used: bool
    search_method: str
    search_notice: str | None
    memory_used: bool
    memory_action: str | None
    life_action: str | None
    pending_confirmation: bool


@dataclass(frozen=True)
class AgentResponse:
    """Structured result returned by `ManiiAgent.run()`."""

    reply: str
    route: str
    tools_used: list[str] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    search_used: bool = False
    search_method: str = "none"
    search_notice: str | None = None
    memory_used: bool = False
    memory_action: str | None = None
    life_action: str | None = None
    pending_confirmation: bool = False


class ManiiAgent:
    """LangGraph workflow orchestrator reusing existing MANII AI modules."""

    def __init__(
        self,
        brain: ManiiBrain | None = None,
        memory_manager: MemoryManager | None = None,
        life_manager: DailyLifeManager | None = None,
        study_manager: StudyManager | None = None,
        career_manager: CareerManager | None = None,
        automation_engine: AutomationEngine | None = None,
        tool_registry: ToolRegistry | None = None,
        search_fn: Callable[..., Any] | None = None,
    ) -> None:
        self.brain = brain
        self.memory_manager = memory_manager
        self.life_manager = life_manager
        self.study_manager = study_manager
        self.career_manager = career_manager
        self.automation_engine = automation_engine
        self.tools = tool_registry or ToolRegistry()
        self.search_fn = search_fn or search_web
        self._graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(AgentState)
        graph.add_node("route_intent", self._route_intent)
        graph.add_node("handle_memory", self._handle_memory)
        graph.add_node("handle_automation", self._handle_automation)
        graph.add_node("handle_daily_life", self._handle_daily_life)
        graph.add_node("handle_career", self._handle_career)
        graph.add_node("handle_study", self._handle_study)
        graph.add_node("permission_gate", self._permission_gate)
        graph.add_node("execute_local_tool", self._execute_local_tool)
        graph.add_node("execute_web_search", self._execute_web_search)
        graph.add_node("respond_direct", self._respond_direct)

        graph.add_edge(START, "route_intent")
        graph.add_conditional_edges(
            "route_intent",
            lambda state: state["route"],
            {
                "memory": "handle_memory",
                "automation": "handle_automation",
                "daily_life": "handle_daily_life",
                "career": "handle_career",
                "study": "handle_study",
                "permission_blocked": "permission_gate",
                "local_tool": "execute_local_tool",
                "web_search": "execute_web_search",
                "direct_chat": "respond_direct",
            },
        )
        graph.add_edge("handle_memory", END)
        graph.add_edge("handle_automation", END)
        graph.add_edge("handle_daily_life", END)
        graph.add_edge("handle_career", END)
        graph.add_edge("handle_study", END)
        graph.add_edge("permission_gate", END)
        graph.add_edge("execute_local_tool", END)
        graph.add_edge("execute_web_search", END)
        graph.add_edge("respond_direct", END)
        return graph.compile()

    def _route_intent(self, state: AgentState) -> dict[str, Any]:
        text = state["user_message"].strip()

        # 0. Pending confirmation inside Daily Life Manager takes priority.
        if self.life_manager is not None and self.life_manager.has_pending_confirmation():
            life_res = self.life_manager.handle_command(text)
            if life_res is not None:
                return {
                    "route": "daily_life",
                    "reply": life_res.reply,
                    "life_action": life_res.action,
                    "pending_confirmation": life_res.pending_confirmation,
                    "tools_used": ["daily_life_tool"],
                }

        # 1. Sensitive actions (files, shell, email, payments, deploy) ALWAYS
        # require explicit permission first — never let them fall into other tools!
        sensitive = detect_sensitive_action(text)
        if sensitive is not None:
            return {"route": "permission_blocked", "sensitive_label": sensitive}

        # 2. Pending memory confirmation or explicit memory commands.
        if self.memory_manager is not None:
            mem_result = self.memory_manager.handle_command(text)
            if mem_result is not None:
                return {
                    "route": "memory",
                    "reply": mem_result.reply,
                    "memory_used": True,
                    "memory_action": mem_result.action,
                    "pending_confirmation": mem_result.pending_confirmation,
                    "tools_used": ["memory_tool"],
                }

        # 2.5 Automation Engine commands (checked before daily_life so recurring
        # "every day..." / "every Sunday" / workflow / pause / resume route here).
        if self.automation_engine is not None:
            auto_res = self.automation_engine.handle_command(text)
            if auto_res is not None:
                return {
                    "route": "automation",
                    "reply": auto_res.reply,
                    "tools_used": [f"automation_{auto_res.action}"],
                }

        # 3. Daily Life Manager commands (tasks, schedule, reminders, notes, expenses, summary).
        if self.life_manager is not None:
            life_res = self.life_manager.handle_command(text)
            if life_res is not None:
                return {
                    "route": "daily_life",
                    "reply": life_res.reply,
                    "life_action": life_res.action,
                    "pending_confirmation": life_res.pending_confirmation,
                    "tools_used": ["daily_life_tool"],
                }

        # 4. Career & Placement Assistant commands (career progress, jobs, resume, interviews).
        if self.career_manager is not None:
            self.career_manager.brain = self.brain
            if self.search_fn is not search_web:
                self.career_manager.search_fn = self.search_fn
            career_res = self.career_manager.handle_command(text)
            if career_res is not None:
                return {
                    "route": "career",
                    "reply": career_res.reply,
                    "sources": list(career_res.sources or []),
                    "search_used": bool(career_res.sources),
                    "search_method": "live_web_search" if career_res.sources else "none",
                    "tools_used": [f"career_{career_res.action}"],
                }

        # 5. Study Assistant voice/text commands (teach, quiz, mock interview, progress).
        if self.study_manager is not None:
            self.study_manager.brain = self.brain
            study_res = self.study_manager.handle_command(text)
            if study_res is not None:
                return {
                    "route": "study",
                    "reply": study_res.reply,
                    "tools_used": [f"study_{study_res.action}"],
                }

        # 3. Safe approved local tools (work offline too!).
        math_expr = _extract_math_expression(text)
        if math_expr is not None:
            return {"route": "local_tool", "tool_name": "calculator", "tool_arg": math_expr}

        if _DATETIME_RE.search(text):
            return {"route": "local_tool", "tool_name": "datetime_info", "tool_arg": ""}

        if _SYSTEM_INFO_RE.search(text):
            return {"route": "local_tool", "tool_name": "system_info", "tool_arg": ""}

        if _WORKSPACE_LIST_RE.search(text):
            return {"route": "local_tool", "tool_name": "workspace_list", "tool_arg": ""}

        # 4. Current-events / real-time queries -> live web search / grounding.
        if state.get("use_web_search", True) and needs_web_search(text):
            return {"route": "web_search"}

        # 5. Default -> Gemini AI brain (+ relevant memory context).
        return {"route": "direct_chat"}

    @staticmethod
    def _handle_memory(state: AgentState) -> dict[str, Any]:
        # Already executed deterministically during routing so memory commands
        # take priority over generic chat or web search.
        return {
            "reply": state.get("reply", ""),
            "memory_used": True,
            "tools_used": state.get("tools_used", ["memory_tool"]),
        }

    @staticmethod
    def _handle_automation(state: AgentState) -> dict[str, Any]:
        return {
            "reply": state.get("reply", ""),
            "tools_used": state.get("tools_used", ["automation_tool"]),
        }

    @staticmethod
    def _handle_daily_life(state: AgentState) -> dict[str, Any]:
        return {
            "reply": state.get("reply", ""),
            "life_action": state.get("life_action"),
            "tools_used": state.get("tools_used", ["daily_life_tool"]),
        }

    @staticmethod
    def _handle_career(state: AgentState) -> dict[str, Any]:
        return {
            "reply": state.get("reply", ""),
            "sources": state.get("sources", []),
            "search_used": state.get("search_used", False),
            "tools_used": state.get("tools_used", ["career_tool"]),
        }

    @staticmethod
    def _handle_study(state: AgentState) -> dict[str, Any]:
        return {
            "reply": state.get("reply", ""),
            "tools_used": state.get("tools_used", ["study_tool"]),
        }

    @staticmethod
    def _permission_gate(state: AgentState) -> dict[str, Any]:
        label = state.get("sensitive_label", "perform this sensitive action")
        return {
            "reply": (
                f"I need your explicit permission before I {label}. "
                "For your security, NEXORA AI does not execute sensitive actions "
                "like deleting files, running terminal commands, sending emails, "
                "making purchases, or publishing code automatically."
            ),
            "pending_confirmation": True,
            "tools_used": ["permission_gate"],
        }

    def _execute_local_tool(self, state: AgentState) -> dict[str, Any]:
        tool_name = state.get("tool_name", "")
        tool_arg = state.get("tool_arg", "")
        try:
            if tool_arg:
                output = self.tools.execute(tool_name, tool_arg)
            else:
                output = self.tools.execute(tool_name)
            return {
                "reply": str(output),
                "tools_used": [tool_name],
            }
        except Exception as exc:
            logger.warning("Local tool '%s' failed: %s", tool_name, exc)
            return {
                "reply": f"Could not run tool '{tool_name}': {exc}",
                "tools_used": [tool_name],
            }

    def _execute_web_search(self, state: AgentState) -> dict[str, Any]:
        if self.brain is None:
            return {
                "reply": "GEMINI_API_KEY is not configured yet. Update .env and restart.",
                "tools_used": ["web_search_tool"],
            }
        reply, sources, search_method = self.brain.ask_with_grounding(
            state["user_message"],
            fallback_search_fn=self.search_fn,
            grounding_prompt_builder=build_grounded_prompt,
        )
        notice = None
        if not sources:
            notice = "No live web results found for this query; answered using Gemini's knowledge."
        return {
            "reply": reply,
            "sources": sources,
            "search_used": bool(sources),
            "search_method": search_method,
            "search_notice": notice,
            "tools_used": ["web_search_tool"] if sources else ["gemini_brain"],
        }

    def _respond_direct(self, state: AgentState) -> dict[str, Any]:
        if self.brain is None:
            return {
                "reply": "GEMINI_API_KEY is not configured yet. Update .env and restart.",
                "tools_used": [],
            }
        text = state["user_message"]
        extra_context = ""
        memory_used = False
        if self.memory_manager is not None:
            extra_context, matched = self.memory_manager.get_context_for_query(text)
            memory_used = bool(matched)
        reply = self.brain.ask(text, extra_context=extra_context or None)
        tools_used = ["gemini_brain"]
        if memory_used:
            tools_used.insert(0, "memory_retrieval")
        return {
            "reply": reply,
            "memory_used": memory_used,
            "tools_used": tools_used,
        }

    def run(self, user_message: str, use_web_search: bool = True) -> AgentResponse:
        """Execute one turn through the LangGraph agent workflow."""
        final_state = self._graph.invoke(
            {
                "user_message": user_message,
                "use_web_search": use_web_search,
                "tools_used": [],
                "sources": [],
                "search_used": False,
                "search_method": "none",
                "search_notice": None,
                "memory_used": False,
                "memory_action": None,
                "life_action": None,
                "pending_confirmation": False,
            }
        )
        return AgentResponse(
            reply=str(final_state.get("reply", "")),
            route=str(final_state.get("route", "direct_chat")),
            tools_used=list(final_state.get("tools_used", [])),
            sources=list(final_state.get("sources", [])),
            search_used=bool(final_state.get("search_used", False)),
            search_method=str(final_state.get("search_method", "none")),
            search_notice=final_state.get("search_notice"),
            memory_used=bool(final_state.get("memory_used", False)),
            memory_action=final_state.get("memory_action"),
            life_action=final_state.get("life_action"),
            pending_confirmation=bool(final_state.get("pending_confirmation", False)),
        )
