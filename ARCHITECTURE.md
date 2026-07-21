# Architecture

## System purpose and scope

Owl is a proposal-first governance layer: proposed actions are classified
by risk and presented for a recorded review decision within Owl's own
workflow, with a hash-linked `AuditEvent` recording that decision. This document
describes the architecture that exists today in this repository - not
future integrations, enterprise modules, or deployment targets. See
`THREAT_MODEL.md` for how these components can fail, be bypassed, or be
misunderstood, and `SECURITY.md` for the current security posture as fact.

## Framing distinctions

These distinctions apply throughout this document and are not repeated at
every mention:

- Owl records and governs decisions inside its own workflow; it does not
  execute or intercept external actions.
- Risk is derived from the caller-declared action type; Owl does not
  currently infer semantic intent from a proposal's title or target.
- A recorded reviewer string is not authenticated identity.
- A reported result is not a verified outcome.
- Hash-linked decision evidence is not the same as complete, signed,
  externally anchored, or immutable history.
- Local-first describes deployment and data movement, not a security
  guarantee.

## Major components and responsibilities

- **`owl_core/models.py`** - the shared vocabulary: `RiskLevel`,
  `Decision`, and `ActionType` enums, and the `Proposal` dataclass. Every
  other component operates on these types.
- **`owl_core/risk.py`** - a fixed, deterministic table mapping each
  `ActionType` to a `RiskLevel` and a plain-language reason. No model
  call, no runtime configuration; a code change and redeploy is currently
  the only way to change classification.
- **`owl_core/audit.py`** - `AuditEvent` and `AuditChain`: SHA-256
  hash-linked decision records and the `verify()` routine that detects
  post-hoc mutation of a stored event.
- **`owl_core/service.py`** - `GovernanceCore`, the single implementation
  of proposal storage, risk derivation from the declared `ActionType`,
  and decision invariants (blocked-risk cannot be approved, a decided proposal cannot
  be re-decided, only `approved`/`denied`/`escalated` are legal decision
  values). Both the CLI demo and the API call this same class rather than
  reimplementing its rules.
- **`owl_core/demo.py`** / **`owl_core/demo_data.py`** - a CLI walkthrough
  over six synthetic seeded proposals, applying a fixed demo decision
  policy and printing the resulting audit-chain status. No server, no
  API key.
- **`owl_core/live.py`** / **`owl_core/live_cli.py`** - Owl Live-Use
  (Phase A): `Session` and `LiveSession` extend the same governance core
  across process boundaries via a local JSON snapshot per session,
  persisted outside this repository, plus a separate `record_result()`
  step for a consumer to report what happened after a decision.
- **`apps/api/main.py`** - a thin FastAPI wrapper over one
  process-lifetime `GovernanceCore` instance. Six endpoints: `GET
  /health`, `GET /proposals`, `GET /proposals/{id}`, `POST
  /proposals/{id}/decision`, `GET /audit`, `GET /audit/verify`.
- **`apps/web/index.html`** - a dependency-free HTML/JS dashboard. Holds
  no state of its own; it only calls the API's HTTP endpoints and
  renders whatever they return.
- **`tests/`** - 162 tests, one file per core module plus API behavior,
  run against a fresh in-memory core each time.

## Proposal, classification, decision, audit, and result flow

```
Propose -> Classify (derived from declared action type) -> Decide -> Audit Record
                                                        \
                                                         -> (Live-Use only)
                                                            Result Report
```

1. **Propose**: a caller supplies `action_type`, `title`, and `target`.
2. **Classify**: `GovernanceCore` derives `risk_level` and `risk_reason`
   from `action_type` via `classify()` - the caller cannot supply or
   override this value.
3. **Decide**: a caller supplies a `decision` (`approved`, `denied`, or
   `escalated`) and a `reviewer` string. `GovernanceCore.decide()`
   enforces its invariants and produces one `AuditEvent`, appended to the
   hash chain.
4. **Audit**: the decision event is now part of the verifiable chain;
   `verify()` can detect any later mutation of a stored event.
5. **Result** (Live-Use only): a consumer separately calls
   `record_result()` to report what happened after the decision. This is
   recorded, not verified, and is not part of the hash chain.

## API, web dashboard, CLI, and Live-Use boundaries

Owl currently has three independent state universes that do not
communicate with one another:

1. **CLI demo** (`python -m owl_core.demo`) - a fresh `GovernanceCore`
   for the lifetime of one process, seeded with synthetic data, discarded
   on exit.
2. **API + dashboard** (`uvicorn apps.api.main:app`, then
   `apps/web/index.html` pointed at it) - one `GovernanceCore` instance
   for the API process's lifetime, shared by every dashboard client
   pointed at that process, discarded on restart. The dashboard itself
   holds no independent state; it hardcodes `reviewer: "web-ui"` on every
   decision it submits rather than accepting a name from the person
   clicking the button.
3. **Live-Use** (`owl_core.live_cli`) - a `LiveSession` per session id,
   each with its own `GovernanceCore(proposals=[])`, persisted to a JSON
   file outside this repository after every mutating call, reloaded via
   `resume()` (which re-verifies the audit chain cryptographically, not
   just re-reads the file) in a later process.

A proposal created through one of these three surfaces is invisible to
the other two. There is no shared database, no shared process, and no
synchronization between them today.

## Core data models

- **`Proposal`** - `id`, `action_type`, `title`, `target`, `risk_level`,
  `risk_reason`, `decision`, `created_at`, `decided_at`, `decided_by`.
- **`AuditEvent`** - `id`, `proposal_id`, `action_type`, `decision`,
  `risk_level`, `reviewer`, `timestamp`, `previous_hash`, `event_hash`.
- **`Session`** (Live-Use) - `id`, `created_at`, `label` (an opaque,
  caller-supplied tag Owl assigns no meaning to).
- **Result record** (Live-Use, not a class - a plain dict) - `proposal_id`,
  `status` (`ResultStatus`), `summary`, `recorded_at`.

## State and persistence locations

- **CLI demo and API**: in-memory only, for the lifetime of one process.
  No database, no file persistence.
- **Live-Use**: one JSON snapshot file per session, written to
  `~/Library/Application Support/Owl/sessions/` on macOS (outside this
  repository, outside git), via write-to-temp-then-atomic-rename, with
  owner-only permissions (`0600`/`0700`) applied after write.
- **Dashboard**: no persistence; a browser tab reflecting whatever the
  configured API base currently returns.

## What is hash-chained and what is not

Hash-chained: the eight fields listed in `AuditEvent`'s hash payload
(`owl_core/audit.py`) - `id`, `proposal_id`, `action_type`, `decision`,
`risk_level`, `reviewer`, `timestamp`, `previous_hash`. `verify()`
recomputes and checks these against each stored `event_hash` and the
chain's linkage.

Not hash-chained today: a proposal's `title` and `target` (not part of
the audit event at all - `docs/ADR_001_audit_event_schema.md` records
this as a known future direction, not yet implemented); Live-Use result
records (status, summary - stored as plain snapshot metadata alongside
the chain, not as chain-linked entries); anything about who is running
the process or which build of Owl produced a given event.

## Where risk policy is encoded

Entirely in `owl_core/risk.py`'s `_RISK_TABLE`, a fixed Python dict keyed
by `ActionType`. There is no separate policy file, no runtime
configuration, no versioning of the table independent of the code that
defines it, and no distinction today between an ordinary code change and
a policy change - both are the same kind of commit. See `THREAT_MODEL.md`
for the governance implications of this.

## Trust and authority assumptions

- The operator running Owl (CLI, API process, or Live-Use consumer) is
  in the same trust domain as the data it governs.
- `action_type` is trusted as declared; Owl does not inspect `title` or
  `target` to check whether the declared type matches the actual
  underlying action.
- `reviewer` is trusted as declared; Owl does not authenticate it.
- A Live-Use result report is trusted as declared; Owl does not verify it
  against anything external.

## External-consumer responsibilities

A system integrating with Owl is expected to: declare an honest
`action_type` for each proposal; wait for a recorded decision before
treating an action as approved; not execute an action Owl has not
recorded a decision for, if it wants Owl's record to reflect reality;
and, for Live-Use, report results honestly and promptly. Owl does not
enforce any of these; it assumes them.

## Execution boundaries

Owl never executes, deploys, sends, or modifies anything on a proposer's
or consumer's behalf. No outbound network-call implementation was
identified in the current `owl_core/` or `apps/` source, and Owl has no
interception or sandboxing capability of any kind. An integrated consumer
is expected to check Owl's recorded decision and act on it separately;
nothing technically prevents that consumer, or any other process, from
acting without ever consulting Owl at all.

## Current deployment model

Current use assumes a single machine and single operator. The CLI demo
and API each use one process-local governance core. Live-Use persists a
session across separate CLI invocations through a local JSON file, but
does not safely support concurrent writers. The optional API
dependencies are installed through the `api` extra; development and test
environments may also install the `dev` extra. The API runs via
`uvicorn`; the dashboard is a static file opened directly in a browser,
pointed at a running API's base URL by a plain text field. No
containerization, no orchestration, no multi-user deployment path exists
in this version.

## Known architectural limitations

- No persistence for the CLI-demo/API path; all state is lost on
  restart.
- No shared state across the three surfaces described above.
- No authentication or authorization anywhere in the API layer; open
  CORS on the demo API.
- No schema versioning on `AuditEvent` yet (`docs/ADR_001_audit_event_schema.md`
  designs this but nothing in this repository implements it).
- No policy-versioning or policy-approval layer independent of ordinary
  code changes to `owl_core/risk.py`.
- No concurrency or file-locking protection in Live-Use session storage.
- See `docs/LIMITATIONS.md` and `THREAT_MODEL.md` for the complete,
  precisely-scoped list; this section is a summary, not a substitute.

## Extension points and deferred architecture

The following are documented directions, not built capabilities. Naming
them here is a category-level acknowledgment that they are anticipated,
not a commitment to a specific design:

- **Audit-event schema evolution** - `schema_version` and an `event_type`
  discriminator, so a persisted chain can eventually distinguish decision
  events from other kinds and be verified correctly across format
  changes (`docs/ADR_001_audit_event_schema.md`).
- **Authenticated identity** - replacing the free-text `reviewer` field
  with something that establishes who actually made a decision.
- **Durable, shared storage** - a persistence layer the CLI demo, API,
  and Live-Use paths could all use, replacing today's three
  non-communicating in-memory/file-based stores.
- **Policy versioning and authority** - a way to know which version of
  the risk-classification table produced a given decision, and who was
  authorized to change it, independent of ordinary code deploys.
- **A bounded local review capability** - a self-scan feature scoped to
  repositories the operator already owns or is authorized to inspect,
  referenced only at the category level in `docs/ROADMAP.md`; no such
  feature exists in this repository today.
- **Integrations** - any mechanism for external systems to create
  proposals or consume decisions beyond the current API/CLI/Live-Use
  surfaces described above.

None of these exist in the current codebase. This section exists so that,
if and when any of them are built, this document can be updated to
describe what was actually implemented rather than what was intended.
