from __future__ import annotations

from .models import Decision
from .service import GovernanceCore

# Simple default policy for the CLI demo only - not a product feature.
_DEMO_DECISIONS = {
    "low": Decision.APPROVED,
    "medium": Decision.APPROVED,
    "high": Decision.ESCALATED,
    "blocked": Decision.DENIED,
}


def main() -> None:
    core = GovernanceCore()

    print("The Owl - deterministic core demo (no API key, no cloud model)\n")
    print("Seeded proposals:\n")
    for p in core.list_proposals():
        print(f"  {p.id}  [{p.risk_level.value:8}]  {p.title}")
        print(f"           -> {p.risk_reason}")

    print("\nApplying demo decisions...\n")
    for p in core.list_proposals():
        decision = _DEMO_DECISIONS[p.risk_level.value]
        core.decide(p.id, decision, reviewer="demo")
        print(f"  {p.id}  {p.risk_level.value:8} -> {decision.value}")

    valid, break_index = core.audit.verify()
    print(f"\nAudit events recorded: {len(core.audit.events)}")
    print(f"Audit chain valid: {valid}")
    if not valid:
        print(f"Tamper detected at event index: {break_index}")


if __name__ == "__main__":
    main()
