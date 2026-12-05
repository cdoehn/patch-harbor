"""Shared watcher fixtures and behavior probes."""
from __future__ import annotations

import struct
from pathlib import Path
from uuid import uuid4

from patchharbor_watcher.platform import linux
from patchharbor import api
from patchharbor_watcher.execute_boundary import ExecuteCompletion


def inotify_record(wd=1, mask=linux.IN_CREATE, name=b"file"):
    raw = b"" if name is None else name + b"\0"
    raw += b"\0" * (-len(raw) % 4)
    return struct.pack("=iIII", wd, mask, 0, len(raw)) + raw


def completion_document(status='no_candidate', lock=None, code=10, *, error_kind=None, error_message=None):
    """Independent complete wire fixtures; individual tests deliberately corrupt fields."""
    resolved = status in ('attempted', 'dry_run')
    if status == 'dry_run':
        code = 0
    if status == 'locked':
        code = {'repository': 12, 'registry': 8, 'exchange_state': 10}[lock.kind]
    success = code == 0
    primary = {'kind': 'success' if success else 'entrypoint_exit',
               'entrypoint_started': True, 'entrypoint_exit_code': code,
               'timed_out': False, 'interrupted': False, 'patchharbor_error_code': None}
    error = None
    if status == 'dry_run':
        primary.update(kind='dry_run_success', entrypoint_started=False, entrypoint_exit_code=None)
    elif status != 'attempted':
        kinds = {4: ('validation_error', 'configuration_error'),
                 8: ('repository_error', 'registry_error'),
                 10: ('validation_error', 'task_bundle_error'),
                 12: ('repository_busy', 'repository_busy')}
        kind, category = kinds.get(code, ('execution_error', 'tool_error'))
        primary.update(kind=kind, entrypoint_started=False, entrypoint_exit_code=None, patchharbor_error_code=code)
        error = {'kind': error_kind or category, 'message': error_message or 'controlled worker outcome',
                 'patchharbor_error_code': code, 'emergency_diagnostics_path': None}
    return {
        'output_version': 3, 'command': 'execute', 'success': success,
        'process_exit_code': code, 'error': error,
        'result': {
            'run_id': str(uuid4()), 'repository_resolved': resolved,
            'repo_id': '00000000-0000-4000-8000-000000000001' if resolved else None,
            'repository_path': str(Path.cwd().resolve()) if resolved else None,
            'primary_result': primary,
            'result_bundle': {'attempted': resolved, 'status': 'created' if resolved else 'not_attempted',
                'path': str(Path('result.zip').resolve()) if resolved else None, 'emergency_diagnostics_path': None},
            'attempt_persistence': {'status': 'recorded' if status == 'attempted' else 'not_attempted', 'error': None},
        },
        'watcher_progress': {'version': 1, 'status': status, 'blocked_on': None if lock is None else {
            'kind': lock.kind, 'repo_id': lock.repo_id}},
    }


def completion(status='no_candidate', lock=None, code=10):
    document = completion_document(status, lock, code)
    return ExecuteCompletion(document['process_exit_code'], document, None, '')


def target(path):
    identity = path.stat()
    return api.ExchangeWatchTarget(path, identity.st_dev, identity.st_ino, (api.RepositoryId('00000000-0000-4000-8000-000000000001'),))
