"""Persistent SQLite storage for MANII AI Phase 6 – Study & Learning Assistant.

Tables (local SQLite, parameterized SQL only, explicit Windows-safe close):
- `topic_progress`     : subject, topic, difficulty, status, notes
- `quiz_attempts`      : subject, topic, difficulty, score, percentage, weak_areas, asked_questions
- `coding_practice`    : language, problem_title, difficulty, code_submitted, score, feedback
- `interview_sessions` : subject, topic, total_questions, avg_score, strengths, weaknesses, report
- `study_plans`        : subject, topic, plan_date, goal, completed, revision_due
- `activity_log`       : activity_type, subject, summary, activity_date
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

DIFFICULTY_LEVELS: tuple[str, ...] = ("Beginner", "Intermediate", "Advanced")

STUDY_SUBJECTS: tuple[dict[str, Any], ...] = (
    {
        "name": "Python Programming",
        "short": "Python",
        "icon": "PY",
        "topics": {
            "Beginner": ["Variables & Data Types", "Conditions & Loops", "Functions & Scope", "Lists, Tuples & Dicts"],
            "Intermediate": ["File Handling & Exceptions", "OOP in Python", "Comprehensions & Generators", "Modules & Virtual Envs"],
            "Advanced": ["Decorators & Context Managers", "Async/Await Basics", "Type Hints & Dataclasses", "Testing & Performance"],
        },
    },
    {
        "name": "Core Java",
        "short": "Java",
        "icon": "JV",
        "topics": {
            "Beginner": ["Java Syntax & Data Types", "Control Flow & Loops", "Arrays & Strings", "Methods"],
            "Intermediate": ["OOP Pillars (Encapsulation, Inheritance)", "Interfaces & Abstract Classes", "Collections Framework", "Exception Handling"],
            "Advanced": ["Multithreading & Concurrency", "Streams & Lambdas", "JVM Memory & GC", "Generics"],
        },
    },
    {
        "name": "SQL and DBMS",
        "short": "SQL",
        "icon": "DB",
        "topics": {
            "Beginner": ["SELECT, WHERE & ORDER BY", "INSERT, UPDATE, DELETE", "Keys & Constraints", "Basic ER Modeling"],
            "Intermediate": ["JOINs & Subqueries", "GROUP BY & Aggregates", "Normalization (1NF–3NF)", "Indexes & Views"],
            "Advanced": ["Window Functions & CTEs", "ACID & Transactions", "Query Optimization", "Concurrency Control"],
        },
    },
    {
        "name": "Data Structures and Algorithms",
        "short": "DSA",
        "icon": "DS",
        "topics": {
            "Beginner": ["Big-O Complexity", "Arrays & Strings", "Hash Maps & Sets", "Recursion Basics"],
            "Intermediate": ["Linked Lists", "Stacks & Queues", "Binary Search & Sorting", "Trees & BFS/DFS"],
            "Advanced": ["Heaps & Tries", "Graphs & Shortest Path", "Dynamic Programming", "Greedy & Backtracking"],
        },
    },
    {
        "name": "Machine Learning",
        "short": "ML",
        "icon": "ML",
        "topics": {
            "Beginner": ["Supervised vs Unsupervised", "Train/Test Split & Overfitting", "Linear & Logistic Regression", "Evaluation Metrics"],
            "Intermediate": ["Decision Trees & Random Forest", "Feature Engineering", "Clustering (K-Means)", "Cross-Validation"],
            "Advanced": ["Gradient Boosting (XGBoost)", "Neural Network Basics", "Bias-Variance Tradeoff", "Model Deployment Basics"],
        },
    },
    {
        "name": "Generative AI",
        "short": "GenAI",
        "icon": "GA",
        "topics": {
            "Beginner": ["What Are LLMs & Tokens", "Prompt Engineering Basics", "Temperature & Parameters", "Embeddings & Similarity"],
            "Intermediate": ["RAG Architecture", "Vector Databases", "Structured Outputs & JSON", "Evaluating LLM Responses"],
            "Advanced": ["Fine-Tuning & LoRA", "Hallucination Mitigation", "Context Window Optimization", "Multimodal AI Systems"],
        },
    },
    {
        "name": "Agentic AI",
        "short": "Agentic",
        "icon": "AG",
        "topics": {
            "Beginner": ["What Is an AI Agent", "Tools & Function Calling", "Memory in Agents", "Single-Agent Loops"],
            "Intermediate": ["LangGraph State & Edges", "Human-in-the-Loop Approvals", "ReAct & Planning Patterns", "Error Handling & Retries"],
            "Advanced": ["Multi-Agent Orchestration", "Safety & Permission Gates", "Agent Evaluation & Tracing", "Production Agent Design"],
        },
    },
    {
        "name": "Aptitude and Logical Reasoning",
        "short": "Aptitude",
        "icon": "AP",
        "topics": {
            "Beginner": ["Percentages & Ratios", "Time, Speed & Distance", "Number Series", "Coding-Decoding"],
            "Intermediate": ["Profit, Loss & Interest", "Permutations & Combinations", "Probability Basics", "Syllogisms & Seating"],
            "Advanced": ["Data Interpretation", "Blood Relations & Puzzles", "Time & Work Complex", "Quantitative Shortcuts"],
        },
    },
    {
        "name": "English Communication",
        "short": "English",
        "icon": "EN",
        "topics": {
            "Beginner": ["Grammar & Tenses Clarity", "Self-Introduction Structure", "Vocabulary for Tech", "Active Listening"],
            "Intermediate": ["Explaining Projects Clearly", "Email & Workplace Writing", "STAR Method for HR", "Presentation Confidence"],
            "Advanced": ["System Design Articulation", "Handling Tough Interview Qs", "Group Discussion Strategy", "Concise Storytelling"],
        },
    },
)

SUBJECT_NAMES: tuple[str, ...] = tuple(item["name"] for item in STUDY_SUBJECTS)

INTERVIEW_SUBJECTS: tuple[str, ...] = (
    "Python Programming",
    "Core Java",
    "SQL and DBMS",
    "Data Structures and Algorithms",
    "Machine Learning",
    "Generative AI",
    "Agentic AI",
)


class StudyStoreError(Exception):
    """Raised when SQLite Study Assistant operations fail."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _today_iso() -> str:
    return date.today().strftime("%Y-%m-%d")


def resolve_subject(raw: str | None) -> str:
    """Resolve short aliases (e.g., 'genai', 'java', 'rag', 'dsa') to official subject name."""
    cleaned = (raw or "").strip().lower()
    if not cleaned:
        return "Python Programming"
    aliases = {
        "py": "Python Programming",
        "python": "Python Programming",
        "java": "Core Java",
        "core java": "Core Java",
        "sql": "SQL and DBMS",
        "dbms": "SQL and DBMS",
        "dsa": "Data Structures and Algorithms",
        "data structures": "Data Structures and Algorithms",
        "algorithms": "Data Structures and Algorithms",
        "ml": "Machine Learning",
        "machine learning": "Machine Learning",
        "genai": "Generative AI",
        "gen ai": "Generative AI",
        "generative ai": "Generative AI",
        "rag": "Generative AI",
        "llm": "Generative AI",
        "agentic": "Agentic AI",
        "agentic ai": "Agentic AI",
        "langgraph": "Agentic AI",
        "aptitude": "Aptitude and Logical Reasoning",
        "reasoning": "Aptitude and Logical Reasoning",
        "english": "English Communication",
        "communication": "English Communication",
    }
    if cleaned in aliases:
        return aliases[cleaned]
    for name in SUBJECT_NAMES:
        if cleaned == name.lower() or cleaned in name.lower():
            return name
    for key, official in aliases.items():
        if key in cleaned:
            return official
    return "Python Programming"


def resolve_difficulty(raw: str | None) -> str:
    cleaned = (raw or "Beginner").strip().lower()
    if cleaned in ("advanced", "hard", "expert"):
        return "Advanced"
    if cleaned in ("intermediate", "medium", "mid"):
        return "Intermediate"
    return "Beginner"


class StudyStore:
    """Thread-safe SQLite store for study progress, quizzes, coding, interviews & plans."""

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
            logger.error("Study SQLite connect failed: %s", exc)
            raise StudyStoreError("Could not open the Study SQLite database.") from exc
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
                    CREATE TABLE IF NOT EXISTS topic_progress (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        subject TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        difficulty TEXT NOT NULL DEFAULT 'Beginner',
                        status TEXT NOT NULL DEFAULT 'in_progress',
                        notes TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL,
                        UNIQUE(subject, topic)
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS quiz_attempts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        subject TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        difficulty TEXT NOT NULL,
                        total_questions INTEGER NOT NULL,
                        score INTEGER NOT NULL,
                        percentage REAL NOT NULL,
                        weak_areas_json TEXT NOT NULL DEFAULT '[]',
                        asked_questions_json TEXT NOT NULL DEFAULT '[]',
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS coding_practice (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        language TEXT NOT NULL,
                        problem_title TEXT NOT NULL,
                        difficulty TEXT NOT NULL,
                        code_submitted TEXT NOT NULL,
                        score REAL,
                        feedback TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS interview_sessions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        subject TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        total_questions INTEGER NOT NULL,
                        avg_score REAL NOT NULL,
                        strengths TEXT NOT NULL DEFAULT '',
                        weaknesses TEXT NOT NULL DEFAULT '',
                        report TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS study_plans (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        subject TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        plan_date TEXT NOT NULL,
                        goal TEXT NOT NULL DEFAULT '',
                        completed INTEGER NOT NULL DEFAULT 0,
                        revision_due TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS activity_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        activity_type TEXT NOT NULL,
                        subject TEXT NOT NULL,
                        summary TEXT NOT NULL,
                        activity_date TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
        except sqlite3.Error as exc:
            raise StudyStoreError("Failed to initialize Study database tables.") from exc

    def log_activity(self, activity_type: str, subject: str, summary: str) -> None:
        now = _utc_now()
        today = _today_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO activity_log (activity_type, subject, summary, activity_date, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (activity_type, resolve_subject(subject), summary.strip()[:240], today, now),
            )

    def set_topic_progress(
        self,
        subject: str,
        topic: str,
        difficulty: str = "Beginner",
        status: str = "in_progress",
        notes: str = "",
    ) -> dict[str, Any]:
        sub = resolve_subject(subject)
        diff = resolve_difficulty(difficulty)
        clean_topic = (topic or "").strip() or "Core Concepts"
        clean_status = status if status in ("not_started", "in_progress", "completed") else "in_progress"
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO topic_progress (subject, topic, difficulty, status, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(subject, topic) DO UPDATE SET
                    difficulty = excluded.difficulty,
                    status = excluded.status,
                    notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE topic_progress.notes END,
                    updated_at = excluded.updated_at
                """,
                (sub, clean_topic, diff, clean_status, (notes or "").strip(), now),
            )
            row = conn.execute(
                "SELECT * FROM topic_progress WHERE subject = ? AND topic = ?",
                (sub, clean_topic),
            ).fetchone()
        self.log_activity(
            "lesson",
            sub,
            f"{'Completed' if clean_status == 'completed' else 'Studied'}: {clean_topic} ({diff})",
        )
        return dict(row)

    def record_quiz_attempt(
        self,
        subject: str,
        topic: str,
        difficulty: str,
        total_questions: int,
        score: int,
        weak_areas: list[str],
        asked_questions: list[str],
    ) -> dict[str, Any]:
        sub = resolve_subject(subject)
        diff = resolve_difficulty(difficulty)
        pct = round((score / total_questions) * 100, 1) if total_questions > 0 else 0.0
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO quiz_attempts
                    (subject, topic, difficulty, total_questions, score, percentage, weak_areas_json, asked_questions_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sub,
                    topic.strip() or sub,
                    diff,
                    int(total_questions),
                    int(score),
                    pct,
                    json.dumps(weak_areas),
                    json.dumps(asked_questions),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM quiz_attempts WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        self.log_activity("quiz", sub, f"Quiz on {topic} ({diff}): {score}/{total_questions} ({pct}%)")
        return dict(row)

    def get_previous_quiz_questions(self, subject: str, limit: int = 25) -> list[str]:
        sub = resolve_subject(subject)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT asked_questions_json FROM quiz_attempts WHERE subject = ? ORDER BY id DESC LIMIT 8",
                (sub,),
            ).fetchall()
        questions: list[str] = []
        for row in rows:
            try:
                items = json.loads(row["asked_questions_json"] or "[]")
                if isinstance(items, list):
                    questions.extend(str(q) for q in items)
            except json.JSONDecodeError:
                continue
        return questions[:limit]

    def record_coding_practice(
        self,
        language: str,
        problem_title: str,
        difficulty: str,
        code_submitted: str,
        score: float | None,
        feedback: str,
    ) -> dict[str, Any]:
        lang = "Java" if "java" in (language or "").lower() else "Python"
        diff = resolve_difficulty(difficulty)
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO coding_practice
                    (language, problem_title, difficulty, code_submitted, score, feedback, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (lang, (problem_title or "Practice").strip()[:160], diff, code_submitted, score, feedback, now),
            )
            row = conn.execute("SELECT * FROM coding_practice WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        subject = "Core Java" if lang == "Java" else "Python Programming"
        score_txt = f" ({score}/10)" if score is not None else ""
        self.log_activity("coding", subject, f"Coding ({lang}): {problem_title}{score_txt}")
        return dict(row)

    def record_interview_session(
        self,
        subject: str,
        topic: str,
        total_questions: int,
        avg_score: float,
        strengths: str,
        weaknesses: str,
        report: str,
    ) -> dict[str, Any]:
        sub = resolve_subject(subject)
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO interview_sessions
                    (subject, topic, total_questions, avg_score, strengths, weaknesses, report, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sub, topic.strip() or sub, int(total_questions), round(float(avg_score), 1), strengths, weaknesses, report, now),
            )
            row = conn.execute("SELECT * FROM interview_sessions WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        self.log_activity("interview", sub, f"Mock interview on {topic}: avg {avg_score:.1f}/10")
        return dict(row)

    def add_study_plan(
        self,
        subject: str,
        topic: str,
        plan_date: str | None = None,
        goal: str = "",
        revision_due: str | None = None,
    ) -> dict[str, Any]:
        sub = resolve_subject(subject)
        clean_topic = (topic or "").strip()
        if not clean_topic:
            raise ValueError("Study plan topic cannot be empty.")
        day = (plan_date or _today_iso()).strip()
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("Plan date must use YYYY-MM-DD format.") from exc
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO study_plans (subject, topic, plan_date, goal, completed, revision_due, created_at, updated_at)
                VALUES (?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (sub, clean_topic, day, (goal or "").strip(), revision_due, now, now),
            )
            row = conn.execute("SELECT * FROM study_plans WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        self.log_activity("plan", sub, f"Planned: {clean_topic} ({day})")
        return dict(row)

    def list_study_plans(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM study_plans ORDER BY completed ASC, plan_date ASC, id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def update_study_plan(self, plan_id: int, completed: bool) -> dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM study_plans WHERE id = ?", (int(plan_id),)).fetchone()
            if existing is None:
                raise ValueError(f"Study plan #{plan_id} not found.")
            conn.execute(
                "UPDATE study_plans SET completed = ?, updated_at = ? WHERE id = ?",
                (int(bool(completed)), now, int(plan_id)),
            )
            row = conn.execute("SELECT * FROM study_plans WHERE id = ?", (int(plan_id),)).fetchone()
        if completed:
            self.log_activity("plan", str(row["subject"]), f"Finished plan: {row['topic']}")
        return dict(row)

    def delete_study_plan(self, plan_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM study_plans WHERE id = ?", (int(plan_id),))
        return cur.rowcount > 0

    def generate_revision_schedule(self) -> list[dict[str, Any]]:
        """Create spaced revision plans (+1, +3, +7 days) for recently studied or weak topics."""
        created: list[dict[str, Any]] = []
        with self._connect() as conn:
            weak_quizzes = conn.execute(
                "SELECT DISTINCT subject, topic FROM quiz_attempts WHERE percentage < 70 ORDER BY id DESC LIMIT 3"
            ).fetchall()
            recent_topics = conn.execute(
                "SELECT subject, topic FROM topic_progress ORDER BY updated_at DESC LIMIT 3"
            ).fetchall()

        targets: list[tuple[str, str]] = []
        for row in list(weak_quizzes) + list(recent_topics):
            pair = (str(row["subject"]), str(row["topic"]))
            if pair not in targets:
                targets.append(pair)
        if not targets:
            targets = [("Python Programming", "Functions & Scope"), ("Generative AI", "RAG Architecture")]

        offsets = (1, 3, 7)
        for idx, (sub, topic) in enumerate(targets[:3]):
            due = (date.today() + timedelta(days=offsets[idx % len(offsets)])).strftime("%Y-%m-%d")
            created.append(
                self.add_study_plan(
                    subject=sub,
                    topic=f"Revise: {topic}",
                    plan_date=due,
                    goal="Spaced repetition review",
                    revision_due=due,
                )
            )
        return created

    def compute_streak(self) -> int:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT activity_date FROM activity_log ORDER BY activity_date DESC"
            ).fetchall()
        active_days = {str(r["activity_date"]) for r in rows}
        if not active_days:
            return 0
        streak = 0
        cursor_day = date.today()
        if cursor_day.strftime("%Y-%m-%d") not in active_days:
            cursor_day = cursor_day - timedelta(days=1)
        while cursor_day.strftime("%Y-%m-%d") in active_days:
            streak += 1
            cursor_day -= timedelta(days=1)
        return streak

    def get_progress_overview(self) -> dict[str, Any]:
        with self._connect() as conn:
            topics = [dict(r) for r in conn.execute("SELECT * FROM topic_progress ORDER BY updated_at DESC").fetchall()]
            quizzes = [dict(r) for r in conn.execute("SELECT * FROM quiz_attempts ORDER BY id DESC LIMIT 15").fetchall()]
            coding = [dict(r) for r in conn.execute("SELECT * FROM coding_practice ORDER BY id DESC LIMIT 10").fetchall()]
            interviews = [dict(r) for r in conn.execute("SELECT * FROM interview_sessions ORDER BY id DESC LIMIT 10").fetchall()]
            plans = [dict(r) for r in conn.execute("SELECT * FROM study_plans ORDER BY completed ASC, plan_date ASC").fetchall()]
            recent = [dict(r) for r in conn.execute("SELECT * FROM activity_log ORDER BY id DESC LIMIT 12").fetchall()]
            all_activity = [dict(r) for r in conn.execute("SELECT activity_date, COUNT(*) AS cnt FROM activity_log GROUP BY activity_date").fetchall()]

        activity_by_day = {str(r["activity_date"]): int(r["cnt"]) for r in all_activity}
        weekly = []
        for offset in range(6, -1, -1):
            d = date.today() - timedelta(days=offset)
            iso = d.strftime("%Y-%m-%d")
            weekly.append({"date": iso, "label": d.strftime("%a"), "count": activity_by_day.get(iso, 0)})

        subject_stats: list[dict[str, Any]] = []
        strengths: list[str] = []
        weaknesses: list[str] = []
        total_completed = 0
        total_curriculum = 0

        for sub_meta in STUDY_SUBJECTS:
            name = sub_meta["name"]
            total_sub_topics = sum(len(v) for v in sub_meta["topics"].values())
            total_curriculum += total_sub_topics
            completed_sub = sum(1 for t in topics if t["subject"] == name and t["status"] == "completed")
            total_completed += completed_sub
            sub_quizzes = [q["percentage"] for q in quizzes if q["subject"] == name]
            avg_quiz = round(sum(sub_quizzes) / len(sub_quizzes), 1) if sub_quizzes else None
            if avg_quiz is not None:
                if avg_quiz >= 75:
                    strengths.append(name)
                elif avg_quiz < 60:
                    weaknesses.append(name)
            pct = round((completed_sub / total_sub_topics) * 100) if total_sub_topics else 0
            subject_stats.append(
                {
                    "name": name,
                    "short": sub_meta["short"],
                    "icon": sub_meta["icon"],
                    "topics": sub_meta["topics"],
                    "completed_topics": completed_sub,
                    "total_topics": total_sub_topics,
                    "progress_pct": pct,
                    "avg_quiz_pct": avg_quiz,
                    "quiz_count": len(sub_quizzes),
                }
            )

        all_quiz_pcts = [q["percentage"] for q in quizzes]
        overall_quiz_avg = round(sum(all_quiz_pcts) / len(all_quiz_pcts), 1) if all_quiz_pcts else 0.0
        overall_pct = round((total_completed / total_curriculum) * 100, 1) if total_curriculum else 0.0

        return {
            "subjects": subject_stats,
            "interview_subjects": list(INTERVIEW_SUBJECTS),
            "difficulty_levels": list(DIFFICULTY_LEVELS),
            "overall_progress_pct": overall_pct,
            "topics_completed": total_completed,
            "total_topics": total_curriculum,
            "quiz_count": len(quizzes),
            "avg_quiz_pct": overall_quiz_avg,
            "coding_count": len(coding),
            "interview_count": len(interviews),
            "streak_days": self.compute_streak(),
            "strengths": strengths,
            "weaknesses": weaknesses,
            "weekly_activity": weekly,
            "quiz_history": quizzes,
            "coding_history": coding,
            "interview_history": interviews,
            "study_plans": plans,
            "recent_activity": recent,
        }

    def check_health(self) -> tuple[bool, str]:
        try:
            streak = self.compute_streak()
            return True, f"Study DB ready ({streak}-day streak)."
        except StudyStoreError as exc:
            return False, str(exc)
