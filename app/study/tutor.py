"""Interactive Study Tutor, MCQ Quiz Engine, Coding Tutor & Mock Interviewer (Phase 6).

Reuses the existing `ManiiBrain` (zero duplicate Gemini API initialization) and
optional `MemoryManager` (no duplicate memory storage).
Security: NEVER executes arbitrary Python/Java code (`exec`, `eval`, `subprocess`).
Python code uses safe `ast.parse()` for offline syntax checking only.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import threading
import uuid
from dataclasses import dataclass
from typing import Any

from app.brain import BrainError, ManiiBrain
from app.memory import MemoryManager
from app.study.store import StudyStore, resolve_difficulty, resolve_subject

logger = logging.getLogger(__name__)

_WAKE_PREFIX_RE = re.compile(r"^(?:hey\s+)?(?:nexora|manii)(?:\s+ai)?[,:\s]+", re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True)
class StudyCommandResult:
    reply: str
    action: str


def _extract_json_block(raw_text: str) -> Any:
    """Safely extract JSON object or array from Gemini output."""
    text = (raw_text or "").strip()
    fence = _CODE_FENCE_RE.search(text)
    candidate = fence.group(1).strip() if fence else text
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        start_obj = candidate.find("{")
        end_obj = candidate.rfind("}")
        if start_obj >= 0 and end_obj > start_obj:
            return json.loads(candidate[start_obj : end_obj + 1])
        raise ValueError("Model did not return valid JSON.")


def safe_python_syntax_check(code: str) -> str | None:
    """Check Python syntax safely using AST parsing (NEVER executes code!)."""
    try:
        ast.parse(code)
        return None
    except SyntaxError as exc:
        return f"Line {exc.lineno}: {exc.msg}"


class StudyManager:
    """Coordinates teaching, quizzes, coding review, mock interviews & voice commands."""

    def __init__(
        self,
        store: StudyStore,
        brain: ManiiBrain | None = None,
        memory_manager: MemoryManager | None = None,
    ) -> None:
        self.store = store
        self.brain = brain
        self.memory_manager = memory_manager
        self._lock = threading.Lock()
        self._active_interviews: dict[str, dict[str, Any]] = {}

    def _require_brain(self) -> ManiiBrain:
        if self.brain is None:
            raise BrainError("GEMINI_API_KEY is not configured yet. Update .env and restart.")
        return self.brain

    def _memory_hint(self, query: str) -> str:
        if self.memory_manager is None:
            return ""
        ctx, _ = self.memory_manager.get_context_for_query(query, limit=3)
        return f"\n\n{ctx}" if ctx else ""

    # ---------------- 1. INTERACTIVE LESSON ----------------
    def teach_topic(
        self,
        subject: str,
        topic: str,
        difficulty: str = "Beginner",
    ) -> dict[str, Any]:
        sub = resolve_subject(subject)
        diff = resolve_difficulty(difficulty)
        clean_topic = (topic or "").strip() or sub
        brain = self._require_brain()

        prompt = (
            f"You are NEXORA AI, a patient personal tutor teaching ONE focused topic at a time.\n"
            f"Subject: {sub}\nTopic: {clean_topic}\nLevel: {diff}\n"
            f"{self._memory_hint(f'{sub} {clean_topic}')}\n\n"
            "Teach using this exact structure (concise, beginner-friendly, do not add unrelated topics):\n"
            "1. **Concept Explanation** (clear & simple)\n"
            "2. **Real-World Example**\n"
            "3. **Code / Worked Example** (include line-by-line explanation)\n"
            "4. **Quick Practice Exercise** (1 small exercise for the student to try)"
        )
        lesson_text = brain.ask(prompt)
        progress = self.store.set_topic_progress(sub, clean_topic, diff, status="in_progress")
        return {
            "subject": sub,
            "topic": clean_topic,
            "difficulty": diff,
            "lesson": lesson_text,
            "progress": progress,
        }

    # ---------------- 2. SAFE CODING TUTOR ----------------
    def generate_coding_problem(
        self,
        language: str = "Python",
        difficulty: str = "Beginner",
        topic: str = "",
    ) -> dict[str, Any]:
        lang = "Java" if "java" in (language or "").lower() else "Python"
        diff = resolve_difficulty(difficulty)
        brain = self._require_brain()
        focus = topic.strip() or ("Loops & Functions" if diff == "Beginner" else "OOP & Data Structures")

        prompt = (
            f"Generate ONE {diff} {lang} coding practice problem focused on '{focus}'.\n"
            "Include:\n"
            "- **Title**\n- **Problem Statement**\n- **Sample Input & Output**\n"
            "- **2 Test Cases** (input -> expected output)\n- **1 Hint**\n"
            "Do NOT reveal the full solution yet."
        )
        problem_text = brain.ask(prompt)
        return {
            "language": lang,
            "difficulty": diff,
            "topic": focus,
            "problem": problem_text,
        }

    def review_code(
        self,
        language: str,
        code: str,
        mode: str = "explain",
        problem_title: str = "Practice Code",
        difficulty: str = "Beginner",
    ) -> dict[str, Any]:
        lang = "Java" if "java" in (language or "").lower() else "Python"
        clean_code = (code or "").strip()
        if not clean_code:
            raise ValueError("Please paste some code first.")
        if len(clean_code) > 6000:
            raise ValueError("Code snippet is too long (max 6000 characters).")

        syntax_error = safe_python_syntax_check(clean_code) if lang == "Python" else None
        brain = self._require_brain()

        mode_clean = (mode or "explain").strip().lower()
        syntax_note = (
            f"\nStatic Python AST syntax check found: {syntax_error}"
            if syntax_error
            else ("\nStatic Python AST syntax check: passed with no syntax errors." if lang == "Python" else "")
        )
        if mode_clean == "debug":
            instruction = (
                "Identify any syntax errors, runtime bugs, or logic mistakes, explain WHY they happen, "
                "and show the corrected code clearly. Do not claim you executed the code."
            )
        elif mode_clean == "assess":
            instruction = (
                f"Evaluate this solution for '{problem_title}' ({difficulty}). "
                "Walk through edge cases and sample test cases mentally (do not claim to execute it), "
                "give constructive feedback, suggest 1 improvement, and end with 'Score: X/10'."
            )
        else:
            instruction = (
                "Explain this code step by step, line by line, in beginner-friendly language."
            )

        prompt = (
            f"You are NEXORA AI's safe {lang} Coding Tutor.{syntax_note}\n"
            f"Task: {instruction}\n\n"
            f"```{lang.lower()}\n{clean_code}\n```"
        )
        feedback = brain.ask(prompt)

        score: float | None = None
        if mode_clean == "assess":
            m_score = re.search(r"score\s*[:=-]?\s*(\d+(?:\.\d+)?)\s*/\s*10", feedback, re.IGNORECASE)
            if m_score:
                score = max(0.0, min(10.0, float(m_score.group(1))))

        self.store.record_coding_practice(lang, problem_title, difficulty, clean_code, score, feedback)
        return {
            "language": lang,
            "mode": mode_clean,
            "syntax_error": syntax_error,
            "score": score,
            "feedback": feedback,
        }

    # ---------------- 3. MCQ QUIZ ENGINE ----------------
    def generate_quiz(
        self,
        subject: str,
        topic: str = "",
        difficulty: str = "Beginner",
        num_questions: int = 4,
    ) -> dict[str, Any]:
        sub = resolve_subject(subject)
        diff = resolve_difficulty(difficulty)
        clean_topic = (topic or "").strip() or sub
        count = max(2, min(8, int(num_questions)))
        prev = self.store.get_previous_quiz_questions(sub, limit=15)
        avoid_block = (
            "\nAvoid repeating these previously asked questions:\n- " + "\n- ".join(prev[:10])
            if prev
            else ""
        )

        brain = self._require_brain()
        prompt = (
            f"Generate {count} brand-new multiple-choice questions (MCQs) in valid JSON ONLY.\n"
            f"Subject: {sub}\nTopic: {clean_topic}\nDifficulty: {diff}{avoid_block}\n\n"
            "Return STRICT JSON array with objects matching:\n"
            '[{"question":"...","options":["A","B","C","D"],"answer_index":0,"explanation":"..."}]\n'
            "Rules: exactly 4 options per question, answer_index must be integer 0, 1, 2, or 3, "
            "concise clear explanation."
        )
        raw = brain.ask(prompt)
        parsed = _extract_json_block(raw)
        if not isinstance(parsed, list) or not parsed:
            raise ValueError("Could not parse quiz questions from Gemini. Please try again.")

        questions: list[dict[str, Any]] = []
        for idx, item in enumerate(parsed[:count]):
            if not isinstance(item, dict):
                continue
            opts = item.get("options") or []
            if len(opts) != 4:
                continue
            ans_idx = int(item.get("answer_index", 0))
            if ans_idx not in (0, 1, 2, 3):
                ans_idx = 0
            questions.append(
                {
                    "index": idx,
                    "question": str(item.get("question", "")).strip(),
                    "options": [str(o).strip() for o in opts],
                    "answer_index": ans_idx,
                    "explanation": str(item.get("explanation", "")).strip(),
                }
            )
        if not questions:
            raise ValueError("Quiz generator returned no valid 4-option MCQs.")

        return {
            "subject": sub,
            "topic": clean_topic,
            "difficulty": diff,
            "questions": questions,
        }

    def grade_quiz(
        self,
        subject: str,
        topic: str,
        difficulty: str,
        questions: list[dict[str, Any]],
        selected_indices: list[int],
    ) -> dict[str, Any]:
        score = 0
        weak_areas: list[str] = []
        asked: list[str] = []
        details: list[dict[str, Any]] = []

        for idx, q in enumerate(questions):
            chosen = selected_indices[idx] if idx < len(selected_indices) else -1
            correct = int(q.get("answer_index", 0))
            is_correct = chosen == correct
            if is_correct:
                score += 1
            else:
                weak_areas.append(str(q.get("question", ""))[:80])
            asked.append(str(q.get("question", ""))[:120])
            details.append(
                {
                    "index": idx,
                    "question": q.get("question", ""),
                    "selected_index": chosen,
                    "correct_index": correct,
                    "is_correct": is_correct,
                    "explanation": q.get("explanation", ""),
                }
            )

        attempt = self.store.record_quiz_attempt(
            subject=subject,
            topic=topic,
            difficulty=difficulty,
            total_questions=len(questions),
            score=score,
            weak_areas=weak_areas,
            asked_questions=asked,
        )
        return {
            "score": score,
            "total": len(questions),
            "percentage": attempt["percentage"],
            "details": details,
            "attempt": attempt,
        }

    # ---------------- 4. MOCK INTERVIEW SYSTEM ----------------
    def start_interview(self, subject: str, topic: str = "", total_questions: int = 3) -> dict[str, Any]:
        sub = resolve_subject(subject)
        clean_topic = (topic or "").strip() or sub
        count = max(1, min(6, int(total_questions)))
        brain = self._require_brain()

        q1 = brain.ask(
            f"You are conducting a technical mock interview for a software engineering candidate.\n"
            f"Subject: {sub}\nTopic: {clean_topic}\n"
            "Ask ONLY Interview Question 1 of "
            f"{count}. Keep it focused, clear, and one question only (no answers or hints)."
        )
        session_id = uuid.uuid4().hex[:10]
        with self._lock:
            self._active_interviews[session_id] = {
                "subject": sub,
                "topic": clean_topic,
                "total_questions": count,
                "current_q": q1,
                "history": [],
            }
        return {
            "session_id": session_id,
            "subject": sub,
            "topic": clean_topic,
            "question_number": 1,
            "total_questions": count,
            "question": q1,
        }

    def answer_interview(self, session_id: str, answer: str) -> dict[str, Any]:
        clean_ans = (answer or "").strip()
        if not clean_ans:
            raise ValueError("Please provide an answer (typed or spoken).")
        with self._lock:
            sess = self._active_interviews.get(session_id)
        if sess is None:
            raise ValueError("Interview session not found or already completed.")

        brain = self._require_brain()
        eval_prompt = (
            f"Evaluate this mock interview answer.\n"
            f"Subject: {sess['subject']} | Topic: {sess['topic']}\n"
            f"Question: {sess['current_q']}\n"
            f"Candidate Answer: {clean_ans}\n\n"
            "Provide:\n"
            "- **Technical Correctness & Missing Concepts**\n"
            "- **Constructive Feedback**\n"
            "- **Score: X/10** (explicit numeric score out of 10)"
        )
        feedback = brain.ask(eval_prompt)
        m_score = re.search(r"score\s*[:=-]?\s*(\d+(?:\.\d+)?)\s*/\s*10", feedback, re.IGNORECASE)
        score = max(0.0, min(10.0, float(m_score.group(1)))) if m_score else 6.0

        with self._lock:
            sess["history"].append(
                {
                    "question": sess["current_q"],
                    "answer": clean_ans,
                    "score": score,
                    "feedback": feedback,
                }
            )
            answered_count = len(sess["history"])
            total = sess["total_questions"]

        if answered_count >= total:
            report_data = self.finish_interview(session_id)
            return {
                "completed": True,
                "score": score,
                "feedback": feedback,
                "final_report": report_data,
            }

        prev_qs = "\n".join(f"- {h['question']}" for h in sess["history"])
        next_q = brain.ask(
            f"Ask ONLY Interview Question {answered_count + 1} of {total} on {sess['subject']} ({sess['topic']}).\n"
            f"Do not repeat these earlier questions:\n{prev_qs}\n"
            "Ask one concise question only."
        )
        with self._lock:
            sess["current_q"] = next_q
        return {
            "completed": False,
            "score": score,
            "feedback": feedback,
            "question_number": answered_count + 1,
            "total_questions": total,
            "next_question": next_q,
        }

    def finish_interview(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            sess = self._active_interviews.pop(session_id, None)
        if sess is None:
            raise ValueError("Interview session not found.")
        history = sess["history"]
        avg_score = sum(h["score"] for h in history) / len(history) if history else 0.0
        strengths = "Strong grasp on core concepts." if avg_score >= 7 else "Good attempt on foundational points."
        weaknesses = "Review deeper edge cases and missing terminology." if avg_score < 8 else "Minor polish on conciseness."
        report_lines = [
            f"Mock Interview Report — {sess['subject']} ({sess['topic']})",
            f"Average Score: {avg_score:.1f}/10 ({len(history)} question(s))",
            f"Strengths: {strengths}",
            f"Areas to Improve: {weaknesses}",
        ]
        report = "\n".join(report_lines)
        saved = self.store.record_interview_session(
            subject=sess["subject"],
            topic=sess["topic"],
            total_questions=len(history),
            avg_score=avg_score,
            strengths=strengths,
            weaknesses=weaknesses,
            report=report,
        )
        return {"report": report, "avg_score": round(avg_score, 1), "session": saved}

    # ---------------- 5. VOICE / TEXT CHAT COMMANDS ----------------
    def handle_command(self, raw_message: str) -> StudyCommandResult | None:
        cleaned = _WAKE_PREFIX_RE.sub("", (raw_message or "").strip()).strip()
        lowered = cleaned.lower().rstrip(".!?")

        if re.search(r"\b(show|view|check)\s+(?:my\s+)?learning\s+progress\b", lowered) or lowered == "/progress":
            ov = self.store.get_progress_overview()
            reply = (
                f"Learning Progress Summary:\n"
                f"- Overall topic progress: {ov['overall_progress_pct']}% ({ov['topics_completed']}/{ov['total_topics']} topics)\n"
                f"- Quizzes taken: {ov['quiz_count']} (avg {ov['avg_quiz_pct']}%)\n"
                f"- Coding reviews: {ov['coding_count']} | Mock interviews: {ov['interview_count']}\n"
                f"- Current streak: {ov['streak_days']} day(s)\n"
                f"Open the Study Assistant tab for full charts, quizzes, and coding practice."
            )
            return StudyCommandResult(reply=reply, action="progress")

        m_teach = re.match(r"^(?:teach\s+me|lesson\s+on)\s+(.+)$", cleaned, re.IGNORECASE)
        if m_teach:
            phrase = m_teach.group(1).strip().rstrip(".")
            sub = resolve_subject(phrase)
            diff = resolve_difficulty(phrase)
            try:
                res = self.teach_topic(sub, phrase, diff)
                return StudyCommandResult(reply=res["lesson"], action="lesson")
            except BrainError as exc:
                return StudyCommandResult(reply=str(exc), action="error")

        m_quiz = re.match(r"^(?:start|give\s+me|create)\s+(?:a|an)?\s*(.+?)\s+(?:quiz|test|mcq)\b", cleaned, re.IGNORECASE)
        if m_quiz:
            phrase = m_quiz.group(1).strip()
            sub = resolve_subject(phrase)
            diff = resolve_difficulty(phrase)
            try:
                quiz = self.generate_quiz(sub, topic=phrase, difficulty=diff, num_questions=3)
                lines = [f"Quick {diff} {sub} Quiz (open Study Assistant -> MCQ Quiz for interactive grading!):"]
                for idx, q in enumerate(quiz["questions"], start=1):
                    lines.append(f"\nQ{idx}. {q['question']}")
                    for o_idx, opt in enumerate(q["options"]):
                        lines.append(f"   {chr(65 + o_idx)}) {opt}")
                return StudyCommandResult(reply="\n".join(lines), action="quiz")
            except (BrainError, ValueError) as exc:
                return StudyCommandResult(reply=str(exc), action="error")

        m_int = re.match(r"^(?:conduct|start)\s+(?:a\s+)?mock\s+interview\s+(?:on|for)\s+(.+)$", cleaned, re.IGNORECASE)
        if m_int:
            phrase = m_int.group(1).strip().rstrip(".")
            sub = resolve_subject(phrase)
            try:
                res = self.start_interview(sub, topic=phrase, total_questions=3)
                reply = (
                    f"Starting Mock Interview ({res['subject']} — {res['topic']}).\n"
                    f"Question 1/{res['total_questions']}: {res['question']}\n"
                    "(Tip: open Study Assistant -> Mock Interview for scored tracking & final report!)"
                )
                return StudyCommandResult(reply=reply, action="interview")
            except BrainError as exc:
                return StudyCommandResult(reply=str(exc), action="error")

        return None
