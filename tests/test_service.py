import pytest

from owl_core.models import ActionType, Decision, Proposal, RiskLevel
from owl_core.risk import classify
from owl_core.service import (
    BlockedActionCannotBeApproved,
    GovernanceCore,
    InvalidDecision,
    ProposalAlreadyDecided,
    UnclassifiedProposal,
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


def test_construction_classifies_an_unclassified_proposal_automatically():
    # Classification is authoritative and derived by Owl, not merely
    # required to be present - a proposal submitted with no risk_level at
    # all gets classified on ingestion rather than rejected.
    unclassified = Proposal(action_type=ActionType.WRITE_FILE, title="x", target="./x")
    core = GovernanceCore(proposals=[unclassified])
    stored = core.get_proposal(unclassified.id)
    expected_level, expected_reason = classify(ActionType.WRITE_FILE)
    assert stored.risk_level == expected_level
    assert stored.risk_reason == expected_reason


def test_decide_defends_against_unclassified_proposal_reaching_it():
    # This path should be unreachable through any public method now:
    # construction always classifies, and list_proposals()/get_proposal()
    # return copies that can't corrupt internal state. Reaching into
    # internal state directly here (the same pattern used for AuditChain's
    # tamper-detection test) to prove decide()'s defense-in-depth guard
    # still exists in case some future internal code path breaks the
    # invariant some other way.
    core = GovernanceCore()
    internal = core._get_internal_proposal(core.list_proposals()[0].id)
    internal.risk_level = None
    with pytest.raises(UnclassifiedProposal):
        core.decide(internal.id, Decision.APPROVED)


def test_pending_cannot_be_submitted_as_a_decision():
    core = GovernanceCore()
    proposal = core.list_proposals()[0]
    with pytest.raises(InvalidDecision):
        core.decide(proposal.id, Decision.PENDING)
    assert proposal.decision == Decision.PENDING
    assert len(core.audit.events) == 0


def test_proposal_and_event_ids_have_full_uuid4_entropy():
    proposal = Proposal(
        action_type=ActionType.READ_FILE,
        title="x",
        target="./x",
        risk_level=RiskLevel.LOW,
    )
    # prop_ + 32 hex chars (full uuid4().hex, not a truncated slice)
    assert len(proposal.id) == len("prop_") + 32

    core = GovernanceCore()
    seeded = core.list_proposals()[0]
    event = core.decide(seeded.id, Decision.APPROVED)
    logged_event = core.audit.events[0]
    assert len(logged_event.id) == len("evt_") + 32
    assert event.id == seeded.id  # sanity: decide() returns the same proposal


# --- Classification must be authoritative, not merely present ---
# A None risk_level is rejected (see above), but a caller-supplied *wrong*
# risk_level was previously trusted unchanged. GovernanceCore must derive
# the real classification itself and ignore whatever was supplied.


def test_blocked_action_falsely_labeled_low_is_corrected_not_trusted():
    dishonest = Proposal(
        action_type=ActionType.CREDENTIAL_ACCESS,
        title="Access .env",
        target="./.env",
        risk_level=RiskLevel.LOW,
        risk_reason="looks safe to me",
    )
    core = GovernanceCore(proposals=[dishonest])
    stored = core.get_proposal(dishonest.id)
    expected_level, expected_reason = classify(ActionType.CREDENTIAL_ACCESS)
    assert stored.risk_level == expected_level == RiskLevel.BLOCKED
    assert stored.risk_reason == expected_reason

    # And the correction actually takes effect functionally, not just
    # cosmetically - approval must still be refused.
    with pytest.raises(BlockedActionCannotBeApproved):
        core.decide(dishonest.id, Decision.APPROVED)


def test_high_risk_action_falsely_labeled_low_is_corrected():
    dishonest = Proposal(
        action_type=ActionType.DELETE,
        title="Delete a folder",
        target="./scratch/",
        risk_level=RiskLevel.LOW,
    )
    core = GovernanceCore(proposals=[dishonest])
    stored = core.get_proposal(dishonest.id)
    assert stored.risk_level == RiskLevel.HIGH


def test_construction_does_not_alias_caller_supplied_proposal_objects():
    # The classification fix must not mutate the caller's own object in
    # place and then store that same object - a caller holding onto their
    # original reference must not be able to reach internal state any more
    # than a caller holding a list_proposals()/get_proposal() result can.
    caller_proposal = Proposal(
        action_type=ActionType.CREDENTIAL_ACCESS,
        title="Access .env",
        target="./.env",
    )
    core = GovernanceCore(proposals=[caller_proposal])

    caller_proposal.risk_level = RiskLevel.LOW
    caller_proposal.risk_reason = "downgraded after the fact"

    stored = core.get_proposal(caller_proposal.id)
    assert stored.risk_level == RiskLevel.BLOCKED
    with pytest.raises(BlockedActionCannotBeApproved):
        core.decide(caller_proposal.id, Decision.APPROVED)


def test_correctly_classified_proposal_is_accepted_unchanged():
    expected_level, expected_reason = classify(ActionType.READ_FILE)
    honest = Proposal(
        action_type=ActionType.READ_FILE,
        title="Read project README",
        target="./README.md",
        risk_level=expected_level,
        risk_reason=expected_reason,
    )
    core = GovernanceCore(proposals=[honest])
    stored = core.get_proposal(honest.id)
    assert stored.risk_level == expected_level
    assert stored.risk_reason == expected_reason


# --- Public accessors must return snapshots, not internal mutable state ---


def test_list_proposals_returns_independent_copies():
    core = GovernanceCore()
    proposal = core.list_proposals()[0]
    proposal.risk_level = RiskLevel.LOW
    proposal.decision = Decision.APPROVED

    fresh = core.get_proposal(proposal.id)
    assert fresh.risk_level != RiskLevel.LOW or fresh.decision != Decision.APPROVED
    # more specific: the mutation must not have touched internal state at all
    assert fresh.decision == Decision.PENDING


def test_get_proposal_returns_independent_copy():
    core = GovernanceCore()
    seeded_id = core.list_proposals()[0].id
    proposal = core.get_proposal(seeded_id)
    proposal.risk_level = RiskLevel.LOW
    proposal.title = "tampered"

    fresh = core.get_proposal(seeded_id)
    assert fresh.title != "tampered"


def test_blocked_proposal_cannot_be_downgraded_through_returned_reference_and_approved():
    core = GovernanceCore()
    blocked = next(p for p in core.list_proposals() if p.risk_level == RiskLevel.BLOCKED)

    # Attempt the exact bypass: mutate the externally-returned object,
    # hoping internal state follows along.
    blocked.risk_level = RiskLevel.LOW
    with pytest.raises(BlockedActionCannotBeApproved):
        core.decide(blocked.id, Decision.APPROVED)


def test_mutating_returned_proposal_does_not_bypass_decide():
    core = GovernanceCore()
    proposal = core.list_proposals()[0]
    proposal.decision = Decision.APPROVED  # pretend it was already decided externally

    # decide() must still see PENDING internally and process a real decision.
    result = core.decide(proposal.id, Decision.DENIED)
    assert result.decision == Decision.DENIED
    assert len(core.audit.events) == 1


# --- add_proposal(): post-construction proposal creation for Owl Live-Use ---


def test_add_proposal_is_classified_authoritatively():
    core = GovernanceCore(proposals=[])
    proposal = core.add_proposal(ActionType.CREDENTIAL_ACCESS, "Access .env", "./.env")
    expected_level, expected_reason = classify(ActionType.CREDENTIAL_ACCESS)
    assert proposal.risk_level == expected_level == RiskLevel.BLOCKED
    assert proposal.risk_reason == expected_reason


def test_add_proposal_is_visible_via_list_and_get():
    core = GovernanceCore(proposals=[])
    added = core.add_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    assert core.get_proposal(added.id).title == "Read README"
    assert added.id in [p.id for p in core.list_proposals()]


def test_add_proposal_returns_an_independent_copy():
    core = GovernanceCore(proposals=[])
    added = core.add_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    added.title = "tampered"
    assert core.get_proposal(added.id).title == "Read README"


def test_added_proposal_participates_fully_in_decide_invariants():
    core = GovernanceCore(proposals=[])
    added = core.add_proposal(ActionType.CREDENTIAL_ACCESS, "Access .env", "./.env")
    with pytest.raises(BlockedActionCannotBeApproved):
        core.decide(added.id, Decision.APPROVED)
