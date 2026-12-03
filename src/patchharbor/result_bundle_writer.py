"""Write one already captured State or Result Bundle to a ZIP."""

from __future__ import annotations

import stat
import zipfile
from typing import BinaryIO

from patchharbor.progress import activity

from patchharbor.bundle_handoff import BundleHandoff, CHAT_INSTRUCTIONS_NAME, ENVIRONMENT_NAME
from patchharbor.errors import reference_bundle_error
from patchharbor.json_document import serialize_json_document
from patchharbor.repository_bundle_snapshot import RepositoryBundleSnapshot
from patchharbor.run_report import RunReport
from patchharbor.result_resources import ReferenceRuntimePayload
from patchharbor.resource_policy import ReferenceSnapshotLimitError, check_reference_file_count


def _zip_info(name: str, *, executable: bool = False) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    permissions = 0o755 if executable else 0o644
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | permissions) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    return info


def _write_entry(
    archive: zipfile.ZipFile,
    name: str,
    content: bytes | memoryview,
    *,
    executable: bool = False,
) -> None:
    activity("BUNDLE-ZIP", f"Write member: {name} ({len(content)} bytes)")
    archive.writestr(
        _zip_info(name, executable=executable),
        content,
    )
    activity("BUNDLE-ZIP", f"Written: {name}", "success")


def write_reference_bundle(
    destination: BinaryIO,
    *,
    manifest: dict[str, object],
    context_document: dict[str, object],
    handoff: BundleHandoff,
    run_report: RunReport,
    snapshot: RepositoryBundleSnapshot,
    execution_log: bytes | None = None,
    runtime: ReferenceRuntimePayload | None = None,
) -> None:
    """Write one captured State or Result Bundle to a caller-owned binary stream."""
    try:
        check_reference_file_count(len(snapshot.base_entries), len(snapshot.untracked_entries))
    except ReferenceSnapshotLimitError as exc:
        raise reference_bundle_error(str(exc)) from exc
    if run_report.execution_present != (execution_log is not None):
        raise reference_bundle_error(
            "Reference bundle execution state and execution log disagree"
        )
    try:
        with zipfile.ZipFile(
            destination,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            allowZip64=True,
        ) as archive:
            for name, document in (
                ("manifest.json", manifest),
                ("context.json", context_document),
                ("logs/run.json", run_report.as_run_document()),
            ):
                _write_entry(
                    archive,
                    name,
                    serialize_json_document(document).encode("utf-8"),
                )
            for name, content in handoff.entries():
                _write_entry(archive, name, content)
            if runtime is not None:
                for name, content in runtime.entries():
                    _write_entry(archive, name, content)
            if execution_log is not None:
                _write_entry(
                    archive,
                    "logs/execution.log",
                    execution_log,
                )
            for entry in snapshot.base_entries:
                _write_entry(
                    archive,
                    f"base/{entry.path.decoded}",
                    entry.content,
                    executable=entry.executable,
                )
            _write_entry(
                archive,
                "changes/staged.patch",
                snapshot.staged_patch,
            )
            _write_entry(
                archive,
                "changes/unstaged.patch",
                snapshot.unstaged_patch,
            )
            for entry in snapshot.untracked_entries:
                _write_entry(
                    archive,
                    f"untracked/{entry.path.decoded}",
                    entry.content,
                    executable=entry.executable,
                )
    except (OSError, RuntimeError, ValueError, zipfile.LargeZipFile) as exc:
        raise reference_bundle_error("cannot create the reference bundle") from exc
