"""Career & Placement Mentor reusing existing Gemini, Memory, and Web Search modules (Phase 7).

Security & honesty guarantees:
- Never invents qualifications, experience, achievements, or certifications.
- Never fabricates job vacancies; live search always includes source links & retrieval timestamp.
- Never submits job applications, sends emails, or publishes personal resume information.
"""

from __future__ import annotations

import io
import logging
import re
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from app.brain import BrainError, ManiiBrain
from app.career.store import CareerStore
from app.memory import MemoryManager
from app.tools import search_web

logger = logging.getLogger(__name__)

_WAKE_PREFIX_RE = re.compile(r"^(?:hey\s+)?(?:nexora|manii)(?:\s+ai)?[,:\s]+", re.IGNORECASE)


@dataclass(frozen=True)
class CareerCommandResult:
    reply: str
    action: str
    sources: list[dict[str, str]] | None = None


def extract_resume_text(filename: str, content_bytes: bytes) -> str:
    """Extract plain text from uploaded `.txt`, `.md`, or `.pdf` resume locally."""
    if not content_bytes:
        raise ValueError("Uploaded file is empty.")
    if len(content_bytes) > 5 * 1024 * 1024:
        raise ValueError("Resume file is too large (max 5 MB).")

    ext = (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else "txt"
    if ext in ("txt", "md"):
        return content_bytes.decode("utf-8", errors="replace").strip()

    if ext == "pdf":
        try:
            from pypdf import PdfReader  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ValueError(
                "PDF reading requires pypdf. Paste your resume text directly or upload a .txt file."
            ) from exc
        reader = PdfReader(io.BytesIO(content_bytes))
        pages = [(p.extract_text() or "").strip() for p in reader.pages[:8]]
        text = "\n\n".join(p for p in pages if p).strip()
        if not text:
            raise ValueError("Could not extract text from PDF. Paste the resume text directly instead.")
        return text

    raise ValueError("Supported resume formats: .txt, .md, or .pdf.")


class CareerManager:
    """Coordinates resume coaching, job search, skill gaps, interviews & portfolio."""

    def __init__(
        self,
        store: CareerStore,
        brain: ManiiBrain | None = None,
        memory_manager: MemoryManager | None = None,
        search_fn: Callable[..., Any] | None = None,
    ) -> None:
        self.store = store
        self.brain = brain
        self.memory_manager = memory_manager
        self.search_fn = search_fn or search_web
        self._lock = threading.Lock()
        self._active_interviews: dict[str, dict[str, Any]] = {}

    def _require_brain(self) -> ManiiBrain:
        if self.brain is None:
            raise BrainError("GEMINI_API_KEY is not configured yet. Update .env and restart.")
        return self.brain

    # ---------------- RESUME ASSISTANT ----------------
    def assist_resume(
        self,
        resume_text: str,
        target_role: str = "Software Engineer",
        mode: str = "review",
        filename: str = "pasted_resume.txt",
        job_description: str = "",
    ) -> dict[str, Any]:
        cleaned = (resume_text or "").strip()
        if not cleaned:
            raise ValueError("Please paste or upload your resume text first.")
        if len(cleaned) > 12000:
            raise ValueError("Resume text is too long (max 12,000 characters).")

        brain = self._require_brain()
        mode_map = {
            "review": "Give a clear resume review: strengths, weak spots, missing sections, and top 5 concrete improvements.",
            "ats": "Suggest ATS-friendly formatting, clear section headers, keyword alignment (only for real skills present), and readability improvements.",
            "skills": "Reorganize and improve the Skills section cleanly by category using ONLY skills clearly stated in the resume.",
            "project_bullets": "Rewrite the project descriptions into crisp action-verb bullet points without inventing metrics or fake results.",
            "summary": "Write 2 concise professional summary options tailored to the target role using ONLY real facts in the resume.",
            "customize": f"Customize recommendations for the target role/JD below:\n{job_description[:2000]}",
        }
        task_instruction = mode_map.get(mode.lower(), mode_map["review"])

        prompt = (
            "You are NEXORA AI's ethical Career & Resume Mentor.\n"
            f"Target Role: {target_role or 'Software Engineer'}\n"
            f"Task: {task_instruction}\n\n"
            "STRICT RULE: Never invent qualifications, work experience, achievements, percentages, "
            "or certifications that do not appear in the resume below. Clearly flag where the "
            "candidate should add their own real details.\n\n"
            f"Resume Text:\n{cleaned}"
        )
        feedback = brain.ask(prompt)
        meta = self.store.update_resume_meta(filename=filename, target_role=target_role, mode=mode)
        return {"mode": mode, "target_role": target_role, "feedback": feedback, "resume_meta": meta}

    # ---------------- LIVE JOB & INTERNSHIP SEARCH ----------------
    def find_opportunities(self, query: str, max_results: int = 5) -> dict[str, Any]:
        cleaned = (query or "").strip()
        if not cleaned:
            raise ValueError("Please provide a job or internship search query.")
        retrieved_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        raw_results = self.search_fn(cleaned, max_results=max_results)
        opportunities = [item.to_dict() for item in raw_results]
        note = (
            f"Retrieved live at {retrieved_at}. Always open the source link to confirm the "
            "vacancy is still active before applying."
        )
        return {
            "query": cleaned,
            "retrieved_at": retrieved_at,
            "note": note,
            "opportunities": opportunities,
        }

    # ---------------- SKILL GAP ROADMAP ----------------
    def analyze_and_advise_skill_gap(
        self,
        required_skills: str,
        target_role: str = "Software Engineer",
    ) -> dict[str, Any]:
        gap = self.store.analyze_skill_gap(required_skills)
        roadmap = ""
        if self.brain is not None and gap["missing_skills"]:
            missing_names = ", ".join(m["skill"] for m in gap["missing_skills"])
            roadmap = self.brain.ask(
                f"Create a concise, practical week-by-week improvement roadmap for a candidate "
                f"targeting '{target_role}' who needs to strengthen these skills: {missing_names}. "
                "Keep steps ordered by priority."
            )
        gap["roadmap"] = roadmap
        return gap

    # ---------------- PROJECT / README IMPROVER ----------------
    def improve_project(self, project_id: int, mode: str = "description") -> dict[str, Any]:
        proj = self.store.get_project(project_id)
        if proj is None:
            raise ValueError(f"Project #{project_id} not found.")
        brain = self._require_brain()
        task = (
            "Generate a clean, ready-to-paste GitHub README.md structure (Overview, Features, Tech Stack, Setup, Future Work) using only the facts below."
            if mode == "readme"
            else "Write 3 strong resume-ready bullet points and a concise portfolio summary using only the facts below (do NOT invent fake metrics)."
        )
        prompt = (
            f"Task: {task}\n\n"
            f"Project: {proj['name']}\n"
            f"Description: {proj['description']}\n"
            f"Technologies: {proj['technologies']}\n"
            f"Skills Demonstrated: {proj['skills_demonstrated']}\n"
            f"Status: {proj['status']}\n"
        )
        return {"project": proj, "mode": mode, "output": brain.ask(prompt)}

    # ---------------- ADAPTIVE INTERVIEW COACH ----------------
    def start_interview(
        self,
        interview_type: str = "Technical",
        topic: str = "Python",
        company: str = "",
        total_questions: int = 3,
    ) -> dict[str, Any]:
        brain = self._require_brain()
        difficulty = self.store.recommended_interview_difficulty(interview_type)
        count = max(1, min(6, int(total_questions)))
        company_note = f" tailored for {company}" if company.strip() else ""
        q1 = brain.ask(
            f"You are conducting a {difficulty}-level {interview_type} mock interview{company_note} "
            f"focused on '{topic}'. Ask ONLY Question 1 of {count}. One concise question, no hints."
        )
        session_id = uuid.uuid4().hex[:10]
        with self._lock:
            self._active_interviews[session_id] = {
                "interview_type": interview_type,
                "topic": topic,
                "company": company,
                "difficulty": difficulty,
                "total_questions": count,
                "current_q": q1,
                "history": [],
            }
        return {
            "session_id": session_id,
            "interview_type": interview_type,
            "topic": topic,
            "company": company,
            "difficulty": difficulty,
            "question_number": 1,
            "total_questions": count,
            "question": q1,
        }

    def answer_interview(self, session_id: str, answer: str) -> dict[str, Any]:
        clean_ans = (answer or "").strip()
        if not clean_ans:
            raise ValueError("Please provide an answer (typed or voice).")
        with self._lock:
            sess = self._active_interviews.get(session_id)
        if sess is None:
            raise ValueError("Interview session not found or already completed.")

        brain = self._require_brain()
        feedback = brain.ask(
            f"Evaluate this {sess['difficulty']} {sess['interview_type']} interview answer.\n"
            f"Topic: {sess['topic']}\nQuestion: {sess['current_q']}\n"
            f"Candidate Answer: {clean_ans}\n\n"
            "Give:\n- **Strengths**\n- **Weaknesses / Missing Points**\n"
            "- **Improvement Suggestion**\n- **Score: X/10**"
        )
        m_score = re.search(r"score\s*[:=-]?\s*(\d+(?:\.\d+)?)\s*/\s*10", feedback, re.IGNORECASE)
        score = max(0.0, min(10.0, float(m_score.group(1)))) if m_score else 6.0

        with self._lock:
            sess["history"].append({"question": sess["current_q"], "answer": clean_ans, "score": score})
            done_count = len(sess["history"])
            total = sess["total_questions"]

        if done_count >= total:
            with self._lock:
                finished = self._active_interviews.pop(session_id, sess)
            avg = sum(h["score"] for h in finished["history"]) / len(finished["history"])
            strengths = "Solid structure and clarity." if avg >= 7 else "Demonstrated foundational understanding."
            weaknesses = "Needs deeper examples and edge-case coverage." if avg < 8 else "Minor conciseness polish."
            suggestions = "Practice articulating trade-offs and concise STAR stories." if finished["interview_type"] == "HR" else "Review core internals and practice aloud."
            report = (
                f"{finished['interview_type']} Interview Report — {finished['topic']} ({finished['difficulty']})\n"
                f"Average Score: {avg:.1f}/10 ({len(finished['history'])} questions)\n"
                f"Strengths: {strengths}\nWeaknesses: {weaknesses}\nSuggestions: {suggestions}"
            )
            saved = self.store.record_interview(
                interview_type=finished["interview_type"],
                topic=finished["topic"],
                company=finished["company"],
                difficulty=finished["difficulty"],
                total_questions=len(finished["history"]),
                avg_score=avg,
                strengths=strengths,
                weaknesses=weaknesses,
                suggestions=suggestions,
                report=report,
            )
            return {"completed": True, "score": score, "feedback": feedback, "final_report": report, "session": saved}

        prev = "\n".join(f"- {h['question']}" for h in sess["history"])
        next_q = brain.ask(
            f"Ask ONLY Question {done_count + 1} of {total} for this {sess['difficulty']} "
            f"{sess['interview_type']} interview on '{sess['topic']}'. Do not repeat:\n{prev}"
        )
        with self._lock:
            sess["current_q"] = next_q
        return {
            "completed": False,
            "score": score,
            "feedback": feedback,
            "question_number": done_count + 1,
            "total_questions": total,
            "next_question": next_q,
        }

    # ---------------- VOICE / TEXT COMMANDS ----------------
    def handle_command(self, raw_message: str) -> CareerCommandResult | None:
        cleaned = _WAKE_PREFIX_RE.sub("", (raw_message or "").strip()).strip()
        lowered = cleaned.lower().rstrip(".!?")

        if re.search(r"\b(show|check|view)\s+(?:my\s+)?career\s+progress\b", lowered):
            ov = self.store.get_dashboard_overview()
            reply = (
                f"Career Readiness Summary:\n"
                f"- Overall readiness: {ov['readiness_pct']}%\n"
                f"- Active goals: {len(ov['goals'])}\n"
                f"- Tracked skills: {len(ov['skills'])} (avg {ov['avg_skill_pct']}%)\n"
                f"- Job applications: {len(ov['jobs'])}\n"
                f"- Portfolio projects: {len(ov['projects'])}\n"
                f"- Career interviews: {len(ov['interviews'])} (avg {ov['avg_interview_score']}/10)\n"
                "Open Career Assistant for full dashboards, resume review, and job tracking."
            )
            return CareerCommandResult(reply=reply, action="progress")

        m_jobs = re.match(r"^(?:find|search)\s+(?:current\s+)?(.+?(?:internship|internships|job|jobs|opening|openings).*)$", cleaned, re.IGNORECASE)
        if m_jobs:
            q = m_jobs.group(1).strip().rstrip(".")
            found = self.find_opportunities(q, max_results=4)
            if not found["opportunities"]:
                return CareerCommandResult(
                    reply=f"No live listings returned for '{q}' right now (retrieved {found['retrieved_at']}). Try a broader role/location keyword.",
                    action="job_search",
                )
            lines = [f"Live search results for '{q}' (retrieved {found['retrieved_at']}):"]
            for o in found["opportunities"]:
                lines.append(f"- [{o['source']}] {o['title']}")
            lines.append(found["note"])
            return CareerCommandResult(reply="\n".join(lines), action="job_search", sources=found["opportunities"])

        if re.search(r"\breview\s+(?:my\s+)?resume\b", lowered):
            return CareerCommandResult(
                reply="Open **Career Assistant → Resume** to paste or upload your resume (.txt, .md, or .pdf) for a safe review, ATS tips, and customized summary — your resume stays private on your laptop.",
                action="resume_guide",
            )

        if re.search(r"\bcompanies\s+matching\s+my\s+skills\b", lowered):
            skills = [s["name"] for s in self.store.list_skills()[:6]]
            if not skills:
                return CareerCommandResult(
                    reply="Add your current skills in **Career Assistant → Skill Gap** first so I can match roles and companies accurately.",
                    action="skills_needed",
                )
            found = self.find_opportunities(f"software engineer hiring {' '.join(skills[:3])}", max_results=4)
            lines = [f"Companies/news matching your skills ({', '.join(skills[:4])}), retrieved {found['retrieved_at']}:"]
            for o in found["opportunities"]:
                lines.append(f"- [{o['source']}] {o['title']}")
            lines.append(found["note"])
            return CareerCommandResult(reply="\n".join(lines), action="company_match", sources=found["opportunities"])

        m_int = re.match(r"^(?:conduct|start)\s+(?:a\s+)?(.+?)\s+(technical|hr)\s+interview\b", cleaned, re.IGNORECASE)
        if m_int:
            topic = m_int.group(1).strip()
            itype = "HR" if m_int.group(2).lower() == "hr" else "Technical"
            try:
                res = self.start_interview(interview_type=itype, topic=topic, total_questions=3)
                return CareerCommandResult(
                    reply=(
                        f"Starting {res['difficulty']} {itype} Interview on {topic}.\n"
                        f"Question 1/{res['total_questions']}: {res['question']}\n"
                        "(Open Career Assistant → Interview Coach for scored feedback & reports.)"
                    ),
                    action="interview",
                )
            except BrainError as exc:
                return CareerCommandResult(reply=str(exc), action="error")

        if re.search(r"\bcreate\s+(?:a\s+)?placement\s+(?:preparation\s+)?plan\b", lowered):
            brain = self._require_brain()
            goals = ", ".join(g["target_role"] or g["title"] for g in self.store.list_goals()[:2]) or "Software Engineer"
            plan = brain.ask(
                f"Create a concise 4-week placement preparation plan for a student targeting '{goals}', "
                "covering Technical (Python, Java, SQL, DSA, ML/GenAI), Aptitude, and Communication."
            )
            return CareerCommandResult(reply=plan, action="prep_plan")

        return None
