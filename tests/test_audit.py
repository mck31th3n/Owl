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

    # Simulate tampering: mutate a field on an already-hashed event.
    chain.events[2].decision = "denied"
    tampered_chain = AuditChain()
    tampered_chain._events = chain.events

    is_valid, break_index = tampered_chain.verify()
    assert is_valid is False
    assert break_index == 2


def test_empty_chain_is_valid():
    chain = AuditChain()
    is_valid, break_index = chain.verify()
    assert is_valid is True
    assert break_index is None
