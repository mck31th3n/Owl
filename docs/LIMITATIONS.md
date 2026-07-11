# Limitations

## Self-scan posture is a design intent, not an enforced guarantee

Self-scan-only is the intended product posture and default UI flow. Because this is open-source software, the project cannot technically prevent a forked or modified version from being pointed at repositories outside the user's ownership or permission. The Owl Review Cycle is designed and documented for local repositories the user owns or is authorized to inspect.

## This is not a security scanner

The Owl and its optional review feature may flag risky patterns, missing safeguards, or public-readiness concerns, but neither is a replacement for professional security testing or vulnerability scanning.

## Scope of the tamper-evident audit chain

The hash chain detects post-hoc mutation of a stored event - changing any past event breaks the hash link, and `verify()` reports exactly where. It does not defend against an actor with full write access recomputing every hash and producing a new, internally consistent chain from scratch: there is no signing or external anchoring in v0.1. "Tamper-evident" describes accidental or partial mutation, not a cryptographic guarantee against a fully compromised machine.

The audit chain detects mutation and broken linkage after events are recorded, but it does not yet authenticate event origin against code running inside the same Python process. `GovernanceCore` currently exposes its `AuditChain` instance to direct callers.

## Live-Use Phase A persistence

Live-Use (`owl_core/live.py`, `owl_core/live_cli.py`) adds a separate, private, core/CLI-only capability for recording real proposals, decisions, and reported results across process boundaries. It is not exposed over HTTP and does not execute anything.

Only decision audit events are hash-chain verified. Result status and summary (what a consumer reports actually happened after a decision) are stored as ordinary snapshot metadata alongside the chain, not as chain-linked entries - editing a result between two statuses that are both legal for the same decision is not currently detectable.

The audit chain detects an event, hash, or link altered without recomputing the hash over the new content. It does not detect coherent tail truncation: deleting a proposal together with its matching audit event and any result, all at once, leaves a shorter but internally consistent, cryptographically valid history.

The Live-Use snapshot format (one JSON file per session, versioned via `snapshot_schema_version`) is an experimental Phase A format, distinct from the persistent audit-event schema described in `docs/ADR_001_audit_event_schema.md`. Nothing in this repository implements that ADR yet.

There is no file locking or concurrent-writer safety - two processes writing to the same session concurrently is last-write-wins.

Session files and their containing directory are hardened to owner-only permissions (`0600` / `0700`) after the file is written, not before - there is a brief window where a newly-created file or directory may have broader default permissions. This hardening is best-effort and silently no-ops on platforms without POSIX permission bits.

`ESCALATED` is a terminal decision state in Phase A - there is no later transition that resolves an escalated proposal into approved or denied within the same session.

Session writes use write-to-temp-file-then-atomic-rename, which eliminates partial/truncated files if the process dies mid-write. It does not by itself guarantee durability across a power loss, which would additionally require an fsync of the temp file and its containing directory.

`list_sessions()` (and the `list-sessions` CLI command) is a lightweight directory index only - it reads each file's top-level fields but does not verify the audit chain or run the same consistency checks `resume()` does. A session listed here is not thereby proven untampered; only `resume()` (or `show`, which calls it) actually verifies a session.

## This is not production software

Pre-alpha, single-operator, local-only. No multi-user roles, no production auth model, no SaaS deployment path in v1. State is in-memory only and resets whenever the API process restarts.

## Open CORS on the local API

The local demo API allows open CORS (`allow_origins=["*"]`) so the static dashboard can call it directly from `file://` or a local static server. This is acceptable for local pre-alpha demo use only and is not a production security model.

## Non-goals

- Not a multi-agent orchestration platform
- Not a cloud platform or multi-tenant SaaS
- Not a version control replacement
- Not a sandboxed OS
- Not autonomous AI agent software
- Not connected to any private system or ecosystem
