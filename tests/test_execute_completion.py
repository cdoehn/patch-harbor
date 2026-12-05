"""Complete current Execute envelopes, independent of presentation and scheduling."""
from copy import deepcopy

import pytest

from patchharbor import api
from tests.watcher_support import completion_document


def _document(status='attempted', code=0):
    document = completion_document(status, code=code)
    document.pop('watcher_progress')
    return document


@pytest.mark.parametrize('status, code', [('attempted', 0), ('attempted', 23), ('no_candidate', 10), ('dry_run', 0)])
def test_current_completion_decodes_all_independent_facts(status, code):
    document = _document(status, code)
    facts = api.ExecuteCompletionData.from_document(document)
    assert facts.process_exit_code == code
    assert facts.success is (code == 0)
    assert facts.primary_result.as_execute_document() == document['result']['primary_result']
    assert facts.bundle_status.value == document['result']['result_bundle']['status']
    assert facts.attempt_persistence.as_document() == document['result']['attempt_persistence']


@pytest.mark.parametrize('path, value', [
    (('output_version',), 2), (('output_version',), 3.0), (('command',), 'bundle'),
    (('success',), 1), (('success',), False), (('process_exit_code',), True),
    (('process_exit_code',), 23), (('result', 'run_id'), 'short-id'),
    (('result', 'repository_resolved'), 1), (('result', 'repo_id'), None),
    (('result', 'repository_path'), 'relative'),
    (('result', 'primary_result', 'timed_out'), True),
    (('result', 'result_bundle', 'attempted'), 1),
    (('result', 'result_bundle', 'status'), 'not_attempted'),
    (('result', 'result_bundle', 'path'), None),
    (('result', 'attempt_persistence', 'status'), 'failed'),
    (('result', 'attempt_persistence', 'error'), {}),
])
def test_completion_rejects_bad_types_and_contradictory_facts(path, value):
    document = _document()
    target = document
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    with pytest.raises(ValueError):
        api.ExecuteCompletionData.from_document(document)


@pytest.mark.parametrize('path', [(), ('result',), ('result', 'primary_result'),
    ('result', 'result_bundle'), ('result', 'attempt_persistence'), ('error',)])
def test_each_completion_object_is_closed(path):
    document = _document('no_candidate', 10)
    target = document
    for part in path:
        target = target[part]
    for key in list(target):
        damaged = deepcopy(document)
        inner = damaged
        for part in path:
            inner = inner[part]
        inner.pop(key)
        with pytest.raises(ValueError):
            api.ExecuteCompletionData.from_document(damaged)
    target['unknown'] = 'future data is not implicitly accepted'
    with pytest.raises(ValueError):
        api.ExecuteCompletionData.from_document(document)



def test_execute_success_cannot_claim_no_entrypoint_ran():
    document = _document()
    document['result']['primary_result'].update(entrypoint_started=False, entrypoint_exit_code=None)
    with pytest.raises(ValueError, match='entrypoint'):
        api.ExecuteCompletionData.from_document(document)
