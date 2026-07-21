# Threat Model

## Purpose and scope

This document analyzes what could go wrong in Owl, where, and under whose
authority - as a complement to `SECURITY.md` (which states Owl's current
security posture as fact) and `docs/LIMITATIONS.md` (which states specific,
narrow technical boundaries). This document does not repeat those in full;
it organizes the same underlying facts around assets, actors, and threats.

Owl is a proposal-first governance layer. Within Owl's governed workflow,
proposed actions are classified by risk and presented for a recorded
review decision before an integrated consumer is expected to execute
them, with a hash-chained record of that decision. Owl does not
currently intercept or prevent execution outside that workflow. This
document treats the governed workflow as the system under analysis - not
the actions Owl's consumers ultimately take outside Owl, and not a claim
that those actions cannot happen without it.

This document is kept as a single file for v0.1. If abuse cases,
healthcare-specific threats, or deployment-specific scenarios expand
materially in a future revision, they should move into a dedicated
appendix while the core model and trust boundaries stay here.

## System purpose recap

Propose -> Risk Scan -> Review Decision -> Approve / Deny / Escalate ->
Audit Record. This sequence describes Owl's governed workflow, not a
technical guarantee that external actors cannot bypass it. A separate
Live-Use capability (Phase A) extends this across process boundaries via
local session files, and adds a `record_result()` step where a consumer
reports what actually happened after a decision.

## Assets

- **Proposal records** - what was proposed, by what action type, against
  what target.
- **Decision records** - who decided, what they decided, and when; the
  hash-chained portion of the audit trail.
- **Result records** - what a consumer reports happened after a decision
  (Live-Use only; explicitly not hash-chained).
- **The classification table's integrity** - that Owl derives the risk
  level associated with the declared action type, rather than accepting
  a caller-supplied risk level. This does not establish that the
  declared action type truthfully represents the underlying action.
- **Live-Use session files** - local JSON snapshots outside git, containing
  local paths, timestamps, and potentially unpublished project details.
- **The public repository's own claims** - `README.md`, `SECURITY.md`, and
  `docs/LIMITATIONS.md`'s truthfulness about what Owl does and doesn't do
  is itself an asset; a false claim here undermines every other control.

## Actors

- **Reviewer** - a human (or, currently, anyone able to supply a
  `reviewer` string) who approves, denies, or escalates a proposal.
- **Proposer** - whatever creates a proposal: a human, a script, an AI
  agent. Owl does not authenticate or distinguish between these.
- **Consumer** - the process that reads a decision and, separately,
  reports a result back to Owl. May or may not be the same actor as the
  proposer.
- **Operator** - whoever runs the API process or CLI, with full local
  filesystem and process access to Owl's own state.
- **External reader** - anyone viewing the public repository, its
  history, its claims, or (if the local demo API is exposed) its
  responses.

## Threat actors

- **Careless or misconfigured proposer** - declares an incorrect action
  type because of error, weak mapping, or incomplete context, without
  intending to evade review.
- **Adversarial proposer** - deliberately declares a lower-risk action
  type to obtain a less restrictive governance path. Both this and the
  careless case above produce the same technical failure - an
  inappropriately low risk classification - but intent and appropriate
  response differ.
- A local process or user (malicious or merely careless) with filesystem
  access to Live-Use session files or the running API.
- A consumer that reports false or incomplete results after a decision.
- Anyone able to reach the demo API if it is bound beyond a trusted
  local interface. The API has no authentication, and its permissive
  CORS configuration allows browser-based requests from any origin once
  the service is reachable.

## Trust boundaries

1. **API caller <-> `GovernanceCore`.** The caller supplies `action_type`,
   `title`, `target`, and `reviewer`; the core supplies classification and
   enforces decision rules within Owl's governed workflow. The core is
   authoritative for the risk level derived from the declared
   `action_type`; it is not authoritative for the truthfulness of
   `action_type` itself, nor for the identity behind `reviewer`.
2. **Live-Use consumer <-> `LiveSession`.** Same shape as above, crossing
   process boundaries via a local JSON file instead of HTTP.
3. **Local filesystem <-> Owl's session storage.** Owner-only permission
   bits (`0600`/`0700`), not encryption; no protection against the
   authenticated OS user, admins, malware, backups, or a compromised host.
4. **Owl's documentation <-> Owl's actual behavior.** `SECURITY.md` and
   `docs/LIMITATIONS.md` exist specifically to police this boundary; a gap
   between them and the code is itself a threat.
5. **The governed proposal flow <-> everything outside it.** Nothing in
   the current implementation requires that a consequential action go
   through Owl at all - see "Execution outside the governed path" below.

## Governance integrity threats (first-class, not generic web-app threats)

These are Owl's differentiated risk surface - the ways its specific
purpose (turning actions into reviewable, accountable decisions) can be
undermined without touching a database or a network stack.

### Reviewer spoofing / false authority attribution

Owl is designed around human review, but the current implementation does
not authenticate the reviewer or verify that the reviewer is human.
`decide()`'s `reviewer` parameter (`owl_core/service.py`) and the
identical `--reviewer` CLI flag / API `reviewer` field are free-text
strings with no identity verification anywhere in the stack, defaulting
to the literal string `"human"`. Any caller can attribute a review
decision to any name. **Owl does not currently mitigate this - it
records whichever string it is given as fact.**

### Risk-classification evasion through false action declaration

Also describable as approval laundering through semantic misrepresentation.
Risk classification (`owl_core/risk.py`) is a fixed table keyed
exclusively on the caller-supplied `action_type` enum value - it does not
inspect `title` or `target` content, and it does not attempt to infer
execution intent. A caller may declare a lower-risk `action_type` while
proposing semantically higher-risk behavior: a credential-access action
described as `write_file` targeting `./.env` is classified `MEDIUM`, not
`BLOCKED`. The demo's "Access .env" example is only shown as blocked
because it is honestly labeled `CREDENTIAL_ACCESS`.

This is not privilege escalation in the operating-system sense - no
technical permission boundary is crossed. It is that the current
classifier relies on the declared enum rather than inspecting proposal
content or execution intent, so Owl may assign an inappropriately low
risk level to a dangerous action, laundering it through a
lower-governance review path. **Owl mitigates this only for
honestly-labeled proposals; it does not detect or prevent
misrepresentation, because it does not currently understand action
semantics beyond the declared enum.**

### Unauthorized or unreviewed policy-table modification

Owl's risk classification derives from a code-defined table
(`owl_core/risk.py`). Anyone able to modify and deploy that table can
change how actions are classified. The current project has no separate
policy-approval workflow, signed policy artifact, versioned policy
authority record, or runtime verification that the expected
classification table is in use. Git history provides change visibility,
but is not an institutional policy-control system. **This matters
particularly for any future deployment where changing a single
classification rule could silently alter required review levels across
many workflows.**

### Evidence omission and fabricated results

`record_result()` (Live-Use only) exists specifically to record what a
consumer reports happened - and, by explicit design, does not verify
that report. This covers three distinct failures: **fabrication** (a
consumer reports `succeeded` for an action that actually failed),
**omission** (a consumer never calls `record_result()` at all, so no
result exists), and **post-record modification** (a stored result is
edited after the fact, since the results section is not hash-chained -
see Silent Tail Truncation and the STRIDE Tampering entry below). These
are distinct failures: fabrication cannot be solved merely by chaining;
omission requires expected-event or reconciliation logic outside Owl's
current scope; post-record modification could be made more detectable
through chain inclusion, signing, or external anchoring. **Owl only
records what it is told; it does not verify it, and omission and
fabrication both go undetected by the current design.**

### Execution outside the governed path

Owl has no interception, sandboxing, or enforcement capability of any
kind. Nothing in the current implementation prevents a proposer or
consumer from simply performing an action directly, without ever creating
an Owl proposal. **This is true of the current build but is not currently
stated anywhere in `README.md` or `docs/LIMITATIONS.md`.** Correcting
that is intentionally out of scope for this document - it is being
raised here as a threat-model fact, with a separate follow-up proposal
to add concise disclosure language to both files, subject to its own
authorization and commit.

### Silent tail truncation

Already documented narrowly in `docs/LIMITATIONS.md`: deleting a proposal,
its matching audit event, and any result together leaves a shorter but
internally consistent, cryptographically valid chain. Listed here as a
first-class governance-evidence threat: an actor with write access to a
session file can remove an inconvenient decision entirely, and the
remaining record will verify as clean.

### Misinterpretation or overclaim propagation

A user, integrator, employer, or institutional reviewer may interpret
Owl's governance record as proof that an action was authorized by a
verified person, executed as approved, or produced the reported result.
Current records do not establish those facts. Documentation must
consistently distinguish recorded assertions from independently verified
evidence.

## STRIDE-mapped threats

- **Spoofing:** reviewer identity (see above); no distinction between a
  human and an automated caller anywhere in the stack.
- **Tampering:** direct edits to a Live-Use session file's result section
  (not hash-chained, so an edit between two legal statuses for the same
  decision is undetectable); a caller mutating a proposal object it holds
  a reference to (mitigated - `GovernanceCore` and `AuditChain` both
  return independent copies through `replace()`).
- **Repudiation:** a reviewer denying they made a decision Owl recorded
  under their name has no stronger counter-evidence than the free-text
  `reviewer` field itself; a consumer denying they reported a given
  result has the same weakness on the (unchained) result side.
- **Information disclosure:** Live-Use session files may contain local
  paths, usernames, and unpublished commit hashes (`owl_core/live.py`'s
  own module comment); mitigated by living outside git and under
  owner-only permissions, not encrypted.
- **Denial of service:** explicitly out of scope for a local, single-user,
  pre-alpha demo; not analyzed further here.
- **Elevation of privilege:** no technical privilege boundary is crossed
  in the current build; the closest analogue is risk-classification
  evasion through false action declaration (see Governance Integrity
  Threats above), which is a governance-review-path effect, not an
  operating-system-style privilege gain.

## Current mitigations

- Risk level cannot be supplied or overridden by the caller once an
  action type is declared. `GovernanceCore` derives the risk level
  through `classify()` whenever a proposal is added.
- Blocked-risk proposals cannot be approved, only denied or escalated -
  enforced in `service.py`, not just a UI label.
- Decision events are hash-chain verified on load (`LiveSession.resume()`
  refuses a session whose chain fails `verify()`).
- All public accessors return independent copies (`replace()`), closing
  the aliasing class of bug across `GovernanceCore`, `AuditChain`, and
  `LiveSession`.
- Live-Use session files are written outside git, under owner-only
  permissions, via write-then-atomic-rename.
- The current dashboard (`apps/web/index.html`) constructs dynamic
  content using `createElement` and `textContent` rather than inserting
  untrusted values through `innerHTML`.

## Risks Owl only classifies or records (not prevents)

- What actually happens after an approval (Live-Use `record_result()` is
  a report, not a verification).
- Whether a proposal's declared action type honestly describes the
  underlying action.
- Whether the named reviewer is who they claim to be.

## Risks Owl does not technically prevent

- An action being taken without ever creating a proposal.
- A session file may be directly modified in areas not covered by the
  verified audit-event hash chain, including the current `results`
  section. The exact fields included in the decision-event hash
  calculation are defined in `owl_core/audit.py` and bounded in
  `docs/LIMITATIONS.md`.
- Silent tail truncation of a session's history.

## Risks deferred to the OS, deployment environment, or external institution

- Encryption at rest (currently just filesystem permission bits).
- Multi-user identity and access control.
- Network binding, firewalling, and transport security for the demo API
  are delegated to the deployment environment. The current API also has
  no authentication and uses permissive CORS; those are separate
  application-layer limitations.
- Physical or OS-level compromise of the host machine.
- Any regulatory, legal, or contractual controls (HIPAA risk analysis,
  BAAs, etc.) - entirely outside Owl's current scope.

## Assumptions and dependencies

- The operator running Owl is the same trust domain as the data being
  governed (single-operator, pre-alpha assumption).
- Proposers and consumers are assumed to act in good faith about the
  action type they declare; Owl provides no adversarial-proposer defense.
- Python's `hashlib.sha256` and the standard library are trusted; no
  independent cryptographic audit of Owl's own hash-chain implementation
  has been performed.

## Out-of-scope threats (this document)

- Supply-chain attacks on Owl's dependencies (tracked instead under
  `SECURITY.md`'s dependency posture section).
- Attacks on GitHub's infrastructure itself, or on the developer's local
  machine outside Owl's own code.
- Denial-of-service against the local demo API.

## Production-specific threat expansion (illustrative, not exhaustive)

Moving Owl toward any production use would surface: multi-tenant
isolation failures, authentication bypass, privilege escalation between
reviewer roles, audit-log injection via a compromised upstream service,
and availability requirements this pre-alpha build does not address at
all. See `SECURITY.md`'s "what would be required before production or
healthcare use" section for the corresponding control list.

## Healthcare-specific threat expansion (illustrative, not exhaustive)

**This section illustrates representative additional risks a healthcare
deployment would need to threat-model in full. It is not a claim that
current Owl has been clinically or institutionally threat-modeled or
validated. A full healthcare threat model belongs to a later bounded
demonstrator or pilot, where the exact workflow, data flow, institution,
integration surface, and authority structure are known.**

Representative extensions beyond the generic threats above:

- **PHI disclosure** - via Live-Use session content, logs, or any future
  integration surface not designed to hold PHI today.
- **False clinician attribution** - reviewer spoofing (see Governance
  Integrity Threats above) becoming a clinical-accountability failure
  rather than an abstract one.
- **Improper role or authority mapping** - Owl has no concept of clinical
  roles today; any future role-to-authority mapping would need its own
  design and review, not an extension of the current free-text
  `reviewer` field.
- **Unsafe reliance on stale patient context** - a proposal or decision
  made against outdated clinical information, with nothing in Owl today
  to detect staleness.
- **Patient or encounter mismatch** - a proposal, model output, decision,
  or reported outcome may be associated with the wrong patient,
  encounter, order, or clinical context. Owl currently has no
  patient-identity, encounter-binding, or context-consistency controls.
- **Incomplete EHR event capture** - a governed action's real-world
  effect not being fully or accurately reflected back to Owl, compounding
  the existing evidence-omission risk above.
- **Emergency or break-glass bypass** - any expedited-approval path
  introduced for clinical urgency would need its own threat analysis;
  none exists in the current build.
- **Model-result substitution** - a different model or version producing
  the underlying recommendation than the one a reviewer believed they
  were reviewing.
- **Inaccurate outcome reporting** - a materially more consequential
  instance of the evidence-omission/fabrication risk above, where the
  action affects a patient.
- **Vendor and integration compromise** - a compromised upstream system
  submitting proposals or reporting results Owl has no way to
  independently verify.
- **Retention and deletion failures** - Owl currently has no retention or
  deletion policy at all; a healthcare deployment would require one.

None of these are mitigated by the current build; all require the
controls already listed in `SECURITY.md`'s "what would be required
before production or healthcare use" section, plus dedicated clinical
and regulatory review beyond Owl's own scope.

## Residual-risk posture

Even with every documented mitigation in place, Owl's current residual
risk is: a sufficiently motivated or careless proposer/reviewer/consumer
can spoof identity, misrepresent an action's semantics, omit or fabricate
a result, or bypass Owl entirely, and the audit trail will not by itself
reveal any of these - it will only reveal tampering with what was
actually recorded. Owl converts good-faith action-taking into an
accountable record; it does not yet defend against bad-faith
participation in its own process. Nor does the record independently
prove that the represented identity, action semantics, execution, or
outcome were true.
