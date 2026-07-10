from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from uuid import uuid4

GENESIS_HASH = "0" * 64


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class AuditEvent:
    proposal_id: str
    action_type: str
    decision: str
    risk_level: str
    reviewer: str
    id: str = field(default_factory=lambda: f"evt_{uuid4().hex}")
    timestamp: str = field(default_factory=_now)
    previous_hash: str = ""
    event_hash: str = ""

    def _payload_for_hash(self) -> str:
        payload = {
            "id": self.id,
            "proposal_id": self.proposal_id,
            "action_type": self.action_type,
            "decision": self.decision,
            "risk_level": self.risk_level,
            "reviewer": self.reviewer,
            "timestamp": self.timestamp,
            "previous_hash": self.previous_hash,
        }
        return json.dumps(payload, sort_keys=True)

    def compute_hash(self) -> str:
        return hashlib.sha256(self._payload_for_hash().encode("utf-8")).hexdigest()


class AuditChain:
    """Append-only, hash-linked audit log. Tampering with any past event
    invalidates every hash computed after it, which is the whole point."""

    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> AuditEvent:
        event.previous_hash = self._events[-1].event_hash if self._events else GENESIS_HASH
        event.event_hash = event.compute_hash()
        self._events.append(event)
        return event

    @property
    def events(self) -> list[AuditEvent]:
        # Independent copies, not shared references - callers must not be
        # able to mutate sealed events through this accessor. All fields on
        # AuditEvent are immutable primitives, so a shallow per-event copy
        # is sufficient.
        return [replace(e) for e in self._events]

    def verify(self) -> tuple[bool, int | None]:
        """Returns (is_valid, index_of_first_break_or_None)."""
        expected_previous = GENESIS_HASH
        for i, event in enumerate(self._events):
            if event.previous_hash != expected_previous:
                return False, i
            if event.compute_hash() != event.event_hash:
                return False, i
            expected_previous = event.event_hash
        return True, None

    def to_json(self) -> str:
        return json.dumps([asdict(e) for e in self._events], indent=2)
