# Privacy

## Local-first by default

The Owl runs locally. In this version, it makes no external network calls at all - it does not upload proposal data, repository content, or audit logs anywhere.

## No cloud model required

The core governance loop (proposal, risk classification, approval, audit log) works fully deterministically, without any LLM or external API call.

## Optional review feature (future)

A local repository review feature is planned for a later phase. It will be local-path-only in v1: no remote cloning, no arbitrary GitHub URL scanning, no cloud upload. See `docs/LIMITATIONS.md` for the boundary this promise can and can't technically enforce once the code is open-sourced.

## Optional cloud-assisted review (v2, not yet built)

Any future cloud-assisted review step will require explicit, per-request user confirmation before any file content leaves the machine. Off by default.
