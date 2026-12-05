from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from uuid import UUID

import pytest

from patchharbor.exit_status import ExitCode, exit_code_for_error
from patchharbor.errors import FailureReason
from patchharbor.errors import ErrorKind, PatchHarborError
from patchharbor.models import (
    GitObjectFormat,
    GitObjectId,
    RepositoryContext,
    RepositoryId,
    RepositoryPath,
)
from patchharbor.run_report import (
    AttemptPersistenceResult, AttemptPersistenceStatus,
    ExecutePrimaryOutcome,
    PrimaryResult,
    PrimaryResultKind,
    BundlePublicationResult,
    BundlePublicationStatus,
    RunOperation,
    RunReport,
    RunSession,
    RunTiming,
    completed_process_exit_code,
    physical_absolute_path_text,
)


_RUN_ID = UUID("12345678-1234-4234-8234-123456789abc")
_REPO_ID = RepositoryId("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")


def _context(repository: Path) -> RepositoryContext:
    return RepositoryContext(
        repo_id=_REPO_ID,
        repository_path=RepositoryPath(repository.resolve()),
        base_commit=GitObjectId("a" * 40, GitObjectFormat.SHA1),
        dirty=False,
        state_fingerprint="7c9d2a24e397e0e5",
        fingerprint_algorithm="patchharbor-state-v1",
    )


def _timing(duration_seconds: float = 1.25) -> RunTiming:
    return RunTiming(
        run_id=_RUN_ID,
        started_at=datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
        ended_at=datetime(2026, 8, 12, 10, 0, 2, tzinfo=timezone.utc),
        duration_seconds=duration_seconds,
    )


def test_run_report_drives_persisted_and_bundle_json_results(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    context = _context(repository)
    bundle_path = tmp_path / "results" / "bundle.zip"
    report = RunReport(
        timing=_timing(),
        operation=RunOperation.BUNDLE,
        dry_run=False,
        context=context,
        repository=context.repository_path,
        repo_id=context.repo_id,
        warnings=(),
        primary_result=PrimaryResult.success_result(),
        result_bundle=BundlePublicationResult.created(bundle_path),
    )

    persisted = report.as_run_document()
    completion = report.state_bundle_result()

    assert set(persisted) == {
        "run_id",
        "operation",
        "dry_run",
        "started_at",
        "ended_at",
        "duration_seconds",
        "repository_resolved",
        "repo_id",
        "repository_path",
        "base_commit",
        "state_fingerprint",
        "fingerprint_algorithm",
        "warnings",
        "execution_present",
        "primary_result",
        "result_bundle",
        "process_exit_code",
    }
    assert set(persisted["primary_result"]) == {
        "kind",
        "success",
        "patchharbor_error_code",
        "entrypoint_started",
        "entrypoint_exit_code",
        "timed_out",
        "interrupted",
    }
    assert set(persisted["result_bundle"]) == {
        "attempted",
        "status",
        "error",
    }
    assert set(completion) == {
        "run_id",
        "repo_id",
        "repository_path",
        "base_commit",
        "state_fingerprint",
        "fingerprint_algorithm",
        "state_bundle_status",
        "state_bundle_path",
        "emergency_diagnostics_path",
    }

    assert persisted["run_id"] == completion["run_id"]
    assert persisted["repo_id"] == completion["repo_id"]
    assert persisted["repository_path"] == completion["repository_path"]
    assert persisted["base_commit"] == completion["base_commit"]
    assert persisted["state_fingerprint"] == completion["state_fingerprint"]
    assert persisted["fingerprint_algorithm"] == completion["fingerprint_algorithm"]
    assert persisted["result_bundle"]["status"] == completion["state_bundle_status"]
    assert persisted["execution_present"] is False
    assert completion["state_bundle_path"] == str(bundle_path.resolve())
    json.dumps(persisted, allow_nan=False)
    json.dumps(completion, allow_nan=False)


@pytest.mark.parametrize("ended_monotonic", [float("nan"), float("inf"), 9.0])
def test_run_session_never_emits_nonfinite_or_negative_duration(
    ended_monotonic: float,
) -> None:
    session = RunSession(
        run_id=_RUN_ID,
        started_at=datetime(2026, 8, 12, 12, 0, tzinfo=timezone.utc),
        started_monotonic=10.0,
    )

    timing = session.finish(
        ended_at=datetime(2026, 8, 12, 12, 0, 1, tzinfo=timezone.utc),
        ended_monotonic=ended_monotonic,
    )

    assert timing.duration_seconds == 0.0
    json.dumps({"duration_seconds": timing.duration_seconds}, allow_nan=False)


def test_run_report_redacts_secret_environment_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "sensitive-value-123"
    monkeypatch.setenv("PATCHHARBOR_TEST_SECRET", secret)
    repository = tmp_path / "repository"
    repository.mkdir()
    context = _context(repository)
    report = RunReport(
        timing=_timing(),
        operation=RunOperation.BUNDLE,
        dry_run=False,
        context=context,
        repository=context.repository_path,
        repo_id=context.repo_id,
        warnings=(f"warning contains {secret}",),
        primary_result=PrimaryResult.tool_failure(
            kind=PrimaryResultKind.EXECUTION_ERROR,
            failure_reason=FailureReason.RESULT_BUNDLE_ERROR,
        ),
        result_bundle=BundlePublicationResult.failed(
            f"bundle error contains {secret}"
        ),
    )

    serialized = json.dumps(report.as_run_document(), allow_nan=False)

    assert secret not in serialized
    assert "[redacted]" in serialized

    monkeypatch.setenv("PATCHHARBOR_SHORT_TOKEN", "x7")
    short_secret_report = BundlePublicationResult.failed("failure contains x7")
    assert "x7" not in json.dumps(
        short_secret_report.as_run_document(),
        allow_nan=False,
    )


@pytest.mark.parametrize(
    ("error", "expected_kind"),
    (
        (
            PatchHarborError(
                "mismatch",
                FailureReason.STATE_MISMATCH,
                error_kind=ErrorKind.STATE_MISMATCH,
            ),
            PrimaryResultKind.STATE_MISMATCH,
        ),
        (
            PatchHarborError(
                "busy",
                FailureReason.REPOSITORY_BUSY,
                error_kind=ErrorKind.REPOSITORY_BUSY,
            ),
            PrimaryResultKind.REPOSITORY_BUSY,
        ),
        (
            PatchHarborError(
                "repository",
                FailureReason.REPOSITORY_ERROR,
                error_kind=ErrorKind.REPOSITORY_RESOLUTION_ERROR,
            ),
            PrimaryResultKind.REPOSITORY_ERROR,
        ),
        (
            PatchHarborError(
                "invalid entrypoint",
                FailureReason.NO_VALID_SCRIPT,
            ),
            PrimaryResultKind.VALIDATION_ERROR,
        ),
        (
            PatchHarborError(
                "cannot read package",
                FailureReason.SOURCE_ERROR,
            ),
            PrimaryResultKind.VALIDATION_ERROR,
        ),
        (
            PatchHarborError(
                "execution",
                FailureReason.EXECUTION_ERROR,
            ),
            PrimaryResultKind.EXECUTION_ERROR,
        ),
    ),
)
def test_execute_primary_outcome_maps_tool_errors_once(
    error: PatchHarborError,
    expected_kind: PrimaryResultKind,
) -> None:
    outcome = ExecutePrimaryOutcome.from_tool_error(error)

    assert outcome.result.kind is expected_kind
    assert outcome.result.success is False
    assert outcome.result.patchharbor_error_code == int(exit_code_for_error(error))
    assert outcome.result.process_exit_code == int(exit_code_for_error(error))


@pytest.mark.parametrize(
    ("operation", "primary_result", "bundle_status", "expected_exit"),
    (
        (
            RunOperation.BUNDLE,
            PrimaryResult.success_result(),
            BundlePublicationStatus.CREATED,
            0,
        ),
        (
            RunOperation.BUNDLE,
            PrimaryResult.tool_failure(
                kind=PrimaryResultKind.REPOSITORY_ERROR,
                failure_reason=FailureReason.REPOSITORY_ERROR,
            ),
            BundlePublicationStatus.FAILED,
            int(ExitCode.RESULT_BUNDLE_ERROR),
        ),
        (
            RunOperation.EXECUTE,
            PrimaryResult.dry_run_success_result(),
            BundlePublicationStatus.CREATED,
            0,
        ),
        (
            RunOperation.EXECUTE,
            PrimaryResult.dry_run_success_result(),
            BundlePublicationStatus.FAILED,
            int(ExitCode.RESULT_BUNDLE_ERROR),
        ),
        (
            RunOperation.EXECUTE,
            PrimaryResult.entrypoint_success_result(),
            BundlePublicationStatus.CREATED,
            0,
        ),
        (
            RunOperation.EXECUTE,
            PrimaryResult.entrypoint_success_result(),
            BundlePublicationStatus.FAILED,
            int(ExitCode.RESULT_BUNDLE_ERROR),
        ),
        (
            RunOperation.EXECUTE,
            PrimaryResult.entrypoint_exit_result(23),
            BundlePublicationStatus.FAILED,
            23,
        ),
        (
            RunOperation.EXECUTE,
            PrimaryResult.timeout_result(),
            BundlePublicationStatus.FAILED,
            124,
        ),
        (
            RunOperation.EXECUTE,
            PrimaryResult.interrupted_result(),
            BundlePublicationStatus.FAILED,
            130,
        ),
        (
            RunOperation.EXECUTE,
            PrimaryResult.tool_failure(
                kind=PrimaryResultKind.VALIDATION_ERROR,
                failure_reason=FailureReason.INTERPRETER_ERROR,
            ),
            BundlePublicationStatus.FAILED,
            int(ExitCode.INTERPRETER_ERROR),
        ),
    ),
)
def test_completed_process_exit_code_preserves_primary_result_priority(
    operation: RunOperation,
    primary_result: PrimaryResult,
    bundle_status: BundlePublicationStatus,
    expected_exit: int,
) -> None:
    assert completed_process_exit_code(
        operation=operation,
        primary_result=primary_result,
        result_bundle_status=bundle_status,
    ) == expected_exit


def test_execute_primary_outcome_models_entrypoint_exit_timeout_and_interrupt() -> None:
    entrypoint_exit = ExecutePrimaryOutcome.entrypoint_exit(23)
    timeout = ExecutePrimaryOutcome.from_execution_result(
        entrypoint_started=True,
        entrypoint_exit_code=None,
        patchharbor_error=PatchHarborError("timed out", FailureReason.TIMEOUT),
    )
    interrupted = ExecutePrimaryOutcome.from_execution_result(
        entrypoint_started=True,
        entrypoint_exit_code=None,
        patchharbor_error=PatchHarborError(
            "interrupted", FailureReason.INTERRUPTED
        ),
    )

    assert entrypoint_exit.result.as_execute_document() == {
        "kind": "entrypoint_exit",
        "entrypoint_started": True,
        "entrypoint_exit_code": 23,
        "timed_out": False,
        "interrupted": False,
        "patchharbor_error_code": None,
    }
    assert timeout.result.as_execute_document() == {
        "kind": "timeout",
        "entrypoint_started": True,
        "entrypoint_exit_code": None,
        "timed_out": True,
        "interrupted": False,
        "patchharbor_error_code": int(ExitCode.TIMEOUT),
    }
    assert interrupted.result.as_execute_document() == {
        "kind": "interrupted",
        "entrypoint_started": True,
        "entrypoint_exit_code": None,
        "timed_out": False,
        "interrupted": True,
        "patchharbor_error_code": int(ExitCode.INTERRUPTED),
    }


def test_execution_result_keeps_entrypoint_tool_and_process_codes_separate() -> None:
    entrypoint_exit = ExecutePrimaryOutcome.from_execution_result(
        entrypoint_started=True,
        entrypoint_exit_code=int(ExitCode.INTERPRETER_ERROR),
        patchharbor_error=None,
    )
    tool_failure = ExecutePrimaryOutcome.from_execution_result(
        entrypoint_started=False,
        entrypoint_exit_code=None,
        patchharbor_error=PatchHarborError(
            "cannot start interpreter", FailureReason.INTERPRETER_ERROR
        ),
    )

    assert entrypoint_exit.result.entrypoint_exit_code == int(
        ExitCode.INTERPRETER_ERROR
    )
    assert entrypoint_exit.result.patchharbor_error_code is None
    assert entrypoint_exit.result.process_exit_code == int(
        ExitCode.INTERPRETER_ERROR
    )
    assert tool_failure.result.entrypoint_exit_code is None
    assert tool_failure.result.patchharbor_error_code == int(
        ExitCode.INTERPRETER_ERROR
    )
    assert tool_failure.result.process_exit_code == int(
        ExitCode.INTERPRETER_ERROR
    )

    with pytest.raises(ValueError):
        ExecutePrimaryOutcome.from_execution_result(
            entrypoint_started=True,
            entrypoint_exit_code=23,
            patchharbor_error=PatchHarborError(
                "tool failure", FailureReason.EXECUTION_ERROR
            ),
        )


def test_primary_result_rejects_conflated_process_codes() -> None:
    with pytest.raises(ValueError):
        PrimaryResult(
            kind=PrimaryResultKind.ENTRYPOINT_EXIT,
            failure_reason=FailureReason.INTERPRETER_ERROR,
            entrypoint_started=True,
            entrypoint_exit_code=int(ExitCode.INTERPRETER_ERROR),
        )
    with pytest.raises(ValueError):
        PrimaryResult(
            kind=PrimaryResultKind.TIMEOUT,
            failure_reason=FailureReason.TIMEOUT,
            entrypoint_started=False,
        )


@pytest.mark.parametrize("outcome", [
    PrimaryResult.success_result(), PrimaryResult.dry_run_success_result(),
    PrimaryResult.entrypoint_success_result(), PrimaryResult.entrypoint_exit_result(23),
    PrimaryResult.entrypoint_exit_result(-9), PrimaryResult.timeout_result(),
    PrimaryResult.interrupted_result(),
    PrimaryResult.from_tool_error(PatchHarborError("bad input", FailureReason.SOURCE_ERROR)),
])
def test_primary_documents_preserve_only_consistent_derived_outcomes(outcome):
    assert PrimaryResult.from_document(outcome.as_document()) == outcome
    assert PrimaryResult.from_execute_document(outcome.as_execute_document()) == outcome
    for field in ("success", "timed_out", "interrupted"):
        altered = outcome.as_document()
        altered[field] = not altered[field]
        with pytest.raises(ValueError):
            PrimaryResult.from_document(altered)
    for field in ("success", "timed_out", "interrupted", "entrypoint_started"):
        altered = outcome.as_document()
        altered[field] = int(altered[field])
        with pytest.raises(ValueError):
            PrimaryResult.from_document(altered)


@pytest.mark.parametrize("fields", [
    {"kind": "success"},
    {"kind": PrimaryResultKind.SUCCESS, "failure_reason": FailureReason.TIMEOUT},
    {"kind": PrimaryResultKind.SUCCESS, "entrypoint_started": True},
    {"kind": PrimaryResultKind.DRY_RUN_SUCCESS, "entrypoint_started": True, "entrypoint_exit_code": 0},
    {"kind": PrimaryResultKind.ENTRYPOINT_EXIT, "entrypoint_started": True, "entrypoint_exit_code": 0},
    {"kind": PrimaryResultKind.ENTRYPOINT_EXIT, "entrypoint_started": True, "entrypoint_exit_code": True},
    {"kind": PrimaryResultKind.TIMEOUT, "entrypoint_started": True, "failure_reason": FailureReason.INTERRUPTED},
    {"kind": PrimaryResultKind.VALIDATION_ERROR, "failure_reason": FailureReason.TIMEOUT},
])
def test_primary_kind_rejects_conflicting_constructor_facts(fields):
    with pytest.raises(ValueError):
        PrimaryResult(**fields)


def test_result_bundle_outcome_rejects_inconsistent_state(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        BundlePublicationResult(
            status=BundlePublicationStatus.CREATED,
            path=tmp_path / "bundle.zip",
            emergency_diagnostics_path=tmp_path / "emergency",
        )
    with pytest.raises(ValueError):
        BundlePublicationResult(
            status=BundlePublicationStatus.FAILED,
        )


def test_manual_bundle_report_rejects_execution_or_created_failure(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    context = _context(repository)
    with pytest.raises(ValueError):
        RunReport(
            timing=_timing(),
            operation=RunOperation.BUNDLE,
            dry_run=False,
            context=context,
            repository=context.repository_path,
            repo_id=context.repo_id,
            warnings=(),
            primary_result=PrimaryResult(
                kind=PrimaryResultKind.SUCCESS,
                failure_reason=None,
                entrypoint_started=True,
                entrypoint_exit_code=0,
            ),
            result_bundle=BundlePublicationResult.created(tmp_path / "bundle.zip"),
        )
    with pytest.raises(ValueError):
        RunReport(
            timing=_timing(),
            operation=RunOperation.BUNDLE,
            dry_run=False,
            context=context,
            repository=context.repository_path,
            repo_id=context.repo_id,
            warnings=(),
            primary_result=PrimaryResult.tool_failure(
                kind=PrimaryResultKind.REPOSITORY_ERROR,
                failure_reason=FailureReason.REPOSITORY_ERROR,
            ),
            result_bundle=BundlePublicationResult.created(tmp_path / "invalid.zip"),
        )

def test_run_timestamps_uuid_and_paths_are_canonical(tmp_path: Path) -> None:
    timing = RunTiming(
        run_id=_RUN_ID,
        started_at=datetime(
            2026,
            8,
            12,
            14,
            30,
            tzinfo=timezone(timedelta(hours=2)),
        ),
        ended_at=datetime(
            2026,
            8,
            12,
            14,
            30,
            1,
            tzinfo=timezone(timedelta(hours=2)),
        ),
        duration_seconds=1.0,
    )

    assert str(timing.run_id) == "12345678-1234-4234-8234-123456789abc"
    assert timing.started_at_text == "2026-08-12T12:30:00Z"
    assert timing.ended_at_text == "2026-08-12T12:30:01Z"
    assert physical_absolute_path_text(tmp_path / "missing" / "result.zip") == str(
        (tmp_path / "missing" / "result.zip").resolve()
    )


def test_resolved_execute_report_cannot_leave_bundle_unattempted(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    context = _context(repository)

    with pytest.raises(ValueError):
        RunReport(
            timing=_timing(),
            operation=RunOperation.EXECUTE,
            dry_run=True,
            context=context,
            repository=context.repository_path,
            repo_id=context.repo_id,
            warnings=(),
            primary_result=PrimaryResult.tool_failure(
                kind=PrimaryResultKind.STATE_MISMATCH,
                failure_reason=FailureReason.STATE_MISMATCH,
            ),
            result_bundle=BundlePublicationResult.not_attempted(
                "repository has already been resolved"
            ),
        )


def test_execute_report_is_single_source_for_completion_representations(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    context = _context(repository)
    emergency_path = tmp_path / "emergency"
    emergency_path.mkdir()
    primary_error = PatchHarborError(
        "repository state changed",
        FailureReason.STATE_MISMATCH,
        error_kind=ErrorKind.STATE_MISMATCH,
    )
    outcome = ExecutePrimaryOutcome.from_tool_error(primary_error)
    bundle_result = BundlePublicationResult.failed(
        "secondary bundle failure"
    ).with_emergency_diagnostics(emergency_path)
    report = RunReport(
        timing=_timing(),
        operation=RunOperation.EXECUTE,
        dry_run=False,
        context=context,
        repository=context.repository_path,
        repo_id=context.repo_id,
        warnings=(),
        primary_result=outcome.result,
        result_bundle=bundle_result,
        primary_tool_error=outcome.tool_error,
    )

    run_document = report.as_run_document()
    envelope = report.execute_json_envelope()
    reported_error = report.reported_error()

    assert run_document["primary_result"]["kind"] == "state_mismatch"
    assert run_document["result_bundle"]["status"] == "failed"
    assert run_document["process_exit_code"] == int(ExitCode.STATE_MISMATCH)
    assert envelope["result"] == report.execute_result()
    assert envelope["error"] == {
        "kind": "state_mismatch",
        "message": "repository state changed",
        "patchharbor_error_code": int(ExitCode.STATE_MISMATCH),
        "emergency_diagnostics_path": str(emergency_path.resolve()),
    }
    assert envelope["process_exit_code"] == int(ExitCode.STATE_MISMATCH)
    assert exit_code_for_error(reported_error) is ExitCode.STATE_MISMATCH
    assert reported_error.error_kind is ErrorKind.STATE_MISMATCH
    assert reported_error.run_report is report


def test_entrypoint_exit_does_not_become_a_tool_error_when_bundle_fails(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    context = _context(repository)
    outcome = ExecutePrimaryOutcome.entrypoint_exit(23)
    bundle_result = BundlePublicationResult.failed("bundle failed")
    report = RunReport(
        timing=_timing(),
        operation=RunOperation.EXECUTE,
        dry_run=False,
        context=context,
        repository=context.repository_path,
        repo_id=context.repo_id,
        warnings=(),
        primary_result=outcome.result,
        result_bundle=bundle_result,
        primary_tool_error=outcome.tool_error,
    )

    envelope = report.execute_json_envelope()

    assert report.completion_tool_error is None
    assert envelope["error"] is None
    assert envelope["process_exit_code"] == 23
    assert envelope["result"]["primary_result"]["kind"] == "entrypoint_exit"
    assert envelope["result"]["result_bundle"]["status"] == "failed"
    with pytest.raises(ValueError):
        report.reported_error()


def test_bundle_failure_becomes_effective_error_only_after_primary_success(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    context = _context(repository)
    outcome = ExecutePrimaryOutcome.entrypoint_success()
    bundle_result = BundlePublicationResult.failed("bundle publication failed")
    report = RunReport(
        timing=_timing(),
        operation=RunOperation.EXECUTE,
        dry_run=False,
        context=context,
        repository=context.repository_path,
        repo_id=context.repo_id,
        warnings=(),
        primary_result=outcome.result,
        result_bundle=bundle_result,
        primary_tool_error=outcome.tool_error,
    )

    envelope = report.execute_json_envelope()
    error = report.reported_error()

    assert envelope["error"]["kind"] == "result_bundle_error"
    assert envelope["error"]["patchharbor_error_code"] == int(
        ExitCode.RESULT_BUNDLE_ERROR
    )
    assert envelope["process_exit_code"] == int(ExitCode.RESULT_BUNDLE_ERROR)
    assert exit_code_for_error(error) is ExitCode.RESULT_BUNDLE_ERROR
    assert error.error_kind is ErrorKind.RESULT_BUNDLE_ERROR

@pytest.mark.parametrize(
    ("repository_present", "repo_id_present"),
    ((True, False), (False, True)),
)
def test_execute_report_rejects_partial_repository_resolution(
    tmp_path: Path,
    repository_present: bool,
    repo_id_present: bool,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    outcome = ExecutePrimaryOutcome.from_tool_error(
        PatchHarborError(
            "repository resolution failed",
            FailureReason.REPOSITORY_ERROR,
            error_kind=ErrorKind.REPOSITORY_RESOLUTION_ERROR,
        )
    )

    with pytest.raises(ValueError):
        RunReport(
            timing=_timing(),
            operation=RunOperation.EXECUTE,
            dry_run=False,
            context=None,
            repository=(
                RepositoryPath(repository.resolve())
                if repository_present
                else None
            ),
            repo_id=_REPO_ID if repo_id_present else None,
            warnings=(),
            primary_result=outcome.result,
            result_bundle=BundlePublicationResult.not_attempted(
                "repository was not safely resolved"
            ),
            primary_tool_error=outcome.tool_error,
        )

def test_execute_result_reports_dry_run_without_execution(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    context = _context(repository)
    bundle_path = tmp_path / "results" / "dry-run.zip"
    report = RunReport(
        timing=_timing(),
        operation=RunOperation.EXECUTE,
        dry_run=True,
        context=context,
        repository=context.repository_path,
        repo_id=context.repo_id,
        warnings=(),
        primary_result=PrimaryResult.dry_run_success_result(),
        result_bundle=BundlePublicationResult.created(bundle_path),
    )

    result = report.execute_result()

    assert set(result) == {
        "run_id",
        "repository_resolved",
        "repo_id",
        "repository_path",
        "primary_result",
        "result_bundle",
        "attempt_persistence",
    }
    assert result["repository_resolved"] is True
    assert result["repo_id"] == str(context.repo_id)
    assert result["repository_path"] == str(repository.resolve())
    assert result["primary_result"] == {
        "kind": "dry_run_success",
        "entrypoint_started": False,
        "entrypoint_exit_code": None,
        "timed_out": False,
        "interrupted": False,
        "patchharbor_error_code": None,
    }
    assert result["result_bundle"] == {
        "attempted": True,
        "status": "created",
        "path": str(bundle_path.resolve()),
        "emergency_diagnostics_path": None,
    }
    assert report.as_run_document()["execution_present"] is False
    json.dumps(result, allow_nan=False)



def test_reserved_child_statuses_are_not_reclassified_as_tool_errors() -> None:
    for code in (2, 7, 11, 124, 130):
        outcome = ExecutePrimaryOutcome.from_execution_result(
            entrypoint_started=True, entrypoint_exit_code=code, patchharbor_error=None,
        )
        assert outcome.result.kind is PrimaryResultKind.ENTRYPOINT_EXIT
        assert outcome.result.failure_reason is None
        assert outcome.tool_error is None
        assert outcome.result.process_exit_code == code


def test_core_outcomes_store_reasons_not_numeric_tool_statuses() -> None:
    from dataclasses import fields
    from patchharbor.run_report import RunToolError

    assert "patchharbor_error_code" not in {field.name for field in fields(PrimaryResult)}
    assert "patchharbor_error_code" not in {field.name for field in fields(RunToolError)}
    failure = ExecutePrimaryOutcome.from_tool_error(
        PatchHarborError("missing source", FailureReason.SOURCE_ERROR)
    )
    assert failure.result.failure_reason is FailureReason.SOURCE_ERROR
    assert failure.tool_error.reason is FailureReason.SOURCE_ERROR


@pytest.mark.parametrize("outcome, bundle_failed, expected_code", [
    (ExecutePrimaryOutcome.entrypoint_success(), False, 10),
    (ExecutePrimaryOutcome.entrypoint_success(), True, 11),
    (ExecutePrimaryOutcome.entrypoint_exit(23), False, 23),
    (ExecutePrimaryOutcome.entrypoint_exit(23), True, 23),
    (ExecutePrimaryOutcome.timeout(), False, 124),
    (ExecutePrimaryOutcome.interrupted(), False, 130),
])
def test_late_ledger_failure_preserves_execution_and_published_evidence(
    tmp_path, outcome, bundle_failed, expected_code,
):
    context = _context(tmp_path)
    bundle = (BundlePublicationResult.failed("publication failed") if bundle_failed
              else BundlePublicationResult.created(tmp_path / "result.zip"))
    published = RunReport.completed_execute(
        timing=_timing(), dry_run=False, context=context,
        repository=context.repository_path, repo_id=context.repo_id,
        warnings=(), primary_outcome=outcome, result_bundle=bundle,
    )
    evidence = published.as_run_document()
    error = PatchHarborError("ledger write failed", FailureReason.TASK_BUNDLE_ERROR)
    completed = published.with_attempt_persistence(AttemptPersistenceResult.failed(error))
    assert completed.primary_result is published.primary_result
    assert completed.result_bundle is published.result_bundle
    assert completed.as_run_document() == evidence
    assert completed.process_exit_code == expected_code
    assert completed.success is False
    document = completed.execute_json_envelope()
    assert document["output_version"] == 3
    assert document["process_exit_code"] == expected_code
    assert document["result"]["primary_result"] == outcome.result.as_execute_document()
    assert document["result"]["attempt_persistence"]["error"]["patchharbor_error_code"] == 10
    assert document["result"]["attempt_persistence"]["status"] == "failed"
    from patchharbor.execute_completion import ExecuteCompletionData
    decoded = ExecuteCompletionData.from_document(document)
    assert decoded.primary_result == completed.primary_result
    assert decoded.attempt_persistence == completed.attempt_persistence
    with pytest.raises(ValueError, match="already completed"):
        completed.with_attempt_persistence(AttemptPersistenceResult.recorded())


@pytest.mark.parametrize("status, error", [
    ("recorded", None),
    (AttemptPersistenceStatus.FAILED, None),
    (AttemptPersistenceStatus.RECORDED, object()),
])
def test_attempt_persistence_rejects_contradictory_outcomes(status, error):
    with pytest.raises(ValueError):
        AttemptPersistenceResult(status, error)


@pytest.mark.parametrize("exit_code", [0, 23])
def test_application_publishes_once_and_retains_child_outcome_on_ledger_failure(
    tmp_path, monkeypatch, exit_code,
):
    from types import SimpleNamespace
    import patchharbor.application_results as application_results
    from patchharbor.execution import ScriptExecutionResult

    context = _context(tmp_path)
    published = []
    saved = []
    def publish(gate, *, primary_outcome, **kwargs):
        report = RunReport.completed_execute(
            timing=_timing(), dry_run=False, context=context,
            repository=context.repository_path, repo_id=context.repo_id,
            warnings=(), primary_outcome=primary_outcome,
            result_bundle=BundlePublicationResult.created(tmp_path / "result.zip"),
        )
        published.append(report)
        return report
    def no_snapshot(*args):
        raise OSError("optional receipt unavailable")
    def refuse_ledger(succeeded, commit):
        saved.append((succeeded, commit))
        raise PatchHarborError("ledger write failed", FailureReason.TASK_BUNDLE_ERROR)
    monkeypatch.setattr(application_results, "_complete_mutation_result_bundle", publish)
    monkeypatch.setattr(application_results, "capture_consistent_repository_snapshot", no_snapshot)
    gate = SimpleNamespace(resolved=SimpleNamespace(repository=tmp_path, repo_id=context.repo_id))
    execution = ScriptExecutionResult.exited(exit_code, b"entrypoint output")
    if exit_code == 0:
        with pytest.raises(PatchHarborError) as caught:
            application_results._complete_entrypoint_execution(
                gate, execution, publish_attempt_outcome=refuse_ledger,
            )
        completed = caught.value.run_report
    else:
        completed = application_results._complete_entrypoint_execution(
            gate, execution, publish_attempt_outcome=refuse_ledger,
        )
    assert len(published) == 1
    assert saved == [(exit_code == 0, None)]
    assert completed.primary_result.entrypoint_exit_code == exit_code
    assert completed.primary_result.entrypoint_started is True
    assert completed.as_run_document() == published[0].as_run_document()
    assert completed.result_bundle is published[0].result_bundle
    assert completed.process_exit_code == (10 if exit_code == 0 else exit_code)


@pytest.mark.parametrize("fields", [
    {"status": "created", "path": Path("result.zip")},
    {"status": BundlePublicationStatus.CREATED, "path": "result.zip"},
    {"status": BundlePublicationStatus.FAILED, "error": 123},
    {"status": BundlePublicationStatus.NOT_ATTEMPTED, "path": Path("result.zip"), "error": "no context"},
])
def test_publication_requires_a_valid_typed_variant(fields):
    with pytest.raises(ValueError):
        BundlePublicationResult(**fields)


@pytest.mark.parametrize("factory, attempted", [
    (lambda path: BundlePublicationResult.created(path), True),
    (lambda path: BundlePublicationResult.failed("failed"), True),
    (lambda path: BundlePublicationResult.not_attempted("no context"), False),
])
def test_publication_attempt_flag_is_derived_and_roundtrips(tmp_path, factory, attempted):
    result = factory(tmp_path / "result.zip")
    assert result.attempted is attempted
    assert result.as_run_document()["attempted"] is attempted
    assert result.as_execute_document()["attempted"] is attempted
