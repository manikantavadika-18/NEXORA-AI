"""FastAPI backend server connecting the MANII AI desktop UI to existing modules.

Reuses:
- `app.config.Settings` / `load_settings()`
- `app.brain.ManiiBrain` (single shared instance, no duplicated API init)
- `app.voice.VoiceListener` & `app.voice.VoiceSpeaker`

Bound strictly to localhost (127.0.0.1) for security and optimized for
Windows laptops with 8 GB RAM (no extra frameworks or Node build tools).
"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import __version__
from app.agents import ManiiAgent
from app.automation import (
    AutomationEngine,
    AutomationStore,
    AutomationStoreError,
    classify_action_permission,
)
from app.brain import BrainError, ManiiBrain, MissingApiKeyError
from app.brain.gemini_client import MAX_INPUT_CHARS
from app.career import CareerManager, CareerStore, CareerStoreError, extract_resume_text
from app.config import PROJECT_ROOT, Settings, load_settings
from app.diagnostics import backup_all_databases, build_diagnostics_report
from app.memory import (
    MEMORY_CATEGORIES,
    MemoryManager,
    MemoryStore,
    MemoryStoreError,
    SensitiveMemoryError,
)
from app.study import StudyManager, StudyStore, StudyStoreError
from app.tasks import (
    DailyLifeManager,
    DailyLifeStore,
    EXPENSE_CATEGORIES,
    LifeStoreError,
    NOTE_CATEGORIES,
    REMINDER_RECURRENCES,
    ReminderNotifier,
    TASK_PRIORITIES,
)
from app.tools import ToolRegistry, search_web
from app.voice import (
    MicrophoneNotFoundError,
    MicrophonePermissionError,
    SpeechNetworkError,
    SpeechNotUnderstoodError,
    SpeechTimeoutError,
    VoiceError,
    VoiceListener,
    VoiceSpeaker,
)

logger = logging.getLogger(__name__)

FRONTEND_DIR = PROJECT_ROOT / "frontend"


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=MAX_INPUT_CHARS)
    speak: bool = False
    use_web_search: bool = False


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=300)
    max_results: int = Field(default=4, ge=1, le=8)


class MemoryCreateRequest(BaseModel):
    memory_content: str = Field(..., min_length=1, max_length=500)
    category: str | None = Field(default=None, max_length=60)


class MemoryUpdateRequest(BaseModel):
    memory_content: str = Field(..., min_length=1, max_length=500)
    category: str | None = Field(default=None, max_length=60)


class TaskRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    priority: str = Field(default="medium")
    due_date: str | None = None
    completed: bool | None = None


class ScheduleRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    schedule_date: str
    start_time: str
    end_time: str | None = None
    notes: str = Field(default="", max_length=500)


class ReminderRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=300)
    due_at: str
    recurrence: str = Field(default="none")
    active: bool | None = None


class NoteRequest(BaseModel):
    title: str = Field(default="", max_length=160)
    content: str = Field(..., min_length=1, max_length=4000)
    category: str = Field(default="General")


class ExpenseRequest(BaseModel):
    amount: float = Field(..., gt=0, le=10_000_000)
    category: str = Field(default="Other")
    expense_date: str | None = None
    description: str = Field(default="", max_length=300)


class StudyLessonRequest(BaseModel):
    subject: str
    topic: str
    difficulty: str = "Beginner"


class StudyTopicCompleteRequest(BaseModel):
    subject: str
    topic: str
    difficulty: str = "Beginner"
    status: str = "completed"


class StudyCodeProblemRequest(BaseModel):
    language: str = "Python"
    difficulty: str = "Beginner"
    topic: str = ""


class StudyCodeReviewRequest(BaseModel):
    language: str = "Python"
    code: str = Field(..., min_length=1, max_length=6000)
    mode: str = "explain"
    problem_title: str = "Practice Code"
    difficulty: str = "Beginner"


class StudyQuizGenRequest(BaseModel):
    subject: str
    topic: str = ""
    difficulty: str = "Beginner"
    num_questions: int = Field(default=4, ge=2, le=8)


class StudyQuizSubmitRequest(BaseModel):
    subject: str
    topic: str
    difficulty: str = "Beginner"
    questions: list[dict[str, Any]]
    selected_indices: list[int]


class StudyInterviewStartRequest(BaseModel):
    subject: str
    topic: str = ""
    total_questions: int = Field(default=3, ge=1, le=6)


class StudyInterviewAnswerRequest(BaseModel):
    session_id: str
    answer: str = Field(..., min_length=1, max_length=4000)


class StudyPlanRequest(BaseModel):
    subject: str
    topic: str = Field(..., min_length=1, max_length=200)
    plan_date: str | None = None
    goal: str = ""


class StudyPlanToggleRequest(BaseModel):
    completed: bool


class CareerGoalRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    target_role: str = ""
    preferred_companies: str = ""
    timeline: str = ""
    progress_pct: int = Field(default=0, ge=0, le=100)


class CareerSkillRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    category: str = "Technical"
    proficiency: int = Field(default=50, ge=0, le=100)
    target_level: str = "Intermediate"


class CareerSkillGapRequest(BaseModel):
    required_skills: str = Field(..., min_length=1, max_length=2000)
    target_role: str = "Software Engineer"


class CareerJobRequest(BaseModel):
    company: str = Field(..., min_length=1, max_length=120)
    job_title: str = Field(..., min_length=1, max_length=160)
    location: str = ""
    eligibility: str = ""
    required_skills: str = ""
    deadline: str | None = None
    status: str = "Interested"
    application_url: str = ""
    interview_date: str | None = None
    notes: str = ""


class CareerJobStatusRequest(BaseModel):
    status: str
    notes: str | None = None


class CareerJobSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=200)


class CareerResumeRequest(BaseModel):
    resume_text: str = Field(..., min_length=1, max_length=12000)
    target_role: str = "Software Engineer"
    mode: str = "review"
    job_description: str = ""


class CareerInterviewStartRequest(BaseModel):
    interview_type: str = "Technical"
    topic: str = "Python"
    company: str = ""
    total_questions: int = Field(default=3, ge=1, le=6)


class CareerInterviewAnswerRequest(BaseModel):
    session_id: str
    answer: str = Field(..., min_length=1, max_length=4000)


class CareerProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=140)
    github_url: str = ""
    description: str = ""
    technologies: str = ""
    status: str = "In Progress"
    deployment_url: str = ""
    skills_demonstrated: str = ""


class CareerMilestoneRequest(BaseModel):
    track: str = "Technical"
    title: str = Field(..., min_length=1, max_length=200)
    target_date: str | None = None
    notes: str = ""


class AutomationCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    automation_type: str = "scheduled"
    trigger_type: str = "daily"
    schedule_value: str = Field(default="09:00", max_length=80)
    action_config: dict[str, Any]
    enabled: bool = True


class AutomationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    trigger_type: str | None = None
    schedule_value: str | None = None
    action_config: dict[str, Any] | None = None
    enabled: bool | None = None


class AutomationToggleRequest(BaseModel):
    enabled: bool


class FileFolderRequest(BaseModel):
    folder: str = Field(default="", max_length=260)
    approved: bool = False


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_INPUT_CHARS)


class VoiceSettingsUpdate(BaseModel):
    voice_enabled: bool | None = None
    voice_rate: int | None = Field(default=None, ge=80, le=350)
    voice_language: str | None = Field(default=None, min_length=2, max_length=16)


class _AppState:
    """Thread-safe container holding shared backend services."""

    def __init__(
        self,
        settings: Settings,
        brain: ManiiBrain | None = None,
        listener: VoiceListener | None = None,
        speaker: VoiceSpeaker | None = None,
        memory_manager: MemoryManager | None = None,
        life_manager: DailyLifeManager | None = None,
        study_manager: StudyManager | None = None,
        career_manager: CareerManager | None = None,
        automation_engine: AutomationEngine | None = None,
    ) -> None:
        self.settings = settings
        self.brain = brain
        self.ai_error: str | None = None
        self.brain_lock = threading.Lock()
        self.listen_lock = threading.Lock()
        self.speak_lock = threading.Lock()
        self.voice_state_lock = threading.Lock()
        self.voice_state: str = "idle"
        self.voice_detail: str = "Ready to assist"
        self.recent_conversations_lock = threading.Lock()
        self.recent_conversations: list[dict[str, str]] = []

        self.tts_enabled = settings.voice_enabled
        self.voice_rate = settings.voice_rate
        self.voice_language = settings.voice_language
        self.search_fn = search_web
        self.tool_registry = ToolRegistry()

        self.memory_error: str | None = None
        if memory_manager is not None:
            self.memory_manager: MemoryManager | None = memory_manager
        else:
            try:
                self.memory_manager = MemoryManager(MemoryStore(settings.memory_db_path))
            except MemoryStoreError as exc:
                self.memory_manager = None
                self.memory_error = str(exc)

        self.life_error: str | None = None
        self.reminder_notifier: ReminderNotifier | None = None
        if life_manager is not None:
            self.life_manager: DailyLifeManager | None = life_manager
            self.reminder_notifier = ReminderNotifier(life_manager.store)
        else:
            try:
                life_store = DailyLifeStore(settings.life_db_path)
                self.life_manager = DailyLifeManager(life_store)
                self.reminder_notifier = ReminderNotifier(life_store)
            except LifeStoreError as exc:
                self.life_manager = None
                self.life_error = str(exc)

        self.study_error: str | None = None
        if study_manager is not None:
            self.study_manager: StudyManager | None = study_manager
        else:
            try:
                self.study_manager = StudyManager(
                    StudyStore(settings.study_db_path),
                    brain=self.brain,
                    memory_manager=self.memory_manager,
                )
            except StudyStoreError as exc:
                self.study_manager = None
                self.study_error = str(exc)

        self.career_error: str | None = None
        if career_manager is not None:
            self.career_manager: CareerManager | None = career_manager
        else:
            try:
                self.career_manager = CareerManager(
                    CareerStore(settings.study_db_path),
                    brain=self.brain,
                    memory_manager=self.memory_manager,
                    search_fn=self.search_fn,
                )
            except CareerStoreError as exc:
                self.career_manager = None
                self.career_error = str(exc)

        self.automation_error: str | None = None
        print(
    f"[DB PATH DEBUG] LIFE_DB_PATH={settings.life_db_path} | "
    f"Environment={__import__('os').getenv('LIFE_DB_PATH', 'NOT SET')}"
)
        if automation_engine is not None:
            self.automation_engine: AutomationEngine | None = automation_engine
        else:
            try:
                auto_store = AutomationStore(
                    settings.life_db_path,
                    timezone_name=settings.app_timezone,
                )
                self.automation_engine = AutomationEngine(
                    auto_store,
                    life_store=self.life_manager.store if self.life_manager is not None else None,
                    study_store=self.study_manager.store if self.study_manager is not None else None,
                    career_store=self.career_manager.store if self.career_manager is not None else None,
                )
            except AutomationStoreError as exc:
                self.automation_engine = None
                self.automation_error = str(exc)

        self.agent = ManiiAgent(
            brain=self.brain,
            memory_manager=self.memory_manager,
            life_manager=self.life_manager,
            study_manager=self.study_manager,
            career_manager=self.career_manager,
            automation_engine=self.automation_engine,
            tool_registry=self.tool_registry,
            search_fn=self.search_fn,
        )

        self.listener = listener or VoiceListener(
            language=settings.voice_language,
            listen_timeout=settings.voice_listen_timeout,
            phrase_time_limit=settings.voice_phrase_time_limit,
        )
        self.speaker = speaker or VoiceSpeaker(
            rate=settings.voice_rate,
            volume=settings.voice_volume,
            enabled=settings.voice_enabled,
        )

    def set_voice_state(self, state: str, detail: str) -> None:
        with self.voice_state_lock:
            self.voice_state = state
            self.voice_detail = detail

    def get_voice_state(self) -> dict[str, str]:
        with self.voice_state_lock:
            return {"state": self.voice_state, "detail": self.voice_detail}

    def record_conversation(self, role: str, text: str, *, route: str = "direct_chat", source: str = "text") -> None:
        tz = ZoneInfo(self.settings.app_timezone or "Asia/Kolkata")
        stamp = datetime.now(tz).strftime("%H:%M")
        entry = {
            "role": role,
            "text": (text or "").strip()[:260],
            "timestamp": stamp,
            "route": route,
            "source": source,
        }
        with self.recent_conversations_lock:
            self.recent_conversations.append(entry)
            if len(self.recent_conversations) > 16:
                self.recent_conversations = self.recent_conversations[-16:]

    def get_recent_conversations(self, limit: int = 8) -> list[dict[str, str]]:
        with self.recent_conversations_lock:
            return list(reversed(self.recent_conversations[-limit:]))

    def clear_recent_conversations(self) -> None:
        with self.recent_conversations_lock:
            self.recent_conversations.clear()


def _speak_with_com_guard(speaker: VoiceSpeaker, text: str) -> bool:
    """Speak safely from a FastAPI worker thread on Windows (COM init/cleanup)."""
    com_initialized = False
    try:
        try:
            import pythoncom  # type: ignore[import-untyped]

            pythoncom.CoInitialize()
            com_initialized = True
        except Exception:
            pass
        return speaker.speak(text)
    finally:
        if com_initialized:
            try:
                import pythoncom  # type: ignore[import-untyped]

                pythoncom.CoUninitialize()
            except Exception:
                pass


def _start_speech_async(state: _AppState, text: str) -> bool:
    """Speak `text` in a single daemon thread so UI responses stay instant."""
    if not state.tts_enabled or not state.speaker.enabled:
        return False

    def _runner() -> None:
        if not state.speak_lock.acquire(blocking=False):
            return
        try:
            state.set_voice_state("speaking", "Speaking reply...")
            _speak_with_com_guard(state.speaker, text)
        finally:
            state.speak_lock.release()
            # Only return to idle if not currently listening/thinking.
            if state.get_voice_state()["state"] == "speaking":
                state.set_voice_state("idle", "Ready to assist")

    threading.Thread(target=_runner, daemon=True, name="manii-tts").start()
    return True


def create_app(
    settings: Settings | None = None,
    brain: ManiiBrain | None = None,
    listener: VoiceListener | None = None,
    speaker: VoiceSpeaker | None = None,
    memory_manager: MemoryManager | None = None,
    life_manager: DailyLifeManager | None = None,
    study_manager: StudyManager | None = None,
    career_manager: CareerManager | None = None,
    automation_engine: AutomationEngine | None = None,
    frontend_dir: Path | None = None,
) -> FastAPI:
    """Create the FastAPI app (supports dependency injection for clean tests)."""
    resolved_settings = settings or load_settings()
    resolved_frontend = frontend_dir or FRONTEND_DIR
    owns_brain = brain is None

    state = _AppState(
        settings=resolved_settings,
        brain=brain,
        listener=listener,
        speaker=speaker,
        memory_manager=memory_manager,
        life_manager=life_manager,
        study_manager=study_manager,
        career_manager=career_manager,
        automation_engine=automation_engine,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if state.brain is None:
            try:
                state.brain = ManiiBrain(state.settings)
                state.ai_error = None
            except MissingApiKeyError as exc:
                state.brain = None
                state.ai_error = str(exc)
        state.agent.brain = state.brain
        if state.study_manager is not None:
            state.study_manager.brain = state.brain
        if state.career_manager is not None:
            state.career_manager.brain = state.brain
        if state.reminder_notifier is not None:
            state.reminder_notifier.start()
        if state.automation_engine is not None:
            state.automation_engine.start()
        try:
            yield
        finally:
            if state.automation_engine is not None:
                state.automation_engine.stop()
            if state.reminder_notifier is not None:
                state.reminder_notifier.stop()
            if owns_brain and state.brain is not None:
                state.brain.close()

    app = FastAPI(
        title="NEXORA AI – Your Intelligent AI Companion",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.manii = state

    @app.middleware("http")
    async def add_security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none';",
        )
        path = request.url.path
        if path == "/" or path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    if resolved_frontend.exists():
        app.mount(
            "/static",
            StaticFiles(directory=str(resolved_frontend)),
            name="static",
        )

    @app.get("/", include_in_schema=False)
    def serve_index():
        index_file = resolved_frontend / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Frontend UI files not found.")
        return FileResponse(str(index_file))

    @app.get("/api/status")
    def get_status() -> dict[str, Any]:
        summary = state.settings.safe_summary()
        # Never re-probe microphone or TTS hardware while actively listening/speaking.
        if state.listen_lock.locked():
            mic_ok, mic_msg = True, "Microphone active (currently listening)."
        else:
            mic_ok, mic_msg = state.listener.check_microphone()

        if state.speak_lock.locked() or state.speaker.is_speaking:
            tts_ok, tts_msg = True, "Speaker TTS active (currently speaking)."
        else:
            tts_ok, tts_msg = state.speaker.check_available()

        turns_used = state.brain.turn_count if state.brain is not None else 0
        if state.memory_manager is not None:
            mem_ok, mem_msg = state.memory_manager.store.check_health()
            try:
                mem_count = state.memory_manager.store.count_memories()
            except MemoryStoreError:
                mem_count = 0
        else:
            mem_ok, mem_msg, mem_count = False, state.memory_error or "Memory unavailable.", 0

        if state.life_manager is not None:
            life_ok, life_msg = state.life_manager.store.check_health()
            try:
                pending_tasks_count = len(state.life_manager.store.list_tasks(status="pending"))
                active_reminders_count = len(state.life_manager.store.list_reminders(active_only=True))
            except LifeStoreError:
                pending_tasks_count, active_reminders_count = 0, 0
        else:
            life_ok, life_msg = False, state.life_error or "Daily Life DB unavailable."
            pending_tasks_count, active_reminders_count = 0, 0

        if state.study_manager is not None:
            study_ok, study_msg = state.study_manager.store.check_health()
        else:
            study_ok, study_msg = False, state.study_error or "Study DB unavailable."

        if state.career_manager is not None:
            career_ok, career_msg = state.career_manager.store.check_health()
            try:
                career_readiness = state.career_manager.store.get_dashboard_overview()["readiness_pct"]
            except CareerStoreError:
                career_readiness = 0
        else:
            career_ok, career_msg, career_readiness = False, state.career_error or "Career DB unavailable.", 0

        if state.automation_engine is not None:
            auto_ok, auto_msg = state.automation_engine.store.check_health()
            try:
                auto_active = sum(
                    1 for j in state.automation_engine.store.list_automations() if j["enabled"]
                )
            except AutomationStoreError:
                auto_active = 0
        else:
            auto_ok, auto_msg, auto_active = False, state.automation_error or "Automation unavailable.", 0

        return {
            "assistant_name": summary["assistant_name"],
            "version": __version__,
            "phase": "Phase 9 + Advanced Dashboard",
            "ai_ready": state.brain is not None,
            "ai_error": state.ai_error,
            "api_key_status": summary["gemini_api_key"],
            "model": summary["gemini_model"],
            "temperature": summary["gemini_temperature"],
            "max_output_tokens": summary["gemini_max_output_tokens"],
            "max_history_turns": summary["gemini_max_history_turns"],
            "turns_used": turns_used,
            "mic_ready": mic_ok,
            "mic_message": mic_msg,
            "tts_ready": tts_ok,
            "tts_message": tts_msg,
            "voice_enabled": state.tts_enabled,
            "voice_language": state.voice_language,
            "voice_rate": state.voice_rate,
            "voice_volume": state.speaker.volume,
            "web_search_ready": True,
            "memory_ready": mem_ok,
            "memory_message": mem_msg,
            "memory_count": mem_count,
            "life_ready": life_ok,
            "life_message": life_msg,
            "pending_tasks_count": pending_tasks_count,
            "active_reminders_count": active_reminders_count,
            "study_ready": study_ok,
            "study_message": study_msg,
            "career_ready": career_ok,
            "career_message": career_msg,
            "career_readiness_pct": career_readiness,
            "automation_ready": auto_ok,
            "automation_message": auto_msg,
            "automation_count": auto_active,
            "timezone": state.settings.app_timezone,
            "agent_ready": True,
            "tools": state.tool_registry.list_tools(),
            "voice_state": state.get_voice_state(),
        }

    @app.get("/api/tools")
    def get_tools() -> dict[str, Any]:
        return {"tools": state.tool_registry.list_tools()}

    @app.get("/api/voice/state")
    def get_voice_state() -> dict[str, str]:
        return state.get_voice_state()

    @app.post("/api/chat")
    def post_chat(payload: ChatRequest) -> dict[str, Any]:
        cleaned = payload.message.strip()
        if not cleaned:
            raise HTTPException(status_code=400, detail="Please enter a non-empty message.")

        # Keep test-injected search_fn and brain synced cleanly with the LangGraph agent.
        state.agent.brain = state.brain
        state.agent.search_fn = state.search_fn

        state.set_voice_state("thinking", "Thinking…")
        try:
            with state.brain_lock:
                agent_res = state.agent.run(
                    cleaned,
                    use_web_search=payload.use_web_search,
                )
                turns = state.brain.turn_count if state.brain is not None else 0
        except ValueError as exc:
            state.set_voice_state("idle", "Ready to assist")
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except BrainError as exc:
            state.set_voice_state("error", "AI connection error")
            raise HTTPException(status_code=502, detail=str(exc)) from None

        if state.brain is None and agent_res.route in ("direct_chat", "web_search"):
            state.set_voice_state("idle", "Ready to assist")
            raise HTTPException(
                status_code=503,
                detail=state.ai_error
                or "GEMINI_API_KEY is not configured yet. Update .env and restart.",
            )

        speech_queued = False
        if payload.speak:
            speech_queued = _start_speech_async(state, agent_res.reply)
        if not speech_queued:
            state.set_voice_state("idle", "Ready to assist")

        mem_count = 0
        if state.memory_manager is not None:
            try:
                mem_count = state.memory_manager.store.count_memories()
            except MemoryStoreError:
                pass

        state.record_conversation("user", cleaned, route=agent_res.route, source="voice" if payload.speak else "text")
        state.record_conversation("assistant", agent_res.reply, route=agent_res.route, source="voice" if payload.speak else "text")

        return {
            "reply": agent_res.reply,
            "turns_used": turns,
            "model": state.settings.gemini_model,
            "speech_queued": speech_queued,
            "sources": agent_res.sources,
            "search_used": agent_res.search_used,
            "search_method": agent_res.search_method,
            "search_notice": agent_res.search_notice,
            "memory_action": agent_res.memory_action,
            "memory_used": agent_res.memory_used,
            "memory_count": mem_count,
            "life_action": agent_res.life_action,
            "pending_confirmation": agent_res.pending_confirmation,
            "route": agent_res.route,
            "tools_used": agent_res.tools_used,
        }

    # ---------- Phase 5: Daily Life Manager REST Endpoints ----------
    def _require_life_store() -> DailyLifeStore:
        if state.life_manager is None:
            raise HTTPException(
                status_code=503,
                detail=state.life_error or "Daily Life SQLite database is unavailable.",
            )
        return state.life_manager.store

    @app.get("/api/tasks")
    def api_list_tasks(status: str = "all") -> dict[str, Any]:
        store = _require_life_store()
        try:
            items = store.list_tasks(status=status)
            return {
                "priorities": list(TASK_PRIORITIES),
                "tasks": [t.to_dict() for t in items],
            }
        except LifeStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from None

    @app.post("/api/tasks")
    def api_create_task(payload: TaskRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.add_task(
                title=payload.title,
                priority=payload.priority,
                due_date=payload.due_date,
            )
            return {"task": rec.to_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except LifeStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from None

    @app.put("/api/tasks/{task_id}")
    def api_update_task(task_id: int, payload: TaskRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.update_task(
                task_id,
                title=payload.title,
                priority=payload.priority,
                due_date=payload.due_date,
                completed=payload.completed,
            )
            return {"task": rec.to_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except LifeStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from None

    @app.delete("/api/tasks/{task_id}")
    def api_delete_task(task_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        store = _require_life_store()
        if not store.delete_task(task_id):
            raise HTTPException(status_code=404, detail=f"Task #{task_id} not found.")
        return {"deleted": True, "id": task_id}

    @app.get("/api/schedules")
    def api_list_schedules(schedule_date: str | None = None) -> dict[str, Any]:
        store = _require_life_store()
        try:
            items = store.list_schedules(schedule_date=schedule_date)
            return {"schedules": [s.to_dict() for s in items]}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/schedules")
    def api_create_schedule(payload: ScheduleRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.add_schedule(
                title=payload.title,
                schedule_date=payload.schedule_date,
                start_time=payload.start_time,
                end_time=payload.end_time,
                notes=payload.notes,
            )
            return {"schedule": rec.to_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/schedules/{schedule_id}")
    def api_update_schedule(schedule_id: int, payload: ScheduleRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.update_schedule(
                schedule_id,
                title=payload.title,
                schedule_date=payload.schedule_date,
                start_time=payload.start_time,
                end_time=payload.end_time,
                notes=payload.notes,
            )
            return {"schedule": rec.to_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.delete("/api/schedules/{schedule_id}")
    def api_delete_schedule(schedule_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        store = _require_life_store()
        if not store.delete_schedule(schedule_id):
            raise HTTPException(status_code=404, detail=f"Schedule #{schedule_id} not found.")
        return {"deleted": True, "id": schedule_id}

    @app.get("/api/reminders")
    def api_list_reminders(active_only: bool = False) -> dict[str, Any]:
        store = _require_life_store()
        items = store.list_reminders(active_only=active_only)
        return {
            "recurrences": list(REMINDER_RECURRENCES),
            "reminders": [r.to_dict() for r in items],
        }

    @app.get("/api/reminders/notifications")
    def api_reminder_notifications() -> dict[str, Any]:
        if state.reminder_notifier is None:
            return {"notifications": []}
        state.reminder_notifier.check_now()
        notes = state.reminder_notifier.pop_notifications()
        if notes and state.tts_enabled:
            for item in notes:
                _start_speech_async(state, f"Reminder: {item['message']}")
        return {"notifications": notes}

    @app.post("/api/reminders")
    def api_create_reminder(payload: ReminderRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.add_reminder(
                message=payload.message,
                due_at=payload.due_at,
                recurrence=payload.recurrence,
            )
            return {"reminder": rec.to_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/reminders/{reminder_id}")
    def api_update_reminder(reminder_id: int, payload: ReminderRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.update_reminder(
                reminder_id,
                message=payload.message,
                due_at=payload.due_at,
                recurrence=payload.recurrence,
                active=payload.active,
            )
            return {"reminder": rec.to_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.delete("/api/reminders/{reminder_id}")
    def api_delete_reminder(reminder_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        store = _require_life_store()
        if not store.delete_reminder(reminder_id):
            raise HTTPException(status_code=404, detail=f"Reminder #{reminder_id} not found.")
        return {"deleted": True, "id": reminder_id}

    @app.get("/api/notes")
    def api_list_notes(q: str | None = None, category: str | None = None) -> dict[str, Any]:
        store = _require_life_store()
        items = store.list_notes(query=q, category=category)
        return {
            "categories": list(NOTE_CATEGORIES),
            "notes": [n.to_dict() for n in items],
        }

    @app.post("/api/notes")
    def api_create_note(payload: NoteRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.add_note(
                title=payload.title,
                content=payload.content,
                category=payload.category,
            )
            return {"note": rec.to_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/notes/{note_id}")
    def api_update_note(note_id: int, payload: NoteRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.update_note(
                note_id,
                title=payload.title or None,
                content=payload.content,
                category=payload.category,
            )
            return {"note": rec.to_dict()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.delete("/api/notes/{note_id}")
    def api_delete_note(note_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        store = _require_life_store()
        if not store.delete_note(note_id):
            raise HTTPException(status_code=404, detail=f"Note #{note_id} not found.")
        return {"deleted": True, "id": note_id}

    @app.get("/api/expenses")
    def api_list_expenses(month: str | None = None) -> dict[str, Any]:
        store = _require_life_store()
        items = store.list_expenses(month=month)
        totals = store.get_expense_totals()
        return {
            "categories": list(EXPENSE_CATEGORIES),
            "totals": totals,
            "expenses": [e.to_dict() for e in items],
        }

    @app.post("/api/expenses")
    def api_create_expense(payload: ExpenseRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.add_expense(
                amount=payload.amount,
                category=payload.category,
                expense_date=payload.expense_date,
                description=payload.description,
            )
            return {"expense": rec.to_dict(), "totals": store.get_expense_totals()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/expenses/{expense_id}")
    def api_update_expense(expense_id: int, payload: ExpenseRequest) -> dict[str, Any]:
        store = _require_life_store()
        try:
            rec = store.update_expense(
                expense_id,
                amount=payload.amount,
                category=payload.category,
                expense_date=payload.expense_date,
                description=payload.description,
            )
            return {"expense": rec.to_dict(), "totals": store.get_expense_totals()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.delete("/api/expenses/{expense_id}")
    def api_delete_expense(expense_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        store = _require_life_store()
        if not store.delete_expense(expense_id):
            raise HTTPException(status_code=404, detail=f"Expense #{expense_id} not found.")
        return {"deleted": True, "id": expense_id, "totals": store.get_expense_totals()}

    @app.get("/api/summary")
    def api_daily_summary(target_date: str | None = None) -> dict[str, Any]:
        store = _require_life_store()
        try:
            return store.build_daily_summary(target_date=target_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    # ---------- Phase 6: Study & Learning Assistant REST Endpoints ----------
    def _require_study() -> StudyManager:
        if state.study_manager is None:
            raise HTTPException(status_code=503, detail=state.study_error or "Study Assistant unavailable.")
        state.study_manager.brain = state.brain
        return state.study_manager

    @app.get("/api/study/overview")
    def api_study_overview() -> dict[str, Any]:
        mgr = _require_study()
        return mgr.store.get_progress_overview()

    @app.post("/api/study/lesson")
    def api_study_lesson(payload: StudyLessonRequest) -> dict[str, Any]:
        mgr = _require_study()
        try:
            with state.brain_lock:
                return mgr.teach_topic(payload.subject, payload.topic, payload.difficulty)
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/study/topic/complete")
    def api_study_complete_topic(payload: StudyTopicCompleteRequest) -> dict[str, Any]:
        mgr = _require_study()
        return mgr.store.set_topic_progress(
            payload.subject,
            payload.topic,
            payload.difficulty,
            status=payload.status,
        )

    @app.post("/api/study/code/problem")
    def api_study_code_problem(payload: StudyCodeProblemRequest) -> dict[str, Any]:
        mgr = _require_study()
        try:
            with state.brain_lock:
                return mgr.generate_coding_problem(payload.language, payload.difficulty, payload.topic)
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/study/code/review")
    def api_study_code_review(payload: StudyCodeReviewRequest) -> dict[str, Any]:
        mgr = _require_study()
        try:
            with state.brain_lock:
                return mgr.review_code(
                    language=payload.language,
                    code=payload.code,
                    mode=payload.mode,
                    problem_title=payload.problem_title,
                    difficulty=payload.difficulty,
                )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/study/quiz/generate")
    def api_study_quiz_generate(payload: StudyQuizGenRequest) -> dict[str, Any]:
        mgr = _require_study()
        try:
            with state.brain_lock:
                return mgr.generate_quiz(
                    payload.subject,
                    topic=payload.topic,
                    difficulty=payload.difficulty,
                    num_questions=payload.num_questions,
                )
        except (ValueError, BrainError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/study/quiz/submit")
    def api_study_quiz_submit(payload: StudyQuizSubmitRequest) -> dict[str, Any]:
        mgr = _require_study()
        return mgr.grade_quiz(
            subject=payload.subject,
            topic=payload.topic,
            difficulty=payload.difficulty,
            questions=payload.questions,
            selected_indices=payload.selected_indices,
        )

    @app.post("/api/study/interview/start")
    def api_study_interview_start(payload: StudyInterviewStartRequest) -> dict[str, Any]:
        mgr = _require_study()
        try:
            with state.brain_lock:
                return mgr.start_interview(payload.subject, payload.topic, payload.total_questions)
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/study/interview/answer")
    def api_study_interview_answer(payload: StudyInterviewAnswerRequest) -> dict[str, Any]:
        mgr = _require_study()
        try:
            with state.brain_lock:
                return mgr.answer_interview(payload.session_id, payload.answer)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.get("/api/study/plans")
    def api_study_plans() -> dict[str, Any]:
        mgr = _require_study()
        return {"plans": mgr.store.list_study_plans()}

    @app.post("/api/study/plans")
    def api_study_plan_create(payload: StudyPlanRequest) -> dict[str, Any]:
        mgr = _require_study()
        try:
            return {"plan": mgr.store.add_study_plan(payload.subject, payload.topic, payload.plan_date, payload.goal)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/study/plans/{plan_id}")
    def api_study_plan_update(plan_id: int, payload: StudyPlanToggleRequest) -> dict[str, Any]:
        mgr = _require_study()
        try:
            return {"plan": mgr.store.update_study_plan(plan_id, payload.completed)}
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

    @app.delete("/api/study/plans/{plan_id}")
    def api_study_plan_delete(plan_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        mgr = _require_study()
        if not mgr.store.delete_study_plan(plan_id):
            raise HTTPException(status_code=404, detail=f"Study plan #{plan_id} not found.")
        return {"deleted": True, "id": plan_id}

    @app.post("/api/study/plans/revision")
    def api_study_generate_revision() -> dict[str, Any]:
        mgr = _require_study()
        return {"created": mgr.store.generate_revision_schedule()}

    # ---------- Phase 7: Career & Placement Assistant REST Endpoints ----------
    def _require_career() -> CareerManager:
        if state.career_manager is None:
            raise HTTPException(status_code=503, detail=state.career_error or "Career Assistant unavailable.")
        state.career_manager.brain = state.brain
        state.career_manager.search_fn = state.search_fn
        return state.career_manager

    @app.get("/api/career/overview")
    def api_career_overview() -> dict[str, Any]:
        return _require_career().store.get_dashboard_overview()

    @app.post("/api/career/goals")
    def api_career_add_goal(payload: CareerGoalRequest) -> dict[str, Any]:
        try:
            return {"goal": _require_career().store.add_goal(payload.title, payload.target_role, payload.preferred_companies, payload.timeline, payload.progress_pct)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/career/goals/{goal_id}")
    def api_career_update_goal(goal_id: int, payload: CareerGoalRequest) -> dict[str, Any]:
        try:
            return {"goal": _require_career().store.update_goal(goal_id, title=payload.title, target_role=payload.target_role, preferred_companies=payload.preferred_companies, timeline=payload.timeline, progress_pct=payload.progress_pct)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.delete("/api/career/goals/{goal_id}")
    def api_career_delete_goal(goal_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        if not _require_career().store.delete_goal(goal_id):
            raise HTTPException(status_code=404, detail=f"Goal #{goal_id} not found.")
        return {"deleted": True, "id": goal_id}

    @app.post("/api/career/skills")
    def api_career_upsert_skill(payload: CareerSkillRequest) -> dict[str, Any]:
        try:
            return {"skill": _require_career().store.upsert_skill(payload.name, payload.category, payload.proficiency, payload.target_level)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.delete("/api/career/skills/{skill_id}")
    def api_career_delete_skill(skill_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        if not _require_career().store.delete_skill(skill_id):
            raise HTTPException(status_code=404, detail=f"Skill #{skill_id} not found.")
        return {"deleted": True, "id": skill_id}

    @app.post("/api/career/skill-gap")
    def api_career_skill_gap(payload: CareerSkillGapRequest) -> dict[str, Any]:
        mgr = _require_career()
        try:
            with state.brain_lock:
                return mgr.analyze_and_advise_skill_gap(payload.required_skills, payload.target_role)
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/career/jobs")
    def api_career_add_job(payload: CareerJobRequest) -> dict[str, Any]:
        try:
            return {"job": _require_career().store.add_job(
                payload.company, payload.job_title, location=payload.location,
                eligibility=payload.eligibility, required_skills=payload.required_skills,
                deadline=payload.deadline, status=payload.status,
                application_url=payload.application_url, interview_date=payload.interview_date, notes=payload.notes,
            )}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/career/jobs/{job_id}")
    def api_career_update_job(job_id: int, payload: CareerJobStatusRequest) -> dict[str, Any]:
        try:
            return {"job": _require_career().store.update_job_status(job_id, payload.status, payload.notes)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.delete("/api/career/jobs/{job_id}")
    def api_career_delete_job(job_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        if not _require_career().store.delete_job(job_id):
            raise HTTPException(status_code=404, detail=f"Job #{job_id} not found.")
        return {"deleted": True, "id": job_id}

    @app.post("/api/career/jobs/search")
    def api_career_job_search(payload: CareerJobSearchRequest) -> dict[str, Any]:
        try:
            return _require_career().find_opportunities(payload.query)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/career/resume/assist")
    def api_career_resume_assist(payload: CareerResumeRequest) -> dict[str, Any]:
        mgr = _require_career()
        try:
            with state.brain_lock:
                return mgr.assist_resume(
                    payload.resume_text,
                    target_role=payload.target_role,
                    mode=payload.mode,
                    job_description=payload.job_description,
                )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/career/resume/upload")
    async def api_career_resume_upload(
        file: UploadFile = File(...),
        target_role: str = Form("Software Engineer"),
        mode: str = Form("review"),
    ) -> dict[str, Any]:
        mgr = _require_career()
        max_bytes = 5 * 1024 * 1024  # 5 MB safety limit
        raw = await file.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail="Resume file is too large (maximum allowed size is 5 MB).",
            )
        try:
            extracted = extract_resume_text(file.filename or "resume.txt", raw)
            with state.brain_lock:
                return mgr.assist_resume(extracted, target_role=target_role, mode=mode, filename=file.filename or "resume.txt")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/career/interview/start")
    def api_career_interview_start(payload: CareerInterviewStartRequest) -> dict[str, Any]:
        mgr = _require_career()
        try:
            with state.brain_lock:
                return mgr.start_interview(payload.interview_type, payload.topic, payload.company, payload.total_questions)
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/career/interview/answer")
    def api_career_interview_answer(payload: CareerInterviewAnswerRequest) -> dict[str, Any]:
        mgr = _require_career()
        try:
            with state.brain_lock:
                return mgr.answer_interview(payload.session_id, payload.answer)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.post("/api/career/projects")
    def api_career_add_project(payload: CareerProjectRequest) -> dict[str, Any]:
        try:
            return {"project": _require_career().store.add_project(
                payload.name, github_url=payload.github_url, description=payload.description,
                technologies=payload.technologies, status=payload.status,
                deployment_url=payload.deployment_url, skills_demonstrated=payload.skills_demonstrated,
            )}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/career/projects/{project_id}/improve")
    def api_career_improve_project(project_id: int, mode: str = "description") -> dict[str, Any]:
        mgr = _require_career()
        try:
            with state.brain_lock:
                return mgr.improve_project(project_id, mode=mode)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except BrainError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.delete("/api/career/projects/{project_id}")
    def api_career_delete_project(project_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        if not _require_career().store.delete_project(project_id):
            raise HTTPException(status_code=404, detail=f"Project #{project_id} not found.")
        return {"deleted": True, "id": project_id}

    @app.post("/api/career/milestones")
    def api_career_add_milestone(payload: CareerMilestoneRequest) -> dict[str, Any]:
        try:
            return {"milestone": _require_career().store.add_milestone(payload.track, payload.title, payload.target_date, payload.notes)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/career/milestones/{milestone_id}")
    def api_career_toggle_milestone(milestone_id: int, payload: StudyPlanToggleRequest) -> dict[str, Any]:
        try:
            return {"milestone": _require_career().store.toggle_milestone(milestone_id, payload.completed)}
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

    @app.delete("/api/career/milestones/{milestone_id}")
    def api_career_delete_milestone(milestone_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        if not _require_career().store.delete_milestone(milestone_id):
            raise HTTPException(status_code=404, detail=f"Milestone #{milestone_id} not found.")
        return {"deleted": True, "id": milestone_id}

    # ---------- Phase 9: Advanced Dashboard & Global Search ----------
    @app.get("/api/dashboard/overview")
    def api_dashboard_overview() -> dict[str, Any]:
        tz_name = state.settings.app_timezone or "Asia/Kolkata"
        try:
            now_dt = datetime.now(ZoneInfo(tz_name))
        except Exception:
            now_dt = datetime.now()
        today_iso = now_dt.strftime("%Y-%m-%d")

        # Tasks, Schedules, Reminders, Notes, Expenses (REAL SQLite data)
        tasks_data: dict[str, Any] = {
            "available": False, "total": 0, "completed": 0, "pending": 0, "due_today": [], "recent": []
        }
        reminders_data: dict[str, Any] = {"available": False, "active_count": 0, "upcoming": []}
        expenses_data: dict[str, Any] = {"available": False, "daily_total": 0.0, "monthly_total": 0.0}
        notes_count = 0
        schedules_today_count = 0

        if state.life_manager is not None:
            ls = state.life_manager.store
            try:
                all_tasks = [t.to_dict() for t in ls.list_tasks(status="all")]
                completed_tasks = [t for t in all_tasks if t["completed"]]
                pending_tasks = [t for t in all_tasks if not t["completed"]]
                due_today = [t for t in pending_tasks if t.get("due_date") == today_iso]
                tasks_data = {
                    "available": True,
                    "total": len(all_tasks),
                    "completed": len(completed_tasks),
                    "pending": len(pending_tasks),
                    "due_today": due_today[:6],
                    "pending_preview": pending_tasks[:5],
                    "recent": all_tasks[:5],
                }
                active_rems = [r.to_dict() for r in ls.list_reminders(active_only=True)]
                reminders_data = {
                    "available": True,
                    "active_count": len(active_rems),
                    "upcoming": active_rems[:5],
                }
                notes_count = len(ls.list_notes())
                schedules_today_count = len(ls.list_schedules(schedule_date=today_iso))
                totals = ls.get_expense_totals()
                expenses_data = {
                    "available": True,
                    "daily_total": float(totals.get("daily_total", 0.0)),
                    "monthly_total": float(totals.get("monthly_total", 0.0)),
                }
            except LifeStoreError:
                pass

        # Personal Memory count (REAL SQLite data)
        memories_count = 0
        memory_available = False
        if state.memory_manager is not None:
            try:
                memories_count = state.memory_manager.store.count_memories()
                memory_available = True
            except MemoryStoreError:
                pass

        # Study progress (REAL SQLite data — explicitly notes hours are not tracked)
        study_data: dict[str, Any] = {
            "available": False,
            "overall_progress_pct": 0,
            "topics_completed": 0,
            "total_topics": 0,
            "quiz_count": 0,
            "avg_quiz_pct": 0,
            "streak_days": 0,
            "sessions_7d": 0,
            "hours_tracked": False,
            "weekly_activity": [],
            "recent_activity": [],
        }
        if state.study_manager is not None:
            try:
                ov = state.study_manager.store.get_progress_overview()
                weekly = ov.get("weekly_activity", [])
                study_data = {
                    "available": True,
                    "overall_progress_pct": ov.get("overall_progress_pct", 0),
                    "topics_completed": ov.get("topics_completed", 0),
                    "total_topics": ov.get("total_topics", 0),
                    "quiz_count": ov.get("quiz_count", 0),
                    "avg_quiz_pct": ov.get("avg_quiz_pct", 0),
                    "streak_days": ov.get("streak_days", 0),
                    "sessions_7d": sum(int(w.get("count", 0)) for w in weekly),
                    "hours_tracked": False,
                    "weekly_activity": weekly,
                    "recent_activity": ov.get("recent_activity", [])[:6],
                }
            except StudyStoreError:
                pass

        # Career preparation progress (REAL SQLite data)
        career_data: dict[str, Any] = {
            "available": False,
            "readiness_pct": 0,
            "avg_skill_pct": 0,
            "jobs_count": 0,
            "projects_count": 0,
            "goals_count": 0,
            "upcoming_deadlines": [],
        }
        if state.career_manager is not None:
            try:
                cov = state.career_manager.store.get_dashboard_overview()
                career_data = {
                    "available": True,
                    "readiness_pct": cov.get("readiness_pct", 0),
                    "avg_skill_pct": cov.get("avg_skill_pct", 0),
                    "jobs_count": len(cov.get("jobs", [])),
                    "projects_count": len(cov.get("projects", [])),
                    "goals_count": len(cov.get("goals", [])),
                    "upcoming_deadlines": cov.get("upcoming_deadlines", [])[:4],
                }
            except CareerStoreError:
                pass

        # Automation status & history (REAL SQLite data)
        automation_data: dict[str, Any] = {
            "available": False,
            "timezone": tz_name,
            "active_count": 0,
            "total_count": 0,
            "success_count": 0,
            "failure_count": 0,
            "active_jobs": [],
            "recent_logs": [],
        }
        if state.automation_engine is not None:
            try:
                jobs = state.automation_engine.store.list_automations()
                logs = state.automation_engine.store.list_logs(limit=25)
                automation_data = {
                    "available": True,
                    "timezone": state.automation_engine.store.timezone_name,
                    "active_count": sum(1 for j in jobs if j["enabled"]),
                    "total_count": len(jobs),
                    "success_count": sum(1 for lg in logs if lg["status"] in ("success", "preview")),
                    "failure_count": sum(1 for lg in logs if lg["status"] in ("failed", "blocked")),
                    "active_jobs": [j for j in jobs if j["enabled"]][:5],
                    "recent_logs": logs[:6],
                }
            except AutomationStoreError:
                pass

        return {
            "assistant_name": state.settings.assistant_name,
            "server_date": today_iso,
            "server_time": now_dt.strftime("%H:%M:%S"),
            "timezone": tz_name,
            "ai_ready": state.brain is not None,
            "model": state.settings.gemini_model,
            "voice_enabled": state.tts_enabled,
            "tasks": tasks_data,
            "reminders": reminders_data,
            "notes_count": notes_count,
            "schedules_today_count": schedules_today_count,
            "expenses": expenses_data,
            "memories_count": memories_count,
            "memory_available": memory_available,
            "study": study_data,
            "career": career_data,
            "automation": automation_data,
            "recent_conversations": state.get_recent_conversations(limit=8),
            "conversations_persisted": False,
        }

    @app.get("/api/search/global")
    def api_global_search(q: str = "") -> dict[str, Any]:
        needle = (q or "").strip().lower()
        if len(needle) < 2:
            return {"query": q.strip(), "count": 0, "results": []}

        hits: list[dict[str, str]] = []

        def _add(module: str, view: str, title: str, subtitle: str, badge: str) -> None:
            if len(hits) < 40:
                hits.append({
                    "module": module,
                    "view": view,
                    "title": title[:100],
                    "subtitle": subtitle[:140],
                    "badge": badge,
                })

        if state.memory_manager is not None:
            try:
                for m in state.memory_manager.store.list_memories():
                    if needle in m.memory_content.lower() or needle in m.category.lower():
                        _add("Memory", "memory", m.memory_content, m.category, f"#{m.id}")
            except MemoryStoreError:
                pass

        if state.life_manager is not None:
            ls = state.life_manager.store
            try:
                for t in ls.list_tasks(status="all"):
                    if needle in t.title.lower() or needle in t.priority.lower():
                        _add("Tasks", "tasks", t.title, f"Priority: {t.priority}" + (f" • Due {t.due_date}" if t.due_date else ""), "Done" if t.completed else "Pending")
                for s in ls.list_schedules():
                    if needle in s.title.lower() or needle in s.notes.lower():
                        _add("Calendar", "calendar", s.title, f"{s.schedule_date} at {s.start_time}", "Schedule")
                for r in ls.list_reminders(active_only=False):
                    if needle in r.message.lower():
                        _add("Reminders", "reminders", r.message, f"Due {r.due_at} ({r.recurrence})", "Active" if r.active else "Done")
                for n in ls.list_notes(query=needle):
                    _add("Notes", "notes", n.title or n.content[:40], n.content, n.category)
                for e in ls.list_expenses():
                    if needle in e.description.lower() or needle in e.category.lower():
                        _add("Expenses", "expenses", f"₹{e.amount:.2f} — {e.description or e.category}", f"{e.category} • {e.expense_date}", "Expense")
            except LifeStoreError:
                pass

        if state.study_manager is not None:
            try:
                for p in state.study_manager.store.list_study_plans():
                    if needle in p["subject"].lower() or needle in p["topic"].lower():
                        _add("Study", "study", p["topic"], f"{p['subject']} • {p['plan_date']}", "Done" if p["completed"] else "Planned")
            except StudyStoreError:
                pass

        if state.career_manager is not None:
            try:
                cov = state.career_manager.store.get_dashboard_overview()
                for j in cov.get("jobs", []):
                    if needle in j["company"].lower() or needle in j["job_title"].lower():
                        _add("Career", "career", f"{j['company']} — {j['job_title']}", j.get("location") or j["status"], j["status"])
                for p in cov.get("projects", []):
                    if needle in p["name"].lower() or needle in (p.get("technologies") or "").lower():
                        _add("Career", "career", p["name"], p.get("technologies") or p.get("description") or "", p["status"])
            except CareerStoreError:
                pass

        if state.automation_engine is not None:
            try:
                for a in state.automation_engine.store.list_automations():
                    if needle in a["name"].lower() or needle in a["trigger_type"].lower():
                        _add("Automation", "automation", a["name"], f"{a['trigger_type']} • next {a['next_run_at'] or '—'}", "Active" if a["enabled"] else "Paused")
            except AutomationStoreError:
                pass

        return {"query": q.strip(), "count": len(hits), "results": hits}

    # ---------- Phase 8: Automation Engine REST Endpoints ----------
    def _require_automation() -> AutomationEngine:
        if state.automation_engine is None:
            raise HTTPException(
                status_code=503,
                detail=state.automation_error or "Automation Engine unavailable.",
            )
        return state.automation_engine

    def _validate_action_config(cfg: dict[str, Any]) -> None:
        steps = cfg.get("steps")
        items = steps if isinstance(steps, list) and steps else [cfg]
        for step in items:
            if not isinstance(step, dict):
                raise HTTPException(status_code=400, detail="Each workflow step must be an object.")
            action_name = str(step.get("action") or "").strip().lower()
            perm = classify_action_permission(action_name)
            if perm == "prohibited":
                raise HTTPException(
                    status_code=403,
                    detail=f"Action '{action_name}' is prohibited without explicit authorization.",
                )

    @app.get("/api/automation/overview")
    def api_automation_overview() -> dict[str, Any]:
        eng = _require_automation()
        jobs = eng.store.list_automations()
        logs = eng.store.list_logs(limit=30)
        return {
            "timezone": eng.store.timezone_name,
            "active_count": sum(1 for j in jobs if j["enabled"]),
            "total_count": len(jobs),
            "success_count": sum(1 for lg in logs if lg["status"] in ("success", "preview")),
            "failure_count": sum(1 for lg in logs if lg["status"] in ("failed", "blocked")),
            "jobs": jobs,
            "logs": logs,
        }

    @app.post("/api/automation/jobs")
    def api_automation_create_job(payload: AutomationCreateRequest) -> dict[str, Any]:
        eng = _require_automation()
        _validate_action_config(payload.action_config)
        try:
            job = eng.store.create_automation(
                name=payload.name,
                trigger_type=payload.trigger_type,
                schedule_value=payload.schedule_value,
                action_config=payload.action_config,
                automation_type=payload.automation_type,
                enabled=payload.enabled,
            )
            return {"job": job}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.put("/api/automation/jobs/{job_id}")
    def api_automation_update_job(job_id: int, payload: AutomationUpdateRequest) -> dict[str, Any]:
        eng = _require_automation()
        if payload.action_config is not None:
            _validate_action_config(payload.action_config)
        try:
            job = eng.store.update_automation(
                job_id,
                name=payload.name,
                trigger_type=payload.trigger_type,
                schedule_value=payload.schedule_value,
                action_config=payload.action_config,
                enabled=payload.enabled,
            )
            return {"job": job}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/automation/jobs/{job_id}/toggle")
    def api_automation_toggle_job(job_id: int, payload: AutomationToggleRequest) -> dict[str, Any]:
        eng = _require_automation()
        try:
            job = eng.store.update_automation(job_id, enabled=payload.enabled)
            return {"job": job}
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

    @app.post("/api/automation/jobs/{job_id}/run")
    def api_automation_run_job(job_id: int) -> dict[str, Any]:
        eng = _require_automation()
        job = eng.store.get_automation(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Automation #{job_id} not found.")
        return eng.execute_automation(job, advance_schedule=False)

    @app.delete("/api/automation/jobs/{job_id}")
    def api_automation_delete_job(job_id: int, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise HTTPException(status_code=400, detail="Deletion requires confirmation (confirmed=true).")
        eng = _require_automation()
        if not eng.store.delete_automation(job_id):
            raise HTTPException(status_code=404, detail=f"Automation #{job_id} not found.")
        return {"deleted": True, "id": job_id}

    @app.get("/api/automation/reports/{report_type}")
    def api_automation_report(report_type: str) -> dict[str, Any]:
        eng = _require_automation()
        try:
            return eng.generate_report(report_type)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/automation/files/preview")
    def api_automation_files_preview(payload: FileFolderRequest) -> dict[str, Any]:
        eng = _require_automation()
        try:
            return eng.preview_file_organization(payload.folder)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/automation/files/apply")
    def api_automation_files_apply(payload: FileFolderRequest) -> dict[str, Any]:
        eng = _require_automation()
        try:
            return eng.apply_file_organization(payload.folder, approved=payload.approved)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.get("/api/automation/notifications")
    def api_automation_notifications() -> dict[str, Any]:
        eng = _require_automation()
        return {"notifications": eng.pop_notifications()}

    # ---------- Phase 10: Diagnostics & Safe SQLite Backup ----------
    @app.get("/api/diagnostics")
    def api_diagnostics() -> dict[str, Any]:
        if state.listen_lock.locked():
            mic_ok = True
        else:
            mic_ok, _ = state.listener.check_microphone()
        if state.speak_lock.locked() or state.speaker.is_speaking:
            tts_ok = True
        else:
            tts_ok, _ = state.speaker.check_available()
        return build_diagnostics_report(
            state.settings,
            ai_ready=state.brain is not None,
            mic_ready=mic_ok,
            tts_ready=tts_ok,
            web_search_ready=True,
            memory_ready=state.memory_manager is not None,
            life_ready=state.life_manager is not None,
            study_ready=state.study_manager is not None,
            career_ready=state.career_manager is not None,
            automation_ready=state.automation_engine is not None,
        )

    @app.post("/api/system/backup")
    def api_system_backup() -> dict[str, Any]:
        try:
            backups = backup_all_databases(state.settings)
            return {"ok": True, "backup_dir": "data/backups", "backups": backups}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Backup failed: {exc}") from None

    # ---------- Phase 3: Personal Memory REST Endpoints ----------
    @app.get("/api/memories")
    def list_memories(category: str | None = None) -> dict[str, Any]:
        if state.memory_manager is None:
            raise HTTPException(
                status_code=503,
                detail=state.memory_error or "Local memory database is unavailable.",
            )
        try:
            items = state.memory_manager.store.list_memories(category=category)
            return {
                "categories": list(MEMORY_CATEGORIES),
                "count": len(items),
                "memories": [item.to_dict() for item in items],
            }
        except MemoryStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from None

    @app.post("/api/memories")
    def create_memory(payload: MemoryCreateRequest) -> dict[str, Any]:
        if state.memory_manager is None:
            raise HTTPException(
                status_code=503,
                detail=state.memory_error or "Local memory database is unavailable.",
            )
        try:
            record, status = state.memory_manager.store.save_memory(
                payload.memory_content,
                category=payload.category,
            )
            return {"status": status, "memory": record.to_dict()}
        except (SensitiveMemoryError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except MemoryStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from None

    @app.put("/api/memories/{memory_id}")
    def update_memory(memory_id: int, payload: MemoryUpdateRequest) -> dict[str, Any]:
        if state.memory_manager is None:
            raise HTTPException(
                status_code=503,
                detail=state.memory_error or "Local memory database is unavailable.",
            )
        try:
            updated = state.memory_manager.store.update_memory(
                memory_id,
                payload.memory_content,
                category=payload.category,
            )
            return {"status": "updated", "memory": updated.to_dict()}
        except (SensitiveMemoryError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except MemoryStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from None

    @app.delete("/api/memories/{memory_id}")
    def delete_memory(memory_id: int, confirmed: bool = False) -> dict[str, Any]:
        if state.memory_manager is None:
            raise HTTPException(
                status_code=503,
                detail=state.memory_error or "Local memory database is unavailable.",
            )
        if not confirmed:
            raise HTTPException(
                status_code=400,
                detail="Deletion requires confirmation (confirmed=true).",
            )
        try:
            deleted = state.memory_manager.store.delete_memory(memory_id)
            if not deleted:
                raise HTTPException(status_code=404, detail=f"Memory #{memory_id} not found.")
            return {"deleted": True, "id": memory_id}
        except MemoryStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from None

    @app.post("/api/search")
    def post_search(payload: SearchRequest) -> dict[str, Any]:
        results = state.search_fn(payload.query.strip(), max_results=payload.max_results)
        return {
            "query": payload.query.strip(),
            "results": [item.to_dict() for item in results],
        }

    @app.post("/api/voice/listen")
    def post_voice_listen() -> dict[str, Any]:
        if not state.listen_lock.acquire(blocking=False):
            raise HTTPException(
                status_code=409,
                detail="Already listening. Please finish speaking first.",
            )
        try:
            state.set_voice_state("listening", "Listening... speak now")
            transcript = state.listener.listen()
            state.set_voice_state("thinking", "Processing your speech...")
            logger.info("Voice listen succeeded (%d chars).", len(transcript))
            return {"transcript": transcript}
        except MicrophoneNotFoundError as exc:
            logger.warning("Voice listen failed: microphone not found.")
            state.set_voice_state("error", "No microphone found")
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except MicrophonePermissionError as exc:
            logger.warning("Voice listen failed: microphone permission denied.")
            state.set_voice_state("error", "Microphone blocked")
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except SpeechTimeoutError as exc:
            logger.info("Voice listen timed out (no speech detected).")
            state.set_voice_state("idle", "Ready to assist")
            raise HTTPException(status_code=408, detail=str(exc)) from None
        except SpeechNotUnderstoodError as exc:
            logger.info("Voice listen could not transcribe audio.")
            state.set_voice_state("idle", "Could not understand speech")
            raise HTTPException(status_code=422, detail=str(exc)) from None
        except SpeechNetworkError as exc:
            logger.warning("Voice listen failed: STT service unavailable.")
            state.set_voice_state("error", "Speech service offline")
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except VoiceError as exc:
            logger.warning("Voice listen failed: %s", exc)
            state.set_voice_state("error", "Voice input error")
            raise HTTPException(status_code=500, detail=str(exc)) from None
        finally:
            state.listen_lock.release()

    @app.post("/api/voice/speak")
    def post_voice_speak(payload: SpeakRequest) -> dict[str, Any]:
        queued = _start_speech_async(state, payload.text.strip())
        return {"queued": queued}

    @app.post("/api/voice/check")
    def post_voice_check() -> dict[str, Any]:
        mic_ok, mic_msg = state.listener.check_microphone()
        tts_ok, tts_msg = state.speaker.check_available()
        if tts_ok and state.tts_enabled:
            _start_speech_async(
                state,
                f"{state.settings.assistant_name} audio check is working.",
            )
        return {
            "mic_ready": mic_ok,
            "mic_message": mic_msg,
            "tts_ready": tts_ok,
            "tts_message": tts_msg,
        }

    @app.post("/api/settings/voice")
    def update_voice_settings(payload: VoiceSettingsUpdate) -> dict[str, Any]:
        if payload.voice_enabled is not None:
            state.tts_enabled = payload.voice_enabled
            state.speaker.enabled = payload.voice_enabled
        if payload.voice_rate is not None:
            state.voice_rate = payload.voice_rate
            state.speaker.rate = payload.voice_rate
        if payload.voice_language is not None:
            cleaned_lang = payload.voice_language.strip()
            if cleaned_lang:
                state.voice_language = cleaned_lang
                state.listener.language = cleaned_lang

        return {
            "voice_enabled": state.tts_enabled,
            "voice_rate": state.voice_rate,
            "voice_language": state.voice_language,
        }

    @app.post("/api/reset")
    def post_reset() -> dict[str, Any]:
        if state.brain is not None:
            with state.brain_lock:
                state.brain.reset_conversation()
        if state.memory_manager is not None:
            state.memory_manager.clear_pending()
        state.clear_recent_conversations()
        state.set_voice_state("idle", "Conversation cleared")
        return {"ok": True, "turns_used": 0}

    return app
