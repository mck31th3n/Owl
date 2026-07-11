from owl_core.models import ActionType, RiskLevel
from owl_core.risk import classify


def test_read_is_low_risk():
    level, reason = classify(ActionType.READ_FILE)
    assert level == RiskLevel.LOW
    assert reason


def test_write_is_medium_risk():
    level, _ = classify(ActionType.WRITE_FILE)
    assert level == RiskLevel.MEDIUM


def test_delete_is_high_risk():
    level, _ = classify(ActionType.DELETE)
    assert level == RiskLevel.HIGH


def test_credential_access_is_blocked():
    level, _ = classify(ActionType.CREDENTIAL_ACCESS)
    assert level == RiskLevel.BLOCKED


def test_path_traversal_is_blocked():
    level, _ = classify(ActionType.PATH_TRAVERSAL)
    assert level == RiskLevel.BLOCKED


def test_shell_command_is_high_risk():
    level, _ = classify(ActionType.SHELL_COMMAND)
    assert level == RiskLevel.HIGH


def test_deploy_is_high_risk():
    level, _ = classify(ActionType.DEPLOY)
    assert level == RiskLevel.HIGH


def test_publish_is_high_risk():
    level, _ = classify(ActionType.PUBLISH)
    assert level == RiskLevel.HIGH


def test_visibility_change_is_high_risk():
    level, _ = classify(ActionType.VISIBILITY_CHANGE)
    assert level == RiskLevel.HIGH


def test_public_copy_change_is_medium_risk():
    level, _ = classify(ActionType.PUBLIC_COPY_CHANGE)
    assert level == RiskLevel.MEDIUM


def test_every_action_type_has_a_classification():
    for action_type in ActionType:
        level, reason = classify(action_type)
        assert isinstance(level, RiskLevel)
        assert reason
