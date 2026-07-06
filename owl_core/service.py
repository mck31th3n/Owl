from __future__ import annotations

from datetime import datetime, timezone

from .audit import AuditChain, AuditEvent
from .demo_data import seeded_proposals
from .models import Decision, Proposal, RiskLevel


class ProposalNotFound(Exception):
    pass


class BlockedActionCannotBeApproved(Exception):
    pass


class ProposalAlreadyDecided(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class GovernanceCore:
    """In-memory governance state: proposals + audit chain in one place, so
    the CLI demo and the API call the same logic instead of each
    reimplementing it. No database, no auth, no external calls - v0.1 only."""

    def __init__(self, proposals: list[Proposal] | None = None) -> None:
        seed = proposals if proposals is not None else seeded_proposals()
        self._proposals: dict[str, Proposal] = {p.id: p for p in seed}
        self.audit = AuditChain()

    def list_proposals(self) -> list[Proposal]:
        return list(self._proposals.values())

    def get_proposal(self, proposal_id: str) -> Proposal:
        try:
            return self._proposals[proposal_id]
        except KeyError:
            raise ProposalNotFound(proposal_id) from None

    def decide(self, proposal_id: str, decision: Decision, reviewer: str = "human") -> Proposal:
        proposal = self.get_proposal(proposal_id)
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
            risk_level=proposal.risk_level.value if proposal.risk_level else "unknown",
            reviewer=reviewer,
        )
        self.audit.append(event)
        return proposal
