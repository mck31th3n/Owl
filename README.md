# The Owl

A local-first AI action governance dashboard.

The Owl turns proposed AI actions into reviewable decisions before they affect files, messages, APIs, or external systems.

## Status

Pre-alpha. Deterministic governance core, thin API, and a minimal dependency-free web dashboard are built, tested, and verified end-to-end (approve/deny/escalate updates the audit trail live in the browser).

## Try It

No API key, no cloud model, no external calls required.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[api,dev]"

# CLI demo: seeded proposals -> risk classification -> decisions -> audit verify
python -m owl_core.demo

# Or run the API and hit it yourself
uvicorn apps.api.main:app --reload
# then: GET /health, GET /proposals, POST /proposals/{id}/decision, GET /audit, GET /audit/verify

# Or open the dashboard (with the API running):
# open apps/web/index.html

pytest
```

See `docs/DEMO_SCRIPT.md` for the full five-minute walkthrough.

## See It Work

![Demo: seeding proposals, deciding each one, and the audit trail updating live](docs/screenshots/demo.gif)

Proposal inbox with six seeded scenarios, risk badges, and the blocked-action guard:

![Proposal inbox showing six seeded proposals with risk badges](docs/screenshots/01-proposal-inbox.png)

After a few decisions - mixed outcomes and a live, hash-chained audit trail:

![Dashboard after approve/escalate/deny decisions, with a populated audit trail](docs/screenshots/02-decisions-and-audit-trail.png)

## Core Flow

```
Propose -> Risk Scan -> Human Review -> Approve / Deny / Escalate -> Audit Log
```

## Live-Use Phase A

A separate, core/CLI-only capability for recording real proposals, decisions, and reported results across process boundaries - no HTTP endpoint, no execution, no auto-approval.

```
create proposal -> human decision -> consumer reports the result
```

Owl records what was proposed, what was decided, and what a caller reports actually happened afterward. It does not execute anything and does not verify that a reported result is true - it only records what it's told.

Runtime session records are written outside this repository by default (`~/Library/Application Support/Owl/sessions/` on macOS). They are private runtime data and should not be committed to git.

```bash
python -m owl_core.live_cli new-session --label "example"
python -m owl_core.live_cli propose <session_id> write_file "Write a report" "./out.md"
python -m owl_core.live_cli decide <session_id> <proposal_id> approved --reviewer "you"
python -m owl_core.live_cli record-result <session_id> <proposal_id> succeeded --summary "wrote it"
python -m owl_core.live_cli show <session_id>
python -m owl_core.live_cli show <session_id> --pending-only
python -m owl_core.live_cli list-sessions
```

`action_type` accepts: `read_file`, `write_file`, `delete`, `credential_access`, `external_send`, `shell_command`, `path_traversal`, `deploy`, `publish`, `visibility_change`, `public_copy_change` - the last four exist to distinguish externally-visible actions (deploying, publishing, changing what's public, changing repo/resource visibility) from the original, more generic categories, since those carry meaningfully different risk than an ordinary file write.

See `docs/LIMITATIONS.md` for exactly what is and isn't tamper-evident in this mode.

## What This Is

A proposal-first review layer: no AI-initiated action executes directly. Every state-changing action becomes a proposal, gets classified by risk, and requires a human decision before anything happens. Every decision is recorded in a tamper-evident audit trail.

## What This Is Not

- Not a multi-agent orchestration platform
- Not a cloud service or SaaS product
- Not connected to any private system
- Not autonomous execution software
- Not a production security tool

See `docs/LIMITATIONS.md` for the full non-goals list.

## Documentation

- `docs/DEMO_SCRIPT.md` - install, run, and the five-minute demo flow
- `docs/CASE_STUDY.md` - problem, design principle, tradeoffs
- `docs/PRIVACY.md` - what stays local, what doesn't
- `docs/LIMITATIONS.md` - explicit non-goals and known gaps
- `docs/ROADMAP.md` - what's in v1 vs. deferred to v2

## License

MIT
