"""Strict decoder for the current Execute completion wire contract.

This boundary reads facts only: it never resolves paths or authorizes execution.
Persisted Result evidence deliberately has its own publication-time schema.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from patchharbor.errors import ErrorKind, FailureReason, PatchHarborError
from patchharbor.exit_status import completed_process_exit_code, reason_for_exit_code
from patchharbor.run_report import (
    AttemptPersistenceResult, AttemptPersistenceStatus, BundlePublicationStatus,
    PrimaryResult, PrimaryResultKind, RunToolError,
)


def _object(value: object, fields: set[str], label: str) -> dict:
    if type(value) is not dict or set(value) != fields:
        raise ValueError(f"invalid {label} schema")
    return value


def _uuid(value: object) -> str:
    if type(value) is not str:
        raise ValueError("completion ID must be text")
    parsed = UUID(value)
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("completion ID must be canonical UUID v4")
    return value


def _path(value: object) -> str | None:
    if value is not None and (type(value) is not str or '\0' in value or not Path(value).is_absolute()):
        raise ValueError("completion path must be absolute text")
    return value


def _error(document: object) -> tuple[RunToolError | None, str | None]:
    if document is None:
        return None, None
    data = _object(document, {"kind", "message", "patchharbor_error_code", "emergency_diagnostics_path"}, "error")
    if type(data["kind"]) is not str or type(data["message"]) is not str:
        raise ValueError("invalid completion error text")
    error = RunToolError(ErrorKind(data["kind"]), data["message"], reason_for_exit_code(data["patchharbor_error_code"]))
    return error, _path(data["emergency_diagnostics_path"])


@dataclass(frozen=True, slots=True)
class ExecuteCompletionData:
    """Validated immutable facts decoded from one complete Execute envelope."""

    run_id: str
    repo_id: str | None
    repository_path: str | None
    primary_result: PrimaryResult
    bundle_status: BundlePublicationStatus
    bundle_path: str | None
    emergency_diagnostics_path: str | None
    attempt_persistence: AttemptPersistenceResult
    error: RunToolError | None
    process_exit_code: int
    success: bool

    @classmethod
    def from_document(cls, document: object) -> ExecuteCompletionData:
        data = _object(document, {"output_version", "command", "success", "result", "error", "process_exit_code"}, "Execute envelope")
        if type(data["output_version"]) is not int or data["output_version"] != 3 or data["command"] != "execute":
            raise ValueError("unsupported Execute completion version or command")
        if type(data["success"]) is not bool or type(data["process_exit_code"]) is not int:
            raise ValueError("invalid Execute completion flags")
        result = _object(data["result"], {"run_id", "repository_resolved", "repo_id", "repository_path", "primary_result", "result_bundle", "attempt_persistence"}, "Execute result")
        run_id = _uuid(result["run_id"])
        resolved = result["repository_resolved"]
        if type(resolved) is not bool:
            raise ValueError("invalid repository-resolved flag")
        repo_id, repository_path = result["repo_id"], _path(result["repository_path"])
        if resolved:
            repo_id = _uuid(repo_id)
            if repository_path is None:
                raise ValueError("resolved repository requires a path")
        elif repo_id is not None or repository_path is not None:
            raise ValueError("unresolved repository cannot carry identity")
        primary = PrimaryResult.from_execute_document(result["primary_result"])
        if (primary.success or primary.entrypoint_started) and not resolved:
            raise ValueError("successful or started Execute requires a repository")
        if primary.kind is PrimaryResultKind.SUCCESS and not primary.entrypoint_started:
            raise ValueError("successful Execute requires a completed entrypoint")
        bundle = _object(result["result_bundle"], {"attempted", "status", "path", "emergency_diagnostics_path"}, "publication")
        if type(bundle["status"]) is not str or type(bundle["attempted"]) is not bool:
            raise ValueError("invalid publication types")
        status = BundlePublicationStatus(bundle["status"])
        if bundle["attempted"] != (status is not BundlePublicationStatus.NOT_ATTEMPTED):
            raise ValueError("publication status contradicts attempted flag")
        path = _path(bundle["path"])
        diagnostics = _path(bundle["emergency_diagnostics_path"])
        if (status is BundlePublicationStatus.CREATED) != (path is not None):
            raise ValueError("only created publication requires a path")
        if status is BundlePublicationStatus.CREATED and diagnostics is not None:
            raise ValueError("created publication cannot carry emergency diagnostics")
        if resolved == (status is BundlePublicationStatus.NOT_ATTEMPTED):
            raise ValueError("publication contradicts repository resolution")
        persistence = _object(result["attempt_persistence"], {"status", "error"}, "attempt persistence")
        if type(persistence["status"]) is not str:
            raise ValueError("invalid attempt persistence status")
        persistence_error, persistence_diagnostics = _error(persistence["error"])
        attempt = AttemptPersistenceResult(AttemptPersistenceStatus(persistence["status"]), persistence_error)
        if persistence_diagnostics is not None:
            raise ValueError("attempt persistence cannot carry publication diagnostics")
        if attempt.status is not AttemptPersistenceStatus.NOT_ATTEMPTED and (not resolved or primary.kind is PrimaryResultKind.DRY_RUN_SUCCESS):
            raise ValueError("attempt persistence requires a resolved real Execute")
        error, error_diagnostics = _error(data["error"])
        if error is not None and error_diagnostics != diagnostics:
            raise ValueError("completion diagnostics disagree")
        if primary.failure_reason is not None:
            if error is None or error.reason is not primary.failure_reason:
                raise ValueError("completion error contradicts primary failure")
            expected_kind = PrimaryResultKind.for_tool_error(PatchHarborError(error.message, error.reason, error_kind=error.kind))
            if primary.kind is not expected_kind:
                raise ValueError("completion error category contradicts primary kind")
        elif primary.success and status is BundlePublicationStatus.FAILED:
            if error is None or error.kind is not ErrorKind.RESULT_BUNDLE_ERROR or error.reason is not FailureReason.RESULT_BUNDLE_ERROR:
                raise ValueError("publication failure requires its completion error")
        elif primary.success:
            if error != persistence_error:
                raise ValueError("completion error contradicts attempt persistence")
        elif error is not None:
            raise ValueError("child exit cannot be reclassified as a tool error")
        expected_success = primary.success and status is not BundlePublicationStatus.FAILED and attempt.status is not AttemptPersistenceStatus.FAILED
        expected_code = completed_process_exit_code(
            operation="execute", primary_result=primary, result_bundle_status=status,
            attempt_persistence_reason=None if persistence_error is None else persistence_error.reason,
        )
        if data["success"] != expected_success or data["process_exit_code"] != expected_code:
            raise ValueError("completion success or process status contradicts its outcomes")
        return cls(run_id, repo_id, repository_path, primary, status, path, diagnostics,
                   attempt, error, expected_code, expected_success)
