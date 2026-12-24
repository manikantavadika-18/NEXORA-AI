"""MANII AI - Phase 2 Command-Line Interface (Text + Voice).

Usage:
    python main.py                  # Start interactive text chat
    python main.py --ui             # Launch modern desktop-style web UI
    python main.py --voice          # Start continuous voice conversation
    python main.py --voice-check    # Check microphone & TTS speaker safely
    python main.py --check          # Verify setup safely (never prints secrets)
    python main.py --once "Hello"   # Send a single message and exit
"""

from __future__ import annotations

import argparse
import sys

from app import __version__
from app.agents import ManiiAgent
from app.automation import AutomationEngine, AutomationStore, AutomationStoreError
from app.brain import BrainError, ManiiBrain, MissingApiKeyError
from app.config import ConfigError, Settings, configure_logging, load_settings
from app.career import CareerManager, CareerStore, CareerStoreError
from app.memory import MemoryManager, MemoryStore, MemoryStoreError, format_memories_list
from app.study import StudyManager, StudyStore, StudyStoreError
from app.tasks import DailyLifeManager, DailyLifeStore, LifeStoreError, ReminderNotifier
from app.voice import VoiceListener, VoiceSession, VoiceSpeaker, list_input_devices


def format_help_text(assistant_name: str) -> str:
    """Return the local CLI help message."""
    return (
        f"\n{assistant_name} v{__version__} - Phase 8 (Automation Engine)\n"
        "Available commands (work offline too):\n"
        "  /voice   Switch to continuous voice conversation mode\n"
        "  /memory  Show saved personal memories from SQLite\n"
        "  /tasks   Show pending tasks\n"
        "  /summary Show today's daily summary\n"
        "  /help    Show this help message\n"
        "  /status  Show safe configuration and session status\n"
        "  /reset   Clear current conversation context\n"
        "  /exit    Quit the assistant (also /quit, exit, quit)\n"
    )


def format_status_text(settings: Settings, turn_count: int = 0) -> str:
    """Return a non-secret status summary safe to display on screen."""
    summary = settings.safe_summary()
    return (
        "\n--- Status ---\n"
        f"Assistant   : {summary['assistant_name']}\n"
        f"Version     : {__version__} (Phase 3)\n"
        f"API Key     : {summary['gemini_api_key']}\n"
        f"Model       : {summary['gemini_model']}\n"
        f"Temperature : {summary['gemini_temperature']}\n"
        f"Max Tokens  : {summary['gemini_max_output_tokens']}\n"
        f"History Cap : {summary['gemini_max_history_turns']} turns\n"
        f"Memory DB   : {summary['memory_db_name']}\n"
        f"Voice TTS   : {'enabled' if summary['voice_enabled'] else 'disabled'} "
        f"(rate={summary['voice_rate']}, vol={summary['voice_volume']})\n"
        f"STT Lang    : {summary['voice_language']}\n"
        f"Turns Used  : {turn_count}\n"
        "--------------"
    )


def handle_local_command(
    raw_input: str,
    settings: Settings,
    brain: ManiiBrain | None,
) -> tuple[bool, bool, str | None]:
    """Handle built-in local CLI commands.

    Returns a tuple: (was_command, should_exit, output_message).
    """
    command = raw_input.strip().lower()

    if command in ("/exit", "/quit", "exit", "quit"):
        return True, True, f"Goodbye! See you next time from {settings.assistant_name}."

    if command == "/help":
        return True, False, format_help_text(settings.assistant_name)

    if command == "/status":
        turns = brain.turn_count if brain is not None else 0
        return True, False, format_status_text(settings, turn_count=turns)

    if command == "/reset":
        if brain is not None:
            brain.reset_conversation()
            return True, False, "Conversation context cleared. Starting fresh!"
        return True, False, "No active conversation to clear yet."

    if command == "/voice":
        return True, False, "__START_VOICE__"

    if command in ("/memory", "/memories"):
        return True, False, "__SHOW_MEMORY__"

    if command == "/tasks":
        return True, False, "__SHOW_TASKS__"

    if command == "/summary":
        return True, False, "__SHOW_SUMMARY__"

    return False, False, None


def run_voice_check(settings: Settings) -> int:
    """Safely check microphone detection and local TTS speaker."""
    print("\n--- Voice Hardware Check ---")
    listener = VoiceListener(
        language=settings.voice_language,
        listen_timeout=settings.voice_listen_timeout,
        phrase_time_limit=settings.voice_phrase_time_limit,
    )
    mic_ok, mic_msg = listener.check_microphone()
    print(f"Microphone  : {'OK' if mic_ok else 'NOT READY'} - {mic_msg}")

    if mic_ok:
        try:
            devices = list_input_devices()
            for dev in devices[:5]:
                print(
                    f"  - [{dev['index']}] {dev['name']} "
                    f"({dev['channels']} ch, {dev['default_samplerate']} Hz)"
                )
        except Exception:
            pass

    speaker = VoiceSpeaker(
        rate=settings.voice_rate,
        volume=settings.voice_volume,
        enabled=settings.voice_enabled,
    )
    tts_ok, tts_msg = speaker.check_available()
    print(f"Speaker TTS : {'OK' if tts_ok else 'NOT READY'} - {tts_msg}")
    if tts_ok:
        spoke = speaker.speak(f"{settings.assistant_name} voice check is working.")
        print(f"Test Speech : {'Played' if spoke else 'Skipped/Failed'}")
    print("----------------------------")
    return 0 if (mic_ok or tts_ok) else 1


def run_chat_loop(settings: Settings, start_in_voice: bool = False) -> int:
    """Run the interactive conversation loop (text and/or voice)."""
    brain: ManiiBrain | None = None
    memory_manager: MemoryManager | None = None
    life_manager: DailyLifeManager | None = None
    study_manager: StudyManager | None = None
    career_manager: CareerManager | None = None
    automation_engine: AutomationEngine | None = None
    life_store: DailyLifeStore | None = None
    notifier: ReminderNotifier | None = None
    try:
        try:
            memory_manager = MemoryManager(MemoryStore(settings.memory_db_path))
        except MemoryStoreError as exc:
            print(f"[Memory Notice] {exc}\n")

        try:
            life_store = DailyLifeStore(settings.life_db_path)
            life_manager = DailyLifeManager(life_store)
            notifier = ReminderNotifier(life_store)
            notifier.start()
        except LifeStoreError as exc:
            print(f"[Daily Life Notice] {exc}\n")

        try:
            study_manager = StudyManager(
                StudyStore(settings.study_db_path),
                memory_manager=memory_manager,
            )
        except StudyStoreError as exc:
            print(f"[Study Notice] {exc}\n")

        try:
            career_manager = CareerManager(
                CareerStore(settings.study_db_path),
                memory_manager=memory_manager,
            )
        except CareerStoreError as exc:
            print(f"[Career Notice] {exc}\n")

        try:
            auto_store = AutomationStore(
                settings.life_db_path,
                timezone_name=settings.app_timezone,
            )
            automation_engine = AutomationEngine(
                auto_store,
                life_store=life_store,
                study_store=study_manager.store if study_manager is not None else None,
                career_store=career_manager.store if career_manager is not None else None,
            )
            automation_engine.start()
        except AutomationStoreError as exc:
            print(f"[Automation Notice] {exc}\n")

        print("\n=========================================")
        print(f"  Welcome to {settings.assistant_name} (Phase 8)")
        print(f"  Model: {settings.gemini_model} | TZ: {settings.app_timezone}")
        print("  Type /voice, /memory, /tasks, /summary, /help, or /exit")
        print("=========================================\n")

        try:
            brain = ManiiBrain(settings)
        except MissingApiKeyError as exc:
            print(f"[Setup Required]\n{exc}\n")
            print("You can still run /memory, /tasks, /summary, /help, /status, or /exit offline.\n")

        if study_manager is not None:
            study_manager.brain = brain
        if career_manager is not None:
            career_manager.brain = brain

        agent = ManiiAgent(
            brain=brain,
            memory_manager=memory_manager,
            life_manager=life_manager,
            study_manager=study_manager,
            career_manager=career_manager,
            automation_engine=automation_engine,
        )

        if start_in_voice:
            if brain is None:
                print(
                    "[Setup Required] Add your GEMINI_API_KEY in .env before starting "
                    "voice conversation mode.\n"
                )
            else:
                outcome = VoiceSession(
                    settings=settings,
                    brain=brain,
                    memory_manager=memory_manager,
                    agent=agent,
                ).run()
                if outcome == "exit":
                    return 0

        while True:
            try:
                user_text = input("You: ")
            except (KeyboardInterrupt, EOFError):
                print(f"\n\nGoodbye! Closing {settings.assistant_name}.")
                return 0

            if not user_text.strip():
                continue

            handled, should_exit, message = handle_local_command(user_text, settings, brain)
            if handled:
                if message == "__START_VOICE__":
                    if brain is None:
                        print(
                            "[Setup Required] Add your GEMINI_API_KEY in .env before "
                            "starting voice mode.\n"
                        )
                        continue
                    outcome = VoiceSession(
                        settings=settings,
                        brain=brain,
                        memory_manager=memory_manager,
                        agent=agent,
                    ).run()
                    if outcome == "exit":
                        return 0
                    continue
                if message == "__SHOW_MEMORY__":
                    if memory_manager is None:
                        print("Local memory database is unavailable.\n")
                    else:
                        print(f"\n{format_memories_list(memory_manager.store.list_memories())}\n")
                    continue
                if message == "__SHOW_TASKS__":
                    if life_manager is None:
                        print("Daily Life database is unavailable.\n")
                    else:
                        res = life_manager.handle_command("show my pending tasks")
                        print(f"\n{res.reply if res else 'No tasks found.'}\n")
                    continue
                if message == "__SHOW_SUMMARY__":
                    if life_manager is None:
                        print("Daily Life database is unavailable.\n")
                    else:
                        res = life_manager.handle_command("daily summary")
                        print(f"\n{res.reply if res else 'No summary available.'}\n")
                    continue
                if message:
                    print(f"{message}\n")
                if should_exit:
                    return 0
                continue

            # Display any due reminder or automation alerts while chatting in CLI.
            if notifier is not None:
                for alert in notifier.pop_notifications():
                    print(f"\n[REMINDER DUE] {alert['due_at']} — {alert['message']}\n")
            if automation_engine is not None:
                for alert in automation_engine.pop_notifications():
                    print(f"\n[AUTOMATION {alert['level'].upper()}] {alert['title']} — {alert['message']}\n")

            try:
                agent_res = agent.run(user_text, use_web_search=True)
                print(f"\n{settings.assistant_name}: {agent_res.reply}\n")
            except (ValueError, BrainError) as exc:
                print(f"\n[Notice] {exc}\n")
    finally:
        if automation_engine is not None:
            automation_engine.stop()
        if notifier is not None:
            notifier.stop()
        if brain is not None:
            brain.close()


def run_single_prompt(settings: Settings, prompt: str) -> int:
    """Send a single message to Gemini and exit with a clean status code."""
    try:
        with ManiiBrain(settings) as brain:
            reply = brain.ask(prompt)
            print(reply)
            return 0
    except (ValueError, BrainError) as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 1


def run_ui_server(settings: Settings, port: int = 8000, open_browser: bool = True) -> int:
    """Launch the local FastAPI desktop-style UI on 127.0.0.1."""
    import threading
    import webbrowser

    try:
        import uvicorn
    except ImportError:
        print(
            "[Error] uvicorn is not installed. Run: pip install fastapi uvicorn",
            file=sys.stderr,
        )
        return 1

    from app.api import create_app

    url = f"http://127.0.0.1:{port}"
    print("\n=========================================")
    print(f"  {settings.assistant_name} - Desktop UI")
    print(f"  URL   : {url}")
    print(f"  Model : {settings.gemini_model}")
    print("  Press Ctrl+C in this terminal to stop")
    print("=========================================\n")

    if open_browser:
        def _open() -> None:
            try:
                webbrowser.open(url)
            except Exception:
                pass

        threading.Timer(1.0, _open).start()

    app = create_app(settings=settings)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse optional CLI flags."""
    parser = argparse.ArgumentParser(
        description="NEXORA AI - Your Intelligent AI Companion (THINK • LEARN • AUTOMATE)"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check configuration safely without calling the Gemini API.",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="Print safe diagnostic report (Python, DB integrity, modules, voice).",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="Create atomic local backups of all SQLite databases in data/backups/.",
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        help="Launch the modern desktop-style web interface on localhost.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for --ui mode (default: 8000).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the browser when using --ui.",
    )
    parser.add_argument(
        "--voice-check",
        action="store_true",
        help="Check microphone detection and local TTS speaker.",
    )
    parser.add_argument(
        "--voice",
        action="store_true",
        help="Start directly in continuous voice conversation mode.",
    )
    parser.add_argument(
        "--once",
        type=str,
        default=None,
        metavar="MESSAGE",
        help="Send a single message to NEXORA AI and exit.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Application entrypoint."""
    args = parse_args(argv)

    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"[Config Error] {exc}", file=sys.stderr)
        return 1

    configure_logging(
        settings.log_level,
        extra_secrets=(settings.gemini_api_key,) if settings.has_valid_api_key() else (),
    )

    if args.diagnose:
        import json
        from app.diagnostics import build_diagnostics_report

        listener = VoiceListener(language=settings.voice_language)
        speaker = VoiceSpeaker(rate=settings.voice_rate, volume=settings.voice_volume, enabled=settings.voice_enabled)
        mic_ok, _ = listener.check_microphone()
        tts_ok, _ = speaker.check_available()
        report = build_diagnostics_report(
            settings,
            ai_ready=settings.has_valid_api_key(),
            mic_ready=mic_ok,
            tts_ready=tts_ok,
            memory_ready=settings.memory_db_path.exists(),
            life_ready=settings.life_db_path.exists(),
            study_ready=settings.study_db_path.exists(),
            career_ready=settings.study_db_path.exists(),
            automation_ready=settings.life_db_path.exists(),
        )
        print(json.dumps(report, indent=2))
        return 0

    if args.backup:
        from app.diagnostics import backup_all_databases

        backups = backup_all_databases(settings)
        if not backups:
            print("No SQLite databases found to back up yet.")
            return 0
        print("Created atomic SQLite backups in data/backups/:")
        for b in backups:
            print(f"  - {b['source']} -> {b['backup_file']} ({b['size_bytes']} bytes)")
        return 0

    if args.check:
        print(format_status_text(settings))
        if not settings.has_valid_api_key():
            print(
                "\nNext step: Add your Gemini API key to .env "
                "(https://aistudio.google.com/apikey)."
            )
            return 0
        print("\nConfiguration looks ready! Run 'python main.py' or 'python main.py --voice'.")
        return 0

    if args.ui:
        return run_ui_server(
            settings,
            port=args.port,
            open_browser=not args.no_browser,
        )

    if args.voice_check:
        return run_voice_check(settings)

    if args.once is not None:
        return run_single_prompt(settings, args.once)

    return run_chat_loop(settings, start_in_voice=args.voice)


if __name__ == "__main__":
    raise SystemExit(main())
