# Demo Script

Everything below runs fully local. No API key, no cloud model, no external network calls.

## Install

```bash
git clone <repo-url> && cd Owl
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[api,dev]"
```

## Run the tests

```bash
pytest
```

The test suite covers risk classification, audit-chain verification
(including tamper detection), the governance service (including the
blocked-action guard), and API behavior.

## Run the CLI demo

```bash
python -m owl_core.demo
```

Prints the six seeded proposals with their risk classification, applies a
default decision to each, and prints the resulting audit chain status. No
server required.

## Start the API

```bash
uvicorn apps.api.main:app --reload
```

Runs on `http://localhost:8000` by default. In-memory state, no database, no
auth. Endpoints: `GET /health`, `GET /proposals`, `GET /proposals/{id}`,
`POST /proposals/{id}/decision`, `GET /audit`, `GET /audit/verify`.

## Open the dashboard

With the API running, open `apps/web/index.html` directly in a browser (no
build step, no server needed for the page itself). Confirm the "API base"
field at the top points to `http://localhost:8000`, then click Refresh.

## Five-minute demo flow

1. **Proposal Inbox** — six seeded proposals appear, each with a risk badge
   (low / medium / high / blocked) and a plain-language reason.
2. **Approve a low-risk proposal** — click Approve on "Read project README."
   The card collapses to a decision badge; the Audit Trail panel updates
   immediately with a new event and a valid hash-chain link.
3. **Escalate a high-risk proposal** — click Escalate on "Delete a folder."
   Same audit update, different decision recorded.
4. **The blocked-action proof** — "Access .env" is labeled BLOCKED, and its
   Approve button is disabled in the UI. If you try to approve it directly
   via the API instead, the server itself rejects it with `409` — the block
   is enforced in `GovernanceCore.decide()`, not just implied by a red badge.
   Deny or Escalate are still available for a blocked-risk proposal, since a
   human may still want to record that review occurred, mark the item for
   escalated attention, or document why direct approval was refused.
   Escalation and denial are terminal decisions in this version, the same
   as approval - each is recorded once and cannot be revisited. Direct
   approval is blocked.
5. **The audit-chain proof** — every decision produces a hash-chained event
   (`previous_hash` links to the prior event's `event_hash`). `GET
   /audit/verify` (or the banner in the dashboard) reports whether the chain
   is intact. `tests/test_audit.py::test_verify_detects_tampering` shows what
   happens if a sealed event is mutated after the fact: `verify()` catches it
   and reports the exact index where the chain breaks.

## Current limitations

See `docs/LIMITATIONS.md` for the full list. In short: pre-alpha, single-user,
in-memory (state resets on restart), no auth, no database, no `review_cycle`
repo-review feature yet, no cloud-model integration, no desktop app. This
script covers the core governance loop only.
