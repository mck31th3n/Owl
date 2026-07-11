from __future__ import annotations

import argparse
import sys

from .live import (
    DEFAULT_SESSIONS_DIR,
    AuditChainTampered,
    FieldTooLong,
    InvalidResultStatus,
    InvalidSessionId,
    InvalidSessionState,
    LiveSession,
    ResultAlreadyRecorded,
    ResultBeforeDecision,
    ResultStatus,
    Session,
    SessionNotFound,
    UnsupportedSnapshotVersion,
    list_sessions,
)
from .models import ActionType, Decision
from .service import (
    BlockedActionCannotBeApproved,
    InvalidDecision,
    ProposalAlreadyDecided,
    ProposalNotFound,
)

# Direct Python/CLI exercise only, Phase A - no HTTP endpoint. A private
# consumer runs this (or imports owl_core.live directly) to record real
# proposals/decisions/results; Owl neither executes anything nor is
# invoked automatically by anything.


def _cmd_new_session(args: argparse.Namespace) -> None:
    session = LiveSession(session=Session(label=args.label), sessions_dir=args.sessions_dir)
    # Persist an empty session immediately so `show`/`propose` can resume()
    # it even before a first proposal exists.
    session.save()
    print(f"session: {session.session.id}")
    print(f"path:    {session.path}")


def _cmd_propose(args: argparse.Namespace) -> None:
    session = LiveSession.resume(args.session_id, sessions_dir=args.sessions_dir)
    proposal = session.create_proposal(ActionType(args.action_type), args.title, args.target)
    print(f"proposal:   {proposal.id}")
    print(f"risk_level: {proposal.risk_level.value}")
    print(f"risk_reason: {proposal.risk_reason}")


def _cmd_decide(args: argparse.Namespace) -> None:
    session = LiveSession.resume(args.session_id, sessions_dir=args.sessions_dir)
    proposal = session.decide(args.proposal_id, Decision(args.decision), reviewer=args.reviewer)
    print(f"decided: {proposal.id}  {proposal.decision.value}  by {proposal.decided_by}")


def _cmd_record_result(args: argparse.Namespace) -> None:
    session = LiveSession.resume(args.session_id, sessions_dir=args.sessions_dir)
    result = session.record_result(
        args.proposal_id,
        ResultStatus(args.status),
        summary=args.summary,
    )
    print(f"recorded: {result}")


def _cmd_show(args: argparse.Namespace) -> None:
    session = LiveSession.resume(args.session_id, sessions_dir=args.sessions_dir)
    print(f"session: {session.session.id}  ({session.session.label or 'no label'})")
    proposals = session.list_proposals()
    if args.pending_only:
        proposals = [p for p in proposals if p.decision == Decision.PENDING]
    for p in proposals:
        print(f"  {p.id}  [{p.risk_level.value:8}]  {p.decision.value:10}  {p.title}")
    if args.pending_only and not proposals:
        print("  (no pending proposals)")
    valid, break_index = session.verify_audit()
    print(f"audit chain valid: {valid}" + ("" if valid else f" (broken at {break_index})"))


def _cmd_list_sessions(args: argparse.Namespace) -> None:
    entries = list_sessions(sessions_dir=args.sessions_dir)
    if not entries:
        print("(no sessions found)")
        return
    for e in entries:
        if e["error"]:
            print(f"  {e['id']}  ERROR: {e['error']}")
        else:
            label = e["label"] or "no label"
            print(f"  {e['id']}  ({label})  {e['proposal_count']} proposal(s)  created {e['created_at']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m owl_core.live_cli")
    parser.add_argument(
        "--sessions-dir",
        type=str,
        default=None,
        help=f"override the sessions directory (default: {DEFAULT_SESSIONS_DIR})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_new = sub.add_parser("new-session", help="start a new session")
    p_new.add_argument("--label", default=None)
    p_new.set_defaults(func=_cmd_new_session)

    p_propose = sub.add_parser("propose", help="create a proposal in a session")
    p_propose.add_argument("session_id")
    p_propose.add_argument("action_type", choices=[a.value for a in ActionType])
    p_propose.add_argument("title")
    p_propose.add_argument("target")
    p_propose.set_defaults(func=_cmd_propose)

    p_decide = sub.add_parser("decide", help="record the human decision for a proposal (approve/deny/escalate)")
    p_decide.add_argument("session_id")
    p_decide.add_argument("proposal_id")
    p_decide.add_argument("decision", choices=[d.value for d in Decision if d != Decision.PENDING])
    p_decide.add_argument("--reviewer", default="human")
    p_decide.set_defaults(func=_cmd_decide)

    p_record = sub.add_parser(
        "record-result", help="record what actually happened for an already-decided proposal"
    )
    p_record.add_argument("session_id")
    p_record.add_argument("proposal_id")
    p_record.add_argument("status", choices=[s.value for s in ResultStatus])
    p_record.add_argument("--summary", default=None)
    p_record.set_defaults(func=_cmd_record_result)

    p_show = sub.add_parser("show", help="show a session's proposals and audit state")
    p_show.add_argument("session_id")
    p_show.add_argument(
        "--pending-only", action="store_true", help="only list proposals still awaiting a decision"
    )
    p_show.set_defaults(func=_cmd_show)

    p_list_sessions = sub.add_parser("list-sessions", help="list known sessions in the sessions directory")
    p_list_sessions.set_defaults(func=_cmd_list_sessions)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (SessionNotFound, InvalidSessionId, UnsupportedSnapshotVersion) as exc:
        print(f"error: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    except ProposalNotFound as exc:
        print(f"error: no such proposal: {exc}", file=sys.stderr)
        return 1
    except (
        BlockedActionCannotBeApproved,
        ProposalAlreadyDecided,
        InvalidDecision,
        ResultAlreadyRecorded,
        ResultBeforeDecision,
        InvalidResultStatus,
        AuditChainTampered,
        InvalidSessionState,
        FieldTooLong,
    ) as exc:
        print(f"error: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
