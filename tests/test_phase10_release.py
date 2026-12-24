"""Phase 10 release tests: security, diagnostics, backup/restore, headers & upload limits."""

from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import __version__
from app.api import create_app
from app.automation import AutomationEngine, AutomationStore
from app.brain import ManiiBrain
from app.career import CareerManager, CareerStore
from app.config import PROJECT_ROOT, Settings
from app.diagnostics import (
    SecretRedactingFilter,
    backup_sqlite_db,
    build_diagnostics_report,
    check_sqlite_db,
    redact_secrets,
    restore_sqlite_db,
)
from app.memory import MemoryManager, MemoryStore
from app.study import StudyManager, StudyStore
from app.tasks import DailyLifeManager, DailyLifeStore
from app.voice import VoiceSpeaker


class _MockListener:
    language = "en-US"

    def check_microphone(self) -> tuple[bool, str]:
        return True, "Mic ready"


class _MockGemini:
    def __init__(self) -> None:
        self.models = SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(text="OK", candidates=[])
        )

    def close(self) -> None:
        pass


class Phase10ReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.secret = "AIzaSyPhase10SecretKey987654"
        self.mem_db = self.root / "mem.db"
        self.life_db = self.root / "life.db"
        self.study_db = self.root / "study.db"
        self.backup_dir = self.root / "backups"

        self.mem_store = MemoryStore(self.mem_db)
        self.life_store = DailyLifeStore(self.life_db)
        self.study_store = StudyStore(self.study_db)
        self.career_store = CareerStore(self.study_db)
        self.auto_store = AutomationStore(self.life_db)
        self.engine = AutomationEngine(
            self.auto_store,
            life_store=self.life_store,
            study_store=self.study_store,
            career_store=self.career_store,
            approved_base_dir=self.root / "data",
        )
        self.settings = Settings(
            gemini_api_key=self.secret,
            memory_db_path=self.mem_db,
            life_db_path=self.life_db,
            study_db_path=self.study_db,
            app_timezone="Asia/Kolkata",
        )
        self.brain = ManiiBrain(self.settings, client=_MockGemini())
        self.app = create_app(
            settings=self.settings,
            brain=self.brain,
            listener=_MockListener(),
            speaker=VoiceSpeaker(enabled=False),
            memory_manager=MemoryManager(self.mem_store),
            life_manager=DailyLifeManager(self.life_store),
            study_manager=StudyManager(self.study_store),
            career_manager=CareerManager(self.career_store),
            automation_engine=self.engine,
        )

    def tearDown(self) -> None:
        self.engine.stop()
        self._tmp.cleanup()

    def test_secret_redaction_in_logs_and_helpers(self) -> None:
        self.assertNotIn(self.secret, redact_secrets(f"Key leaked: {self.secret}"))
        self.assertNotIn("sk-1234567890abcdef", redact_secrets("Bearer sk-1234567890abcdef"))

        filt = SecretRedactingFilter(extra_secrets=(self.secret,))
        rec = logging.LogRecord("test", logging.INFO, "", 1, f"Using key {self.secret}", (), None)
        filt.filter(rec)
        self.assertNotIn(self.secret, rec.getMessage())
        self.assertIn("[REDACTED]", rec.getMessage())

    def test_sqlite_atomic_backup_integrity_and_restore(self) -> None:
        self.life_store.add_task("Keep me safe", priority="high")
        bak = backup_sqlite_db(self.life_db, backup_dir=self.backup_dir)
        self.assertTrue(bak.exists())
        self.assertEqual(check_sqlite_db(bak)["integrity"], "ok")

        # Restore into a fresh target DB
        restored_path = self.root / "restored_life.db"
        restore_sqlite_db(bak, restored_path)
        restored_store = DailyLifeStore(restored_path)
        self.assertEqual(len(restored_store.list_tasks()), 1)
        self.assertEqual(restored_store.list_tasks()[0].title, "Keep me safe")

        # Corrupt backup refused cleanly
        bad_bak = self.root / "corrupt.db"
        bad_bak.write_bytes(b"not a sqlite file")
        with self.assertRaises(ValueError):
            restore_sqlite_db(bad_bak, self.root / "should_not_exist.db")

    def test_diagnostics_security_headers_and_upload_limit(self) -> None:
        report = build_diagnostics_report(self.settings, ai_ready=True, memory_ready=True)
        self.assertEqual(report["app_version"], __version__)
        self.assertEqual(report["api_key_status"], "<configured>")
        self.assertNotIn(self.secret, str(report))
        self.assertFalse(report["modules"]["wake_word_detection"])

        with TestClient(self.app) as client:
            resp = client.get("/api/diagnostics")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(resp.headers.get("x-frame-options"), "DENY")
            self.assertEqual(resp.headers.get("referrer-policy"), "no-referrer")
            self.assertIn("default-src 'self'", resp.headers.get("content-security-policy", ""))
            self.assertNotIn(self.secret, resp.text)

            # Backup endpoint works without exposing secret
            bak_resp = client.post("/api/system/backup")
            self.assertEqual(bak_resp.status_code, 200)
            self.assertTrue(bak_resp.json()["ok"])

            # Clean up any backup files created inside project data/backups by this test
            for item in bak_resp.json().get("backups", []):
                p = PROJECT_ROOT / "data" / "backups" / item["backup_file"]
                if p.exists() and item["backup_file"].startswith(("mem_", "life_", "study_")):
                    p.unlink()

            # Oversized resume (>5 MB) rejected with 413
            oversized = b"A" * (5 * 1024 * 1024 + 10)
            up = client.post(
                "/api/career/resume/upload",
                files={"file": ("big.txt", oversized, "text/plain")},
                data={"target_role": "SDE", "mode": "review"},
            )
            self.assertEqual(up.status_code, 413)

    def test_release_files_exist_and_no_secret_in_startup_script(self) -> None:
        for fname in ("start_nexora.bat", "start_manii.bat", "INSTALLATION.md", "USER_GUIDE.md", "SECURITY.md", "requirements.txt", ".env.example"):
            self.assertTrue((PROJECT_ROOT / fname).exists(), f"Missing {fname}")
        bat = (PROJECT_ROOT / "start_nexora.bat").read_text(encoding="utf-8")
        self.assertIn("NEXORA AI", bat)
        self.assertNotIn("AIza", bat)


if __name__ == "__main__":
    unittest.main()
