"""Phase 10: Safe Diagnostics, Secret-Redacting Logging & SQLite Backup/Restore.

Lightweight stdlib-only module optimized for Windows and 8 GB RAM laptops.
Never exposes API keys, passwords, or private user content in logs or reports.
"""

from __future__ import annotations

import logging
import platform
import re
import sqlite3
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from app import __version__
from app.config import PROJECT_ROOT, Settings

DEFAULT_LOGS_DIR = PROJECT_ROOT / "logs"
DEFAULT_BACKUP_DIR = PROJECT_ROOT / "data" / "backups"

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z\-_]{10,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{10,}"),
    re.compile(r"(Bearer\s+)[0-9A-Za-z\-_\.]{10,}", re.IGNORECASE),
    re.compile(r"(api[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\"'\s&]{6,}", re.IGNORECASE),
)


def redact_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Replace API keys and token-like patterns with `[REDACTED]`."""
    cleaned = str(text or "")
    for secret in extra_secrets:
        if secret and len(secret) >= 6 and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 1:
            cleaned = pat.sub(r"\1[REDACTED]", cleaned)
        else:
            cleaned = pat.sub("[REDACTED]", cleaned)
    return cleaned


class SecretRedactingFilter(logging.Filter):
    """Logging filter preventing accidental API key or token leakage."""

    def __init__(self, extra_secrets: tuple[str, ...] = ()) -> None:
        super().__init__()
        self._extra_secrets = tuple(s for s in extra_secrets if s and len(s) >= 6)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_secrets(rendered, self._extra_secrets)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True


def attach_rotating_file_handler(
    log_dir: Path | None = None,
    log_level: str = "INFO",
    extra_secrets: tuple[str, ...] = (),
) -> Path | None:
    """Attach a small rotating file handler (1 MB x 3 backups) with secret redaction."""
    target_dir = log_dir or DEFAULT_LOGS_DIR
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        log_path = target_dir / "manii_ai.log"
        root = logging.getLogger()
        for existing in root.handlers:
            if isinstance(existing, RotatingFileHandler) and Path(existing.baseFilename) == log_path.resolve():
                return log_path

        handler = RotatingFileHandler(
            str(log_path),
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setLevel(getattr(logging, log_level.upper(), logging.INFO))
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        handler.addFilter(SecretRedactingFilter(extra_secrets=extra_secrets))
        root.addHandler(handler)
        return log_path
    except OSError:
        return None


def check_sqlite_db(db_path: Path) -> dict[str, Any]:
    """Run read-only PRAGMA integrity_check and row counts on a SQLite file."""
    path = Path(db_path)
    if not path.exists():
        return {"name": path.name, "exists": False, "integrity": "missing", "tables": {}}
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5.0)
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        tables = [
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if not r[0].startswith("sqlite_")
        ]
        counts = {
            t: int(conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0])
            for t in tables
        }
        return {
            "name": path.name,
            "exists": True,
            "size_bytes": path.stat().st_size,
            "integrity": integrity,
            "tables": counts,
        }
    except sqlite3.Error as exc:
        return {"name": path.name, "exists": True, "integrity": f"error: {exc}", "tables": {}}
    finally:
        if conn is not None:
            conn.close()


def backup_sqlite_db(source_db: Path, backup_dir: Path | None = None) -> Path:
    """Create an atomic, consistent backup of a SQLite database using sqlite3.backup()."""
    src = Path(source_db)
    if not src.exists():
        raise FileNotFoundError(f"Database not found: {src.name}")
    target_dir = backup_dir or DEFAULT_BACKUP_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = target_dir / f"{src.stem}_{stamp}.db"
    src_conn = sqlite3.connect(str(src), timeout=5.0)
    dst_conn = sqlite3.connect(str(dest), timeout=5.0)
    try:
        src_conn.backup(dst_conn)
        integrity = dst_conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"Backup integrity check failed: {integrity}")
    finally:
        dst_conn.close()
        src_conn.close()
    return dest


def restore_sqlite_db(backup_file: Path, target_db: Path) -> Path:
    """Safely restore a verified backup into `target_db`, making a pre-restore safety copy first."""
    bak = Path(backup_file)
    dst = Path(target_db)
    if not bak.exists():
        raise FileNotFoundError(f"Backup file not found: {bak.name}")

    check = check_sqlite_db(bak)
    if check["integrity"] != "ok":
        raise ValueError(f"Refusing to restore corrupt backup ({check['integrity']}).")

    if dst.exists():
        backup_sqlite_db(dst, backup_dir=bak.parent)

    dst.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(bak), timeout=5.0)
    dst_conn = sqlite3.connect(str(dst), timeout=5.0)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    return dst


def backup_all_databases(settings: Settings, backup_dir: Path | None = None) -> list[dict[str, Any]]:
    """Create atomic backups for all existing NEXORA AI SQLite databases."""
    results: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for path in (settings.memory_db_path, settings.life_db_path, settings.study_db_path):
        resolved = path.resolve()
        if resolved in seen or not path.exists():
            continue
        seen.add(resolved)
        dest = backup_sqlite_db(path, backup_dir=backup_dir)
        results.append(
            {
                "source": path.name,
                "backup_file": dest.name,
                "size_bytes": dest.stat().st_size,
            }
        )
    return results


def build_diagnostics_report(
    settings: Settings,
    *,
    ai_ready: bool = False,
    mic_ready: bool = False,
    tts_ready: bool = False,
    web_search_ready: bool = True,
    memory_ready: bool = False,
    life_ready: bool = False,
    study_ready: bool = False,
    career_ready: bool = False,
    automation_ready: bool = False,
) -> dict[str, Any]:
    """Generate a safe, non-secret diagnostic snapshot of NEXORA AI."""
    return {
        "app_name": settings.assistant_name,
        "app_version": __version__,
        "python_version": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "timezone": settings.app_timezone,
        "model": settings.gemini_model,
        "api_key_status": settings.masked_api_key(),
        "ai_ready": ai_ready,
        "voice": {"mic_ready": mic_ready, "tts_ready": tts_ready, "enabled": settings.voice_enabled},
        "web_search_ready": web_search_ready,
        "databases": [
            check_sqlite_db(settings.memory_db_path),
            check_sqlite_db(settings.life_db_path),
            check_sqlite_db(settings.study_db_path),
        ],
        "modules": {
            "ai_brain": ai_ready,
            "voice_assistant": mic_ready or tts_ready,
            "web_search": web_search_ready,
            "personal_memory": memory_ready,
            "daily_life_manager": life_ready,
            "study_assistant": study_ready,
            "career_assistant": career_ready,
            "automation_engine": automation_ready,
            "dashboard_ui": True,
            "wake_word_detection": False,
            "cloud_deployment": False,
        },
        "executable": sys.executable,
    }
