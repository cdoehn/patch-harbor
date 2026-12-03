"""Verify, synchronize, and atomically publish one reference bundle."""

from __future__ import annotations


from patchharbor.bundle_limits import bundle_read_limit
from patchharbor.reference_kind import ReferenceBundleKind, kind_for_operation

from contextlib import contextmanager
from collections.abc import Callable
from dataclasses import dataclass
import os
from pathlib import Path
import secrets
import stat
from typing import BinaryIO, Iterator
from uuid import UUID

from patchharbor.progress import activity

from patchharbor.bundle_handoff import BundleHandoff
from patchharbor.errors import PatchHarborError, reference_bundle_error
from patchharbor.identifier_presentation import shorten_identifier
from patchharbor.platform.filesystem import (
    MetadataSyncStatus,
    PathKind,
    path_kind,
    replace_path,
    read_stable_regular_file_with_sha256,
    sync_directory_best_effort,
    sync_regular_file_best_effort,
)
from patchharbor.platform.file_handles import open_regular_nofollow
from patchharbor.result_verification import ReferenceVerification
from patchharbor.repository_bundle_snapshot import RepositoryBundleSnapshot
from patchharbor.reference_reader import read_reference
from patchharbor.run_report import RunReport, RunSession
from patchharbor.result_bundle_writer import write_reference_bundle
from patchharbor.result_resources import ReferenceRuntimePayload
from patchharbor.resource_policy import DEFAULT_RESOURCE_POLICY


@dataclass(frozen=True)
class ReferenceBundlePublication:
    """The temporary and final names of one same-directory publication."""

    temporary_path: Path
    final_path: Path
    reservation_stat: os.stat_result | None = None
    reservation_token: bytes | None = None

    def __post_init__(self) -> None:
        if (self.reservation_stat is None) != (self.reservation_token is None):
            raise ValueError("reference bundle reservation is incomplete")

    @property
    def reserved(self) -> bool:
        """Whether PatchHarbor already owns the temporary path."""
        return self.reservation_stat is not None


@dataclass(frozen=True)
class PublicationDurability:
    """Best-effort synchronization results without a durability claim."""

    temporary_file: MetadataSyncStatus
    directory_before_replace: MetadataSyncStatus
    directory_after_replace: MetadataSyncStatus


@dataclass(frozen=True)
class PublishedReferenceBundle:
    """One atomically published reference bundle and its sync observations."""

    path: Path
    durability: PublicationDurability


def reference_bundle_filename(
    session: RunSession,
    *,
    repository_name: str,
    kind: ReferenceBundleKind,
) -> str:
    """Return the final filename for the explicitly selected reference kind."""
    return (
        f"{repository_name}_{kind.label}_Bundle_{session.filename_timestamp}_"
        f"{shorten_identifier(session.run_id, with_ellipsis=False)}.zip"
    )


def prepare_reference_bundle_publication(
    final_path: Path,
    *,
    run_id: UUID,
) -> ReferenceBundlePublication:
    """Model both names before any bundle bytes are written."""
    temporary_path = final_path.with_name(
        f".{final_path.name}.{run_id}.tmp"
    )
    return ReferenceBundlePublication(
        temporary_path=temporary_path,
        final_path=final_path,
    )


def reserve_reference_bundle_publication(
    final_path: Path,
    *,
    run_id: UUID,
) -> ReferenceBundlePublication:
    """Exclusively reserve the same-directory temporary path for a later run."""
    activity("RESERVE", f"Reserve Result destination: {final_path}")
    publication = prepare_reference_bundle_publication(
        final_path,
        run_id=run_id,
    )
    try:
        if path_kind(publication.final_path) is not PathKind.MISSING:
            raise reference_bundle_error("reference bundle destination already exists")
        reservation_token = secrets.token_bytes(32)
        with publication.temporary_path.open("xb") as destination:
            destination.write(reservation_token)
            destination.flush()
            reservation_stat = os.fstat(destination.fileno())
    except PatchHarborError:
        raise
    except OSError as exc:
        raise reference_bundle_error(
            "cannot reserve the reference bundle temporary path"
        ) from exc
    return ReferenceBundlePublication(
        temporary_path=publication.temporary_path,
        final_path=publication.final_path,
        reservation_stat=reservation_stat,
        reservation_token=reservation_token,
    )


def _same_regular_file(
    path: Path,
    expected: os.stat_result,
    expected_token: bytes | None = None,
) -> bool:
    try:
        observed = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return False
    if not stat.S_ISREG(observed.st_mode) or not os.path.samestat(
        observed,
        expected,
    ):
        return False
    if expected_token is None:
        return True
    try:
        with os.fdopen(open_regular_nofollow(path), "rb") as stream:
            opened = os.fstat(stream.fileno())
            return (
                os.path.samestat(observed, opened)
                and stream.read() == expected_token
            )
    except OSError:
        return False


def _require_owned_temporary_file(
    path: Path,
    expected: os.stat_result,
) -> None:
    if not _same_regular_file(path, expected):
        raise reference_bundle_error(
            "reference bundle temporary file changed during publication"
        )


def _remove_owned_temporary_file(
    path: Path,
    expected: os.stat_result | None,
    expected_token: bytes | None = None,
) -> None:
    if expected is None or not _same_regular_file(
        path,
        expected,
        expected_token,
    ):
        return
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass


def release_reference_bundle_publication(
    publication: ReferenceBundlePublication,
) -> None:
    """Release one unused reservation without touching another process' file."""
    _remove_owned_temporary_file(
        publication.temporary_path,
        publication.reservation_stat,
        publication.reservation_token,
    )


def _verify_reference_bundle(path: Path, *, execution_present: bool,
                          expected_identity: os.stat_result | None = None) -> str:
    # The shared bounded read already verifies CRC, names and all versioned
    # inventories. Publication only adds its producer-specific obligations.
    try:
        facts, digest = read_reference(path, expected_identity=expected_identity)
    except (PatchHarborError, OSError, RuntimeError, ValueError) as exc:
        raise reference_bundle_error(f"reference bundle integrity verification failed: {exc}") from exc
    if not facts.handoff_present:
        raise reference_bundle_error("Result publication requires passive handoff data")
    if facts.primary_result.entrypoint_started != execution_present:
        raise reference_bundle_error("reference bundle execution state changed")
    return digest


@contextmanager
def _publication_destination(
    publication: ReferenceBundlePublication,
    directory_guard=None,
) -> Iterator[tuple[BinaryIO, os.stat_result]]:
    stream: BinaryIO | None = None
    descriptor: int | None = None
    try:
        if publication.reservation_stat is None:
            if path_kind(publication.temporary_path) is not PathKind.MISSING:
                raise reference_bundle_error(
                    "reference bundle temporary path already exists"
                )
            if directory_guard is None:
                stream = publication.temporary_path.open("xb")
            else:
                stream = os.fdopen(directory_guard.create(publication.temporary_path.name), "w+b")
            owned_stat = os.fstat(stream.fileno())
        else:
            descriptor = open_regular_nofollow(publication.temporary_path, writable=True)
            stream = os.fdopen(descriptor, "r+b")
            descriptor = None
            owned_stat = os.fstat(stream.fileno())
            observed = os.lstat(publication.temporary_path)
            if (
                not stat.S_ISREG(observed.st_mode)
                or not os.path.samestat(observed, owned_stat)
                or not os.path.samestat(
                    publication.reservation_stat,
                    owned_stat,
                )
            ):
                raise reference_bundle_error(
                    "reference bundle temporary reservation changed"
                )
            stream.seek(0)
            if stream.read() != publication.reservation_token:
                raise reference_bundle_error(
                    "reference bundle temporary reservation changed"
                )
            stream.seek(0)
            stream.truncate(0)
        yield stream, owned_stat
    except PatchHarborError:
        raise
    except OSError as exc:
        raise reference_bundle_error("cannot create the reference bundle") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if stream is not None:
            stream.close()


def publish_reference_bundle(
    publication: ReferenceBundlePublication,
    *,
    manifest: dict[str, object],
    context_document: dict[str, object],
    handoff: BundleHandoff,
    run_report: RunReport,
    snapshot: RepositoryBundleSnapshot,
    execution_log: bytes | None = None,
    before_publish: Callable[[str], None] | None = None,
    runtime: ReferenceRuntimePayload | None = None,
    directory_guard=None,
    before_atomic_publish: Callable[[], None] | None = None,
) -> PublishedReferenceBundle:
    """Write, verify, best-effort sync, and atomically publish one bundle."""
    activity("PUBLISH", f"Prepare atomic Result publication: {publication.final_path}", "heading")
    owned_stat = publication.reservation_stat
    owned_token = publication.reservation_token
    pinned_descriptor = None
    published_path = None
    verified = False
    def locate_published():
        if directory_guard is None or not verified or owned_stat is None:
            return None
        try:
            info = os.stat(publication.final_path.name, dir_fd=directory_guard.fd,
                           follow_symlinks=False)
            parent = directory_guard.current_path()
            if parent is not None and stat.S_ISREG(info.st_mode) and os.path.samestat(info, owned_stat):
                return parent / publication.final_path.name
        except OSError:
            pass
        return None
    try:
        if directory_guard is not None:
            directory_guard.verify()
        if path_kind(publication.final_path) is not PathKind.MISSING:
            raise reference_bundle_error("reference bundle destination already exists")

        with _publication_destination(publication, directory_guard) as (
            destination,
            destination_stat,
        ):
            owned_stat = destination_stat
            owned_token = None
            write_reference_bundle(
                destination,
                manifest=manifest,
                context_document=context_document,
                handoff=handoff,
                run_report=run_report,
                snapshot=snapshot,
                execution_log=execution_log,
                runtime=runtime,
            )
            if directory_guard is not None:
                pinned_descriptor = os.dup(destination.fileno())

        def require_owned() -> None:
            if directory_guard is not None:
                directory_guard.verify()
            _require_owned_temporary_file(publication.temporary_path, owned_stat)

        def synchronize() -> tuple[MetadataSyncStatus, MetadataSyncStatus]:
            file_sync = sync_regular_file_best_effort(
                publication.temporary_path, expected_identity=owned_stat,
            )
            directory_sync = sync_directory_best_effort(publication.temporary_path.parent)
            return file_sync, directory_sync

        verification = ReferenceVerification(publication.temporary_path,
                                          require_owned=require_owned, synchronize=synchronize)
        activity("VERIFY", "Verify temporary Result structure, required files and CRC")
        digest = verification.run(
            "temporary-result-stable-read",
            lambda: _verify_reference_bundle(publication.temporary_path,
                                         execution_present=run_report.execution_present,
                                         expected_identity=owned_stat),
        )
        if before_publish is not None:
            activity("RECEIPT", "Pin verified Result bytes as recovery evidence before publication")
            before_publish(digest)
            require_owned()
        final_digest = verification.run(
            "temporary-result-final-read",
            lambda: read_stable_regular_file_with_sha256(
                publication.temporary_path, retained_content_limit=1,
                allow_path_identity_fallback=True, expected_identity=owned_stat,
                max_bytes=bundle_read_limit(DEFAULT_RESOURCE_POLICY.max_input_artifact_bytes),
            ).sha256,
        )
        if final_digest != digest:
            raise reference_bundle_error("reference bundle bytes changed before publication")
        verified = True
        if before_atomic_publish is not None:
            before_atomic_publish()
            require_owned()
        activity("PUBLISH", f"Publish verified Result atomically: {publication.final_path}")
        if directory_guard is None:
            replace_path(publication.temporary_path, publication.final_path)
        else:
            directory_guard.publish(pinned_descriptor, publication.final_path.name)
            published_path = directory_guard.path / publication.final_path.name
            directory_guard.verify()
        directory_after_replace = sync_directory_best_effort(
            publication.final_path.parent
        )
        activity("PUBLISH", f"{kind_for_operation(run_report.operation).label} Bundle published: {publication.final_path}", "success")
        return PublishedReferenceBundle(
            path=publication.final_path,
            durability=PublicationDurability(
                temporary_file=verification.file_sync,
                directory_before_replace=verification.directory_sync,
                directory_after_replace=directory_after_replace,
            ),
        )
    except PatchHarborError as exc:
        if directory_guard is not None:
            published_path = locate_published() or published_path
            exc.published_path = published_path
        raise
    except OSError as exc:
        error = reference_bundle_error("cannot publish the reference bundle")
        if directory_guard is not None:
            published_path = locate_published() or published_path
            error.published_path = published_path
        raise error from exc
    except (KeyboardInterrupt, SystemExit, RuntimeError, ValueError) as exc:
        if directory_guard is not None:
            published_path = locate_published() or published_path
            exc.published_path = published_path
        raise
    finally:
        try:
            if directory_guard is None:
                _remove_owned_temporary_file(publication.temporary_path, owned_stat, owned_token)
            elif owned_stat is not None:
                try:
                    directory_guard.remove_owned(publication.temporary_path.name, owned_stat)
                except (OSError, PatchHarborError) as exc:
                    from patchharbor.safe_export_types import SafeExportError, SafeExportErrorCode
                    raise SafeExportError(SafeExportErrorCode.CLEANUP, 'cannot remove safe Result staging file',
                                          published_path=published_path) from exc
        finally:
            if pinned_descriptor is not None:
                os.close(pinned_descriptor)
