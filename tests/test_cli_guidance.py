"""Next-step semantics derive from outcomes and never invoke product operations."""
import pytest

from patchharbor.cli_guidance import NextAction, next_step


@pytest.mark.parametrize('command,expected', [
    ('register', NextAction.CHECK_CONFIGURATION),
    ('context', NextAction.CAPTURE_STATE), ('bundle', NextAction.SHARE_STATE),
    ('inspect', NextAction.CHECK_BINDING), ('pack', NextAction.REVIEW_TASK),
    ('validate', NextAction.REVIEW_TASK), ('execute', NextAction.REVIEW_RESULT),
    ('runtime', NextAction.READ_RUNTIME_HELP), ('unregister', NextAction.REVIEW_REGISTRY),
])
def test_confirmed_operation_selects_its_next_action(command, expected):
    step = next_step(command, success=True, path='/actual/artifact')
    assert step.action is expected
    if command != 'unregister':
        assert step.path == '/actual/artifact'


@pytest.mark.parametrize('command', ['bundle', 'pack', 'execute', 'register', 'validate'])
def test_failure_never_invites_automatic_execution_or_claims_completion(command):
    assert next_step(command, success=False).action is NextAction.REVIEW_DIAGNOSTICS
    assert next_step(command, success=False, reason='repository_busy').action is NextAction.WAIT_FOR_OWNER


def test_dry_run_and_missing_result_are_not_execution_receipts():
    assert next_step('execute', success=True, path='result', dry_run=True).action is NextAction.REVIEW_TASK
    assert next_step('execute', success=True).action is NextAction.REVIEW_DIAGNOSTICS


@pytest.mark.parametrize('configured', [False, True])
def test_configuration_guidance_uses_confirmed_setting(configured):
    expected = NextAction.CAPTURE_STATE if configured else NextAction.CONFIGURE_EXCHANGE
    assert next_step('configure', success=True, exchange_configured=configured).action is expected
