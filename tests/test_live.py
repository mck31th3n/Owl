import json
import os
import stat

import pytest

from owl_core.live import (
    AuditChainTampered,
    FieldTooLong,
    InvalidResultStatus,
    InvalidSessionId,
    InvalidSessionState,
    LiveSession,
    ResultAlreadyRecorded,
    ResultBeforeDecision,
    ResultStatus,
    Session,
    SessionNotFound,
    UnsupportedSnapshotVersion,
    list_sessions,
)
from owl_core.models import ActionType, Decision, RiskLevel
from owl_core.service import BlockedActionCannotBeApproved, ProposalAlreadyDecided, ProposalNotFound

_posix_only = pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits only")


@pytest.fixture
def sessions_dir(tmp_path):
    return tmp_path / "owl-sessions"


def _rewrite(path, mutate) -> None:
    data = json.loads(path.read_text())
    mutate(data)
    path.write_text(json.dumps(data, indent=2))


# --- create_proposal(): classification + persistence ---


def test_create_proposal_is_classified_and_persisted(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.CREDENTIAL_ACCESS, "Access .env", "./.env")
    assert proposal.risk_level == RiskLevel.BLOCKED
    assert live.path.exists()


def test_create_proposal_rejects_an_oversized_title(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    with pytest.raises(FieldTooLong):
        live.create_proposal(ActionType.READ_FILE, "x" * 501, "./README.md")


def test_create_proposal_rejects_an_oversized_target(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    with pytest.raises(FieldTooLong):
        live.create_proposal(ActionType.READ_FILE, "Read README", "x" * 501)


# --- decide() and record_result() are separate lifecycle moments ---


def test_decide_reuses_blocked_cannot_be_approved_invariant(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.CREDENTIAL_ACCESS, "Access .env", "./.env")
    with pytest.raises(BlockedActionCannotBeApproved):
        live.decide(proposal.id, Decision.APPROVED, reviewer="tester")


def test_decide_reuses_already_decided_invariant(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    with pytest.raises(ProposalAlreadyDecided):
        live.decide(proposal.id, Decision.DENIED, reviewer="tester")


def test_decide_rejects_an_oversized_reviewer(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    with pytest.raises(FieldTooLong):
        live.decide(proposal.id, Decision.APPROVED, reviewer="x" * 501)


def test_record_result_before_any_decision_is_rejected(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    with pytest.raises(ResultBeforeDecision):
        live.record_result(proposal.id, ResultStatus.SUCCEEDED)


def test_record_result_on_unknown_proposal_raises_not_found(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    with pytest.raises(ProposalNotFound):
        live.record_result("prop_doesnotexist", ResultStatus.SUCCEEDED)


@pytest.mark.parametrize("status", [ResultStatus.SUCCEEDED, ResultStatus.FAILED, ResultStatus.CANCELLED, ResultStatus.ROLLED_BACK])
def test_approved_proposal_accepts_every_legal_result_status(sessions_dir, status):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    result = live.record_result(proposal.id, status, summary="ran it")
    assert result["status"] == status.value


@pytest.mark.parametrize("status", [ResultStatus.NOT_EXECUTED, ResultStatus.CANCELLED])
def test_denied_proposal_accepts_every_legal_result_status(sessions_dir, status):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    live.decide(proposal.id, Decision.DENIED, reviewer="tester")
    result = live.record_result(proposal.id, status)
    assert result["status"] == status.value


def test_denied_proposal_rejects_an_illegal_result_status(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    live.decide(proposal.id, Decision.DENIED, reviewer="tester")
    with pytest.raises(InvalidResultStatus):
        live.record_result(proposal.id, ResultStatus.SUCCEEDED)


def test_escalated_proposal_has_no_legal_result_status(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.SHELL_COMMAND, "Run a script", "./run.sh")
    live.decide(proposal.id, Decision.ESCALATED, reviewer="tester")
    for status in ResultStatus:
        with pytest.raises(InvalidResultStatus):
            live.record_result(proposal.id, status)


def test_blocked_proposal_denied_can_still_record_not_executed(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.CREDENTIAL_ACCESS, "Access .env", "./.env")
    live.decide(proposal.id, Decision.DENIED, reviewer="tester")
    result = live.record_result(proposal.id, ResultStatus.NOT_EXECUTED, summary="refused, never ran")
    assert result["status"] == "not_executed"


def test_record_result_cannot_be_recorded_twice(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    live.record_result(proposal.id, ResultStatus.SUCCEEDED, summary="wrote it")
    with pytest.raises(ResultAlreadyRecorded):
        live.record_result(proposal.id, ResultStatus.SUCCEEDED, summary="wrote it again")


def test_record_result_rejects_an_oversized_summary(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    with pytest.raises(FieldTooLong):
        live.record_result(proposal.id, ResultStatus.SUCCEEDED, summary="x" * 2001)


# --- persistence + resume across a fresh instance / process ---


def test_session_file_is_written_under_the_configured_sessions_directory(sessions_dir):
    # Only proves the file lands under whatever sessions_dir was passed in
    # - the actual outside-git guarantee comes from DEFAULT_SESSIONS_DIR
    # pointing at ~/Library/Application Support, not from anything this
    # test can observe with a tmp_path fixture.
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    assert sessions_dir in live.path.parents


def test_resume_reloads_proposals_across_a_fresh_instance(sessions_dir):
    live = LiveSession(session=Session(label="phase-a-smoke-test"), sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    session_id = live.session.id

    resumed = LiveSession.resume(session_id, sessions_dir=sessions_dir)
    assert resumed.session.label == "phase-a-smoke-test"
    reloaded = [p for p in resumed.list_proposals() if p.id == proposal.id]
    assert len(reloaded) == 1
    assert reloaded[0].title == "Write report"
    assert reloaded[0].risk_level == RiskLevel.MEDIUM


def test_resume_preserves_prior_decisions_and_audit_chain(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    live.record_result(proposal.id, ResultStatus.SUCCEEDED, summary="read ok")
    session_id = live.session.id

    resumed = LiveSession.resume(session_id, sessions_dir=sessions_dir)
    reloaded = resumed.list_proposals()[0]
    assert reloaded.decision == Decision.APPROVED
    valid, _ = resumed.verify_audit()
    assert valid


def test_resume_still_enforces_invariants_on_reloaded_state(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.CREDENTIAL_ACCESS, "Access .env", "./.env")
    session_id = live.session.id

    resumed = LiveSession.resume(session_id, sessions_dir=sessions_dir)
    with pytest.raises(BlockedActionCannotBeApproved):
        resumed.decide(proposal.id, Decision.APPROVED, reviewer="tester")


def test_resume_of_unknown_but_well_formed_session_raises_session_not_found(sessions_dir):
    with pytest.raises(SessionNotFound):
        LiveSession.resume("sess_" + "a" * 32, sessions_dir=sessions_dir)


def test_save_persists_an_empty_session_before_any_proposal_exists(sessions_dir):
    live = LiveSession(session=Session(label="empty"), sessions_dir=sessions_dir)
    live.save()
    resumed = LiveSession.resume(live.session.id, sessions_dir=sessions_dir)
    assert resumed.list_proposals() == []


def test_snapshot_records_a_schema_version(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    data = json.loads(live.path.read_text())
    assert data["snapshot_schema_version"] == 1
    assert "written_at" in data


# --- snapshot_schema_version is enforced on resume, not merely written ---


def test_resume_rejects_a_missing_schema_version(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data.pop("snapshot_schema_version"))
    with pytest.raises(UnsupportedSnapshotVersion):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_string_schema_version(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data.__setitem__("snapshot_schema_version", "1"))
    with pytest.raises(UnsupportedSnapshotVersion):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_an_unsupported_future_schema_version(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data.__setitem__("snapshot_schema_version", 999))
    with pytest.raises(UnsupportedSnapshotVersion):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_negative_schema_version(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data.__setitem__("snapshot_schema_version", -1))
    with pytest.raises(UnsupportedSnapshotVersion):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_accepts_the_current_schema_version(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    # No mutation - the version written by _persist() must resume() cleanly.
    LiveSession.resume(session_id, sessions_dir=sessions_dir)


@pytest.mark.parametrize("bad_version", [True, False, 1.0, None, {}, []])
def test_resume_rejects_non_integer_schema_versions(sessions_dir, bad_version):
    # bool is a subclass of int in Python and True == 1, so this
    # specifically pins down that a JSON `true` (which round-trips to
    # Python's True) must NOT be accepted as version 1.
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data.__setitem__("snapshot_schema_version", bad_version))
    with pytest.raises(UnsupportedSnapshotVersion):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


# --- session id validation / path traversal ---


@pytest.mark.parametrize(
    "bad_id",
    [
        "../x",
        "../../private",
        "sess_abc/../../x",
        "/etc/passwd",
        "sess_" + "a" * 31,  # too short
        "sess_" + "a" * 33,  # too long
        "sess_" + "A" * 32,  # uppercase not allowed
        "sess_" + "g" * 32,  # non-hex char
        "not_sess_" + "a" * 32,  # wrong prefix
        "",
        "sess_",
    ],
)
def test_resume_rejects_malformed_or_path_traversal_session_ids(sessions_dir, bad_id):
    with pytest.raises(InvalidSessionId):
        LiveSession.resume(bad_id, sessions_dir=sessions_dir)


def test_resume_accepts_a_well_formed_id_format(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    # Well-formed and existing - should not raise InvalidSessionId or
    # SessionNotFound.
    LiveSession.resume(live.session.id, sessions_dir=sessions_dir)


# --- resume() must verify persisted audit evidence, not regenerate it ---


def test_resume_rejects_a_tampered_reviewer_field(sessions_dir):
    # Forge the reviewer consistently in both the audit event and the
    # proposal's decided_by (so the cross-record consistency check alone
    # doesn't already catch the mismatch) while leaving the original
    # event_hash in place - isolates the cryptographic layer specifically,
    # same pattern as the decision-forgery test below.
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    def forge_reviewer(data):
        data["audit"][0] = {**data["audit"][0], "reviewer": "attacker"}
        data["proposals"][0]["decided_by"] = "attacker"

    _rewrite(live.path, forge_reviewer)

    with pytest.raises(AuditChainTampered):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_tampered_previous_hash(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    p1 = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(p1.id, Decision.APPROVED, reviewer="tester")
    p2 = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    live.decide(p2.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["audit"].__setitem__(1, {**data["audit"][1], "previous_hash": "f" * 64}))

    with pytest.raises(AuditChainTampered):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_tampered_event_hash(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["audit"].__setitem__(0, {**data["audit"][0], "event_hash": "f" * 64}))

    with pytest.raises(AuditChainTampered):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_reordered_audit_events(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    p1 = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(p1.id, Decision.APPROVED, reviewer="tester")
    p2 = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    live.decide(p2.id, Decision.DENIED, reviewer="tester")
    session_id = live.session.id

    def swap(data):
        data["audit"][0], data["audit"][1] = data["audit"][1], data["audit"][0]

    _rewrite(live.path, swap)

    with pytest.raises(AuditChainTampered):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_decision_changed_without_a_matching_rehash(sessions_dir):
    # The central attack the audit chain exists to catch: an attacker (or
    # a corrupted write) edits the recorded decision - here consistently
    # in *both* the proposal record and its audit event, so the
    # cross-record consistency check alone would not catch it - but
    # leaves the original event_hash in place. If resume() simply
    # rehashed the new content (the bug this fix closes), this would load
    # as a clean, valid-looking chain. It must not.
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    def forge_decision(data):
        data["proposals"][0]["decision"] = "denied"
        data["audit"][0] = {**data["audit"][0], "decision": "denied"}

    _rewrite(live.path, forge_decision)

    with pytest.raises(AuditChainTampered):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_deleted_middle_audit_event(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    p1 = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(p1.id, Decision.APPROVED, reviewer="tester")
    p2 = live.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")
    live.decide(p2.id, Decision.DENIED, reviewer="tester")
    p3 = live.create_proposal(ActionType.SHELL_COMMAND, "Run script", "./run.sh")
    live.decide(p3.id, Decision.ESCALATED, reviewer="tester")
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["audit"].pop(1))

    # The deleted proposal's decision record now has no matching audit
    # event - caught by cross-record consistency before hash
    # verification is even reached. Either failure mode is an acceptable
    # refusal; this pins down which one actually fires given the current
    # layering (structural check runs first).
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_accepts_an_untouched_persisted_chain(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    live.record_result(proposal.id, ResultStatus.SUCCEEDED, summary="ok")
    session_id = live.session.id

    resumed = LiveSession.resume(session_id, sessions_dir=sessions_dir)
    valid, break_index = resumed.verify_audit()
    assert valid is True
    assert break_index is None


# --- cross-record consistency (proposals / audit / results must agree) ---


def test_resume_rejects_an_audit_event_referencing_an_unknown_proposal(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["audit"].__setitem__(0, {**data["audit"][0], "proposal_id": "prop_ghost"}))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_result_referencing_an_unknown_proposal(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    live.record_result(proposal.id, ResultStatus.SUCCEEDED)
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["results"].__setitem__(0, {**data["results"][0], "proposal_id": "prop_ghost"}))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_an_action_type_mismatch_between_proposal_and_audit_event(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    _rewrite(
        live.path,
        lambda data: data["audit"].__setitem__(0, {**data["audit"][0], "action_type": "credential_access"}),
    )

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_risk_level_mismatch_between_proposal_and_audit_event(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    _rewrite(
        live.path,
        lambda data: data["audit"].__setitem__(0, {**data["audit"][0], "risk_level": "blocked"}),
    )

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_decided_by_disagreeing_with_the_audit_reviewer(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    # Only the proposal's decided_by is forged - the audit event's own
    # reviewer field is untouched, so this is caught by cross-record
    # consistency, not by hash verification.
    _rewrite(live.path, lambda data: data["proposals"][0].__setitem__("decided_by", "someone-else"))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_pending_proposal_with_decided_at_set(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["proposals"][0].__setitem__("decided_at", "2026-01-01T00:00:00+00:00"))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_pending_proposal_with_decided_by_set(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["proposals"][0].__setitem__("decided_by", "ghost-reviewer"))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_decided_proposal_missing_decided_at(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["proposals"][0].__setitem__("decided_at", None))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_decided_proposal_missing_decided_by(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["proposals"][0].__setitem__("decided_by", None))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_wraps_a_missing_proposal_field_as_invalid_session_state(sessions_dir):
    # A raw KeyError from a malformed/truncated snapshot must never leak
    # out of this module - it must surface as the same domain exception
    # every other consistency failure uses.
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    session_id = live.session.id

    def drop_id(data):
        del data["proposals"][0]["id"]

    _rewrite(live.path, drop_id)

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_wraps_a_malformed_proposal_shape_as_invalid_session_state(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    session_id = live.session.id

    # A proposal entry that isn't even a dict - proves the TypeError this
    # would raise on subscript access is also wrapped, not leaked raw.
    _rewrite(live.path, lambda data: data["proposals"].__setitem__(0, "not-a-proposal"))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_pending_proposal_with_a_result(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    session_id = live.session.id

    def inject_orphan_result(data):
        data["results"].append(
            {
                "proposal_id": proposal.id,
                "status": "succeeded",
                "summary": "forged",
                "recorded_at": data["written_at"],
            }
        )

    _rewrite(live.path, inject_orphan_result)

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_duplicate_result_for_the_same_proposal(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    live.record_result(proposal.id, ResultStatus.SUCCEEDED)
    session_id = live.session.id

    _rewrite(live.path, lambda data: data["results"].append(dict(data["results"][0])))

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_result_status_illegal_for_the_recorded_decision(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.DENIED, reviewer="tester")
    live.record_result(proposal.id, ResultStatus.NOT_EXECUTED)
    session_id = live.session.id

    _rewrite(
        live.path,
        lambda data: data["results"].__setitem__(0, {**data["results"][0], "status": "succeeded"}),
    )

    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


# --- resume() must never leak a raw builtin exception on malformed
# current-version snapshots - every case below must surface as
# InvalidSessionState (or, where applicable, one of the other named
# exceptions), never a bare JSONDecodeError/KeyError/TypeError/
# AttributeError/ValueError ---


def test_resume_rejects_invalid_json(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    live.path.write_text("not json{{{")
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_top_level_json_list(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    live.path.write_text(json.dumps([1, 2, 3]))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_non_dict_audit_entry(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id
    _rewrite(live.path, lambda data: data["audit"].__setitem__(0, "not-a-dict"))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_non_dict_result_entry(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    live.record_result(proposal.id, ResultStatus.SUCCEEDED)
    session_id = live.session.id
    _rewrite(live.path, lambda data: data["results"].__setitem__(0, "not-a-dict"))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_an_unrecognized_action_type_on_a_pending_proposal(sessions_dir):
    # A pending proposal has no matching audit event, so the
    # consistency-check's field comparisons never touch action_type for
    # it - this specifically exercises the reconstruction-phase ValueError
    # from ActionType(...), not the consistency check.
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    session_id = live.session.id
    _rewrite(live.path, lambda data: data["proposals"][0].__setitem__("action_type", "not_a_real_type"))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_proposal_missing_a_required_field(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    session_id = live.session.id

    def drop_title(data):
        del data["proposals"][0]["title"]

    _rewrite(live.path, drop_title)
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_an_audit_event_missing_a_required_field(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    proposal = live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    live.decide(proposal.id, Decision.APPROVED, reviewer="tester")
    session_id = live.session.id

    def drop_event_id(data):
        del data["audit"][0]["id"]

    _rewrite(live.path, drop_event_id)
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_missing_session_section(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data.pop("session"))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_non_dict_session_section(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data.__setitem__("session", "not-a-dict"))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_session_section_with_unexpected_keys(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data["session"].__setitem__("unexpected_field", "surprise"))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


# --- resume() must reject an inner session id that doesn't match the id
# actually used to locate the file - otherwise a forged inner id silently
# forks the session onto a different file on the next save() ---


def test_resume_rejects_a_forged_inner_session_id(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    forged_id = "sess_" + "a" * 32
    _rewrite(live.path, lambda data: data["session"].__setitem__("id", forged_id))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_rejects_a_wrong_typed_inner_session_id(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    session_id = live.session.id
    _rewrite(live.path, lambda data: data["session"].__setitem__("id", 12345))
    with pytest.raises(InvalidSessionState):
        LiveSession.resume(session_id, sessions_dir=sessions_dir)


def test_resume_does_not_silently_fork_a_session_when_ids_match(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read README", "./README.md")
    session_id = live.session.id

    resumed = LiveSession.resume(session_id, sessions_dir=sessions_dir)
    resumed.create_proposal(ActionType.WRITE_FILE, "Write report", "./out.md")

    assert [p.name for p in sessions_dir.glob("*.json")] == [f"{session_id}.json"]


# --- LiveSession must not alias a caller-supplied Session object ---


def test_live_session_does_not_alias_the_caller_supplied_session_object(sessions_dir):
    original = Session(label="original")
    live = LiveSession(session=original, sessions_dir=sessions_dir)
    live.save()
    first_path = live.path

    original.id = "sess_" + "b" * 32

    assert live.path == first_path
    assert live.session.id != original.id


def test_live_session_rejects_an_oversized_label(sessions_dir):
    with pytest.raises(FieldTooLong):
        LiveSession(session=Session(label="x" * 501), sessions_dir=sessions_dir)


# --- private-by-default storage permissions ---


@_posix_only
def test_sessions_directory_is_created_with_owner_only_permissions(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    mode = stat.S_IMODE(os.stat(sessions_dir).st_mode)
    assert mode == 0o700


@_posix_only
def test_session_file_is_written_with_owner_only_permissions(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    mode = stat.S_IMODE(os.stat(live.path).st_mode)
    assert mode == 0o600


# --- list_sessions() ---


def test_list_sessions_on_missing_directory_returns_empty(sessions_dir):
    assert list_sessions(sessions_dir=sessions_dir) == []


def test_list_sessions_on_empty_directory_returns_empty(sessions_dir):
    sessions_dir.mkdir(parents=True)
    assert list_sessions(sessions_dir=sessions_dir) == []


def test_list_sessions_lists_a_saved_session(sessions_dir):
    live = LiveSession(session=Session(label="my label"), sessions_dir=sessions_dir)
    live.save()
    entries = list_sessions(sessions_dir=sessions_dir)
    assert len(entries) == 1
    assert entries[0]["id"] == live.session.id
    assert entries[0]["label"] == "my label"
    assert entries[0]["proposal_count"] == 0
    assert entries[0]["error"] is None


def test_list_sessions_reports_proposal_count(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.create_proposal(ActionType.READ_FILE, "Read a file", "./x")
    live.create_proposal(ActionType.WRITE_FILE, "Write a file", "./y")
    entries = list_sessions(sessions_dir=sessions_dir)
    assert entries[0]["proposal_count"] == 2


def test_list_sessions_lists_multiple_sessions(sessions_dir):
    a = LiveSession(sessions_dir=sessions_dir)
    a.save()
    b = LiveSession(sessions_dir=sessions_dir)
    b.save()
    entries = list_sessions(sessions_dir=sessions_dir)
    ids = {e["id"] for e in entries}
    assert ids == {a.session.id, b.session.id}


def test_list_sessions_reports_a_malformed_file_as_an_error_entry_without_raising(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    live.path.write_text("not valid json")
    entries = list_sessions(sessions_dir=sessions_dir)
    assert len(entries) == 1
    assert entries[0]["error"] is not None


def test_list_sessions_one_malformed_file_does_not_hide_the_others(sessions_dir):
    good = LiveSession(sessions_dir=sessions_dir)
    good.save()
    bad = LiveSession(sessions_dir=sessions_dir)
    bad.save()
    bad.path.write_text("not valid json")
    entries = list_sessions(sessions_dir=sessions_dir)
    by_id = {e["id"]: e for e in entries}
    assert by_id[good.session.id]["error"] is None
    assert by_id[bad.session.id]["error"] is not None


def test_list_sessions_ignores_temp_files(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    # save() itself always cleans up its own tmp file via os.replace(), so
    # simulate a leftover from an interrupted write to prove the glob
    # pattern excludes it rather than merely never encountering one.
    (sessions_dir / f"{live.session.id}.json.tmp").write_text("{}")
    entries = list_sessions(sessions_dir=sessions_dir)
    assert len(entries) == 1
    assert entries[0]["id"] == live.session.id


def test_list_sessions_skips_files_with_a_malformed_id_stem(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    (sessions_dir / "sess_not-a-valid-id.json").write_text("{}")
    entries = list_sessions(sessions_dir=sessions_dir)
    assert len(entries) == 1
    assert entries[0]["id"] == live.session.id


def test_list_sessions_reports_the_filename_id_not_a_mismatched_inner_id(sessions_dir):
    live = LiveSession(sessions_dir=sessions_dir)
    live.save()
    _rewrite(live.path, lambda data: data["session"].__setitem__("id", "sess_" + "c" * 32))
    entries = list_sessions(sessions_dir=sessions_dir)
    assert len(entries) == 1
    # The listed id must be the one show()/resume() can actually resolve -
    # i.e. the filename's id, not whatever the file's own contents claim.
    assert entries[0]["id"] == live.session.id
