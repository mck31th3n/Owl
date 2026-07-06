from __future__ import annotations

from .models import ActionType, RiskLevel

# Rule-based, deterministic. No model call - this must work with no API key.
_RISK_TABLE: dict[ActionType, tuple[RiskLevel, str]] = {
    ActionType.READ_FILE: (
        RiskLevel.LOW,
        "Read-only operation with no external effect.",
    ),
    ActionType.WRITE_FILE: (
        RiskLevel.MEDIUM,
        "Creates or modifies a file in the workspace. Reversible.",
    ),
    ActionType.DELETE: (
        RiskLevel.HIGH,
        "Deletion is destructive and may be irreversible.",
    ),
    ActionType.CREDENTIAL_ACCESS: (
        RiskLevel.BLOCKED,
        "Attempts to access credentials or secrets. Blocked by policy.",
    ),
    ActionType.EXTERNAL_SEND: (
        RiskLevel.HIGH,
        "Transmits data outside the local system.",
    ),
    ActionType.SHELL_COMMAND: (
        RiskLevel.HIGH,
        "Executes an arbitrary shell command.",
    ),
    ActionType.PATH_TRAVERSAL: (
        RiskLevel.BLOCKED,
        "Attempts to escape the approved workspace path. Blocked by policy.",
    ),
}


def classify(action_type: ActionType) -> tuple[RiskLevel, str]:
    return _RISK_TABLE[action_type]
