from dataclasses import replace

from owl_core.audit import GENESIS_HASH, AuditChain, AuditEvent


def _event(proposal_id="prop_1", decision="approved") -> AuditEvent:
    return AuditEvent(
        proposal_id=proposal_id,
        action_type="write_file",
        decision=decision,
        risk_level="medium",
        reviewer="human",
    )


def test_first_event_links_to_genesis_hash():
    chain = AuditChain()
    event = chain.append(_event())
    assert event.previous_hash == GENESIS_HASH
    assert event.event_hash


def test_chain_links_sequential_events():
    chain = AuditChain()
    e1 = chain.append(_event("prop_1"))
    e2 = chain.append(_event("prop_2"))
    assert e2.previous_hash == e1.event_hash


def test_append_does_not_alias_the_caller_supplied_event_or_its_return_value():
    chain = AuditChain()
    original = _event(decision="approved")
    returned = chain.append(original)

    # Mutate through both possible references a caller could hold -
    # neither must be able to reach the chain's internal state.
    original.decision = "tampered-via-input"
    returned.decision = "tampered-via-return"

    assert chain.events[0].decision == "approved"
    is_valid, _ = chain.verify()
    assert is_valid is True


def test_verify_passes_on_untampered_chain():
    chain = AuditChain()
    for i in range(5):
        chain.append(_event(f"prop_{i}"))
    is_valid, break_index = chain.verify()
    assert is_valid is True
    assert break_index is None


def test_verify_detects_tampering():
    chain = AuditChain()
    for i in range(5):
        chain.append(_event(f"prop_{i}"))

    # Simulate tampering: mutate a field on an already-hashed event via
    # direct internal-state access. The public `events` accessor is
    # intentionally immutable (see test_events_property_returns_independent_copies
    # below), so this reaches into `_events` on purpose to model what a
    # compromised persistence layer or a bug elsewhere could do.
    chain._events[2].decision = "denied"

    is_valid, break_index = chain.verify()
    assert is_valid is False
    assert break_index == 2


def test_verify_detects_broken_previous_hash_link():
    # Distinct from test_verify_detects_tampering: this corrupts the link
    # field itself rather than the event's own hashed content, exercising
    # the other branch of verify() (previous_hash mismatch, not
    # recomputed-hash mismatch).
    chain = AuditChain()
    for i in range(5):
        chain.append(_event(f"prop_{i}"))

    chain._events[3].previous_hash = "f" * 64

    is_valid, break_index = chain.verify()
    assert is_valid is False
    assert break_index == 3


def test_events_property_returns_independent_copies():
    chain = AuditChain()
    chain.append(_event())

    chain.events[0].decision = "tampered"

    assert chain._events[0].decision != "tampered"
    assert chain.events[0].decision != "tampered"
    is_valid, _ = chain.verify()
    assert is_valid is True


def test_empty_chain_is_valid():
    chain = AuditChain()
    is_valid, break_index = chain.verify()
    assert is_valid is True
    assert break_index is None


# --- restore(): reloading a persisted chain must verify stored evidence,
# not regenerate fresh hashes from whatever content is currently present ---


def test_restore_preserves_stored_hashes_and_verifies_clean():
    original = AuditChain()
    for i in range(3):
        original.append(_event(f"prop_{i}"))
    stored_events = original.events

    reloaded = AuditChain()
    reloaded.restore(stored_events)
    is_valid, break_index = reloaded.verify()
    assert is_valid is True
    assert break_index is None
    # restore() must not recompute anything - hashes are identical, not
    # merely "also valid".
    assert [e.event_hash for e in reloaded.events] == [e.event_hash for e in stored_events]


def test_restore_detects_a_field_tampered_after_persistence():
    original = AuditChain()
    for i in range(3):
        original.append(_event(f"prop_{i}"))
    stored_events = original.events

    tampered = list(stored_events)
    tampered[1] = replace(tampered[1], decision="denied")  # event_hash left as originally stored

    reloaded = AuditChain()
    reloaded.restore(tampered)
    is_valid, break_index = reloaded.verify()
    assert is_valid is False
    assert break_index == 1


def test_restore_detects_a_hash_tampered_after_persistence():
    original = AuditChain()
    for i in range(3):
        original.append(_event(f"prop_{i}"))
    stored_events = original.events

    tampered = list(stored_events)
    tampered[2] = replace(tampered[2], event_hash="f" * 64)

    reloaded = AuditChain()
    reloaded.restore(tampered)
    is_valid, break_index = reloaded.verify()
    assert is_valid is False
    assert break_index == 2


def test_restore_does_not_alias_the_caller_supplied_event_list():
    original = AuditChain()
    for i in range(3):
        original.append(_event(f"prop_{i}"))
    events = original.events

    reloaded = AuditChain()
    reloaded.restore(events)

    # Mutate the caller's own list/objects after restore() - this must
    # not reach into the chain's internal state, same guarantee already
    # given for append() and the events property.
    events[1].decision = "tampered"
    events.pop()

    assert reloaded.events[1].decision != "tampered"
    assert len(reloaded.events) == 3
    is_valid, _ = reloaded.verify()
    assert is_valid is True
