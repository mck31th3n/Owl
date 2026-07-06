# Case Study: The Owl

## Problem

AI assistants are increasingly capable of taking external actions: writing files, calling APIs, sending messages, modifying data, triggering automations. Without a governance layer, these actions can happen too fast, with weak review and unclear accountability.

## Design Principle

No external effect without a proposal, a human decision, and an audit trail.

## User Flow

1. AI proposes an action.
2. The Owl classifies risk.
3. A human reviews the proposal.
4. The human approves, denies, or escalates.
5. The decision is logged.
6. The audit chain can be verified.

## What This Proves

Human-in-the-loop governance design, risk classification into usable workflows, and a portfolio-safe technical artifact built around responsible automation - not just AI usage, but AI control-layer design.

## Tradeoffs

- **In-memory state, not persistence.** State resets whenever the API restarts. Simpler to build and demo; not suitable for anything beyond a local walkthrough.
- **A deterministic risk table, not a model-based classifier.** Every action type maps to a fixed risk level and reason. This makes the governance loop reproducible and auditable without any model call, at the cost of not handling novel or ambiguous action types.
- **Enforcement lives in the core, not the UI.** Both the blocked-action guard and the single-decision guard are implemented in `GovernanceCore`, then surfaced through the API (as a `409`) and the dashboard (as a disabled button). The UI reflects the rule; it does not define it.
