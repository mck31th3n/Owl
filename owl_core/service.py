from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from .audit import AuditChain, AuditEvent
from .demo_data import seeded_proposals
from .models import ActionType, Decision, Proposal, RiskLevel
from .risk import classify


class ProposalNotFound(Exception):
    pass


class BlockedActionCannotBeApproved(Exception):
    pass


class ProposalAlreadyDecided(Exception):
    pass


class UnclassifiedProposal(Exception):
    """Defense-in-depth only: GovernanceCore.__init__ unconditionally
    derives risk_level/risk_reason via classify(), ignoring whatever a
    caller supplied, so this should be structurally unreachable in normal
    use. It exists as a last-resort guard in decide() in case some future
    code path ever bypasses that derivation - the blocked-action guarantee
    below depends on risk_level always being populated and trustworthy."""

    pass


class InvalidDecision(Exception):
    """Raised when decide() is called with a decision value that isn't a
    real human decision (PENDING is a lifecycle state, not a decision)."""

    pass


_VALID_DECISIONS = (Decision.APPROVED, Decision.DENIED, Decision.ESCALATED)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class GovernanceCore:
    """In-memory governance state: proposals + audit chain in one place, so
    the CLI demo and the API call the same logic instead of each
    reimplementing it. No database, no auth, no external calls - v0.1 only."""

    def __init__(self, proposals: list[Proposal] | None = None) -> None:
        seed = proposals if proposals is not None else seeded_proposals()
        classified: list[Proposal] = []
        for proposal in seed:
            # Classification is authoritative and derived by Owl itself,
            # never trusted from whatever the caller supplied - a caller
            # claiming a credential-access proposal is "low risk" must not
            # be able to make that stick. Store a copy, not the caller's
            # own object - mutating and keeping their reference in
            # self._proposals would let them alter internal state after
            # construction, the same hole already closed on the read side.
            risk_level, risk_reason = classify(proposal.action_type)
            classified.append(replace(proposal, risk_level=risk_level, risk_reason=risk_reason))
        self._proposals: dict[str, Proposal] = {p.id: p for p in classified}
        self.audit = AuditChain()

    def add_proposal(self, action_type: ActionType, title: str, target: str) -> Proposal:
        """Classifies and stores a new proposal after construction, using
        the same authoritative classify() call __init__ uses for seed
        proposals - a proposal added this way gets no less scrutiny than
        one present at construction time. Needed because Owl Live-Use
        creates proposals incrementally as a consumer submits them,
        rather than all at once up front like the demo seed data."""
        risk_level, risk_reason = classify(action_type)
        proposal = Proposal(
            action_type=action_type,
            title=title,
            target=target,
            risk_level=risk_level,
            risk_reason=risk_reason,
        )
        self._proposals[proposal.id] = proposal
        return replace(proposal)

    def list_proposals(self) -> list[Proposal]:
        # Independent copies - callers must not be able to mutate internal
        # state (risk_level, decision, etc.) through the returned objects.
        return [replace(p) for p in self._proposals.values()]

    def get_proposal(self, proposal_id: str) -> Proposal:
        return replace(self._get_internal_proposal(proposal_id))

    def _get_internal_proposal(self, proposal_id: str) -> Proposal:
        """Internal-only lookup returning the real mutable Proposal, for use
        by state-changing methods on this class. Never expose this
        object's return value outside GovernanceCore - use get_proposal()
        or list_proposals() for that, which return copies."""
        try:
            return self._proposals[proposal_id]
        except KeyError:
            raise ProposalNotFound(proposal_id) from None

    def decide(self, proposal_id: str, decision: Decision, reviewer: str = "human") -> Proposal:
        proposal = self._get_internal_proposal(proposal_id)
        if decision not in _VALID_DECISIONS:
            raise InvalidDecision(decision)
        if proposal.risk_level is None:
            # Defense-in-depth: construction always classifies proposals,
            # but decide() must not trust that as the only guard - the
            # blocked-action guarantee below depends on
            # risk_level always being populated.
            raise UnclassifiedProposal(proposal_id)
        if proposal.decision != Decision.PENDING:
            raise ProposalAlreadyDecided(proposal_id)
        if proposal.risk_level == RiskLevel.BLOCKED and decision == Decision.APPROVED:
            raise BlockedActionCannotBeApproved(proposal_id)

        proposal.decision = decision
        proposal.decided_at = _now()
        proposal.decided_by = reviewer

        event = AuditEvent(
            proposal_id=proposal.id,
            action_type=proposal.action_type.value,
            decision=decision.value,
            risk_level=proposal.risk_level.value,
            reviewer=reviewer,
        )
        self.audit.append(event)
        return replace(proposal)
