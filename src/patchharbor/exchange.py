"""Classify files from the shared flat PatchHarbor Exchange directory."""

from __future__ import annotations


from dataclasses import dataclass
from enum import Enum
from hashlib import sha256
import os
from pathlib import Path
import stat

from patchharbor.bundle_limits import bundle_read_limit
from patchharbor.progress import activity

from patchharbor.bundle_names import is_browser_temporary_name
from patchharbor.errors import PatchHarborError, task_bundle_error
from patchharbor.exchange_state import (
    ExchangeExecuteStatus,
    ExchangeFileIdentity,
    ExchangeTaskSelection,
    ExchangeStateRecord,
    load_exchange_state,
    merge_exchange_classifications,
)
from patchharbor.models import BundlePayload, RepositoryId, GitObjectId, GitObjectFormat
from patchharbor.task_package import (
    ValidatedTaskBundle,
    resolve_task_payloads,
)
from patchharbor.platform.filesystem import (
    FileChangedDuringRead,
    FileSystemOperationError,
    UnsupportedFileTypeError,
    read_stable_regular_file_with_sha256,
)
from patchharbor.platform.paths import physically_canonicalize
from patchharbor.resource_policy import DEFAULT_RESOURCE_POLICY, ResourcePolicy
from patchharbor.user_paths import RegistrationUserPaths
from patchharbor.scan_cache import ScanCache
from patchharbor.reference_reader import reference_kind_hint, read_reference_or_task_payloads
from patchharbor.zip_payloads import ZipPayloadError


class ExchangeScanError(RuntimeError):
    """The configured Exchange directory could not be scanned safely."""


class ExchangeArtifactKind(str, Enum):
    """Content class relevant to automatic Exchange selection."""

    TASK_BUNDLE = "task_bundle"
    STATE_BUNDLE = "state_bundle"
    RESULT_BUNDLE = "result_bundle"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class ExchangeArtifact:
    """One top-level regular Exchange file classified from its bytes."""

    path: Path
    identity: ExchangeFileIdentity
    mtime_ns: int
    kind: ExchangeArtifactKind
    selection: ExchangeTaskSelection | None = None
    execute_status: ExchangeExecuteStatus | None = None
    package: ValidatedTaskBundle | None = None

    def __post_init__(self) -> None:
        if isinstance(self.mtime_ns, bool) or not isinstance(self.mtime_ns, int):
            raise ValueError("Exchange artifact mtime_ns must be an integer")
        is_patch = self.kind is ExchangeArtifactKind.TASK_BUNDLE
        if (self.selection is not None) != is_patch:
            raise ValueError("only Patch Package artifacts carry selection data")
        if self.package is not None:
            if not is_patch or self.selection is None:
                raise ValueError("only Patch Package artifacts may carry a package")
            if (
                ExchangeTaskSelection.from_manifest(self.package.manifest)
                != self.selection
            ):
                raise ValueError("Patch Package selection data is inconsistent")
        if self.execute_status is not None and not is_patch:
            raise ValueError("only Patch Package artifacts may have execute status")
        if self.path != self.identity.path:
            raise ValueError("Exchange artifact path and identity disagree")

    @property
    def attempted(self) -> bool:
        """Return whether automatic execute has started for this identity."""
        return self.execute_status is not None


@dataclass(frozen=True, slots=True)
class _ExchangeFileSnapshot:
    identity: ExchangeFileIdentity
    mtime_ns: int
    content: bytes | None


@dataclass(frozen=True, slots=True)
class _ContentClassification:
    kind: ExchangeArtifactKind
    selection: ExchangeTaskSelection | None = None
    package: ValidatedTaskBundle | None = None


def _read_exchange_file(
    path: Path,
    *,
    directory: Path,
    resource_policy: ResourcePolicy,
    retained_content_limit: int | None = None,
) -> _ExchangeFileSnapshot:
    activity("OPEN", f"Read and SHA-256 check Exchange file: {path}")
    if path.parent != directory:
        raise ExchangeScanError("exchange file is outside the configured directory")
    try:
        canonical_before = physically_canonicalize(path, must_exist=True)
        if canonical_before.parent != directory or canonical_before != path:
            raise ExchangeScanError(
                "exchange file changed or resolves outside the configured directory"
            )
        stable_file = read_stable_regular_file_with_sha256(
            path,
            retained_content_limit=(
                bundle_read_limit(resource_policy.max_input_artifact_bytes)
                if retained_content_limit is None
                else retained_content_limit
            ),
            allow_path_identity_fallback=True,
        )
        canonical_after = physically_canonicalize(path, must_exist=True)
    except ExchangeScanError:
        raise
    except (
        FileChangedDuringRead,
        UnsupportedFileTypeError,
        FileSystemOperationError,
        OSError,
        RuntimeError,
    ) as exc:
        raise ExchangeScanError(
            "exchange file changed or could not be read safely"
        ) from exc
    if canonical_after != canonical_before:
        raise ExchangeScanError("exchange file changed while it was being read")
    activity("SHA256", f"Stable content read: {path.name}", "success")
    return _ExchangeFileSnapshot(
        identity=ExchangeFileIdentity(
            path=canonical_after,
            sha256=stable_file.sha256,
        ),
        mtime_ns=stable_file.mtime_ns,
        content=stable_file.content,
    )


def _classify_content(
    path: Path,
    content: bytes | None,
    *,
    resource_policy: ResourcePolicy,
    captured_sha256: str | None = None,
) -> _ContentClassification:
    activity("IDENTIFY", f"Inspect content, not filename suffix: {path.name}")
    if content is None:
        activity("SKIP", f"{path.name}: exceeds retained parsing limit", "detail")
        return _ContentClassification(kind=ExchangeArtifactKind.OTHER)
    try:
        payloads = read_reference_or_task_payloads(content, policy=resource_policy)
    except ZipPayloadError as exc:
        activity("SKIP", f"{path.name}: not a supported safe ZIP ({exc})", "detail")
        return _ContentClassification(kind=ExchangeArtifactKind.OTHER)

    activity("IDENTIFY", f"Check PatchHarbor reference marker: {path.name}")
    reference_kind = reference_kind_hint(payloads)
    if reference_kind is not None:
        activity("REFERENCE", f"{path.name}: {reference_kind.label} Bundle", "detail")
        return _ContentClassification(kind=ExchangeArtifactKind(reference_kind.artifact_kind))

    try:
        package = resolve_task_payloads(
            payloads,
            resource_policy=resource_policy,
            package_path=path,
            package_sha256=captured_sha256 if captured_sha256 is not None else sha256(content).hexdigest(),
            package_size=len(content),
        )
    except PatchHarborError as exc:
        activity("SKIP", f"{path.name}: not a valid PatchHarbor patch ({exc})", "detail")
        return _ContentClassification(kind=ExchangeArtifactKind.OTHER)

    activity("TASK", f"{path.name}: validated PatchHarbor package", "success")
    return _ContentClassification(
        kind=ExchangeArtifactKind.TASK_BUNDLE,
        selection=ExchangeTaskSelection.from_manifest(package.manifest),
        package=package,
    )


def _artifact_from_record(
    path: Path,
    record: ExchangeStateRecord,
    *,
    mtime_ns: int,
    package: ValidatedTaskBundle | None = None,
) -> ExchangeArtifact:
    return ExchangeArtifact(
        path=path,
        identity=record.identity,
        mtime_ns=mtime_ns,
        kind=ExchangeArtifactKind(record.kind),
        selection=record.manifest,
        execute_status=record.execute_status,
        package=package,
    )


def _record_from_classification(
    snapshot: _ExchangeFileSnapshot,
    classification: _ContentClassification,
) -> ExchangeStateRecord:
    return ExchangeStateRecord(
        identity=snapshot.identity,
        kind=classification.kind.value,
        manifest=classification.selection,
    )


def classify_exchange_artifact(
    path: Path,
    *,
    resource_policy: ResourcePolicy = DEFAULT_RESOURCE_POLICY,
) -> ExchangeArtifact:
    """Classify one regular file solely from one stable byte capture."""
    try:
        directory = physically_canonicalize(path.parent, must_exist=True)
    except (OSError, RuntimeError) as exc:
        raise ExchangeScanError("cannot resolve exchange directory") from exc
    snapshot = _read_exchange_file(
        path,
        directory=directory,
        resource_policy=resource_policy,
    )
    classification = _classify_content(
        snapshot.identity.path,
        snapshot.content,
        resource_policy=resource_policy,
        captured_sha256=snapshot.identity.sha256,
    )
    return _artifact_from_record(
        snapshot.identity.path,
        _record_from_classification(snapshot, classification),
        mtime_ns=snapshot.mtime_ns,
        package=classification.package,
    )


def _top_level_regular_paths(directory: Path) -> tuple[Path, ...]:
    try:
        with os.scandir(directory) as entries:
            regular_paths: list[Path] = []
            for entry in entries:
                activity("SCAN", f"Inspect directory entry: {entry.name}")
                if is_browser_temporary_name(entry.name):
                    activity("SKIP", f"{entry.name}: unfinished browser download", "detail")
                    continue
                try:
                    metadata = entry.stat(follow_symlinks=False)
                except OSError as exc:
                    activity("SKIP", f"{entry.name}: cannot inspect metadata ({exc})", "warning")
                    continue
                if stat.S_ISREG(metadata.st_mode):
                    regular_paths.append(directory / entry.name)
                else:
                    activity("SKIP", f"{entry.name}: directory, link or non-regular entry; not opened", "detail")
    except OSError as exc:
        raise ExchangeScanError("cannot scan exchange directory") from exc
    regular_paths.sort(key=lambda candidate: os.fsencode(candidate.name))
    return tuple(regular_paths)



def _cached_classification(document):
    if type(document) is not dict or set(document) != {'kind', 'selection'}:
        return None
    try:
        kind = ExchangeArtifactKind(document['kind'])
        data = document['selection']
        if kind is not ExchangeArtifactKind.TASK_BUNDLE:
            return _ContentClassification(kind) if data is None else None
        if type(data) is not dict or set(data) != {'repo_id', 'base_commit', 'state_fingerprint', 'fingerprint_algorithm'}:
            return None
        if not all(type(value) is str for value in data.values()):
            return None
        selection = ExchangeTaskSelection(RepositoryId(data['repo_id']),
            GitObjectId(data['base_commit'], GitObjectFormat.for_hex_length(len(data['base_commit']))),
            data['state_fingerprint'], data['fingerprint_algorithm'])
        return _ContentClassification(kind, selection)
    except (ValueError, TypeError):
        return None


def _classification_document(value):
    return {'kind': value.kind.value, 'selection': None if value.selection is None else
            {key: str(getattr(value.selection, key)) for key in
             ('repo_id', 'base_commit', 'state_fingerprint', 'fingerprint_algorithm')}}

def scan_exchange_directory(
    directory: Path,
    *,
    paths: RegistrationUserPaths | None = None,
    resource_policy: ResourcePolicy = DEFAULT_RESOURCE_POLICY,
) -> tuple[ExchangeArtifact, ...]:
    """Revalidate current package contracts; preserve persistent replay evidence."""
    activity("SCAN", f"Scan Exchange directory: {directory}", "heading")
    initial_state = (
        load_exchange_state(paths)
        if paths is not None
        else None
    )
    initial_records = (
        {record.identity: record for record in initial_state.records}
        if initial_state is not None
        else {}
    )
    scan_cache = ScanCache(paths, resource_policy) if paths is not None else None
    artifacts: list[ExchangeArtifact] = []
    uncached_records: list[ExchangeStateRecord] = []

    for path in _top_level_regular_paths(directory):
        try:
            snapshot = _read_exchange_file(
                path,
                directory=directory,
                resource_policy=resource_policy,
            )
        except ExchangeScanError as exc:
            activity("SKIP", f"{path.name}: unstable or unreadable file ({exc})", "warning")
            # One unstable, unreadable, or concurrently changing download is
            # not evidence that the configured directory itself is unusable.
            # Ignore it for this scan; selected patches are re-opened and
            # hash-verified again before any repository mutation.
            continue
        cached = initial_records.get(snapshot.identity)
        # Replay is never a cache. Reuse classification only after reading all
        # current bytes, under this loaded producer, version and policy namespace.
        classification = (_cached_classification(scan_cache.get(snapshot.identity.sha256))
                          if scan_cache is not None and snapshot.content is not None else None)
        if classification is not None and cached is not None and (
            cached.kind != classification.kind.value or cached.manifest != classification.selection
        ):
            classification = None
        if classification is None:
            classification = _classify_content(
                snapshot.identity.path, snapshot.content, resource_policy=resource_policy,
                captured_sha256=snapshot.identity.sha256,
            )
            if scan_cache is not None and snapshot.content is not None:
                scan_cache.put(snapshot.identity.sha256, _classification_document(classification))
        record = _record_from_classification(snapshot, classification)
        if (cached is not None and cached.kind == "task_bundle"
                and classification.kind is not ExchangeArtifactKind.TASK_BUNDLE):
            activity("SKIP", f"{path.name}: no longer supported; retain prior replay evidence", "warning")
            continue
        uncached_records.append(record)
        artifacts.append(
            _artifact_from_record(
                path,
                record,
                mtime_ns=snapshot.mtime_ns,
                package=classification.package,
            )
        )

    activity("SCAN", f"Classified {len(artifacts)} regular file(s)", "success")
    if paths is None:
        return tuple(artifacts)

    activity("STATE", f"Persist {len(uncached_records)} new classification(s); retain replay state")
    current_state = merge_exchange_classifications(paths, uncached_records)
    current_records = {
        record.identity: record for record in current_state.records
    }
    return tuple(
        _artifact_from_record(
            artifact.path,
            current_records.get(artifact.identity)
            or _record_from_artifact(artifact),
            mtime_ns=artifact.mtime_ns,
            package=artifact.package,
        )
        for artifact in artifacts
    )


def _record_from_artifact(artifact: ExchangeArtifact) -> ExchangeStateRecord:
    return ExchangeStateRecord(
        identity=artifact.identity,
        kind=artifact.kind.value,
        manifest=artifact.selection,
        execute_status=artifact.execute_status,
    )


def materialize_exchange_task(
    artifact: ExchangeArtifact,
    *,
    directory: Path,
    resource_policy: ResourcePolicy = DEFAULT_RESOURCE_POLICY,
) -> ValidatedTaskBundle:
    """Reopen the unique selected identity and require the same valid package."""
    activity("RECHECK", f"Reopen selected package and verify identical content: {artifact.path.name}")
    if (
        artifact.kind is not ExchangeArtifactKind.TASK_BUNDLE
        or artifact.selection is None
    ):
        raise ValueError("only Patch Package artifacts can be materialized")
    try:
        snapshot = _read_exchange_file(
            artifact.path,
            directory=directory,
            resource_policy=resource_policy,
        )
    except ExchangeScanError as exc:
        raise task_bundle_error(
            "selected exchange patch changed during automatic discovery"
        ) from exc
    if snapshot.identity != artifact.identity:
        raise task_bundle_error(
            "selected exchange patch changed during automatic discovery"
        )
    classification = _classify_content(
        artifact.path,
        snapshot.content,
        resource_policy=resource_policy,
        captured_sha256=snapshot.identity.sha256,
    )
    if (
        classification.kind is not ExchangeArtifactKind.TASK_BUNDLE
        or classification.selection != artifact.selection
        or classification.package is None
    ):
        raise task_bundle_error(
            "selected exchange patch changed during automatic discovery"
        )
    return classification.package


def require_exchange_identity_unchanged(
    identity: ExchangeFileIdentity,
    *,
    directory: Path,
) -> None:
    """Require one selected Exchange path to retain the exact captured bytes."""
    try:
        current = _read_exchange_file(
            identity.path,
            directory=directory,
            resource_policy=DEFAULT_RESOURCE_POLICY,
            retained_content_limit=1,
        )
    except ExchangeScanError as exc:
        raise task_bundle_error(
            "selected exchange patch changed before repository mutation"
        ) from exc
    if current.identity != identity:
        raise task_bundle_error(
            "selected exchange patch changed before repository mutation"
        )


def read_exchange_artifact_content(artifact: ExchangeArtifact, *, directory: Path) -> bytes:
    """Reopen the exact classified identity for stricter, non-discovery consumers."""
    snapshot = _read_exchange_file(
        artifact.path, directory=directory, resource_policy=DEFAULT_RESOURCE_POLICY,
    )
    if snapshot.identity != artifact.identity or snapshot.content is None:
        raise ExchangeScanError("exchange artifact changed or exceeds the parsing limit")
    return snapshot.content
