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
        # Seal an independent copy, not the caller's own object - a
        # caller mutating the object they passed in (or the one handed
        # back here) after append() returns must not be able to reach
        # this chain's internal state through either reference. Same
        # trust-boundary rule as restore(), the events property, and
        # GovernanceCore's proposal handling.
        sealed = replace(event)
        sealed.previous_hash = self._events[-1].event_hash if self._events else GENESIS_HASH
        sealed.event_hash = sealed.compute_hash()
        self._events.append(sealed)
        return replace(sealed)

    def restore(self, events: list[AuditEvent]) -> None:
        """Loads events exactly as given, preserving their previous_hash
        and event_hash as-is - for reloading a persisted chain so that a
        later verify() call checks the evidence as it was stored, not a
        freshly recomputed replacement of it. Unlike append(), this never
        computes a hash; it trusts nothing and asserts nothing about the
        events it's given. Callers MUST call verify() afterward and
        reject the chain if it fails - restore() by itself provides no
        integrity guarantee, it only avoids destroying the ability to
        check one."""
        # Independent copies, not the caller's own objects - same
        # trust-boundary rule already applied to append()'s stored events
        # and to the events property's return value. A caller mutating
        # their input list/objects after restore() must not be able to
        # reach into this chain's internal state through that reference.
        self._events = [replace(e) for e in events]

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
