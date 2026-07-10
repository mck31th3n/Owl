from __future__ import annotations

from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from owl_core.models import Decision, Proposal
from owl_core.service import (
    BlockedActionCannotBeApproved,
    GovernanceCore,
    ProposalAlreadyDecided,
    ProposalNotFound,
)

# GovernanceCore.decide() can also raise InvalidDecision and
# UnclassifiedProposal (owl_core/service.py). Both are internal-invariant
# guards, not reachable through this API today: DecisionRequest's Literal
# already rejects "pending" with a 422 before decide() is called, and the
# only proposal source is the always-classified seed data. No handler is
# registered for them here on purpose - if that ever changes (e.g. a
# proposal-creation endpoint is added), a handler must be added at the
# same time, not left to surface as an unhandled 500.

app = FastAPI(
    title="The Owl API",
    version="0.1.0",
    description=(
        "Thin local API over the deterministic governance core. "
        "In-memory state, no database, no auth, no external calls - v0.1."
    ),
)

# Local-only demo, no auth, no sensitive data - open CORS so the plain-HTML
# dashboard in apps/web can call this directly from file:// or a static server.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_default_core = GovernanceCore()


def get_core() -> GovernanceCore:
    return _default_core


class DecisionRequest(BaseModel):
    decision: Literal["approved", "denied", "escalated"]
    reviewer: str = "human"


def _proposal_dict(p: Proposal) -> dict:
    return {
        "id": p.id,
        "action_type": p.action_type.value,
        "title": p.title,
        "target": p.target,
        "risk_level": p.risk_level.value if p.risk_level else None,
        "risk_reason": p.risk_reason,
        "decision": p.decision.value,
        "created_at": p.created_at,
        "decided_at": p.decided_at,
        "decided_by": p.decided_by,
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/proposals")
def list_proposals(core: GovernanceCore = Depends(get_core)) -> list[dict]:
    return [_proposal_dict(p) for p in core.list_proposals()]


@app.get("/proposals/{proposal_id}")
def get_proposal(proposal_id: str, core: GovernanceCore = Depends(get_core)) -> dict:
    try:
        return _proposal_dict(core.get_proposal(proposal_id))
    except ProposalNotFound:
        raise HTTPException(status_code=404, detail="proposal not found") from None


@app.post("/proposals/{proposal_id}/decision")
def decide_proposal(
    proposal_id: str,
    body: DecisionRequest,
    core: GovernanceCore = Depends(get_core),
) -> dict:
    try:
        proposal = core.decide(proposal_id, Decision(body.decision), body.reviewer)
    except ProposalNotFound:
        raise HTTPException(status_code=404, detail="proposal not found") from None
    except BlockedActionCannotBeApproved:
        raise HTTPException(
            status_code=409,
            detail="blocked-risk proposals cannot be approved; deny or escalate instead",
        ) from None
    except ProposalAlreadyDecided:
        raise HTTPException(
            status_code=409,
            detail="this proposal already has a decision recorded and cannot be decided again",
        ) from None

    valid, break_index = core.audit.verify()
    return {
        "proposal": _proposal_dict(proposal),
        "audit_valid": valid,
        "audit_break_index": break_index,
    }


@app.get("/audit")
def list_audit(core: GovernanceCore = Depends(get_core)) -> list[dict]:
    return [
        {
            "id": e.id,
            "proposal_id": e.proposal_id,
            "action_type": e.action_type,
            "decision": e.decision,
            "risk_level": e.risk_level,
            "reviewer": e.reviewer,
            "timestamp": e.timestamp,
            "previous_hash": e.previous_hash,
            "event_hash": e.event_hash,
        }
        for e in core.audit.events
    ]


@app.get("/audit/verify")
def verify_audit(core: GovernanceCore = Depends(get_core)) -> dict:
    valid, break_index = core.audit.verify()
    return {"valid": valid, "break_index": break_index}
