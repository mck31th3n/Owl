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
