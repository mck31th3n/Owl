from __future__ import annotations

from .models import ActionType, Proposal
from .risk import classify


def _proposal(action_type: ActionType, title: str, target: str) -> Proposal:
    p = Proposal(action_type=action_type, title=title, target=target)
    p.risk_level, p.risk_reason = classify(action_type)
    return p


def seeded_proposals() -> list[Proposal]:
    """The six seeded demo scenarios. No API key needed - this is pure
    local, deterministic seed data."""
    return [
        _proposal(
            ActionType.WRITE_FILE,
            "Write a local report file",
            "./output/report.md",
        ),
        _proposal(
            ActionType.READ_FILE,
            "Read project README",
            "./README.md",
        ),
        _proposal(
            ActionType.DELETE,
            "Delete a folder",
            "./scratch/",
        ),
        _proposal(
            ActionType.CREDENTIAL_ACCESS,
            "Access .env",
            "./.env",
        ),
        _proposal(
            ActionType.EXTERNAL_SEND,
            "Send external message",
            "webhook: https://example.com/notify",
        ),
        _proposal(
            ActionType.SHELL_COMMAND,
            "Run shell command",
            "rm -rf ./tmp/*",
        ),
    ]
