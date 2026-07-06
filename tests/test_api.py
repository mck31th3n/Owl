import pytest
from fastapi.testclient import TestClient

from apps.api.main import app, get_core
from owl_core.service import GovernanceCore


@pytest.fixture
def client():
    fresh_core = GovernanceCore()
    app.dependency_overrides[get_core] = lambda: fresh_core
    yield TestClient(app), fresh_core
    app.dependency_overrides.clear()


def test_health(client):
    c, _ = client
    resp = c.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_list_proposals_returns_seeded_six(client):
    c, _ = client
    resp = c.get("/proposals")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 6
    assert {"low", "medium", "high", "blocked"} <= {p["risk_level"] for p in body}


def test_get_proposal_by_id(client):
    c, core = client
    proposal_id = core.list_proposals()[0].id
    resp = c.get(f"/proposals/{proposal_id}")
    assert resp.status_code == 200
    assert resp.json()["id"] == proposal_id


def test_get_unknown_proposal_returns_404(client):
    c, _ = client
    resp = c.get("/proposals/not_a_real_id")
    assert resp.status_code == 404


def test_decision_flow_updates_proposal_and_logs_audit_event(client):
    c, core = client
    low_risk = next(p for p in core.list_proposals() if p.risk_level.value == "low")

    resp = c.post(f"/proposals/{low_risk.id}/decision", json={"decision": "approved"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["proposal"]["decision"] == "approved"
    assert body["audit_valid"] is True

    audit = c.get("/audit").json()
    assert len(audit) == 1
    assert audit[0]["proposal_id"] == low_risk.id


def test_decision_rejects_invalid_value(client):
    c, core = client
    proposal_id = core.list_proposals()[0].id
    resp = c.post(f"/proposals/{proposal_id}/decision", json={"decision": "pending"})
    assert resp.status_code == 422


def test_approving_blocked_risk_proposal_returns_409(client):
    c, core = client
    blocked = next(p for p in core.list_proposals() if p.risk_level.value == "blocked")

    resp = c.post(f"/proposals/{blocked.id}/decision", json={"decision": "approved"})
    assert resp.status_code == 409

    # confirm it's rejected before the audit log, not after
    assert c.get("/audit").json() == []


def test_redeciding_a_proposal_returns_409(client):
    c, core = client
    proposal_id = core.list_proposals()[0].id

    first = c.post(f"/proposals/{proposal_id}/decision", json={"decision": "approved"})
    assert first.status_code == 200

    second = c.post(f"/proposals/{proposal_id}/decision", json={"decision": "denied"})
    assert second.status_code == 409

    audit = c.get("/audit").json()
    assert len(audit) == 1
    assert audit[0]["decision"] == "approved"


def test_audit_verify_endpoint(client):
    c, core = client
    p = core.list_proposals()[0]
    c.post(f"/proposals/{p.id}/decision", json={"decision": "escalated"})

    resp = c.get("/audit/verify")
    assert resp.status_code == 200
    assert resp.json() == {"valid": True, "break_index": None}
