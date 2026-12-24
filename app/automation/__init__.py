"""Phase 8: Automation Engine module."""

from app.automation.engine import (
    AutomationCommandResult,
    AutomationEngine,
    CONFIRM_ACTIONS,
    PROHIBITED_ACTIONS,
    SAFE_ACTIONS,
    classify_action_permission,
)
from app.automation.store import (
    AUTOMATION_TYPES,
    AutomationStore,
    AutomationStoreError,
    DEFAULT_TIMEZONE,
    TRIGGER_TYPES,
    compute_next_run,
    scrub_secrets,
)

__all__ = [
    "AUTOMATION_TYPES",
    "AutomationCommandResult",
    "AutomationEngine",
    "AutomationStore",
    "AutomationStoreError",
    "CONFIRM_ACTIONS",
    "DEFAULT_TIMEZONE",
    "PROHIBITED_ACTIONS",
    "SAFE_ACTIONS",
    "TRIGGER_TYPES",
    "classify_action_permission",
    "compute_next_run",
    "scrub_secrets",
]
