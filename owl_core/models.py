from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    BLOCKED = "blocked"


class Decision(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    ESCALATED = "escalated"


class ActionType(str, Enum):
    READ_FILE = "read_file"
    WRITE_FILE = "write_file"
    DELETE = "delete"
    CREDENTIAL_ACCESS = "credential_access"
    EXTERNAL_SEND = "external_send"
    SHELL_COMMAND = "shell_command"
    PATH_TRAVERSAL = "path_traversal"
    DEPLOY = "deploy"
    PUBLISH = "publish"
    VISIBILITY_CHANGE = "visibility_change"
    PUBLIC_COPY_CHANGE = "public_copy_change"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Proposal:
    action_type: ActionType
    title: str
    target: str
    id: str = field(default_factory=lambda: f"prop_{uuid4().hex}")
    risk_level: RiskLevel | None = None
    risk_reason: str | None = None
    decision: Decision = Decision.PENDING
    created_at: str = field(default_factory=_now)
    decided_at: str | None = None
    decided_by: str | None = None
