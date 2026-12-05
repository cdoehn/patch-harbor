"""Private worker-process transport for the separate PatchHarbor Watcher."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import os
import subprocess
import sys

import patchharbor.api as api

from patchharbor_watcher.protocol import Progress, decode_document, encode_scope, read_progress

DEFAULT_EXECUTE_COMMAND = (sys.executable, "-m", "patchharbor_watcher.worker")


@dataclass(frozen=True, slots=True, init=False)
class ExecuteCompletion:
    """Immutable validated facts plus a defensive copy of the wire evidence."""

    process_exit_code: int
    invalid_response_text: str | None
    stderr_text: str
    validated: api.ExecuteCompletionData | None
    _response_json: str | None
    _progress: Progress

    def __init__(self, process_exit_code: int, execute_result: dict[str, object] | None,
                 invalid_response_text: str | None, stderr_text: str) -> None:
        object.__setattr__(self, 'process_exit_code', process_exit_code)
        object.__setattr__(self, 'invalid_response_text', invalid_response_text)
        object.__setattr__(self, 'stderr_text', stderr_text)
        object.__setattr__(self, 'validated', None)
        object.__setattr__(self, '_response_json', None)
        object.__setattr__(self, '_progress', Progress('error'))
        if execute_result is None:
            return
        try:
            if invalid_response_text is not None:
                raise ValueError('worker response was already rejected')
            if type(execute_result) is not dict or 'watcher_progress' not in execute_result:
                raise ValueError('worker response requires progress')
            facts = api.ExecuteCompletionData.from_document({
                key: value for key, value in execute_result.items() if key != 'watcher_progress'
            })
            # POSIX SystemExit is narrowed to the native unsigned 8-bit status.
            native_code = facts.process_exit_code & 255 if os.name == 'posix' else facts.process_exit_code
            if type(process_exit_code) is not int or process_exit_code != native_code:
                raise ValueError('worker process status contradicts its completion')
            progress = read_progress(execute_result['watcher_progress'])
            _validate_progress(facts, progress)
            frozen_document = json.dumps(execute_result, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
        except (ValueError, RecursionError):
            object.__setattr__(self, 'invalid_response_text', invalid_response_text or repr(execute_result))
            return
        object.__setattr__(self, 'validated', facts)
        object.__setattr__(self, '_progress', progress)
        object.__setattr__(self, '_response_json', frozen_document)

    @property
    def execute_result(self) -> dict[str, object] | None:
        """Return diagnostic evidence without exposing mutable scheduling facts."""
        return None if self._response_json is None else json.loads(self._response_json)

    @property
    def progress(self) -> Progress:
        return self._progress


def _validate_progress(facts: api.ExecuteCompletionData, progress: Progress) -> None:
    """Scheduling metadata must agree with the completed Core facts."""
    primary = facts.primary_result
    persistence = facts.attempt_persistence.status
    if progress.status == 'no_candidate':
        valid = (facts.repo_id is None and not primary.entrypoint_started
                 and primary.kind is api.PrimaryResultKind.VALIDATION_ERROR
                 and primary.failure_reason is api.FailureReason.TASK_BUNDLE_ERROR
                 and facts.error is not None and facts.error.kind is api.ErrorKind.TASK_BUNDLE_ERROR
                 and facts.bundle_status is api.BundlePublicationStatus.NOT_ATTEMPTED
                 and persistence is api.AttemptPersistenceStatus.NOT_ATTEMPTED)
    elif progress.status == 'attempted':
        valid = facts.repo_id is not None and primary.kind is not api.PrimaryResultKind.DRY_RUN_SUCCESS
    elif progress.status == 'dry_run':
        valid = facts.success and primary.kind is api.PrimaryResultKind.DRY_RUN_SUCCESS
    else:
        valid = (not facts.success and not primary.entrypoint_started
                 and persistence is api.AttemptPersistenceStatus.NOT_ATTEMPTED)
        if progress.status == 'locked':
            valid = valid and facts.error is not None and primary.failure_reason in {
                api.FailureReason.REPOSITORY_ERROR, api.FailureReason.TASK_BUNDLE_ERROR,
                api.FailureReason.REPOSITORY_BUSY, api.FailureReason.RESULT_BUNDLE_ERROR,
            }
            lock = progress.blocked_on
            if lock.kind == 'repository' and facts.repo_id is not None:
                valid = valid and lock.repo_id == facts.repo_id
    if not valid:
        raise ValueError('worker progress contradicts Execute completion')


def _parse_execute_response(stdout: bytes) -> tuple[dict[str, object] | None, str | None]:
    try:
        candidate = decode_document(stdout)
    except (UnicodeDecodeError, ValueError):
        return None, stdout.decode('utf-8', errors='replace')
    if type(candidate) is not dict:
        return None, stdout.decode('utf-8', errors='replace')
    return candidate, None


def delegate_to_automatic_execute(
    *,
    exchanges=None,
    execute_command: Sequence[str] = DEFAULT_EXECUTE_COMMAND,
    environment: Mapping[str, str] | None = None,
) -> ExecuteCompletion:
    """Run one API worker with the existing process and signal boundary.

    No new session, process group, timeout, retry, or shell is introduced. The
    worker calls api.execute_next with an advisory scope over its private stdin
    protocol. No explicit candidate path, manual retry or CLI flags are sent.
    """
    arguments = list(execute_command)
    completed = subprocess.run(
        arguments,
        check=False,
        input=encode_scope(exchanges),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=environment,
    )
    execute_result, invalid_response_text = _parse_execute_response(completed.stdout)
    completion = ExecuteCompletion(
        process_exit_code=completed.returncode,
        execute_result=execute_result,
        invalid_response_text=invalid_response_text,
        stderr_text=completed.stderr.decode("utf-8", errors="replace"),
    )
    if completion.validated is None:
        return ExecuteCompletion(completed.returncode, None,
                                 completed.stdout.decode('utf-8', errors='replace'), completion.stderr_text)
    return completion
