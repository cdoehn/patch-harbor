"""Synchronous Python facade for PatchHarbor (public since 1.2.0).

Import with ``from patchharbor import api``. Library requests are silent unless
an observer or output sinks are supplied; the deprecated ``run_scripts`` also
emits a caller-local FutureWarning. No CLI invocation, process-wide chdir,
implicit stdin, sys.exit, signal-handler installation or console rendering occurs
here. Git and trusted entrypoint subprocesses are still run by the existing Core.

``execute`` / ``execute_next`` / ``dry_run`` return a RunReport for known tool and
script failures, retaining the Result-Bundle outcome. Other operations raise
PatchHarborError for tool failures. Bad API argument types/values raise
TypeError/ValueError before Core work. Unexpected exceptions are not disguised.
The full contract and examples live in docs/development/python-api.md.
"""
from __future__ import annotations


import math
from collections.abc import Mapping
import os
from pathlib import Path
from typing import TextIO

from patchharbor.bundle_limits import bundle_size_scope as _bundle_size_scope
import patchharbor.application as _application
from patchharbor.api_types import (
    ActivityEvent, StateBundleResult, CandidateSelector, ConfigurationResult,
    AdmissionCallback, TaskAdmission,
    SafeExportPlan, SafeExportError, SafeExportErrorCode,
    DirectoryCandidate, GitObjectFormat, GitObjectId, OutputStreams, PackageFile,
    ExecuteCompletionData, AttemptPersistenceResult, AttemptPersistenceStatus, PrimaryResult, PrimaryResultKind, ProgressEvent, ProgressObserver,
    RegistryListResult, RegistryRepository, RegistryStatus, RepositoryContext,
    RepositoryId, RepositoryPath, RepositoryResolved, RequestStarted,
    BundlePublicationResult, BundlePublicationStatus, RunOperation, RunReport, RunTiming,
    RunToolError, ScriptPrepared, ScriptResult, UnregisterResult,
    TaskEntry, TaskEntryRole, TaskInspection, TaskManifest, TaskMessage,
    TaskValidationResult, TaskValidationScope, ReferenceContext, ReferenceBundleKind,
    TaskPackResult, RuntimeExportResult, RuntimeExportError, RuntimeExportErrorCode,
    IntegrationCapabilities, ReferenceSnapshot, ReferenceSnapshotError, SnapshotErrorCode,
    SnapshotFile, SnapshotLayer, SnapshotRuntime,
    ExecuteLock, ExecuteLockKind, ExecuteReadiness, AutomaticExecuteResult,
    AutomaticExecuteStatus, ExchangeWatchTarget, WatchControlPaths, WatchTargets,
)
from patchharbor.errors import ErrorKind, FailureReason, PatchHarborError
from patchharbor.script_deprecation import warn_script_api as _warn_script_api
from patchharbor.output import OutputTargets as _OutputTargets
from patchharbor.progress import observe_activity as _observe_activity
from patchharbor.safe_export_types import capture_mode as _capture_mode, supported_host as _safe_host


from patchharbor.monitor_types import MonitorSnapshot, MonitorRepository, MonitorExchange


DEFAULT_TIMEOUT_SECONDS = _application.DEFAULT_TIMEOUT_SECONDS
PathInput = str | os.PathLike[str]

__all__ = [
    "monitor_live", "watcher_observation", "monitor_artifacts", "monitor_overview", "monitor_log", "monitor_snapshot", "MonitorSnapshot", "MonitorRepository", "MonitorExchange",
    "ActivityEvent", "StateBundleResult", "CandidateSelector", "ConfigurationResult",
    "AdmissionCallback", "TaskAdmission", "execute_guarded",
    "SafeExportPlan", "SafeExportError", "SafeExportErrorCode", "prepare_reference_export",
    "DEFAULT_TIMEOUT_SECONDS", "DirectoryCandidate", "ErrorKind", "FailureReason",
    "GitObjectFormat", "GitObjectId", "OutputStreams", "PackageFile", "PathInput",
    "ExecuteCompletionData", "AttemptPersistenceResult", "AttemptPersistenceStatus", "PatchHarborError", "PrimaryResult", "PrimaryResultKind", "ProgressEvent",
    "ProgressObserver", "RegistryListResult", "RegistryRepository", "RegistryStatus",
    "RepositoryContext", "RepositoryId", "RepositoryPath", "RepositoryResolved",
    "RequestStarted", "BundlePublicationResult", "BundlePublicationStatus", "RunOperation",
    "RunReport", "RunTiming", "RunToolError", "ScriptPrepared", "ScriptResult",
    "UnregisterResult", "execute", "execute_next", "bundle", "configure_archive_directory",
    "configure_bundle_suffix", "configure_exchange_directory", "configuration",
    "context", "dry_run", "register", "repositories", "run_scripts", "unregister",
    "TaskEntry", "TaskEntryRole", "TaskInspection", "TaskManifest", "TaskMessage",
    "TaskValidationResult", "TaskValidationScope", "ReferenceContext", "ReferenceBundleKind", "inspect_task", "validate_task",
    "ExecuteLock", "ExecuteLockKind", "ExecuteReadiness", "AutomaticExecuteResult",
    "AutomaticExecuteStatus", "ExchangeWatchTarget", "WatchControlPaths", "WatchTargets",
    "watch_targets", "watch_control_paths", "execute_readiness",
    "pack_task", "TaskPackResult",
    "export_runtime", "RuntimeExportResult", "RuntimeExportError", "RuntimeExportErrorCode",
    "IntegrationCapabilities", "ReferenceSnapshot", "ReferenceSnapshotError", "SnapshotErrorCode",
    "SnapshotFile", "SnapshotLayer", "SnapshotRuntime", "integration_capabilities", "read_reference_snapshot",
]


def integration_capabilities() -> IntegrationCapabilities:
    """Versioned contracts of this loaded API, separate from artifact metadata."""
    return IntegrationCapabilities(2, 2, 2, 1 if _safe_host() else None)


def _sha256_argument(value: str, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be text")
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(f"{name} must be a complete lowercase SHA-256")
    return value


def read_reference_snapshot(
    result: PathInput, *, expected_sha256: str | None = None,
    observer: ProgressObserver | None = None,
    force: bool = False,
) -> ReferenceSnapshot:
    """Fully validate and reconstruct one captured State or Result Bundle without writes or Git."""
    with _bundle_size_scope(force):
        path = _path(result, "result")
        digest = None if expected_sha256 is None else _sha256_argument(expected_sha256, "expected_sha256")
        from patchharbor.reference_snapshot import read_reference_snapshot as _read_reference_snapshot
        with _observe_activity(_observer(observer)):
            return _read_reference_snapshot(path, expected_sha256=digest)


def pack_task(
    content_directory: PathInput, *, reference_bundle: PathInput, entrypoint: str,
    output: PathInput | None = None, output_directory: PathInput | None = None,
    modes: Mapping[str,int] | None = None, observer: ProgressObserver | None = None,
    force: bool = False,
) -> TaskPackResult:
    """Pack explicit contents and a verified reference bundle without applying or replacing.

    Exactly one output choice is required. Success retains its complete evidence
    even if optional cleanup of an owned temporary name produces warnings.
    """
    with _bundle_size_scope(force):
        if (output is None)==(output_directory is None):
            raise ValueError('exactly one of output and output_directory is required')
        contents=_path(content_directory,'content_directory')
        reference=_path(reference_bundle,'reference_bundle')
        destination=_optional_path(output,'output')
        directory=_optional_path(output_directory,'output_directory')
        if not isinstance(entrypoint,str):
            raise TypeError('entrypoint must be text')
        if not entrypoint:
            raise ValueError('entrypoint must be nonempty')
        if modes is not None and not isinstance(modes,Mapping):
            raise TypeError('modes must be a mapping or None')
        requested=dict(modes or {})
        if any(not isinstance(key,str) or type(value) is not int for key,value in requested.items()):
            raise TypeError('modes require string paths and integer values, not bool')
        selected_observer=_observer(observer)
        from patchharbor.task_pack import pack_task as _pack_task
        with _observe_activity(selected_observer):
            return _pack_task(contents,reference_bundle=reference,entrypoint=entrypoint,
                               output=destination,output_directory=directory,modes=requested)


def _path(value: PathInput, name: str) -> Path:
    """Expand user notation but preserve symlinks for Core security checks."""
    raw = os.fspath(value)
    if not isinstance(raw, str):
        raise TypeError(f"{name} must be a text path, not bytes")
    if not raw or "\x00" in raw:
        raise ValueError(f"{name} must be a nonempty path without NUL")
    return Path(raw).expanduser()


def _optional_path(value: PathInput | None, name: str) -> Path | None:
    return None if value is None else _path(value, name)


def _timeout(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("timeout must be a real number")
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("timeout must be finite and greater than zero")
    return seconds


def _observer(value: ProgressObserver | None) -> ProgressObserver | None:
    if value is not None and not callable(value):
        raise TypeError("observer must be callable or None")
    return value


def _output(value: OutputStreams | None) -> _OutputTargets | None:
    if value is None:
        return None
    if not isinstance(value, OutputStreams):
        raise TypeError("output must be OutputStreams or None")
    for sink in (value.text, value.raw, value.warnings):
        if sink is not None and not all(callable(getattr(sink, attr, None))
                                        for attr in ("write", "flush")):
            raise TypeError("output sinks must provide write() and flush()")
    if value.on_warning is not None and not callable(value.on_warning):
        raise TypeError("on_warning must be callable or None")
    return _OutputTargets(
        live_text_stream=value.text, raw_output_stream=value.raw,
        warning_text_stream=value.warnings, warning_observer=value.on_warning,
    )


def _configuration_result(result: tuple[Path, _application.RepositoryConfiguration]) -> ConfigurationResult:
    path, settings = result
    return ConfigurationResult(
        path, settings.exchange_directory, settings.bundle_suffix,
        settings.archive_directory,
    )


def configuration(
    repository: PathInput = ".", *, revalidate: bool = False, observer: ProgressObserver | None = None,
) -> ConfigurationResult:
    """Read a registered repository's local settings; never create defaults.

    With revalidate=True, recheck the loaded physical Exchange target immediately
    before returning it (an explicit readiness check). This does not reserve the
    directory: each subsequent operation still performs its own safety checks.
    """
    if not isinstance(revalidate, bool):
        raise TypeError("revalidate must be boolean")
    path = _path(repository, "repository")
    with _observe_activity(_observer(observer)):
        return _configuration_result(_application.repository_configuration(path, revalidate=revalidate))


def configure_exchange_directory(
    directory: PathInput, *, repository: PathInput = ".", observer: ProgressObserver | None = None,
) -> ConfigurationResult:
    """Persist only the selected registered repository's Exchange directory."""
    path = _path(directory, "directory")
    target = _path(repository, "repository")
    with _observe_activity(_observer(observer)):
        return _configuration_result(_application.configure_exchange_directory(path, repository=target))


def configure_bundle_suffix(
    suffix: str, *, repository: PathInput = ".", observer: ProgressObserver | None = None,
) -> ConfigurationResult:
    """Set the literal suffix after .zip; an empty string clears it."""
    if not isinstance(suffix, str):
        raise TypeError("suffix must be text")
    target = _path(repository, "repository")
    with _observe_activity(_observer(observer)):
        return _configuration_result(_application.configure_bundle_suffix(suffix, repository=target))


def configure_archive_directory(
    name: str, *, repository: PathInput = ".", observer: ProgressObserver | None = None,
) -> ConfigurationResult:
    """Set the single archive child name; an empty string disables archival."""
    if not isinstance(name, str):
        raise TypeError("archive directory name must be text")
    target = _path(repository, "repository")
    with _observe_activity(_observer(observer)):
        return _configuration_result(_application.configure_archive_directory(name, repository=target))


def register(
    repository: PathInput = ".", *, new_id: bool = False,
    observer: ProgressObserver | None = None,
) -> RepositoryContext:
    """Register a clean repository; creating a new local identity is explicit."""
    path = _path(repository, "repository")
    if not isinstance(new_id, bool):
        raise TypeError("new_id must be boolean")
    with _observe_activity(_observer(observer)):
        return _application.register_repository(path, new_id=new_id)


def context(
    repository: PathInput = ".", *, capture_mode: str = "git", observer: ProgressObserver | None = None,
) -> RepositoryContext:
    """Return full binding values and current dirty state of a registered repo."""
    path = _path(repository, "repository")
    mode = _capture_mode(capture_mode)
    with _observe_activity(_observer(observer)):
        if mode == 'safe':
            from patchharbor.safe_export_plan import safe_context
            return safe_context(path)
        return _application.repository_context(path)


def prepare_reference_export(
    repository: PathInput, *, output_directory: PathInput | None = None,
    expected_context: RepositoryContext | None = None, observer: ProgressObserver | None = None,
) -> SafeExportPlan:
    """Inspect source and safe operating boundaries without creating any files."""
    path = _path(repository, 'repository')
    destination = _optional_path(output_directory, 'output_directory')
    from patchharbor.safe_export_plan import prepare_plan
    with _observe_activity(_observer(observer)):
        return prepare_plan(path, output_directory=destination, expected_context=expected_context)


def repositories(*, observer: ProgressObserver | None = None) -> RegistryListResult:
    """Return registered mappings and their observed consistency statuses."""
    with _observe_activity(_observer(observer)):
        return _application.registered_repositories()


def unregister(
    selector: PathInput | RepositoryId, *, cwd: PathInput = ".",
    observer: ProgressObserver | None = None,
) -> UnregisterResult:
    """Remove one mapping selected by UUID or repository path; never its files."""
    if isinstance(selector, RepositoryId):
        text = str(selector)
    else:
        text = os.fspath(selector)
        if not isinstance(text, str):
            raise TypeError("selector must be a text path or repository ID")
    if not text or "\x00" in text:
        raise ValueError("selector must be nonempty and contain no NUL")
    directory = _path(cwd, "cwd")
    with _observe_activity(_observer(observer)):
        repo_id, path = _application.unregister_repository(text, cwd=directory)
        return UnregisterResult(repo_id, path)


def bundle(
    repository: PathInput = ".", *, output_directory: PathInput | None = None,
    capture_mode: str = "git", export_plan: SafeExportPlan | None = None,
    observer: ProgressObserver | None = None,
    force: bool = False,
) -> StateBundleResult:
    """Publish a State Bundle, using Exchange unless output is explicit."""
    with _bundle_size_scope(force):
        path = _path(repository, "repository")
        destination = _optional_path(output_directory, "output_directory")
        mode = _capture_mode(capture_mode)
        if mode == 'safe' and not isinstance(export_plan, SafeExportPlan):
            raise TypeError('safe bundle requires a SafeExportPlan')
        if mode == 'git' and export_plan is not None:
            raise ValueError('export_plan requires capture_mode=safe')
        with _observe_activity(_observer(observer)):
            if mode == 'safe':
                from patchharbor.safe_export import export_reference
                result = export_reference(path, plan=export_plan, output_directory=destination)
            else:
                result = _application.bundle_repository(path, output_directory=destination)
            return StateBundleResult(result.report)


def _inspection_arguments(
    task: PathInput, observer: ProgressObserver | None,
) -> tuple[Path, ProgressObserver | None]:
    path = _path(task, "task")
    actual_observer = _observer(observer)
    try:
        return path.absolute(), actual_observer
    except (OSError, UnicodeError) as exc:
        raise PatchHarborError("cannot anchor task input path: " + str(exc),
                               FailureReason.SOURCE_ERROR) from exc


def inspect_task(
    task: PathInput, *, observer: ProgressObserver | None = None,
    force: bool = False,
) -> TaskInspection:
    """Inspect one explicit package without Git, registration, shell lookup or writes."""
    with _bundle_size_scope(force):
        path, actual_observer = _inspection_arguments(task, observer)
        with _observe_activity(actual_observer):
            return _application.inspect_task(path)


def validate_task(
    task: PathInput, *, repository: PathInput | None = None,
    reference_bundle: PathInput | None = None, observer: ProgressObserver | None = None,
    force: bool = False,
) -> TaskValidationResult:
    """Validate a package, optionally bound to one explicit repository or reference bundle."""
    with _bundle_size_scope(force):
        if repository is not None and reference_bundle is not None:
            raise ValueError("repository and reference_bundle are mutually exclusive")
        path = _path(task, "task")
        target = _optional_path(repository, "repository")
        reference = _optional_path(reference_bundle, "reference_bundle")
        actual_observer = _observer(observer)
        try:
            anchor = Path.cwd() if any(p is not None and not p.is_absolute() for p in (path, target, reference)) else None
            path, target, reference = tuple(None if p is None else p if p.is_absolute() else anchor / p
                                            for p in (path, target, reference))
        except (OSError, UnicodeError) as exc:
            raise PatchHarborError("cannot anchor validation input paths: " + str(exc), FailureReason.SOURCE_ERROR) from exc
        with _observe_activity(actual_observer):
            return _application.validate_task(path, repository=target, reference_bundle=reference)


def execute(
    task: PathInput | None = None, *, repository: PathInput | None = None,
    dry_run: bool = False, output_directory: PathInput | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS, output: OutputStreams | None = None,
    observer: ProgressObserver | None = None,
    force: bool = False,
) -> RunReport:
    """Execute one bound package, or discover the latest manual-retry candidate.

With no task, repository (default current directory) scopes discovery. With an
explicit task its manifest alone resolves the registered repository; supplying
repository as well is rejected instead of silently ignoring a target constraint.
Dry-run preserves the existing safety checks and Result-Bundle generation, but
never writes payloads, runs the entrypoint, consumes replay or archives bundles.
    """
    with _bundle_size_scope(force):
        if task is not None and repository is not None:
            raise ValueError("repository scopes discovery only; do not combine it with task")
        if not isinstance(dry_run, bool):
            raise TypeError("dry_run must be boolean")
        path = _optional_path(task, "task")
        directory = _optional_path(repository, "repository")
        destination = _optional_path(output_directory, "output_directory")
        seconds, targets = _timeout(timeout), _output(output)
        with _observe_activity(_observer(observer)):
            return _application.run_execute_path(
                path, dry_run=dry_run, output_directory=destination,
                timeout_seconds=seconds, output=targets, current_directory=directory,
            )


def execute_guarded(
    task: PathInput, *, expected_sha256: str, expected_repository: PathInput,
    admission: AdmissionCallback, output_directory: PathInput | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS, output: OutputStreams | None = None,
    observer: ProgressObserver | None = None,
    force: bool = False,
) -> RunReport:
    """Execute the captured package only after explicit trusted host admission.

The callback runs once under the ordinary repository lock, before payloads,
with immutable complete package bytes and the bound repository context.
Only True accepts; denial/errors return the normal failure report. This is
host code, not a sandbox. Existing diagnostic/Result effects remain possible.
    """
    with _bundle_size_scope(force):
        path = _path(task, "task")
        target = _path(expected_repository, "expected_repository")
        digest = _sha256_argument(expected_sha256, "expected_sha256")
        if not callable(admission):
            raise TypeError("admission must be callable")
        destination = _optional_path(output_directory, "output_directory")
        seconds, targets = _timeout(timeout), _output(output)
        with _observe_activity(_observer(observer)):
            return _application.run_guarded_execute_path(path, expected_sha256=digest,
                expected_repository=target, admission=admission, output_directory=destination,
                timeout_seconds=seconds, output=targets)


def dry_run(
    task: PathInput | None = None, *, repository: PathInput | None = None,
    output_directory: PathInput | None = None, output: OutputStreams | None = None,
    observer: ProgressObserver | None = None, force: bool = False,
) -> RunReport:
    """Validate via the same Execute boundary without executing the task."""
    return execute(
        task, repository=repository, dry_run=True, output_directory=output_directory,
        output=output, observer=observer, force=force,
    )


def execute_next(
    *, dry_run: bool = False, output_directory: PathInput | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS, output: OutputStreams | None = None,
    observer: ProgressObserver | None = None,
    exchanges: tuple[ExchangeWatchTarget, ...] | None = None,
) -> RunReport:
    """Discover/execute once, optionally limited to freshly observed Exchange roots.

This is not a polling loop. The watcher/larger orchestrator owns that lifecycle.
The existing automatic Core path performs selection, revalidation, mutation and
attempt publication together; no candidate token escapes this boundary.
None keeps global discovery; an empty tuple scans nothing. Stale/foreign roots
fail closed. The report's automatic field describes progress without messages.
    """
    if not isinstance(dry_run, bool):
        raise TypeError("dry_run must be boolean")
    if exchanges is not None and (
        not isinstance(exchanges, tuple)
        or any(not isinstance(target, ExchangeWatchTarget) for target in exchanges)
    ):
        raise TypeError("exchanges must be a tuple of ExchangeWatchTarget or None")
    destination = _optional_path(output_directory, "output_directory")
    seconds, targets = _timeout(timeout), _output(output)
    with _bundle_size_scope(False), _observe_activity(_observer(observer)):
        return _application.run_execute_path(
            None, automatic=True, dry_run=dry_run, output_directory=destination,
            timeout_seconds=seconds, output=targets, exchanges=exchanges,
        )


def watch_targets(*, observer: ProgressObserver | None = None) -> WatchTargets:
    """Read validated Exchange/control targets without scanning bundle contents."""
    with _observe_activity(_observer(observer)):
        return _application.watch_targets()


def watch_control_paths(*, observer: ProgressObserver | None = None) -> WatchControlPaths:
    """Read registry/local config paths, including unset, missing or broken repos."""
    with _observe_activity(_observer(observer)):
        return _application.watch_control_paths()


def execute_readiness(lock: ExecuteLock, *, observer: ProgressObserver | None = None) -> ExecuteReadiness:
    """Probe one known pending lock conflict; release it before returning.

This reads no bundle contents and reserves nothing. Operation/configuration
errors still raise PatchHarborError. Clients must reenter normal Execute gates.
    """
    if not isinstance(lock, ExecuteLock):
        raise TypeError("lock must be ExecuteLock")
    with _observe_activity(_observer(observer)):
        return _application.execute_readiness(lock)


def run_scripts(
    source: PathInput | TextIO, *, cwd: PathInput = ".",
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    select_candidate: CandidateSelector | None = None,
    output: OutputStreams | None = None, observer: ProgressObserver | None = None,
) -> ScriptResult:
    """Deprecated independent runner: script, ScriptBundle, directory or stream.

Emits FutureWarning at the caller. Prefer a repository-bound Task Bundle;
this independent path does not provide repository binding or a Result Bundle.

A directory with several candidates requires the caller's selector; the library
never prompts. For a relative source path, cwd is its base as well as the child's
working directory. Streams stay caller-owned. Tool failures raise PatchHarborError;
normal nonzero script exits are returned as ScriptResult(success=False).
    """
    _warn_script_api()
    directory = _path(cwd, "cwd").absolute()
    seconds, targets = _timeout(timeout), _output(output)
    actual_observer = _observer(observer)
    if select_candidate is not None and not callable(select_candidate):
        raise TypeError("select_candidate must be callable or None")
    is_path = isinstance(source, (str, os.PathLike))
    if is_path:
        path = _path(source, "source")
        if not path.is_absolute():
            path = directory / path
    elif not callable(getattr(source, "read", None)):
        raise TypeError("source must be a text path or a readable text stream")
    with _observe_activity(actual_observer):
        if is_path:
            exit_code = _application.run_script_path(
                path, cwd=directory, timeout_seconds=seconds,
                select_candidate=select_candidate, output=targets,
            )
        else:
            exit_code = _application.run_standard_input(
                source, cwd=directory, timeout_seconds=seconds, output=targets,
            )
        return ScriptResult(exit_code)


def export_runtime(output_directory: PathInput, *, observer: ProgressObserver | None = None) -> RuntimeExportResult:
    """Export this distribution's canonical Core-PYZ into an existing explicit directory."""
    directory = _path(output_directory, 'output_directory')
    selected_observer = _observer(observer)
    from patchharbor.runtime_export import export_runtime as _export_runtime
    with _observe_activity(selected_observer):
        return _export_runtime(directory)


def monitor_snapshot(*, repository: str | None = None, exchange: PathInput | None = None, include_state: bool = True) -> MonitorSnapshot:
    """Observe registered repositories without locks, mutation, recovery or Execute."""
    if repository is not None and (not isinstance(repository, str) or not repository or '\x00' in repository):
        raise ValueError('repository must be a nonempty full ID or path')
    if type(include_state) is not bool:
        raise TypeError('include_state must be boolean')
    directory = _optional_path(exchange, 'exchange')
    from patchharbor.application_monitor import monitor_snapshot as observe
    with _observe_activity(None):
        return observe(repository=repository, exchange=directory, include_state=include_state)


def monitor_artifacts(repository: str, *, include_archive: bool = False) -> dict:
    """Observe a registered target's Exchange and optional archive, without writes."""
    if not isinstance(repository, str) or not repository or '\x00' in repository:
        raise ValueError('repository must be a nonempty full ID or path')
    if type(include_archive) is not bool:
        raise TypeError('include_archive must be boolean')
    from patchharbor.application_monitor_artifacts import monitor_artifacts as observe
    with _observe_activity(None):
        return observe(repository, include_archive=include_archive)


def monitor_log(path: PathInput, *, expected_sha256: str) -> dict:
    """Read a bounded log from the exact, fully validated selected Result identity."""
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64 or any(c not in '0123456789abcdef' for c in expected_sha256):
        raise ValueError('expected_sha256 must be a lowercase SHA-256 digest')
    from patchharbor.application_monitor_artifacts import monitor_log as observe
    with _observe_activity(None):
        return observe(_path(path, 'path'), expected_sha256)


def monitor_overview(repository: str) -> dict:
    """Observe candidate and latest retained Execute evidence without mutating sources."""
    if not isinstance(repository, str) or not repository or '\x00' in repository:
        raise ValueError('repository must be a nonempty full ID or path')
    from patchharbor.application_monitor_artifacts import monitor_overview as observe
    with _observe_activity(None):
        return observe(repository)


def monitor_live(*, instance_id: str | None = None) -> dict:
    """Read optional instance observations; absence is unknown, never stopped/free."""
    if instance_id is not None:
        from uuid import UUID
        if not isinstance(instance_id, str) or str(UUID(instance_id)) != instance_id:
            raise ValueError('instance_id must be a canonical UUID')
    from patchharbor.monitor_live_storage import monitor_live as observe
    return observe(instance_id=instance_id)


def watcher_observation():
    """Create an optional publisher owned by one watcher instance; close on exit."""
    from patchharbor.monitor_live import start_observation_publisher
    return start_observation_publisher('watcher')
