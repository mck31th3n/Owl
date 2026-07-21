# Security

## Scope and status

This document describes Owl's actual, current security posture. Owl is
pre-alpha software: single-operator, local-first, not production-hardened.
This file states what Owl does and does not protect against today - it is
not a compliance certification and not a guarantee.

## Supported versions

Owl has no supported production release at this time. Security reports
are generally evaluated against the current `main` branch. Reporters
should identify the affected commit whenever possible.

## What Owl is / is not

Owl is a proposal-first review layer: AI-proposed actions are classified
by risk and require a human decision before anything executes. It is not
a security scanner, not a sandbox, not an intrusion-detection system, and
not a replacement for professional security testing. See `README.md` and
`docs/LIMITATIONS.md` for the full description of scope.

## Current security-relevant properties

- Deterministic, caller-independent risk classification (`owl_core/risk.py`)
  - a proposal's risk level cannot be supplied or overridden by the caller.
- Blocked-risk actions cannot be approved, only denied or escalated
  (enforced in `owl_core/service.py`, not just a UI label).
- Decision events are recorded in a SHA-256 hash-linked audit chain
  (`owl_core/audit.py`) - see `docs/LIMITATIONS.md` for exactly what this
  chain does and does not detect.
- No outbound network-call implementation was identified in the current
  `owl_core/` or `apps/` source during repository inspection.
- Live-Use session files are written outside this repository
  (`~/Library/Application Support/Owl/sessions/` on macOS) with owner-only
  file/directory permissions (`0600`/`0700`) applied after write.

## Current limitations

- **No authentication or authorization anywhere in the API layer.**
  `apps/api/main.py` accepts any request; the `reviewer` field on a
  decision is a client-supplied free-text string with no identity
  verification behind it.
- **Open CORS** (`allow_origins=["*"]`) on the local demo API - acceptable
  only for local, single-user, pre-alpha use.
- **In-memory API state** - resets on every process restart, no database.
- **No signing or external anchoring on the audit hash chain** - it
  detects post-hoc mutation of stored events, not a rebuild of the entire
  chain by an actor with full write access to the machine. See
  `docs/LIMITATIONS.md` for the precise boundary.
- **No concurrency or file-locking protection** in Live-Use session
  storage - two processes writing the same session concurrently is
  last-write-wins.
- **No dependency lockfile and no automated vulnerability scanning
  configured yet.** Dependencies are floor-pinned (`>=`) in
  `pyproject.toml`, not pinned to exact, reproducible versions.

## Data handling and synthetic-data expectations

Owl is local-first, and no outbound network-call implementation was
identified during repository inspection. All demo data
(`owl_core/demo_data.py`) is synthetic. Live-Use session data is real to
the extent you make it real - Owl does not itself generate or require any
personal, patient, or production data.

**Do not use Owl's current demo or Live-Use capability with real patient
data, real PHI, or any information subject to regulatory protection.**
Nothing in this version has been reviewed or hardened for that.

Owner-only filesystem permissions on Live-Use session files reduce
ordinary local access but do not protect data from the authenticated
operating-system user, administrators, malware, backups, disk
compromise, or a fully compromised host. Filesystem permissions are not
encryption.

## Secrets handling

Owl does not require or intentionally provide a secrets-management
capability. Users can nevertheless place sensitive values into proposal
or session content, and Owl does not detect or redact them. Attempts to
access credentials via a proposal are classified `BLOCKED` by the risk
model as a matter of policy (see `owl_core/demo_data.py` and
`owl_core/risk.py`), but this is a classification, not an enforced
technical control preventing access outside Owl's own proposal flow.

**Do not place real credentials or secrets into Owl.**

## Dependency and vulnerability posture

Runtime dependencies currently include `fastapi` and `uvicorn` for the
optional API. Development and test dependencies include `pytest` and
`httpx`. No lockfile exists yet; versions are floor-pinned only. No
automated dependency-vulnerability scanning is currently configured for
this repository.

## Reporting a vulnerability

Please report suspected security vulnerabilities privately through
GitHub's **Report a vulnerability** feature under this repository's
Security tab. Do not disclose suspected vulnerabilities in a public
issue.

Include, where possible:

- the affected commit or version;
- a description of the issue and potential impact;
- steps to reproduce;
- a minimal proof of concept;
- any suggested mitigation;
- whether the issue has been disclosed elsewhere.

Do not include real patient data, PHI, credentials, unrelated personal
data, or information obtained through testing you were not authorized to
perform. This policy does not grant permission to test systems, accounts,
infrastructure, or data that you do not own or have explicit
authorization to assess.

Owl is a solo-maintained pre-alpha project. Reports will be reviewed as
capacity permits. No guaranteed acknowledgement, remediation, or
disclosure timeline is currently offered.

Public GitHub issues may be used for non-sensitive security questions
only.

## What not to put into Owl

- Real patient data, PHI, or other regulated personal data
- Real production credentials or secrets
- Any data you are not prepared to see written to a local, unencrypted
  JSON file, or (if using the demo API) held in unauthenticated
  in-memory state

## What would be required before production or healthcare use

At minimum: authenticated identity, authority-based access control,
encryption at rest and in transit where applicable, durable and
concurrency-safe storage, signed or externally anchored audit evidence,
defined retention and deletion controls, security monitoring, backup and
recovery procedures, formal threat modeling, and independent security
review. Depending on the deployment and the parties handling PHI, legal
and privacy review would also need to determine whether
business-associate agreements or other contractual controls apply. This
list is illustrative, not exhaustive - see `docs/LIMITATIONS.md` and
`docs/ROADMAP.md` for the current build status against it.

## Explicit non-claims

Owl does not claim HIPAA compliance, any security certification,
production readiness, a cryptographic guarantee against a fully
compromised host, or institutional deployment readiness. Any statement
elsewhere that appears to claim otherwise is an error and should be
reported.
