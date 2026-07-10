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
