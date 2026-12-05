"""Private worker-process transport for the separate PatchHarbor Watcher."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
import json
import subprocess
import sys
from typing import NoReturn

import patchharbor.api as api

from patchharbor_watcher.protocol import Progress, encode_scope, read_progress

DEFAULT_EXECUTE_COMMAND = (sys.executable, "-m", "patchharbor_watcher.worker")


@dataclass(frozen=True, slots=True)
class ExecuteCompletion:
    """Worker transport plus fully validated Core completion facts."""

    process_exit_code: int
    execute_result: dict[str, object] | None
    invalid_response_text: str | None
    stderr_text: str
    validated: api.ExecuteCompletionData | None = field(init=False, default=None)
    _progress: Progress = field(init=False, default_factory=lambda: Progress('error'))

    def __post_init__(self) -> None:
        if self.execute_result is None:
            return
        try:
            document = self.execute_result
            if type(document) is not dict or 'watcher_progress' not in document:
                raise ValueError('worker response requires progress')
            facts = api.ExecuteCompletionData.from_document({
                key: value for key, value in document.items() if key != 'watcher_progress'
            })
            if type(self.process_exit_code) is not int or self.process_exit_code != facts.process_exit_code:
                raise ValueError('worker process status contradicts its completion')
            progress = read_progress(document['watcher_progress'])
        except (ValueError, RecursionError):
            object.__setattr__(self, 'invalid_response_text', self.invalid_response_text or repr(self.execute_result))
            object.__setattr__(self, 'execute_result', None)
            return
        object.__setattr__(self, 'validated', facts)
        object.__setattr__(self, '_progress', progress)

    @property
    def progress(self) -> Progress:
        return self._progress


def _reject_nonfinite_json(value: str) -> NoReturn:
    raise ValueError(f"non-finite JSON value: {value}")


def _parse_execute_response(
    stdout: bytes,
) -> tuple[dict[str, object] | None, str | None]:
    try:
        response_text = stdout.decode("utf-8")
        candidate = json.loads(
            response_text,
            parse_constant=_reject_nonfinite_json,
        )
    except (UnicodeDecodeError, ValueError):
        return None, stdout.decode("utf-8", errors="replace")
    if not isinstance(candidate, dict):
        return None, response_text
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
        return replace(completion, invalid_response_text=completed.stdout.decode('utf-8', errors='replace'))
    return completion
