# ADR 001: Audit-Event Schema for Future Persistence

Status: **Design record only. Not implemented.** No code in this repository
has been changed as a result of this document. It exists so that if/when
persistence, dynamic proposal creation, or result recording are authorized
and built, the audit-event schema is decided in advance rather than
improvised - because once events are hashed and persisted, the hashed
payload cannot be changed compatibly after the fact.

## Current state (v0.1.0, unversioned, in-memory only)

`AuditEvent` (`owl_core/audit.py`) has exactly one implicit kind of event -
a decision record - with these fields:

```
id, proposal_id, action_type, decision, risk_level, reviewer,
timestamp, previous_hash, event_hash
```

All fields except `event_hash` itself participate in `_payload_for_hash()`.
There is no `schema_version` field and no `event_type` discriminator,
because only one kind of event has ever existed. Nothing has ever been
persisted to disk - the chain lives in memory for the lifetime of one
process and is discarded on restart - so there is no existing data to
migrate. This document's backward-compatibility section is therefore
about the future, not a present migration burden.

## Decisions

### 1. `schema_version`

Add an integer `schema_version` field to `AuditEvent`, included in the hash
payload, starting at `1` for the current (unpersisted) shape. Any future
change to which fields participate in the hash must bump this number.
`verify()` must dispatch payload reconstruction by `schema_version` so a
persisted chain spanning multiple schema versions can still be verified
correctly - recomputing a v2 event's hash using v1's field set would
produce a false tamper report.

### 2. `event_type`

Add a string discriminator field. This repo, as it exists today, has
exactly one type: `"decision"`, matching current behavior with no
functional change. Two future types are anticipated but **not designed in
detail here** because they don't exist yet and speculative field lists
would just be guesses: `"proposal_created"` and `"result_recorded"`. When
either is actually built, it gets its own ADR addendum informed by the real
implementation, not a guess made now.

### 3. Canonical serialization

Keep `json.dumps(payload, sort_keys=True)` - already deterministic (sorted
keys, no locale-dependent number/date formatting). This remains the
standard for every event type and every schema version.

### 4. Event identity

The existing `id` field (now full `uuid4().hex`, no longer truncated - see
the M4 fix in this same hardening pass) remains the sole identity field. No
compound keys are needed at any volume this project realistically reaches.

### 5. Which fields are hashed - content-bound but selective

This is the substantive decision, and it directly addresses a real gap:
today's audit event captures *that* a decision happened, but not *what*
was decided - `title` and `target` are not part
of the event at all. An audit trail that can't reconstruct what was
approved is weaker evidence than "tamper-evident audit trail" (`README.md`)
implies once proposals stop being a fixed, publicly-readable seed file.

**Recommendation for the schema version that eventually adds this:**
include `title` and `target` in the hash payload. They describe what was
governed, which is the actual point of the record. Do **not** include:

- `risk_reason` - derivable from `action_type` via `classify()`, not
  independent evidence
- full file contents, environment values, credentials, or tokens under any
  circumstance
- unbounded free text (a future "result summary" field, if built, needs an
  explicit length cap before it can be hashed)

This is a recommendation for future implementation, not a change made in
this pass - `owl_core/audit.py`'s `_payload_for_hash()` is unmodified here.

### 6. Privacy exclusions

Regardless of schema version or event type, the audit event must never
contain: file contents, environment variable values, credentials or
tokens, stack traces, or unrelated terminal output. Two fields already in
the current schema are the most likely to carry sensitive data once real
(non-seeded) proposals exist: `reviewer` and `target` are both free-form
strings with no validation today (confirmed: `apps/api/main.py:44`,
`owl_core/models.py:41`), and either could end up holding a real username
or filesystem path the moment this stops being fed only by
`owl_core/demo_data.py`'s fixed seed. Any future runtime-data store built
on this schema must treat every event as private by default, independent
of which project or session it came from - this is the same rule already
established for a hypothetical live-session sidecar, and it applies here
too, at the schema level, not just at the storage-location level.

### 7. Backward compatibility

No migration is needed today because nothing has ever been persisted -
this whole document is prospective. The rule going forward: `verify()`
must remain able to recompute the hash of an old-schema-version event
using that event's own recorded `schema_version`, not the current one.
Concretely, this means `_payload_for_hash()` becomes a function of
`schema_version` rather than a fixed field list, whenever a second version
is actually built.

## What this ADR does not do

It does not add `schema_version` or `event_type` to `AuditEvent` today. It
does not implement `title`/`target` hashing. It does not build persistence,
`POST /proposals`, or result recording. Those remain separately authorized,
separately scoped work - this document exists so that work, whenever it
happens, doesn't have to re-litigate these questions or discover the
hash-versioning problem after the fact.
