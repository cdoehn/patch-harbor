"""Corrupt local state remains untouched and produces domain errors at API/CLI edges."""
from io import StringIO
import json

import pytest

from patchharbor import api
from patchharbor.cli import main
from patchharbor.configuration import _parse_configuration
from patchharbor.exchange_state import _parse_state
from patchharbor.registry import _parse_registry
from patchharbor.user_paths import registration_user_paths
from tests.registration_support import create_repository, set_isolated_user_environment


@pytest.mark.parametrize('storage, command, kind, code', [
    ('registry', ['registry', 'list'], 'registry_error', 8),
    ('configuration', ['configure', 'show'], 'configuration_error', 4),
    ('exchange', ['execute'], 'task_bundle_error', 10),
])
@pytest.mark.parametrize('damage', ['deep', 'nonfinite', 'duplicate', 'encoding'])
def test_invalid_local_data_is_reported_without_rewrite_or_execution(
    tmp_path, monkeypatch, storage, command, kind, code, damage,
):
    set_isolated_user_environment(monkeypatch, tmp_path / 'user')
    repo = create_repository(tmp_path / 'repo')
    api.register(repo)
    exchange = tmp_path / 'exchange'
    api.configure_exchange_directory(exchange, repository=repo)
    monkeypatch.chdir(repo)
    paths = registration_user_paths()
    path = {'registry': paths.registry_path, 'configuration': repo / '.patchharbor' / 'config.json',
            'exchange': paths.exchange_state_path}[storage]
    path.parent.mkdir(parents=True, exist_ok=True)
    damaged = {
        'deep': b'{"value":' + b'[' * 2000 + b'0' + b']' * 2000 + b'}',
        'nonfinite': b'{"format_version":1e9999}',
        'duplicate': b'{"format_version":1,"format_version":1}',
        'encoding': b'\xff',
    }[damage]
    path.write_bytes(damaged)
    before = (repo / 'tracked.txt').read_bytes()
    json_output = storage != 'configuration'
    if not json_output:
        # Configure reports human-readable errors; the API exposes their category.
        with pytest.raises(api.PatchHarborError) as caught:
            api.configuration(repo)
        assert caught.value.error_kind.value == kind
        assert caught.value.reason is api.FailureReason.SOURCE_ERROR
    stdout, stderr = StringIO(), StringIO()
    arguments = [*command, *(['--json'] if json_output else [])]
    actual = main(arguments, stdin=StringIO(), stdout=stdout, stderr=stderr)
    assert actual == code
    if json_output:
        document = json.loads(stdout.getvalue())
        assert document['success'] is False
        assert document['error']['kind'] == kind
        assert document['process_exit_code'] == code
    else:
        assert stdout.getvalue() == ''
        assert 'configuration' in stderr.getvalue().lower()
    assert 'Traceback' not in stderr.getvalue()
    assert path.read_bytes() == damaged
    assert (repo / 'tracked.txt').read_bytes() == before
    assert not list(exchange.glob('*.zip'))


@pytest.mark.parametrize('module, parse, content, reason', [
    ('patchharbor.registry', _parse_registry, b'{"format_version":1,"repositories":{}}', api.FailureReason.REPOSITORY_ERROR),
    ('patchharbor.configuration', _parse_configuration, b'{}', api.FailureReason.SOURCE_ERROR),
    ('patchharbor.exchange_state', _parse_state, b'{"format_version":5,"entries":[]}', api.FailureReason.TASK_BUNDLE_ERROR),
])
@pytest.mark.parametrize('failure', [RecursionError('decoder nesting'), RuntimeError('implementation bug')])
def test_adapters_distinguish_bad_input_from_programming_failures(monkeypatch, module, parse, content, reason, failure):
    import importlib
    def fail(_text):
        raise failure
    monkeypatch.setattr(importlib.import_module(module), 'parse_json_value', fail)
    expected = api.PatchHarborError if isinstance(failure, RecursionError) else RuntimeError
    with pytest.raises(expected) as caught:
        parse(content)
    if expected is api.PatchHarborError:
        assert caught.value.reason is reason
