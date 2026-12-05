"""Strict private worker scope/progress round trips and Core isolation."""
from __future__ import annotations

from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from patchharbor import api
from patchharbor_watcher import worker
from patchharbor_watcher.execute_boundary import ExecuteCompletion, delegate_to_automatic_execute
from patchharbor_watcher.protocol import MAX_REQUEST_BYTES, Progress, decode_scope, encode_scope, read_progress
from tests.registration_support import create_repository, set_isolated_user_environment


def test_empty_and_global_scope_remain_distinct():
    assert decode_scope(encode_scope(())) == []
    assert decode_scope(encode_scope(None)) is None


@pytest.mark.parametrize('raw', [b'', b'[]', b'{}', b'{"version":1,"version":1,"exchanges":[]}',
    b'{"version":true,"exchanges":[]}', b'{"version":1,"exchanges":{}}',
    b'{"version":1,"exchanges":NaN}',
    # pytest copies the node ID into PYTEST_CURRENT_TEST; keep the large payload
    # out of that environment variable so Windows can reach the test body.
    pytest.param(b'x' * (MAX_REQUEST_BYTES + 1), id='oversized-request')])
def test_invalid_worker_scope_never_calls_core(monkeypatch, raw):
    monkeypatch.setattr(api, 'execute_next', lambda **kw: pytest.fail('invalid request reached Core'))
    with pytest.raises((ValueError, TypeError)):
        worker.main(request=raw, stdout=StringIO(), stderr=StringIO())


def test_scoped_worker_passes_full_physical_binding_to_public_api(monkeypatch, tmp_path):
    target = api.ExchangeWatchTarget(tmp_path, 17, 19, (api.RepositoryId('00000000-0000-4000-8000-000000000001'),))
    calls = []
    def execute(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(automatic=api.AutomaticExecuteResult(api.AutomaticExecuteStatus.NO_CANDIDATE),
            execute_json_envelope=lambda: {'command': 'execute', 'process_exit_code': 10},
            process_exit_code=10, result_bundle=SimpleNamespace(status=api.BundlePublicationStatus.NOT_ATTEMPTED, emergency_diagnostics_path=None))
    monkeypatch.setattr(api, 'execute_next', execute)
    output = StringIO()
    assert worker.main(request=encode_scope((target,)), stdout=output, stderr=StringIO()) == 10
    assert calls == [{'exchanges': (target,)}]
    assert read_progress(json.loads(output.getvalue())['watcher_progress']) == Progress('no_candidate')


@pytest.mark.parametrize('document', [None, {}, {'version': True, 'status': 'no_candidate', 'blocked_on': None},
    {'version': 1, 'status': 'locked', 'blocked_on': None},
    {'version': 1, 'status': 'attempted', 'blocked_on': {'kind': 'registry', 'repo_id': None}},
    {'version': 1, 'status': 'locked', 'blocked_on': {'kind': 'repository', 'repo_id': 'truncated'}},
    {'version': 1, 'status': 'no_candidate', 'blocked_on': None, 'extra': 1}])
def test_invalid_progress_is_error_and_never_guessed_from_console_text(document):
    response = {'watcher_progress': document, 'error': {'kind': 'task_bundle_error',
                'message': 'no state-bound patch package matches a registered repository'}}
    assert ExecuteCompletion(10, response, None, '').progress == Progress('error')


def test_transport_sends_scope_as_private_stdin_without_new_signal_or_shell_boundary(monkeypatch, tmp_path):
    from patchharbor_watcher import execute_boundary
    calls = []
    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=10, stdout=b'{"command":"execute"}', stderr=b'')
    monkeypatch.setattr(execute_boundary.subprocess, 'run', run)
    delegate_to_automatic_execute(exchanges=())
    command, kwargs = calls[0]
    assert command == list(execute_boundary.DEFAULT_EXECUTE_COMMAND)
    assert decode_scope(kwargs['input']) == []
    assert not {'shell', 'start_new_session', 'creationflags', 'timeout'} & kwargs.keys()


def test_core_exposes_missing_exchange_hint_without_creating_or_approving_it(tmp_path, monkeypatch):
    set_isolated_user_environment(monkeypatch, tmp_path / 'user')
    repo = create_repository(tmp_path / 'repo')
    api.register(repo)
    exchange = tmp_path / 'exchange'
    api.configure_exchange_directory(exchange, repository=repo)
    exchange.rmdir()
    controls = api.watch_control_paths()
    assert controls.exchange_paths == (exchange,)
    with pytest.raises(api.PatchHarborError):
        api.watch_targets()
    assert not exchange.exists()


@pytest.mark.parametrize('status, code, progress', [
    ('attempted', 0, 'no_candidate'),
    ('attempted', 23, 'no_candidate'),
    ('attempted', 23, 'error'),
    ('no_candidate', 10, 'attempted'),
    ('no_candidate', 10, 'dry_run'),
])
def test_progress_cannot_override_the_complete_execution_result(status, code, progress):
    from tests.watcher_support import completion_document
    document = completion_document(status, code=code)
    document['watcher_progress']['status'] = progress
    result = ExecuteCompletion(code, document, None, '')
    assert result.validated is None
    assert result.execute_result is None
    assert result.progress == Progress('error')


@pytest.mark.parametrize('actual', [0, 1, -9, True])
def test_idle_document_never_hides_a_disagreeing_real_worker_status(actual):
    from tests.watcher_support import completion_document
    document = completion_document()
    result = ExecuteCompletion(actual, document, None, '')
    assert result.validated is None and result.progress == Progress('error')


@pytest.mark.parametrize('payload', [
    b'{"watcher_progress":{"status":"no_candidate"},"watcher_progress":{}}',
    b'{"output_version":NaN}', b'{"output_version":Infinity}',
    pytest.param(b'[' * 2000 + b'0' + b']' * 2000, id='deep-response'),
    b'\xff', b'\xef\xbb\xbf{}', '{}'.encode('utf-16'),
])
def test_malformed_worker_json_is_a_transport_error(monkeypatch, payload):
    from patchharbor_watcher import execute_boundary
    monkeypatch.setattr(execute_boundary.subprocess, 'run', lambda *args, **kwargs:
        SimpleNamespace(returncode=10, stdout=payload, stderr=b'worker diagnostic'))
    result = delegate_to_automatic_execute()
    assert result.execute_result is None and result.validated is None
    assert result.invalid_response_text == payload.decode('utf-8', errors='replace')
    assert result.stderr_text == 'worker diagnostic'
    assert result.progress == Progress('error')


@pytest.mark.parametrize('document', [
    {'version': 1, 'status': [], 'blocked_on': None},
    {'version': 1, 'status': 'locked', 'blocked_on': {'kind': [], 'repo_id': None}},
    {'version': 1, 'status': 'error', 'blocked_on': False},
])
def test_bad_progress_types_are_expected_validation_errors(document):
    with pytest.raises(ValueError):
        read_progress(document)


def test_posix_status_narrowing_is_checked_without_misclassifying_the_child():
    import os
    if os.name != 'posix':
        pytest.skip('POSIX native process status')
    from tests.watcher_support import completion_document
    document = completion_document('attempted', code=300)
    completion = ExecuteCompletion(44, document, None, '')
    assert completion.validated.primary_result.entrypoint_exit_code == 300
    assert completion.validated.success is False
    assert completion.progress.status == 'attempted'



def test_mutating_wire_documents_cannot_change_validated_facts_or_scheduler_decisions():
    from patchharbor_watcher.loop import WatcherPollOutcome, _shared_poll_outcome
    from tests.watcher_support import completion_document
    document = completion_document()
    completion = ExecuteCompletion(10, document, None, '')
    document['watcher_progress']['status'] = 'attempted'
    document['success'] = True
    diagnostic_copy = completion.execute_result
    diagnostic_copy['result']['primary_result']['kind'] = 'success'
    assert completion.progress == Progress('no_candidate')
    assert completion.validated.success is False
    assert completion.execute_result['success'] is False
    assert completion.execute_result['result']['primary_result']['kind'] == 'validation_error'
    assert _shared_poll_outcome(completion) is WatcherPollOutcome.WAITING


def test_validated_response_does_not_swallow_programming_errors(monkeypatch):
    from tests.watcher_support import completion_document
    def broken(_document):
        raise RuntimeError('implementation bug')
    monkeypatch.setattr(api.ExecuteCompletionData, 'from_document', broken)
    with pytest.raises(RuntimeError, match='implementation bug'):
        ExecuteCompletion(10, completion_document(), None, '')


@pytest.mark.parametrize('raw', [b'1e9999', b'{"version":1,"exchanges":-1e9999}'])
def test_private_request_and_response_use_the_same_strict_json_boundary(raw):
    from patchharbor_watcher.protocol import decode_document
    with pytest.raises(ValueError):
        decode_document(raw)
    with pytest.raises(ValueError):
        decode_scope(raw)



def test_private_json_normalizes_backend_recursion_failure(monkeypatch):
    from types import SimpleNamespace
    import patchharbor_watcher.protocol as protocol
    failure = RecursionError('backend nesting limit')
    def limited(*args, **kwargs):
        raise failure
    monkeypatch.setattr(protocol, 'json', SimpleNamespace(loads=limited))
    for decode in (protocol.decode_document, protocol.decode_scope):
        with pytest.raises(ValueError, match='nesting') as caught:
            decode(b'{"version":1,"exchanges":null}')
        assert caught.value.__cause__ is failure


def test_deep_worker_scope_is_rejected_even_when_json_backend_accepts_the_array():
    # Request schema requires a closed object regardless of decoder capacity.
    with pytest.raises(ValueError):
        decode_scope(b'[' * 2000 + b'0' + b']' * 2000)
