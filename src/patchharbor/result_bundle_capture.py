"""Capture all bytes of one consistent State/Result repository snapshot."""

from __future__ import annotations

from dataclasses import dataclass

from patchharbor.progress import activity

from patchharbor.errors import reference_bundle_error
from patchharbor.git_objects import capture_base_bundle_entries
from patchharbor.git_patches import capture_change_patches
from patchharbor.models import (
    RepositoryContext,
    RepositoryId,
    RepositoryPath,
    RepositorySnapshot,
)
from patchharbor.repository_state import (
    capture_consistent_repository_snapshot,
    repository_context_from_snapshot,
)
from patchharbor.repository_bundle_snapshot import (
    RepositoryBundleSnapshot,
    build_repository_bundle_snapshot,
)


@dataclass(frozen=True)
class CapturedReferenceBundle:
    """One context and all bundle bytes from one unchanged repository state."""

    repository_snapshot: RepositorySnapshot
    context: RepositoryContext
    bundle_snapshot: RepositoryBundleSnapshot


def capture_reference_bundle(
    repository: RepositoryPath,
    repo_id: RepositoryId,
) -> CapturedReferenceBundle:
    """Capture one bundle and reject any before/after state difference."""
    activity("SNAPSHOT", f"Capture current Git state: {repository}", "heading")
    before = capture_consistent_repository_snapshot(repository)
    before_context = repository_context_from_snapshot(
        repository,
        repo_id,
        before,
    )
    activity("SNAPSHOT", "Read tracked base files and their Git object identities")
    base_entries = capture_base_bundle_entries(
        repository,
        before.base_commit,
    )
    activity("SNAPSHOT", "Capture staged/unstaged deltas and untracked files")
    change_patches = capture_change_patches(
        repository,
        before.base_commit,
    )
    bundle_snapshot = build_repository_bundle_snapshot(
        base_entries=(
            (
                entry.path.original_bytes,
                entry.mode,
                entry.object_id,
                entry.content,
            )
            for entry in base_entries
        ),
        staged_patch=change_patches.staged,
        unstaged_patch=change_patches.unstaged,
        untracked_entries=(
            (record.path, record.mode, record.content)
            for record in before.state.untracked
        ),
    )

    activity("SNAPSHOT", "Recheck consistency after capturing all snapshot bytes")
    after = capture_consistent_repository_snapshot(repository)
    after_context = repository_context_from_snapshot(
        repository,
        repo_id,
        after,
    )
    if after != before or after_context != before_context:
        raise reference_bundle_error(
            "repository changed while the reference bundle was captured"
        )

    activity("SNAPSHOT", "Snapshot and context are consistent", "success")
    return CapturedReferenceBundle(
        repository_snapshot=before,
        context=before_context,
        bundle_snapshot=bundle_snapshot,
    )
