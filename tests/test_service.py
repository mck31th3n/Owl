import pytest

from owl_core.models import Decision, RiskLevel
from owl_core.service import (
    BlockedActionCannotBeApproved,
    GovernanceCore,
    ProposalAlreadyDecided,
)


def _blocked_proposal(core: GovernanceCore):
    return next(p for p in core.list_proposals() if p.risk_level == RiskLevel.BLOCKED)


def test_blocked_risk_cannot_be_approved():
    core = GovernanceCore()
    blocked = _blocked_proposal(core)
    with pytest.raises(BlockedActionCannotBeApproved):
        core.decide(blocked.id, Decision.APPROVED)


def test_blocked_risk_leaves_no_audit_event_on_rejected_approval():
    core = GovernanceCore()
    blocked = _blocked_proposal(core)
    with pytest.raises(BlockedActionCannotBeApproved):
        core.decide(blocked.id, Decision.APPROVED)
    assert len(core.audit.events) == 0


def test_blocked_risk_can_still_be_denied():
    core = GovernanceCore()
    blocked = _blocked_proposal(core)
    updated = core.decide(blocked.id, Decision.DENIED)
    assert updated.decision == Decision.DENIED
    assert len(core.audit.events) == 1


def test_blocked_risk_can_still_be_escalated():
    core = GovernanceCore()
    blocked = _blocked_proposal(core)
    updated = core.decide(blocked.id, Decision.ESCALATED)
    assert updated.decision == Decision.ESCALATED


def test_deciding_an_already_decided_proposal_is_rejected():
    core = GovernanceCore()
    proposal = core.list_proposals()[0]
    core.decide(proposal.id, Decision.APPROVED)
    with pytest.raises(ProposalAlreadyDecided):
        core.decide(proposal.id, Decision.DENIED)


def test_rejected_redecision_leaves_only_the_first_audit_event():
    core = GovernanceCore()
    proposal = core.list_proposals()[0]
    core.decide(proposal.id, Decision.APPROVED)
    with pytest.raises(ProposalAlreadyDecided):
        core.decide(proposal.id, Decision.DENIED)
    assert len(core.audit.events) == 1
    assert core.audit.events[0].decision == "approved"
