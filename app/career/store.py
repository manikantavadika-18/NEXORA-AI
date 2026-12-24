"""Persistent SQLite storage for MANII AI Phase 7 – Career & Placement Assistant.

Reuses the existing SQLite database file (`database/manii_study.db`) to avoid
duplicate databases. Uses parameterized SQL only and explicit connection closing.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

JOB_STATUSES: tuple[str, ...] = (
    "Interested",
    "Preparing",
    "Applied",
    "Assessment",
    "Interview",
    "Selected",
    "Rejected",
)

PROJECT_STATUSES: tuple[str, ...] = (
    "Planned",
    "In Progress",
    "Completed",
    "Deployed",
)

SKILL_CATEGORIES: tuple[str, ...] = ("Technical", "Aptitude", "Communication", "Tool")
INTERVIEW_TYPES: tuple[str, ...] = ("Technical", "HR", "Company")
PREP_TRACKS: tuple[str, ...] = ("Technical", "Aptitude", "Communication")

PLACEMENT_TRACKS: dict[str, list[str]] = {
    "Technical": [
        "Python",
        "Core Java",
        "SQL and DBMS",
        "DSA",
        "OOP",
        "Operating Systems",
        "Computer Networks",
        "Machine Learning",
        "Generative AI",
        "Agentic AI",
    ],
    "Aptitude": [
        "Quantitative aptitude",
        "Logical reasoning",
        "Verbal ability",
    ],
    "Communication": [
        "Self introduction",
        "HR questions",
        "Group discussion",
        "English speaking practice",
    ],
}

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class CareerStoreError(Exception):
    """Raised when SQLite career storage fails."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _safe_url(url: str | None) -> str:
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return cleaned
    raise ValueError("Links must start with http:// or https://.")


def _validate_optional_date(val: str | None) -> str | None:
    if val is None or not str(val).strip():
        return None
    cleaned = str(val).strip()
    if not _DATE_RE.match(cleaned):
        raise ValueError(f"Invalid date '{cleaned}'. Use YYYY-MM-DD.")
    datetime.strptime(cleaned, "%Y-%m-%d")
    return cleaned


def _validate_choice(value: str | None, allowed: tuple[str, ...], default: str) -> str:
    if not value or not value.strip():
        return default
    low = value.strip().lower()
    for opt in allowed:
        if opt.lower() == low:
            return opt
    raise ValueError(f"Invalid value '{value}'. Allowed: {', '.join(allowed)}.")


def _normalize_skill_list(raw: str | list[str]) -> list[str]:
    if isinstance(raw, list):
        items = raw
    else:
        items = re.split(r"[,;\n]+", raw or "")
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            out.append(cleaned)
    return out


class CareerStore:
    """Thread-safe Career & Placement tables inside the shared SQLite database."""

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
            logger.error("Career SQLite connect failed: %s", exc)
            raise CareerStoreError("Could not open the shared Career SQLite database.") from exc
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
                    CREATE TABLE IF NOT EXISTS career_goals (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        target_role TEXT NOT NULL DEFAULT '',
                        preferred_companies TEXT NOT NULL DEFAULT '',
                        timeline TEXT NOT NULL DEFAULT '',
                        progress_pct INTEGER NOT NULL DEFAULT 0,
                        status TEXT NOT NULL DEFAULT 'Active',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS career_skills (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL UNIQUE,
                        category TEXT NOT NULL DEFAULT 'Technical',
                        proficiency INTEGER NOT NULL DEFAULT 50,
                        target_level TEXT NOT NULL DEFAULT 'Intermediate',
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS job_applications (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        company TEXT NOT NULL,
                        job_title TEXT NOT NULL,
                        location TEXT NOT NULL DEFAULT '',
                        eligibility TEXT NOT NULL DEFAULT '',
                        required_skills TEXT NOT NULL DEFAULT '',
                        deadline TEXT,
                        status TEXT NOT NULL DEFAULT 'Interested',
                        application_url TEXT NOT NULL DEFAULT '',
                        interview_date TEXT,
                        notes TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS career_interviews (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        interview_type TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        company TEXT NOT NULL DEFAULT '',
                        difficulty TEXT NOT NULL DEFAULT 'Intermediate',
                        total_questions INTEGER NOT NULL,
                        avg_score REAL NOT NULL,
                        strengths TEXT NOT NULL DEFAULT '',
                        weaknesses TEXT NOT NULL DEFAULT '',
                        suggestions TEXT NOT NULL DEFAULT '',
                        report TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS portfolio_projects (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        github_url TEXT NOT NULL DEFAULT '',
                        description TEXT NOT NULL DEFAULT '',
                        technologies TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'In Progress',
                        deployment_url TEXT NOT NULL DEFAULT '',
                        skills_demonstrated TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS prep_milestones (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        track TEXT NOT NULL DEFAULT 'Technical',
                        title TEXT NOT NULL,
                        target_date TEXT,
                        completed INTEGER NOT NULL DEFAULT 0,
                        notes TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS resume_meta (
                        id INTEGER PRIMARY KEY CHECK (id = 1),
                        filename TEXT NOT NULL DEFAULT '',
                        target_role TEXT NOT NULL DEFAULT '',
                        last_mode TEXT NOT NULL DEFAULT '',
                        last_reviewed_at TEXT NOT NULL DEFAULT ''
                    )
                    """
                )
        except sqlite3.Error as exc:
            raise CareerStoreError("Failed to initialize Career tables.") from exc

    # ---------------- GOALS ----------------
    def add_goal(
        self,
        title: str,
        target_role: str = "",
        preferred_companies: str = "",
        timeline: str = "",
        progress_pct: int = 0,
    ) -> dict[str, Any]:
        cleaned = (title or "").strip()
        if not cleaned:
            raise ValueError("Career goal title cannot be empty.")
        pct = max(0, min(100, int(progress_pct)))
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO career_goals (title, target_role, preferred_companies, timeline, progress_pct, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'Active', ?, ?)
                """,
                (cleaned, target_role.strip(), preferred_companies.strip(), timeline.strip(), pct, now, now),
            )
            row = conn.execute("SELECT * FROM career_goals WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return dict(row)

    def list_goals(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM career_goals ORDER BY updated_at DESC, id DESC").fetchall()]

    def update_goal(
        self,
        goal_id: int,
        *,
        title: str | None = None,
        target_role: str | None = None,
        preferred_companies: str | None = None,
        timeline: str | None = None,
        progress_pct: int | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM career_goals WHERE id = ?", (int(goal_id),)).fetchone()
            if existing is None:
                raise ValueError(f"Career goal #{goal_id} not found.")
            new_title = (existing["title"] if title is None else title).strip()
            if not new_title:
                raise ValueError("Career goal title cannot be empty.")
            pct = existing["progress_pct"] if progress_pct is None else max(0, min(100, int(progress_pct)))
            status = "Completed" if pct >= 100 else "Active"
            now = _utc_now()
            conn.execute(
                """
                UPDATE career_goals
                SET title = ?, target_role = ?, preferred_companies = ?, timeline = ?, progress_pct = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_title,
                    existing["target_role"] if target_role is None else target_role.strip(),
                    existing["preferred_companies"] if preferred_companies is None else preferred_companies.strip(),
                    existing["timeline"] if timeline is None else timeline.strip(),
                    pct,
                    status,
                    now,
                    int(goal_id),
                ),
            )
            row = conn.execute("SELECT * FROM career_goals WHERE id = ?", (int(goal_id),)).fetchone()
        return dict(row)

    def delete_goal(self, goal_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM career_goals WHERE id = ?", (int(goal_id),)).rowcount > 0

    # ---------------- SKILLS & GAP ANALYZER ----------------
    def upsert_skill(
        self,
        name: str,
        category: str = "Technical",
        proficiency: int = 50,
        target_level: str = "Intermediate",
    ) -> dict[str, Any]:
        cleaned = (name or "").strip()
        if not cleaned:
            raise ValueError("Skill name cannot be empty.")
        cat = _validate_choice(category, SKILL_CATEGORIES, "Technical")
        prof = max(0, min(100, int(proficiency)))
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO career_skills (name, category, proficiency, target_level, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    category = excluded.category,
                    proficiency = excluded.proficiency,
                    target_level = excluded.target_level,
                    updated_at = excluded.updated_at
                """,
                (cleaned, cat, prof, (target_level or "Intermediate").strip(), now),
            )
            row = conn.execute("SELECT * FROM career_skills WHERE name = ?", (cleaned,)).fetchone()
        return dict(row)

    def list_skills(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM career_skills ORDER BY category ASC, proficiency DESC, name ASC").fetchall()]

    def delete_skill(self, skill_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM career_skills WHERE id = ?", (int(skill_id),)).rowcount > 0

    def analyze_skill_gap(self, required_skills_raw: str | list[str]) -> dict[str, Any]:
        required = _normalize_skill_list(required_skills_raw)
        current_rows = self.list_skills()
        current_map = {r["name"].lower(): r for r in current_rows}

        matched: list[dict[str, Any]] = []
        missing: list[dict[str, Any]] = []

        for req in required:
            low = req.lower()
            found = current_map.get(low)
            if found is None:
                # Soft substring match (e.g. "SQL" matches "SQL and DBMS")
                for k, row in current_map.items():
                    if low in k or k in low:
                        found = row
                        break
            if found is not None:
                prof = int(found["proficiency"])
                if prof >= 60:
                    matched.append({"skill": req, "current_skill": found["name"], "proficiency": prof, "status": "Strong"})
                else:
                    missing.append({"skill": req, "proficiency": prof, "priority": "Medium", "recommended": f"Practice intermediate {req} problems & projects"})
            else:
                missing.append({"skill": req, "proficiency": 0, "priority": "High", "recommended": f"Start Beginner → Intermediate {req} roadmap"})

        missing.sort(key=lambda x: (0 if x["priority"] == "High" else 1, x["proficiency"]))
        match_pct = round((len(matched) / len(required)) * 100, 1) if required else 0.0
        return {
            "required_skills": required,
            "current_skills": current_rows,
            "matched_skills": matched,
            "missing_skills": missing,
            "match_pct": match_pct,
        }

    # ---------------- JOB APPLICATIONS ----------------
    def add_job(
        self,
        company: str,
        job_title: str,
        *,
        location: str = "",
        eligibility: str = "",
        required_skills: str = "",
        deadline: str | None = None,
        status: str = "Interested",
        application_url: str = "",
        interview_date: str | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        comp = (company or "").strip()
        title = (job_title or "").strip()
        if not comp or not title:
            raise ValueError("Company name and job title are required.")
        valid_status = _validate_choice(status, JOB_STATUSES, "Interested")
        valid_url = _safe_url(application_url)
        valid_dl = _validate_optional_date(deadline)
        valid_int = _validate_optional_date(interview_date)
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO job_applications
                    (company, job_title, location, eligibility, required_skills, deadline, status, application_url, interview_date, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (comp, title, location.strip(), eligibility.strip(), required_skills.strip(), valid_dl, valid_status, valid_url, valid_int, notes.strip(), now, now),
            )
            row = conn.execute("SELECT * FROM job_applications WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return dict(row)

    def list_jobs(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if status and status.strip().lower() != "all":
                valid_status = _validate_choice(status, JOB_STATUSES, "Interested")
                rows = conn.execute(
                    "SELECT * FROM job_applications WHERE status = ? ORDER BY COALESCE(deadline, '9999-12-31') ASC, id DESC",
                    (valid_status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM job_applications ORDER BY COALESCE(deadline, '9999-12-31') ASC, id DESC"
                ).fetchall()
        return [dict(r) for r in rows]

    def update_job_status(self, job_id: int, status: str, notes: str | None = None) -> dict[str, Any]:
        valid_status = _validate_choice(status, JOB_STATUSES, "Interested")
        now = _utc_now()
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM job_applications WHERE id = ?", (int(job_id),)).fetchone()
            if existing is None:
                raise ValueError(f"Job application #{job_id} not found.")
            conn.execute(
                "UPDATE job_applications SET status = ?, notes = ?, updated_at = ? WHERE id = ?",
                (valid_status, existing["notes"] if notes is None else notes.strip(), now, int(job_id)),
            )
            row = conn.execute("SELECT * FROM job_applications WHERE id = ?", (int(job_id),)).fetchone()
        return dict(row)

    def delete_job(self, job_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM job_applications WHERE id = ?", (int(job_id),)).rowcount > 0

    # ---------------- INTERVIEWS ----------------
    def recommended_interview_difficulty(self, interview_type: str = "Technical") -> str:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT avg_score FROM career_interviews WHERE interview_type = ? ORDER BY id DESC LIMIT 3",
                (_validate_choice(interview_type, INTERVIEW_TYPES, "Technical"),),
            ).fetchall()
        if not rows:
            return "Beginner"
        avg = sum(float(r["avg_score"]) for r in rows) / len(rows)
        if avg >= 8.0:
            return "Advanced"
        if avg >= 5.5:
            return "Intermediate"
        return "Beginner"

    def record_interview(
        self,
        interview_type: str,
        topic: str,
        company: str,
        difficulty: str,
        total_questions: int,
        avg_score: float,
        strengths: str,
        weaknesses: str,
        suggestions: str,
        report: str,
    ) -> dict[str, Any]:
        itype = _validate_choice(interview_type, INTERVIEW_TYPES, "Technical")
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO career_interviews
                    (interview_type, topic, company, difficulty, total_questions, avg_score, strengths, weaknesses, suggestions, report, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (itype, topic.strip(), company.strip(), difficulty, int(total_questions), round(float(avg_score), 1), strengths, weaknesses, suggestions, report, now),
            )
            row = conn.execute("SELECT * FROM career_interviews WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return dict(row)

    def list_interviews(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM career_interviews ORDER BY id DESC LIMIT 15").fetchall()]

    # ---------------- PORTFOLIO PROJECTS ----------------
    def add_project(
        self,
        name: str,
        *,
        github_url: str = "",
        description: str = "",
        technologies: str = "",
        status: str = "In Progress",
        deployment_url: str = "",
        skills_demonstrated: str = "",
    ) -> dict[str, Any]:
        cleaned = (name or "").strip()
        if not cleaned:
            raise ValueError("Project name cannot be empty.")
        valid_status = _validate_choice(status, PROJECT_STATUSES, "In Progress")
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO portfolio_projects
                    (name, github_url, description, technologies, status, deployment_url, skills_demonstrated, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cleaned, _safe_url(github_url), description.strip(), technologies.strip(), valid_status, _safe_url(deployment_url), skills_demonstrated.strip(), now, now),
            )
            row = conn.execute("SELECT * FROM portfolio_projects WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return dict(row)

    def list_projects(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM portfolio_projects ORDER BY updated_at DESC, id DESC").fetchall()]

    def get_project(self, project_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM portfolio_projects WHERE id = ?", (int(project_id),)).fetchone()
        return dict(row) if row else None

    def delete_project(self, project_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM portfolio_projects WHERE id = ?", (int(project_id),)).rowcount > 0

    # ---------------- MILESTONES ----------------
    def add_milestone(self, track: str, title: str, target_date: str | None = None, notes: str = "") -> dict[str, Any]:
        cleaned = (title or "").strip()
        if not cleaned:
            raise ValueError("Milestone title cannot be empty.")
        valid_track = _validate_choice(track, PREP_TRACKS, "Technical")
        valid_date = _validate_optional_date(target_date)
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO prep_milestones (track, title, target_date, completed, notes, created_at, updated_at)
                VALUES (?, ?, ?, 0, ?, ?, ?)
                """,
                (valid_track, cleaned, valid_date, notes.strip(), now, now),
            )
            row = conn.execute("SELECT * FROM prep_milestones WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return dict(row)

    def list_milestones(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM prep_milestones ORDER BY completed ASC, COALESCE(target_date, '9999-12-31') ASC, id DESC").fetchall()]

    def toggle_milestone(self, milestone_id: int, completed: bool) -> dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM prep_milestones WHERE id = ?", (int(milestone_id),)).fetchone()
            if existing is None:
                raise ValueError(f"Milestone #{milestone_id} not found.")
            conn.execute(
                "UPDATE prep_milestones SET completed = ?, updated_at = ? WHERE id = ?",
                (int(bool(completed)), now, int(milestone_id)),
            )
            row = conn.execute("SELECT * FROM prep_milestones WHERE id = ?", (int(milestone_id),)).fetchone()
        return dict(row)

    def delete_milestone(self, milestone_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM prep_milestones WHERE id = ?", (int(milestone_id),)).rowcount > 0

    # ---------------- RESUME META (never stores raw personal resume publicly!) ----------------
    def update_resume_meta(self, filename: str, target_role: str, mode: str) -> dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO resume_meta (id, filename, target_role, last_mode, last_reviewed_at)
                VALUES (1, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    filename = excluded.filename,
                    target_role = excluded.target_role,
                    last_mode = excluded.last_mode,
                    last_reviewed_at = excluded.last_reviewed_at
                """,
                (filename.strip()[:120], target_role.strip()[:120], mode.strip()[:40], now),
            )
            row = conn.execute("SELECT * FROM resume_meta WHERE id = 1").fetchone()
        return dict(row)

    def get_resume_meta(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM resume_meta WHERE id = 1").fetchone()
        return dict(row) if row else None

    # ---------------- DASHBOARD OVERVIEW ----------------
    def get_dashboard_overview(self) -> dict[str, Any]:
        goals = self.list_goals()
        skills = self.list_skills()
        jobs = self.list_jobs()
        interviews = self.list_interviews()
        projects = self.list_projects()
        milestones = self.list_milestones()
        resume_meta = self.get_resume_meta()

        today = date.today().strftime("%Y-%m-%d")
        deadlines = [
            {"type": "Job Deadline", "title": f"{j['company']} — {j['job_title']}", "date": j["deadline"]}
            for j in jobs
            if j["deadline"] and j["deadline"] >= today and j["status"] not in ("Selected", "Rejected")
        ]
        deadlines.extend(
            {"type": "Interview", "title": f"{j['company']} — {j['job_title']}", "date": j["interview_date"]}
            for j in jobs
            if j["interview_date"] and j["interview_date"] >= today
        )
        deadlines.extend(
            {"type": "Milestone", "title": m["title"], "date": m["target_date"]}
            for m in milestones
            if not m["completed"] and m["target_date"] and m["target_date"] >= today
        )
        deadlines.sort(key=lambda d: d["date"])

        avg_skill = round(sum(s["proficiency"] for s in skills) / len(skills), 1) if skills else 0.0
        avg_goal = round(sum(g["progress_pct"] for g in goals) / len(goals), 1) if goals else 0.0
        avg_interview = round(sum(i["avg_score"] for i in interviews) / len(interviews), 1) if interviews else 0.0
        done_milestones = sum(1 for m in milestones if m["completed"])
        milestone_pct = round((done_milestones / len(milestones)) * 100, 1) if milestones else 0.0

        # Placement readiness score (0..100 weighted honestly from real records!)
        readiness = round(
            (avg_skill * 0.35)
            + (avg_goal * 0.2)
            + (min(100.0, avg_interview * 10.0) * 0.2)
            + (milestone_pct * 0.15)
            + ((100.0 if resume_meta else 0.0) * 0.1)
        )

        return {
            "readiness_pct": readiness,
            "goals": goals,
            "skills": skills,
            "avg_skill_pct": avg_skill,
            "jobs": jobs,
            "job_statuses": list(JOB_STATUSES),
            "project_statuses": list(PROJECT_STATUSES),
            "interviews": interviews,
            "avg_interview_score": avg_interview,
            "projects": projects,
            "milestones": milestones,
            "upcoming_deadlines": deadlines[:8],
            "resume_meta": resume_meta,
            "placement_tracks": PLACEMENT_TRACKS,
            "skill_categories": list(SKILL_CATEGORIES),
            "interview_types": list(INTERVIEW_TYPES),
        }

    def check_health(self) -> tuple[bool, str]:
        try:
            ov = self.get_dashboard_overview()
            return True, f"Career DB ready ({len(ov['jobs'])} jobs, {ov['readiness_pct']}% readiness)."
        except CareerStoreError as exc:
            return False, str(exc)
