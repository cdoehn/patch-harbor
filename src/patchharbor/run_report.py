"""Immutable structured outcomes shared by Result Bundles and JSON CLI output."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
import math
import os
from pathlib import Path
from time import monotonic
from typing import Mapping
from uuid import UUID, uuid4

from patchharbor.errors import ErrorKind, FailureReason, PatchHarborError
from patchharbor.exit_status import (
    completed_process_exit_code, exit_code_for_reason, primary_process_exit_code,
    reason_for_exit_code,
)
from patchharbor.models import RepositoryContext, RepositoryId, RepositoryPath
from patchharbor.watch_contract import AutomaticExecuteResult


_SECRET_ENV_MARKERS = (
    "ACCESS_KEY",
    "API_KEY",
    "CREDENTIAL",
    "PASSWORD",
    "PASSWD",
    "PRIVATE_KEY",
    "SECRET",
    "TOKEN",
)


class RunOperation(str, Enum):
    """Public operations that produce the shared structured run contract."""

    BUNDLE = "bundle"
    EXECUTE = "execute"


class PrimaryResultKind(str, Enum):
    """Stable primary-result categories in the public run contract."""

    SUCCESS = "success"
    DRY_RUN_SUCCESS = "dry_run_success"
    VALIDATION_ERROR = "validation_error"
    REPOSITORY_ERROR = "repository_error"
    STATE_MISMATCH = "state_mismatch"
    REPOSITORY_BUSY = "repository_busy"
    ENTRYPOINT_EXIT = "entrypoint_exit"
    TIMEOUT = "timeout"
    INTERRUPTED = "interrupted"
    EXECUTION_ERROR = "execution_error"

    @classmethod
    def for_tool_error(cls, error: PatchHarborError) -> PrimaryResultKind:
        """Map one tool failure to its stable primary-result category."""
        if error.reason is FailureReason.TIMEOUT:
            return cls.TIMEOUT
        if error.reason is FailureReason.INTERRUPTED:
            return cls.INTERRUPTED
        if error.error_kind is ErrorKind.STATE_MISMATCH:
            return cls.STATE_MISMATCH
        if error.error_kind is ErrorKind.REPOSITORY_BUSY:
            return cls.REPOSITORY_BUSY
        if error.error_kind in {
            ErrorKind.REGISTRY_ERROR,
            ErrorKind.REPOSITORY_RESOLUTION_ERROR,
            ErrorKind.UNSUPPORTED_REPOSITORY_STATE,
        }:
            return cls.REPOSITORY_ERROR
        if error.reason in {
            FailureReason.SOURCE_ERROR,
            FailureReason.NO_VALID_SCRIPT,
            FailureReason.INTERPRETER_ERROR,
            FailureReason.PAYLOAD_PREPARATION_ERROR,
            FailureReason.TASK_BUNDLE_ERROR,
        }:
            return cls.VALIDATION_ERROR
        return cls.EXECUTION_ERROR


class BundlePublicationStatus(str, Enum):
    """Stable status of the Result-Bundle side of one run."""

    CREATED = "created"
    FAILED = "failed"
    NOT_ATTEMPTED = "not_attempted"


@dataclass(frozen=True, slots=True)
class RunToolError:
    """Immutable PatchHarbor tool-error data kept with one completed run."""

    kind: ErrorKind
    message: str
    reason: FailureReason

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ErrorKind) or type(self.message) is not str:
            raise ValueError("tool failure requires a typed category and text")
        if not isinstance(self.reason, FailureReason):
            raise ValueError("tool failure requires a FailureReason")
        object.__setattr__(self, "message", sanitize_structured_text(self.message))

    @property
    def patchharbor_error_code(self) -> int:
        """Compatibility value for JSON/Result serialization, not Core logic."""
        return int(exit_code_for_reason(self.reason))

    @classmethod
    def from_error(cls, error: PatchHarborError) -> RunToolError:
        return cls(
            kind=error.error_kind,
            message=str(error),
            reason=error.reason,
        )

    @classmethod
    def bundle_publication_failure(cls, message: str) -> RunToolError:
        return cls(
            kind=ErrorKind.RESULT_BUNDLE_ERROR,
            message=message,
            reason=FailureReason.RESULT_BUNDLE_ERROR,
        )

    def as_document(
        self,
        *,
        emergency_diagnostics_path: Path | None,
    ) -> dict[str, object]:
        return {
            "kind": self.kind.value,
            "message": self.message,
            "patchharbor_error_code": self.patchharbor_error_code,
            "emergency_diagnostics_path": physical_absolute_path_text(
                emergency_diagnostics_path
            ),
        }

    def as_exception(
        self,
        *,
        report: RunReport,
    ) -> PatchHarborError:
        bundle = report.result_bundle
        return PatchHarborError(
            self.message,
            self.reason,
            error_kind=self.kind,
            emergency_diagnostics_path=bundle.emergency_diagnostics_path,
            emergency_diagnostics_failed=(
                bundle.status is BundlePublicationStatus.FAILED
                and bundle.emergency_diagnostics_path is None
            ),
            run_report=report,
        )


def canonical_uuid_text(value: UUID) -> str:
    """Return one canonical UUID-v4 string or reject the value."""
    text = str(value)
    if value.version != 4 or UUID(text) != value or text != text.lower():
        raise ValueError("run ID must be a canonical UUID v4")
    return text


def rfc3339_utc(value: datetime) -> str:
    """Render one timezone-aware timestamp as RFC-3339 UTC with ``Z``."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("run timestamp must be timezone-aware")
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def finite_duration_seconds(value: float) -> float:
    """Keep structured durations finite and non-negative."""
    duration = float(value)
    if not math.isfinite(duration) or duration < 0.0:
        return 0.0
    return duration


def physical_absolute_path(path: Path) -> Path:
    """Return the physically canonical absolute representation of one path."""
    return path.expanduser().resolve(strict=False)


def physical_absolute_path_text(path: Path | RepositoryPath | None) -> str | None:
    """Serialize one path through the shared physical absolute-path boundary."""
    if path is None:
        return None
    raw_path = path.value if isinstance(path, RepositoryPath) else path
    return str(physical_absolute_path(raw_path))


def sanitize_structured_text(
    value: str,
    *,
    environment: Mapping[str, str] | None = None,
) -> str:
    """Redact secret-looking environment values from structured output text."""
    sanitized = value
    source = os.environ if environment is None else environment
    for name, secret in source.items():
        if not secret:
            continue
        normalized_name = name.upper()
        if any(marker in normalized_name for marker in _SECRET_ENV_MARKERS):
            sanitized = sanitized.replace(secret, "[redacted]")
    return sanitized


@dataclass(frozen=True)
class RunSession:
    """One generated run identity together with its starting clocks."""

    run_id: UUID
    started_at: datetime
    started_monotonic: float

    def __post_init__(self) -> None:
        canonical_uuid_text(self.run_id)
        rfc3339_utc(self.started_at)
        if not math.isfinite(float(self.started_monotonic)):
            raise ValueError("run monotonic start must be finite")

    @classmethod
    def start(cls) -> RunSession:
        """Start one run using the system UTC and monotonic clocks."""
        return cls(
            run_id=uuid4(),
            started_at=datetime.now(timezone.utc),
            started_monotonic=monotonic(),
        )

    @property
    def filename_timestamp(self) -> str:
        """Stable UTC time-and-date component for bundle filenames."""
        return self.started_at.astimezone(timezone.utc).strftime("%H%M%S_%m%d")

    def finish(
        self,
        *,
        ended_at: datetime | None = None,
        ended_monotonic: float | None = None,
    ) -> RunTiming:
        """Finish the session while keeping duration JSON-safe."""
        actual_ended_at = ended_at or datetime.now(timezone.utc)
        actual_ended_monotonic = (
            monotonic() if ended_monotonic is None else ended_monotonic
        )
        return RunTiming(
            run_id=self.run_id,
            started_at=self.started_at,
            ended_at=actual_ended_at,
            duration_seconds=finite_duration_seconds(
                actual_ended_monotonic - self.started_monotonic
            ),
        )


@dataclass(frozen=True)
class RunTiming:
    """Completed wall-clock and monotonic timing of one run."""

    run_id: UUID
    started_at: datetime
    ended_at: datetime
    duration_seconds: float

    def __post_init__(self) -> None:
        canonical_uuid_text(self.run_id)
        rfc3339_utc(self.started_at)
        rfc3339_utc(self.ended_at)
        object.__setattr__(
            self,
            "duration_seconds",
            finite_duration_seconds(self.duration_seconds),
        )

    @property
    def started_at_text(self) -> str:
        return rfc3339_utc(self.started_at)

    @property
    def ended_at_text(self) -> str:
        return rfc3339_utc(self.ended_at)


@dataclass(frozen=True)
class PrimaryResult:
    """The primary side of one run, independent from bundle publication."""

    kind: PrimaryResultKind
    failure_reason: FailureReason | None = None
    entrypoint_started: bool = False
    entrypoint_exit_code: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, PrimaryResultKind):
            raise ValueError("primary result requires a PrimaryResultKind")
        if type(self.entrypoint_started) is not bool:
            raise ValueError("entrypoint-started flag must be boolean")
        if self.failure_reason is not None and not isinstance(self.failure_reason, FailureReason):
            raise ValueError("primary tool failure requires a FailureReason")
        code = self.entrypoint_exit_code
        if code is not None and type(code) is not int:
            raise ValueError("entrypoint exit code must be an integer")
        if self.kind is PrimaryResultKind.SUCCESS:
            valid = self.failure_reason is None and (
                self.entrypoint_started and code == 0
                or not self.entrypoint_started and code is None
            )
        elif self.kind is PrimaryResultKind.DRY_RUN_SUCCESS:
            valid = self.failure_reason is None and not self.entrypoint_started and code is None
        elif self.kind is PrimaryResultKind.ENTRYPOINT_EXIT:
            valid = self.failure_reason is None and self.entrypoint_started and code not in (None, 0)
        elif self.kind in (PrimaryResultKind.TIMEOUT, PrimaryResultKind.INTERRUPTED):
            reason = (FailureReason.TIMEOUT if self.kind is PrimaryResultKind.TIMEOUT
                      else FailureReason.INTERRUPTED)
            valid = self.entrypoint_started and code is None and self.failure_reason is reason
        else:
            valid = code is None and self.failure_reason is not None and self.kind in self._tool_kinds(self.failure_reason)
        if not valid:
            raise ValueError("primary result fields contradict its outcome kind")

    @staticmethod
    def _tool_kinds(reason: FailureReason) -> set[PrimaryResultKind]:
        category = {
            FailureReason.STATE_MISMATCH: ErrorKind.STATE_MISMATCH,
            FailureReason.REPOSITORY_BUSY: ErrorKind.REPOSITORY_BUSY,
            FailureReason.REPOSITORY_ERROR: ErrorKind.REPOSITORY_RESOLUTION_ERROR,
            FailureReason.UNSUPPORTED_REPOSITORY_STATE: ErrorKind.UNSUPPORTED_REPOSITORY_STATE,
        }.get(reason, ErrorKind.TOOL_ERROR)
        return {PrimaryResultKind.for_tool_error(PatchHarborError("primary result", reason, error_kind=kind))
                for kind in (ErrorKind.TOOL_ERROR, category)}

    @property
    def success(self) -> bool:
        return self.kind in (PrimaryResultKind.SUCCESS, PrimaryResultKind.DRY_RUN_SUCCESS)

    @property
    def timed_out(self) -> bool:
        return self.kind is PrimaryResultKind.TIMEOUT

    @property
    def interrupted(self) -> bool:
        return self.kind is PrimaryResultKind.INTERRUPTED

    @classmethod
    def from_document(cls, document: object) -> PrimaryResult:
        """Validate the complete persisted primary result against its derived facts."""
        return cls._from_document(document, include_success=True)

    @classmethod
    def from_execute_document(cls, document: object) -> PrimaryResult:
        """Validate the closed primary-result object in Execute completion JSON."""
        return cls._from_document(document, include_success=False)

    @classmethod
    def _from_document(cls, document: object, *, include_success: bool) -> PrimaryResult:
        fields = {"kind", "patchharbor_error_code", "entrypoint_started",
                  "entrypoint_exit_code", "timed_out", "interrupted"}
        if include_success:
            fields.add("success")
        if type(document) is not dict or set(document) != fields:
            raise ValueError("invalid primary result schema")
        booleans = {"entrypoint_started", "timed_out", "interrupted"}
        if include_success:
            booleans.add("success")
        if any(type(document[name]) is not bool for name in booleans) or type(document["kind"]) is not str:
            raise ValueError("invalid primary result field type")
        code = document["patchharbor_error_code"]
        result = cls(
            kind=PrimaryResultKind(document["kind"]),
            failure_reason=None if code is None else reason_for_exit_code(code),
            entrypoint_started=document["entrypoint_started"],
            entrypoint_exit_code=document["entrypoint_exit_code"],
        )
        expected = result.as_document() if include_success else result.as_execute_document()
        if document != expected:
            raise ValueError("primary result document contradicts its outcome kind")
        return result

    @property
    def kind_text(self) -> str:
        """Return the stable public primary-result kind."""
        return self.kind.value

    @property
    def patchharbor_error_code(self) -> int | None:
        """Existing numeric wire field; internal state keeps the semantic reason."""
        return (None if self.failure_reason is None
                else int(exit_code_for_reason(self.failure_reason)))

    @property
    def process_exit_code(self) -> int:
        return primary_process_exit_code(self)

    @classmethod
    def success_result(cls) -> PrimaryResult:
        return cls(
            kind=PrimaryResultKind.SUCCESS,
            failure_reason=None,
        )

    @classmethod
    def dry_run_success_result(cls) -> PrimaryResult:
        return cls(
            kind=PrimaryResultKind.DRY_RUN_SUCCESS,
            failure_reason=None,
        )

    @classmethod
    def entrypoint_success_result(cls) -> PrimaryResult:
        return cls(
            kind=PrimaryResultKind.SUCCESS,
            failure_reason=None,
            entrypoint_started=True,
            entrypoint_exit_code=0,
        )

    @classmethod
    def entrypoint_exit_result(cls, exit_code: int) -> PrimaryResult:
        if isinstance(exit_code, bool) or not isinstance(exit_code, int):
            raise ValueError("entrypoint exit code must be an integer")
        if exit_code == 0:
            raise ValueError("entrypoint failure requires a nonzero exit code")
        return cls(
            kind=PrimaryResultKind.ENTRYPOINT_EXIT,
            failure_reason=None,
            entrypoint_started=True,
            entrypoint_exit_code=exit_code,
        )

    @classmethod
    def timeout_result(cls) -> PrimaryResult:
        return cls(
            kind=PrimaryResultKind.TIMEOUT,
            failure_reason=FailureReason.TIMEOUT,
            entrypoint_started=True,
        )

    @classmethod
    def interrupted_result(cls) -> PrimaryResult:
        return cls(
            kind=PrimaryResultKind.INTERRUPTED,
            failure_reason=FailureReason.INTERRUPTED,
            entrypoint_started=True,
        )

    @classmethod
    def tool_failure(
        cls,
        *,
        kind: PrimaryResultKind,
        failure_reason: FailureReason,
    ) -> PrimaryResult:
        return cls(
            kind=kind,
            failure_reason=failure_reason,
        )

    @classmethod
    def from_tool_error(cls, error: PatchHarborError) -> PrimaryResult:
        """Create the structured primary result for one tool failure."""
        if error.reason is FailureReason.TIMEOUT:
            return cls.timeout_result()
        if error.reason is FailureReason.INTERRUPTED:
            return cls.interrupted_result()
        return cls.tool_failure(
            kind=PrimaryResultKind.for_tool_error(error),
            failure_reason=error.reason,
        )

    def as_document(self) -> dict[str, object]:
        return {
            "kind": self.kind_text,
            "success": self.success,
            "patchharbor_error_code": self.patchharbor_error_code,
            "entrypoint_started": self.entrypoint_started,
            "entrypoint_exit_code": self.entrypoint_exit_code,
            "timed_out": self.timed_out,
            "interrupted": self.interrupted,
        }

    def as_execute_document(self) -> dict[str, object]:
        return {
            "kind": self.kind_text,
            "entrypoint_started": self.entrypoint_started,
            "entrypoint_exit_code": self.entrypoint_exit_code,
            "timed_out": self.timed_out,
            "interrupted": self.interrupted,
            "patchharbor_error_code": self.patchharbor_error_code,
        }


@dataclass(frozen=True, slots=True)
class ExecutePrimaryOutcome:
    """One primary execute outcome before Result-Bundle publication."""

    result: PrimaryResult
    tool_error: RunToolError | None = None

    def __post_init__(self) -> None:
        if self.result.failure_reason is None:
            if self.tool_error is not None:
                raise ValueError("non-tool primary result cannot carry a tool error")
        else:
            if self.tool_error is None:
                raise ValueError("tool primary result requires immutable error data")
            if (
                self.tool_error.reason
                != self.result.failure_reason
            ):
                raise ValueError("primary tool failure reasons disagree")

    @classmethod
    def dry_run_success(cls) -> ExecutePrimaryOutcome:
        return cls(result=PrimaryResult.dry_run_success_result())

    @classmethod
    def entrypoint_success(cls) -> ExecutePrimaryOutcome:
        return cls(result=PrimaryResult.entrypoint_success_result())

    @classmethod
    def entrypoint_exit(cls, exit_code: int) -> ExecutePrimaryOutcome:
        return cls(result=PrimaryResult.entrypoint_exit_result(exit_code))

    @classmethod
    def timeout(cls) -> ExecutePrimaryOutcome:
        return cls(
            result=PrimaryResult.timeout_result(),
            tool_error=RunToolError.from_error(
                PatchHarborError("entrypoint timed out", FailureReason.TIMEOUT)
            ),
        )

    @classmethod
    def interrupted(cls) -> ExecutePrimaryOutcome:
        return cls(
            result=PrimaryResult.interrupted_result(),
            tool_error=RunToolError.from_error(
                PatchHarborError("entrypoint interrupted", FailureReason.INTERRUPTED)
            ),
        )

    @classmethod
    def tool_failure(
        cls,
        *,
        kind: PrimaryResultKind,
        reason: FailureReason,
        message: str = "PatchHarbor tool failure",
        error_kind: ErrorKind = ErrorKind.TOOL_ERROR,
    ) -> ExecutePrimaryOutcome:
        return cls(
            result=PrimaryResult.tool_failure(
                kind=kind,
                failure_reason=reason,
            ),
            tool_error=RunToolError(
                kind=error_kind,
                message=message,
                reason=reason,
            ),
        )

    @classmethod
    def from_tool_error(cls, error: PatchHarborError) -> ExecutePrimaryOutcome:
        """Create one primary outcome without duplicating error mappings."""
        return cls(
            result=PrimaryResult.from_tool_error(error),
            tool_error=RunToolError.from_error(error),
        )

    @classmethod
    def from_execution_result(
        cls,
        *,
        entrypoint_started: bool,
        entrypoint_exit_code: int | None,
        patchharbor_error: PatchHarborError | None,
    ) -> ExecutePrimaryOutcome:
        """Execute process-result priority without conflating its three codes."""
        if patchharbor_error is not None:
            if entrypoint_exit_code is not None:
                raise ValueError(
                    "tool failure cannot also carry an entrypoint exit code"
                )
            if patchharbor_error.reason is FailureReason.INTERRUPTED:
                if not entrypoint_started:
                    raise ValueError("interruption requires a started entrypoint")
                return cls(
                    result=PrimaryResult.interrupted_result(),
                    tool_error=RunToolError.from_error(patchharbor_error),
                )
            if patchharbor_error.reason is FailureReason.TIMEOUT:
                if not entrypoint_started:
                    raise ValueError("timeout requires a started entrypoint")
                return cls(
                    result=PrimaryResult.timeout_result(),
                    tool_error=RunToolError.from_error(patchharbor_error),
                )
            return cls(
                result=PrimaryResult(
                    kind=PrimaryResultKind.for_tool_error(patchharbor_error),
                    failure_reason=patchharbor_error.reason,
                    entrypoint_started=entrypoint_started,
                ),
                tool_error=RunToolError.from_error(patchharbor_error),
            )

        if not entrypoint_started or entrypoint_exit_code is None:
            raise ValueError("completed execution requires a started entrypoint")
        if entrypoint_exit_code == 0:
            return cls.entrypoint_success()
        return cls.entrypoint_exit(entrypoint_exit_code)

@dataclass(frozen=True)
class BundlePublicationResult:
    """Result-Bundle outcome kept separate from the primary result."""

    status: BundlePublicationStatus
    path: Path | None = None
    error: str | None = None
    emergency_diagnostics_path: Path | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, BundlePublicationStatus):
            raise ValueError("bundle publication requires a typed status")
        if self.error is not None and type(self.error) is not str:
            raise ValueError("bundle publication error must be text")
        if any(path is not None and not isinstance(path, Path)
               for path in (self.path, self.emergency_diagnostics_path)):
            raise ValueError("bundle publication paths must be Path values")
        if self.status is BundlePublicationStatus.CREATED:
            if (
                self.path is None
                or self.error is not None
                or self.emergency_diagnostics_path is not None
            ):
                raise ValueError(
                    "created Result Bundle requires only a published path"
                )
        else:
            if self.path is not None:
                raise ValueError("failed or unattempted Result Bundle has no path")
            if self.error is None:
                raise ValueError(
                    "failed or unattempted Result Bundle requires an error"
                )

        if self.path is not None:
            object.__setattr__(self, "path", physical_absolute_path(self.path))
        if self.emergency_diagnostics_path is not None:
            object.__setattr__(
                self,
                "emergency_diagnostics_path",
                physical_absolute_path(self.emergency_diagnostics_path),
            )
        if self.error is not None:
            object.__setattr__(
                self,
                "error",
                sanitize_structured_text(self.error),
            )

    @property
    def attempted(self) -> bool:
        return self.status is not BundlePublicationStatus.NOT_ATTEMPTED

    @property
    def status_text(self) -> str:
        """Return the stable public Result-Bundle status."""
        return self.status.value

    @classmethod
    def created(cls, path: Path) -> BundlePublicationResult:
        return cls(
            status=BundlePublicationStatus.CREATED,
            path=path,
        )

    @classmethod
    def failed(cls, error: str) -> BundlePublicationResult:
        return cls(
            status=BundlePublicationStatus.FAILED,
            error=error,
        )

    @classmethod
    def not_attempted(cls, error: str) -> BundlePublicationResult:
        return cls(
            status=BundlePublicationStatus.NOT_ATTEMPTED,
            error=error,
        )

    def with_emergency_diagnostics(
        self,
        path: Path | None,
    ) -> BundlePublicationResult:
        return replace(self, emergency_diagnostics_path=path)

    def as_run_document(self) -> dict[str, object]:
        return {
            "attempted": self.attempted,
            "status": self.status_text,
            "error": self.error,
        }

    def as_execute_document(self) -> dict[str, object]:
        return {
            "attempted": self.attempted,
            "status": self.status_text,
            "path": physical_absolute_path_text(self.path),
            "emergency_diagnostics_path": physical_absolute_path_text(
                self.emergency_diagnostics_path
            ),
        }


class AttemptPersistenceStatus(str, Enum):
    """Final replay-ledger bookkeeping, separate from execution and publication."""

    NOT_ATTEMPTED = "not_attempted"
    RECORDED = "recorded"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AttemptPersistenceResult:
    """Outcome of saving the final automatic-attempt status."""

    status: AttemptPersistenceStatus = AttemptPersistenceStatus.NOT_ATTEMPTED
    error: RunToolError | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, AttemptPersistenceStatus):
            raise ValueError("attempt persistence requires a typed status")
        if (self.status is AttemptPersistenceStatus.FAILED) != isinstance(self.error, RunToolError):
            raise ValueError("only failed attempt persistence requires a tool error")
        if self.error is not None and not isinstance(self.error, RunToolError):
            raise ValueError("invalid attempt persistence error")

    @classmethod
    def recorded(cls) -> AttemptPersistenceResult:
        return cls(AttemptPersistenceStatus.RECORDED)

    @classmethod
    def failed(cls, error: PatchHarborError) -> AttemptPersistenceResult:
        return cls(AttemptPersistenceStatus.FAILED, RunToolError.from_error(error))

    def as_document(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "error": None if self.error is None else self.error.as_document(
                emergency_diagnostics_path=None,
            ),
        }


@dataclass(frozen=True)
class RunReport:
    """Single source for persisted and machine-readable run completion data."""

    timing: RunTiming
    operation: RunOperation
    dry_run: bool
    context: RepositoryContext | None
    repository: RepositoryPath | None
    repo_id: RepositoryId | None
    warnings: tuple[str, ...]
    primary_result: PrimaryResult
    result_bundle: BundlePublicationResult
    primary_tool_error: RunToolError | None = None
    attempt_persistence: AttemptPersistenceResult = field(default_factory=AttemptPersistenceResult)
    # In-process automatic scheduling information; persisted Result/CLI schemas
    # remain unchanged. This is not evidence of a successful Execute.
    automatic: AutomaticExecuteResult | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.operation, RunOperation) or type(self.dry_run) is not bool:
            raise ValueError("run operation and dry-run flag require exact types")
        if not isinstance(self.primary_result, PrimaryResult) or not isinstance(self.result_bundle, BundlePublicationResult):
            raise ValueError("run requires validated primary and publication outcomes")
        if self.dry_run and self.primary_result.entrypoint_started:
            raise ValueError("dry runs cannot start an entrypoint")
        if self.primary_result.kind is PrimaryResultKind.DRY_RUN_SUCCESS and not self.dry_run:
            raise ValueError("dry-run success requires a dry run")
        object.__setattr__(
            self,
            "warnings",
            tuple(sanitize_structured_text(warning) for warning in self.warnings),
        )
        if (self.repository is None) != (self.repo_id is None):
            raise ValueError("run repository path and ID must resolve together")
        if self.context is not None:
            if self.repository not in (None, self.context.repository_path):
                raise ValueError("run repository conflicts with its context")
            if self.repo_id not in (None, self.context.repo_id):
                raise ValueError("run repository ID conflicts with its context")
        if not isinstance(self.attempt_persistence, AttemptPersistenceResult):
            raise ValueError("run requires an attempt-persistence outcome")
        if self.attempt_persistence.status is not AttemptPersistenceStatus.NOT_ATTEMPTED:
            if self.operation is not RunOperation.EXECUTE or self.dry_run or not self.repository_resolved:
                raise ValueError("attempt persistence requires a resolved, real Execute")
        if self.operation is RunOperation.EXECUTE:
            if self.primary_result.kind is PrimaryResultKind.SUCCESS and not self.execution_present:
                raise ValueError("successful Execute requires a completed entrypoint")
            if self.repository_resolved != (self.context is not None):
                raise ValueError(
                    "safe Execute repository resolution requires one complete context"
                )
            failure_reason = self.primary_result.failure_reason
            if failure_reason is None:
                if self.primary_tool_error is not None:
                    raise ValueError(
                        "non-tool Execute primary result cannot carry a tool error"
                    )
            else:
                if self.primary_tool_error is None:
                    raise ValueError(
                        "Execute tool failure requires immutable primary error data"
                    )
                if self.primary_tool_error.reason != failure_reason:
                    raise ValueError(
                        "Execute primary result and tool failure reason disagree"
                    )
                expected_kind = PrimaryResultKind.for_tool_error(
                    PatchHarborError(
                        self.primary_tool_error.message,
                        failure_reason,
                        error_kind=self.primary_tool_error.kind,
                    )
                )
                if expected_kind is not self.primary_result.kind:
                    raise ValueError(
                        "Execute primary-result kind and tool-error category disagree"
                    )
        if self.result_bundle.status is BundlePublicationStatus.NOT_ATTEMPTED:
            if self.repository_resolved:
                raise ValueError(
                    "Result Bundle may be not_attempted only before "
                    "repository resolution"
                )
        if self.operation is RunOperation.BUNDLE:
            if self.dry_run or self.execution_present:
                raise ValueError("manual bundle runs cannot execute or be dry-runs")
            if self.primary_result.success:
                if self.result_bundle.status is not BundlePublicationStatus.CREATED:
                    raise ValueError(
                        "successful manual bundle requires a created bundle and exit 0"
                    )
            elif self.result_bundle.status is BundlePublicationStatus.CREATED:
                raise ValueError(
                    "failed manual bundle requires failure status and exit 11"
                )

    @classmethod
    def completed_execute(
        cls,
        *,
        timing: RunTiming,
        dry_run: bool,
        context: RepositoryContext | None,
        repository: RepositoryPath | None,
        repo_id: RepositoryId | None,
        warnings: tuple[str, ...],
        primary_outcome: ExecutePrimaryOutcome,
        result_bundle: BundlePublicationResult,
    ) -> RunReport:
        """Build one complete Execute report from its two independent outcomes."""
        return cls(
            timing=timing,
            operation=RunOperation.EXECUTE,
            dry_run=dry_run,
            context=context,
            repository=repository,
            repo_id=repo_id,
            warnings=warnings,
            primary_result=primary_outcome.result,
            result_bundle=result_bundle,
            primary_tool_error=primary_outcome.tool_error,
        )

    @property
    def run_id(self) -> UUID:
        return self.timing.run_id

    @property
    def run_id_text(self) -> str:
        """Return the stable public run identifier."""
        return canonical_uuid_text(self.run_id)

    @property
    def resolved_repository(self) -> RepositoryPath | None:
        if self.context is not None:
            return self.context.repository_path
        return self.repository

    @property
    def resolved_repo_id(self) -> RepositoryId | None:
        if self.context is not None:
            return self.context.repo_id
        return self.repo_id

    @property
    def repository_resolved(self) -> bool:
        return (
            self.resolved_repository is not None
            and self.resolved_repo_id is not None
        )

    @property
    def execution_present(self) -> bool:
        """An execution log exists only after an entrypoint actually started."""
        return self.primary_result.entrypoint_started

    @property
    def success(self) -> bool:
        """Semantic completion, independent of any command-line status mapping."""
        return (self.primary_result.success
                and self.result_bundle.status is not BundlePublicationStatus.FAILED
                and self.attempt_persistence.status is not AttemptPersistenceStatus.FAILED)

    @property
    def process_exit_code(self) -> int:
        """Return completion priority across execution, publication and persistence."""
        return completed_process_exit_code(
            operation=self.operation,
            primary_result=self.primary_result,
            result_bundle_status=self.result_bundle.status,
            attempt_persistence_reason=(None if self.attempt_persistence.error is None
                                        else self.attempt_persistence.error.reason),
        )

    @property
    def completion_tool_error(self) -> RunToolError | None:
        """Return the effective tool error without replacing a primary failure."""
        if self.primary_tool_error is not None:
            return self.primary_tool_error
        if (
            self.primary_result.success
            and self.result_bundle.status is BundlePublicationStatus.FAILED
        ):
            return RunToolError.bundle_publication_failure(
                self.result_bundle.error or "cannot create the Result Bundle"
            )
        if self.primary_result.success:
            return self.attempt_persistence.error
        return None

    def with_attempt_persistence(self, result: AttemptPersistenceResult) -> RunReport:
        """Attach final bookkeeping without replacing any execution evidence."""
        if self.attempt_persistence.status is not AttemptPersistenceStatus.NOT_ATTEMPTED:
            raise ValueError("attempt persistence has already completed")
        return replace(self, attempt_persistence=result)

    def with_bundle_publication(self, result: BundlePublicationResult) -> RunReport:
        return replace(self, result_bundle=result)

    def reported_error(self) -> PatchHarborError:
        """Create the effective Execute exception solely from this run report."""
        error = self.completion_tool_error
        if error is None:
            raise ValueError("completed run has no PatchHarbor tool error")
        return error.as_exception(report=self)

    def error_document(self) -> dict[str, object] | None:
        """Return the common top-level JSON error from this completed run."""
        error = self.completion_tool_error
        if error is None:
            return None
        return error.as_document(
            emergency_diagnostics_path=(
                self.result_bundle.emergency_diagnostics_path
            )
        )

    def as_run_document(self) -> dict[str, object]:
        """Publication-time evidence; later ledger writes cannot rewrite this view."""
        context = self.context
        return {
            "run_id": self.run_id_text,
            "operation": self.operation.value,
            "dry_run": self.dry_run,
            "started_at": self.timing.started_at_text,
            "ended_at": self.timing.ended_at_text,
            "duration_seconds": self.timing.duration_seconds,
            "repository_resolved": self.repository_resolved,
            "repo_id": (
                None
                if self.resolved_repo_id is None
                else str(self.resolved_repo_id)
            ),
            "repository_path": physical_absolute_path_text(
                self.resolved_repository
            ),
            "base_commit": None if context is None else str(context.base_commit),
            "state_fingerprint": (
                None if context is None else context.state_fingerprint
            ),
            "fingerprint_algorithm": (
                None if context is None else context.fingerprint_algorithm
            ),
            "warnings": list(self.warnings),
            "execution_present": self.execution_present,
            "primary_result": self.primary_result.as_document(),
            "result_bundle": self.result_bundle.as_run_document(),
            "process_exit_code": completed_process_exit_code(
                operation=self.operation, primary_result=self.primary_result,
                result_bundle_status=self.result_bundle.status,
            ),
        }

    def execute_result(self) -> dict[str, object]:
        """Return the closed ``execute --json`` result object."""
        if self.operation is not RunOperation.EXECUTE:
            raise ValueError("run report is not an execute result")
        return {
            "run_id": self.run_id_text,
            "repository_resolved": self.repository_resolved,
            "repo_id": (
                None
                if self.resolved_repo_id is None
                else str(self.resolved_repo_id)
            ),
            "repository_path": physical_absolute_path_text(
                self.resolved_repository
            ),
            "primary_result": self.primary_result.as_execute_document(),
            "result_bundle": self.result_bundle.as_execute_document(),
            "attempt_persistence": self.attempt_persistence.as_document(),
        }

    def execute_json_envelope(self) -> dict[str, object]:
        """Return the complete shared JSON completion for one Execute run."""
        if self.operation is not RunOperation.EXECUTE:
            raise ValueError("run report is not an execute result")
        return {
            "output_version": 3,
            "command": "execute",
            "success": self.success,
            "result": self.execute_result(),
            "error": self.error_document(),
            "process_exit_code": self.process_exit_code,
        }

    def state_bundle_result(self) -> dict[str, object]:
        """Return the closed successful ``bundle --json`` result object."""
        if (
            self.operation is not RunOperation.BUNDLE
            or not self.primary_result.success
            or self.context is None
            or self.result_bundle.status is not BundlePublicationStatus.CREATED
            or self.result_bundle.path is None
        ):
            raise ValueError("run report is not a successful manual bundle")
        return {
            "run_id": self.run_id_text,
            "repo_id": str(self.context.repo_id),
            "repository_path": physical_absolute_path_text(
                self.context.repository_path
            ),
            "base_commit": str(self.context.base_commit),
            "state_fingerprint": self.context.state_fingerprint,
            "fingerprint_algorithm": self.context.fingerprint_algorithm,
            "state_bundle_status": self.result_bundle.status_text,
            "state_bundle_path": physical_absolute_path_text(
                self.result_bundle.path
            ),
            "emergency_diagnostics_path": physical_absolute_path_text(
                self.result_bundle.emergency_diagnostics_path
            ),
        }


def unresolved_execute_report(
    *,
    session: RunSession,
    dry_run: bool,
    error: PatchHarborError,
    warnings: tuple[str, ...] = (),
) -> RunReport:
    """Complete one Execute failure before a repository is safely resolved."""
    primary_outcome = ExecutePrimaryOutcome.from_tool_error(error)
    return RunReport.completed_execute(
        timing=session.finish(),
        dry_run=dry_run,
        context=None,
        repository=None,
        repo_id=None,
        warnings=warnings,
        primary_outcome=primary_outcome,
        result_bundle=BundlePublicationResult.not_attempted(str(error)),
    )
