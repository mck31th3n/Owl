import json

import pytest

from owl_core.live_cli import main


@pytest.fixture
def sessions_dir(tmp_path):
    return tmp_path / "owl-sessions"


def _new_session(sessions_dir) -> str:
    argv = ["--sessions-dir", str(sessions_dir), "new-session"]
    assert main(argv) == 0
    (path,) = sessions_dir.glob("*.json")
    return json.loads(path.read_text())["session"]["id"]


def test_new_session_and_propose_succeed_with_exit_zero(sessions_dir):
    sid = _new_session(sessions_dir)
    assert main(["--sessions-dir", str(sessions_dir), "propose", sid, "read_file", "Read README", "./README.md"]) == 0


def test_oversized_title_produces_a_clean_error_not_a_traceback(sessions_dir, capsys):
    sid = _new_session(sessions_dir)
    exit_code = main(
        ["--sessions-dir", str(sessions_dir), "propose", sid, "read_file", "x" * 501, "./README.md"]
    )
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "error: FieldTooLong" in captured.err
    assert "Traceback" not in captured.err


def test_malformed_session_id_produces_a_clean_error_not_a_traceback(sessions_dir, capsys):
    exit_code = main(["--sessions-dir", str(sessions_dir), "show", "../not-a-session"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "error: InvalidSessionId" in captured.err
    assert "Traceback" not in captured.err


def test_unknown_but_well_formed_session_id_produces_a_clean_error(sessions_dir, capsys):
    exit_code = main(["--sessions-dir", str(sessions_dir), "show", "sess_" + "a" * 32])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "error: SessionNotFound" in captured.err


def test_approving_a_blocked_proposal_produces_a_clean_error(sessions_dir, capsys):
    sid = _new_session(sessions_dir)
    main(["--sessions-dir", str(sessions_dir), "propose", sid, "credential_access", "Access .env", "./.env"])
    (path,) = sessions_dir.glob("*.json")
    prop_id = json.loads(path.read_text())["proposals"][0]["id"]

    exit_code = main(["--sessions-dir", str(sessions_dir), "decide", sid, prop_id, "approved", "--reviewer", "t"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "error: BlockedActionCannotBeApproved" in captured.err
    assert "Traceback" not in captured.err


def test_new_additive_action_types_are_accepted_by_propose(sessions_dir):
    sid = _new_session(sessions_dir)
    for action_type in ("deploy", "publish", "visibility_change", "public_copy_change"):
        assert main(["--sessions-dir", str(sessions_dir), "propose", sid, action_type, "t", "target"]) == 0


def test_list_sessions_on_empty_directory(sessions_dir, capsys):
    exit_code = main(["--sessions-dir", str(sessions_dir), "list-sessions"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "no sessions found" in captured.out


def test_list_sessions_shows_created_sessions(sessions_dir, capsys):
    sid1 = _new_session(sessions_dir)
    main(["--sessions-dir", str(sessions_dir), "new-session", "--label", "second"])
    exit_code = main(["--sessions-dir", str(sessions_dir), "list-sessions"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert sid1 in captured.out
    assert "second" in captured.out


def test_show_pending_only_hides_decided_proposals(sessions_dir, capsys):
    sid = _new_session(sessions_dir)
    main(["--sessions-dir", str(sessions_dir), "propose", sid, "read_file", "Pending one", "./a"])
    main(["--sessions-dir", str(sessions_dir), "propose", sid, "read_file", "Will be decided", "./b"])
    (path,) = sessions_dir.glob("*.json")
    proposals = json.loads(path.read_text())["proposals"]
    decided_id = next(p["id"] for p in proposals if p["title"] == "Will be decided")
    main(["--sessions-dir", str(sessions_dir), "decide", sid, decided_id, "approved", "--reviewer", "t"])

    exit_code = main(["--sessions-dir", str(sessions_dir), "show", sid, "--pending-only"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Pending one" in captured.out
    assert "Will be decided" not in captured.out


def test_show_pending_only_with_no_pending_proposals_says_so(sessions_dir, capsys):
    sid = _new_session(sessions_dir)
    exit_code = main(["--sessions-dir", str(sessions_dir), "show", sid, "--pending-only"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "no pending proposals" in captured.out


def test_list_sessions_shows_an_error_line_for_a_malformed_session_without_hiding_others(sessions_dir, capsys):
    good_sid = _new_session(sessions_dir)
    main(["--sessions-dir", str(sessions_dir), "new-session", "--label", "bad"])
    bad_path = next(p for p in sessions_dir.glob("*.json") if good_sid not in p.name)
    bad_path.write_text("not valid json")

    exit_code = main(["--sessions-dir", str(sessions_dir), "list-sessions"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert good_sid in captured.out
    assert "ERROR:" in captured.out
