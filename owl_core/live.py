from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from uuid import uuid4

from .audit import AuditChain, AuditEvent
from .models import ActionType, Decision, Proposal
from .service import GovernanceCore

# --- Owl Live-Use, Phase A ---
#
# This module is a PRIVATE, EXPERIMENTAL runtime session snapshot format.
# It is not the persistent audit-event format described in
# docs/ADR_001_audit_event_schema.md - that ADR is a forward design record
# for a versioned, append-only audit-event store; nothing here implements
# it. This is a whole-session JSON snapshot rewritten on every write,
# scoped to Phase A only, and may be replaced entirely once ADR 001 (or a
# successor) is actually implemented. SNAPSHOT_SCHEMA_VERSION versions
# *this* format, independently of any future ADR-001 schema_version.
#
# macOS convention for per-app application state. Deliberately outside the
# git-tracked repo - runtime records may reveal local paths, usernames,
# timestamps, and unpublished commit hashes about whatever the consumer is
# actually working on, even when that work is itself public-facing.
DEFAULT_SESSIONS_DIR = Path.home() / "Library" / "Application Support" / "Owl" / "sessions"

# TAMPER-EVIDENCE BOUNDARY: resume() cryptographically verifies the
# decision audit chain, not the results section. Result records
# (record_result()'s status/summary) are plain snapshot metadata
# alongside the chain, not chain-linked entries themselves - editing a
# result between two statuses that are both legal for the same decision
# (e.g. succeeded -> failed, or a changed summary) is not currently
# detectable. Do not describe the full proposal-decision-result record
# as tamper-evident; only the decision portion is. ADR 001 deliberately
# deferred designing a result_recorded event type - closing this gap
# requires that design, not a Phase A patch.
#
# Precisely what the decision chain's guarantee covers: an event, hash,
# or link altered WITHOUT recomputing the hash over the new content is
# refused (AuditChainTampered). What it does NOT cover: content removed
# entirely from the tail (a proposal + its matching audit event + any
# result, all deleted together) leaves a shorter but internally
# consistent, cryptographically valid chain - silent history truncation
# is not currently detected. Do not claim "any alteration is refused"
# without that qualifier.

SNAPSHOT_SCHEMA_VERSION = 1

_SESSION_ID_RE = re.compile(r"^sess_[0-9a-f]{32}$")

MAX_SHORT_FIELD_LENGTH = 500
MAX_SUMMARY_LENGTH = 2000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_length(value: str, field_name: str, max_len: int) -> None:
    if len(value) > max_len:
        raise FieldTooLong(f"{field_name} exceeds {max_len} characters")


class ResultStatus(str, Enum):
    """Bounded vocabulary for what actually happened after a decision -
    deliberately separate from Decision, which only records permission,
    not outcome."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    ROLLED_BACK = "rolled_back"
    NOT_EXECUTED = "not_executed"


# Which ResultStatus values are legal recordable outcomes for a given
# Decision. ESCALATED has no legal result: an escalated proposal has not
# been given or refused permission, so there is nothing to execute yet.
# PENDING isn't a key here at all - record_result() rejects PENDING before
# this table is even consulted (ResultBeforeDecision).
_LEGAL_RESULT_STATUSES: dict[Decision, frozenset[ResultStatus]] = {
    Decision.APPROVED: frozenset(
        {ResultStatus.SUCCEEDED, ResultStatus.FAILED, ResultStatus.CANCELLED, ResultStatus.ROLLED_BACK}
    ),
    Decision.DENIED: frozenset({ResultStatus.NOT_EXECUTED, ResultStatus.CANCELLED}),
    Decision.ESCALATED: frozenset(),
}


@dataclass
class Session:
    """An opaque handle a private consumer uses to group proposals/results
    it records. Owl assigns no meaning to `label` beyond a caller-supplied
    tag for their own later lookup - Owl does not know or care what
    project or system it names."""

    id: str = field(default_factory=lambda: f"sess_{uuid4().hex}")
    created_at: str = field(default_factory=_now)
    label: str | None = None


class SessionNotFound(Exception):
    """A well-formed session id has no corresponding file on disk."""

    pass


class InvalidSessionId(Exception):
    """A session id doesn't match ^sess_[0-9a-f]{32}$, or the path it
    resolves to would fall outside the configured sessions directory."""

    pass


class ResultAlreadyRecorded(Exception):
    pass


class ResultBeforeDecision(Exception):
    """record_result() was called on a proposal that is still PENDING."""

    pass


class InvalidResultStatus(Exception):
    """The given ResultStatus isn't a legal outcome for the proposal's
    actual decision (e.g. SUCCEEDED after DENIED)."""

    pass


class AuditChainTampered(Exception):
    """A persisted session's audit chain failed cryptographic
    verification on resume - some stored event, hash, or link was
    altered after it was written. The session is refused, not repaired."""

    pass


class InvalidSessionState(Exception):
    """A persisted session's proposals/audit/results don't agree with
    each other (unknown references, mismatched decisions, duplicate
    decision or result records, a result on a still-pending proposal,
    ...). The session is refused, not repaired."""

    pass


class FieldTooLong(Exception):
    pass


class UnsupportedSnapshotVersion(Exception):
    """The persisted snapshot's snapshot_schema_version is missing, of
    the wrong type, or not a version this build of Owl knows how to
    interpret. Refused rather than parsed speculatively - a future,
    structurally different snapshot format must not be read as if it
    were today's."""

    pass


def _validate_session_id(session_id: str) -> None:
    if not _SESSION_ID_RE.fullmatch(session_id):
        raise InvalidSessionId(session_id)


def _resolve_session_path(directory: Path, session_id: str) -> Path:
    _validate_session_id(session_id)
    resolved_dir = directory.resolve()
    path = (resolved_dir / f"{session_id}.json").resolve()
    if path.parent != resolved_dir:
        raise InvalidSessionId(session_id)
    return path


def _check_session_consistency(data: dict) -> None:
    """Cross-checks proposals, audit events, and results against each
    other so a hand-edited or partially-written file can't be loaded as
    if it were a coherent session, even if each individual JSON object
    parses fine on its own. May itself raise a raw KeyError/TypeError/
    AttributeError for shapes it doesn't explicitly anticipate (e.g. a
    non-dict entry) - resume() wraps the whole reconstruction pipeline,
    this function included, in one outer catch that converts all of
    those into InvalidSessionState, so this function does not need its
    own separate wrapper."""
    for key in ("proposals", "audit", "results"):
        if key not in data or not isinstance(data[key], list):
            raise InvalidSessionState(f"missing or malformed '{key}' section")

    proposals_by_id = {p["id"]: p for p in data["proposals"]}
    if len(proposals_by_id) != len(data["proposals"]):
        raise InvalidSessionState("duplicate proposal id")

    audit_by_proposal: dict[str, list[dict]] = {}
    for evt in data["audit"]:
        pid = evt.get("proposal_id")
        if pid not in proposals_by_id:
            raise InvalidSessionState(f"audit event references unknown proposal {pid}")
        audit_by_proposal.setdefault(pid, []).append(evt)

    for pid, proposal in proposals_by_id.items():
        events = audit_by_proposal.get(pid, [])
        if len(events) > 1:
            raise InvalidSessionState(f"proposal {pid} has more than one decision event")
        is_pending = proposal["decision"] == Decision.PENDING.value
        if is_pending:
            if events:
                raise InvalidSessionState(f"pending proposal {pid} has a decision event")
            if proposal["decided_at"] is not None or proposal["decided_by"] is not None:
                raise InvalidSessionState(f"pending proposal {pid} has decided_at/decided_by set")
            continue

        if not events:
            raise InvalidSessionState(f"decided proposal {pid} has no decision event")
        event = events[0]
        if event["decision"] != proposal["decision"]:
            raise InvalidSessionState(f"proposal {pid} decision disagrees with its audit event")
        if event["action_type"] != proposal["action_type"]:
            raise InvalidSessionState(f"proposal {pid} action_type disagrees with its audit event")
        if event["risk_level"] != proposal["risk_level"]:
            raise InvalidSessionState(f"proposal {pid} risk_level disagrees with its audit event")
        if proposal["decided_at"] is None or proposal["decided_by"] is None:
            raise InvalidSessionState(f"decided proposal {pid} is missing decided_at/decided_by")
        if event["reviewer"] != proposal["decided_by"]:
            raise InvalidSessionState(f"proposal {pid} decided_by disagrees with its audit event reviewer")

    results_by_proposal: dict[str, list[dict]] = {}
    for r in data["results"]:
        pid = r.get("proposal_id")
        if pid not in proposals_by_id:
            raise InvalidSessionState(f"result references unknown proposal {pid}")
        results_by_proposal.setdefault(pid, []).append(r)

    for pid, results in results_by_proposal.items():
        if len(results) > 1:
            raise InvalidSessionState(f"proposal {pid} has more than one result recorded")
        proposal = proposals_by_id[pid]
        try:
            decision = Decision(proposal["decision"])
            status = ResultStatus(results[0]["status"])
        except ValueError as exc:
            raise InvalidSessionState(f"proposal {pid} has an unrecognized decision/status value") from exc
        if decision == Decision.PENDING:
            raise InvalidSessionState(f"proposal {pid} has a result but was never decided")
        if status not in _LEGAL_RESULT_STATUSES.get(decision, frozenset()):
            raise InvalidSessionState(
                f"result status '{status.value}' is not legal for decision '{decision.value}' on proposal {pid}"
            )


def _harden_permissions(dir_path: Path, file_path: Path | None = None) -> None:
    """Best-effort: private-by-default storage means 0700 on the sessions
    directory and 0600 on each session file, not whatever the process
    umask happens to leave behind. Failures are swallowed - permission
    bits are a hardening measure on top of the outside-git boundary, not
    the boundary itself, and some filesystems/platforms don't support
    POSIX permission bits at all."""
    try:
        os.chmod(dir_path, 0o700)
        if file_path is not None:
            os.chmod(file_path, 0o600)
    except OSError:
        pass


def list_sessions(sessions_dir: Path | str | None = None) -> list[dict]:
    """Lightweight index of the session files in a directory - deliberately
    does not verify the audit chain or fully reconstruct each session (see
    resume() for that); it only reads enough of each file to list it. This
    keeps listing fast and means one malformed session doesn't stop the
    others from being listed - an entry that fails to read comes back with
    an "error" field set instead of being silently skipped or raising.

    Returns entries sorted by filename (a session's id embeds no ordering
    information itself, so this is just a stable, deterministic order),
    each a dict with: id, label, created_at, written_at, proposal_count,
    error (None on success). Does not check snapshot_schema_version - a
    snapshot from a future, structurally different format would still be
    listed (with whatever fields it happens to share with the current
    shape); only resume() enforces the version check."""
    directory = Path(sessions_dir) if sessions_dir is not None else DEFAULT_SESSIONS_DIR
    if not directory.exists():
        return []
    entries: list[dict] = []
    for path in sorted(directory.glob("sess_*.json")):
        session_id = path.stem
        if not _SESSION_ID_RE.fullmatch(session_id):
            continue
        try:
            data = json.loads(path.read_text())
            session_data = data["session"]
            # Report the filename-derived id, not the inner session.id -
            # they're supposed to agree (resume() enforces that), but if a
            # file was hand-edited so they don't, the id printed here must
            # still be one `show`/`resume` can actually resolve.
            entries.append(
                {
                    "id": session_id,
                    "label": session_data.get("label"),
                    "created_at": session_data["created_at"],
                    "written_at": data.get("written_at"),
                    "proposal_count": len(data.get("proposals", [])),
                    "error": None,
                }
            )
        except (OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
            entries.append(
                {
                    "id": session_id,
                    "label": None,
                    "created_at": None,
                    "written_at": None,
                    "proposal_count": None,
                    "error": f"{exc.__class__.__name__}: {exc}",
                }
            )
    return entries


class LiveSession:
    """Owl Live-Use core capability, Phase A: create_proposal(), decide(),
    and record_result() - three distinct lifecycle moments, scoped to one
    Session, persisted to disk outside git on every write. Backed by a
    GovernanceCore instance so classification and decision invariants
    (blocked cannot be approved, no re-deciding, PENDING isn't a valid
    decision, ...) are reused, not reimplemented.

    No HTTP surface. No execution. No auto-approval. A private consumer
    calls this directly (CLI or Python import); Owl never executes or
    intercepts anything - it only records what it is told happened."""

    def __init__(self, session: Session | None = None, sessions_dir: Path | str | None = None) -> None:
        # Independent copy, not the caller's own object - same
        # trust-boundary rule applied to every other public boundary in
        # this module (GovernanceCore, AuditChain, ...). A caller
        # mutating the Session object they passed in after construction
        # must not be able to change which file this instance persists
        # to.
        self.session = replace(session) if session is not None else Session()
        _check_length(self.session.label or "", "label", MAX_SHORT_FIELD_LENGTH)
        self._dir = Path(sessions_dir) if sessions_dir is not None else DEFAULT_SESSIONS_DIR
        # Empty list, not None - GovernanceCore falls back to demo seed
        # data when proposals is None, which a live session must never do.
        self._core = GovernanceCore(proposals=[])
        self._results: dict[str, dict] = {}

    @property
    def path(self) -> Path:
        return _resolve_session_path(self._dir, self.session.id)

    def save(self) -> None:
        """Persists current state immediately. create_proposal(),
        decide(), and record_result() already do this on every write;
        this exists so a freshly-created, still-empty session can be
        written to disk too (so a later process can resume() it before
        any proposal exists)."""
        self._persist()

    def list_proposals(self) -> list[Proposal]:
        return self._core.list_proposals()

    def verify_audit(self) -> tuple[bool, int | None]:
        return self._core.audit.verify()

    def create_proposal(self, action_type: ActionType, title: str, target: str) -> Proposal:
        _check_length(title, "title", MAX_SHORT_FIELD_LENGTH)
        _check_length(target, "target", MAX_SHORT_FIELD_LENGTH)
        proposal = self._core.add_proposal(action_type, title, target)
        self._persist()
        return proposal

    def decide(self, proposal_id: str, decision: Decision, reviewer: str) -> Proposal:
        """The human governance decision alone - approve, deny, or
        escalate. Delegates entirely to GovernanceCore.decide(), so every
        existing guard there (blocked cannot be approved, no
        re-deciding, PENDING rejected as a decision, unknown proposal
        raises) applies identically here, unmodified."""
        _check_length(reviewer, "reviewer", MAX_SHORT_FIELD_LENGTH)
        proposal = self._core.decide(proposal_id, decision, reviewer=reviewer)
        self._persist()
        return proposal

    def record_result(
        self,
        proposal_id: str,
        status: ResultStatus,
        summary: str | None = None,
    ) -> dict:
        """Records what a consumer reports actually happened, for an
        already-decided proposal. This method does not grant or refuse
        permission - decide() already did that, earlier and separately.
        Owl does not verify the report; it only records it. Unlike
        decide(), the recorded result is NOT part of the hash-chained
        audit trail - see the TAMPER-EVIDENCE BOUNDARY note at module
        level."""
        if summary is not None:
            _check_length(summary, "summary", MAX_SUMMARY_LENGTH)
        proposal = self._core.get_proposal(proposal_id)  # raises ProposalNotFound
        if proposal.decision == Decision.PENDING:
            raise ResultBeforeDecision(proposal_id)
        if proposal_id in self._results:
            raise ResultAlreadyRecorded(proposal_id)
        legal = _LEGAL_RESULT_STATUSES.get(proposal.decision, frozenset())
        if status not in legal:
            raise InvalidResultStatus(
                f"'{status.value}' is not a legal result for decision '{proposal.decision.value}'"
            )
        result = {
            "proposal_id": proposal_id,
            "status": status.value,
            "summary": summary,
            "recorded_at": _now(),
        }
        self._results[proposal_id] = result
        self._persist()
        return dict(result)

    def _persist(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        data = {
            "snapshot_schema_version": SNAPSHOT_SCHEMA_VERSION,
            "written_at": _now(),
            "session": asdict(self.session),
            "proposals": [asdict(p) for p in self._core.list_proposals()],
            "results": list(self._results.values()),
            "audit": json.loads(self._core.audit.to_json()),
        }
        path = self.path
        # Write-then-rename: eliminates the partial/truncated-file case if
        # the process dies mid-write. It does not by itself guarantee
        # durability across a power loss (that would additionally require
        # an fsync of the temp file and the containing directory), which
        # is out of scope for a local Phase A demo.
        tmp_path = path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(data, indent=2))
        os.replace(tmp_path, path)
        _harden_permissions(self._dir, path)

    @classmethod
    def resume(cls, session_id: str, sessions_dir: Path | str | None = None) -> LiveSession:
        """Reloads a previously-persisted session. Required for real CLI
        use: each CLI invocation is a fresh process, so create_proposal()
        in one call and decide()/record_result() in a later call must be
        able to find the same session's state on disk.

        Three distinct failure modes, each its own exception:
        - snapshot_schema_version missing/wrong-typed/unsupported ->
          UnsupportedSnapshotVersion
        - the file doesn't parse as a coherent current-version session at
          all (invalid JSON, wrong top-level shape, missing/wrong-typed
          fields, an inner session id that doesn't match session_id,
          unrecognized enum values, ...) -> InvalidSessionState
        - the file parses and is internally coherent, but its audit
          chain fails cryptographic verification against its own stored
          hashes (some event/hash/link was altered after being written,
          WITHOUT recomputing the hash over the new content) ->
          AuditChainTampered

        Note on what AuditChainTampered does NOT catch: content removed
        entirely from the tail of a session (a proposal, its matching
        audit event, and any result all deleted together) leaves a
        shorter but internally self-consistent and cryptographically
        valid chain - this is silent history truncation, not something
        the current design detects. See the TAMPER-EVIDENCE BOUNDARY
        note at module level."""
        directory = Path(sessions_dir) if sessions_dir is not None else DEFAULT_SESSIONS_DIR
        path = _resolve_session_path(directory, session_id)
        if not path.exists():
            raise SessionNotFound(session_id)

        try:
            data = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            raise InvalidSessionState(f"session file is not valid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise InvalidSessionState("session file is not a JSON object")

        version = data.get("snapshot_schema_version")
        # type(...) is int, not isinstance(...) - bool is a subclass of
        # int in Python and True == 1, so isinstance(True, int) is True
        # and would let a boolean silently pass as version 1.
        if type(version) is not int or version != SNAPSHOT_SCHEMA_VERSION:
            raise UnsupportedSnapshotVersion(version)

        try:
            return cls._reconstruct(session_id, directory, data)
        except (KeyError, TypeError, AttributeError, ValueError, FieldTooLong) as exc:
            # Any shape this reconstruction pipeline doesn't explicitly
            # anticipate - missing/extra/wrong-typed fields, an
            # unrecognized enum value, a non-dict entry where a dict was
            # expected, ... - is refused through InvalidSessionState, not
            # leaked as a raw builtin exception. AuditChainTampered is
            # deliberately not in this tuple: a cryptographic-verification
            # failure is a distinct, more specific finding and must
            # propagate as itself, not be reclassified as "malformed".
            raise InvalidSessionState(f"malformed session data: {exc!r}") from exc

    @classmethod
    def _reconstruct(cls, session_id: str, directory: Path, data: dict) -> LiveSession:
        _check_session_consistency(data)

        session_data = data["session"]
        if not isinstance(session_data, dict) or session_data.get("id") != session_id:
            # Covers both a forged/mismatched id (which would otherwise
            # let a resumed session silently fork onto a different file
            # on its next save()) and a wrong-typed id.
            raise InvalidSessionState("session id in file does not match the requested session id")

        proposals = [
            # risk_level/risk_reason deliberately omitted - GovernanceCore's
            # constructor unconditionally re-derives them via classify(),
            # so whatever was persisted would be discarded anyway.
            Proposal(
                action_type=ActionType(p["action_type"]),
                title=p["title"],
                target=p["target"],
                id=p["id"],
                decision=Decision(p["decision"]),
                created_at=p["created_at"],
                decided_at=p["decided_at"],
                decided_by=p["decided_by"],
            )
            for p in data["proposals"]
        ]
        core = GovernanceCore(proposals=proposals)

        stored_events = [
            AuditEvent(
                proposal_id=evt["proposal_id"],
                action_type=evt["action_type"],
                decision=evt["decision"],
                risk_level=evt["risk_level"],
                reviewer=evt["reviewer"],
                id=evt["id"],
                timestamp=evt["timestamp"],
                previous_hash=evt["previous_hash"],
                event_hash=evt["event_hash"],
            )
            for evt in data["audit"]
        ]
        core.audit.restore(stored_events)
        valid, break_index = core.audit.verify()
        if not valid:
            raise AuditChainTampered(f"session {session_id} audit chain invalid at event index {break_index}")

        instance = cls(session=Session(**session_data), sessions_dir=directory)
        instance._core = core
        instance._results = {r["proposal_id"]: r for r in data["results"]}
        return instance
