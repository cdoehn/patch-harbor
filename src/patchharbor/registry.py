"""Locked and atomic persistence of the central repository registry."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path

from patchharbor.errors import PatchHarborError, registry_error, repository_resolution_error
from patchharbor.json_document import DuplicateJsonKey, parse_json_value
from patchharbor.models import (
    RegistryMapping,
    RegistrySnapshot,
    RepositoryId,
    RepositoryPath,
)
from patchharbor.platform.filesystem import (
    FileSystemOperationError,
    PathKind,
    atomic_replace_bytes,
    path_kind,
)
from patchharbor.user_paths import RegistrationUserPaths


RegistryEntries = dict[RepositoryId, RepositoryPath]


@dataclass(frozen=True)
class RegistryFileState:
    """Validated snapshot plus exact bytes present before a mutation."""

    snapshot: RegistrySnapshot
    content: bytes | None


def _error(message: str) -> PatchHarborError:
    return registry_error(message)


def _canonical_repository_id(value: object) -> RepositoryId:
    if not isinstance(value, RepositoryId):
        raise _error("repository registry entry has a non-canonical ID")
    try:
        canonical = RepositoryId(str(value))
    except ValueError as exc:
        raise _error("repository registry entry has a non-canonical ID") from exc
    if canonical != value:
        raise _error("repository registry entry has a non-canonical ID")
    return canonical


def _canonical_repository_path(value: object) -> RepositoryPath:
    if not isinstance(value, RepositoryPath):
        raise _error("repository registry entry has an invalid path")
    try:
        canonical = RepositoryPath(Path(str(value)))
    except ValueError as exc:
        raise _error("repository registry entry has an invalid path") from exc
    if canonical != value:
        raise _error("repository registry entry has an invalid path")
    return canonical


def registry_snapshot(
    repositories: Mapping[RepositoryId, RepositoryPath],
) -> RegistrySnapshot:
    """Freeze one mapping set in canonical repository-ID order."""
    canonical_entries: RegistryEntries = {}
    for raw_id, raw_path in repositories.items():
        repo_id = _canonical_repository_id(raw_id)
        repository_path = _canonical_repository_path(raw_path)
        canonical_entries[repo_id] = repository_path
    return RegistrySnapshot(
        repositories=tuple(
            RegistryMapping(repo_id=repo_id, repository_path=repository_path)
            for repo_id, repository_path in sorted(
                canonical_entries.items(),
                key=lambda item: str(item[0]).encode("ascii"),
            )
        )
    )


def require_registered_mapping(
    snapshot: RegistrySnapshot,
    repo_id: RepositoryId,
    repository: RepositoryPath,
) -> None:
    """Require exactly one registration for both the repository ID and path."""
    id_matches = tuple(
        mapping for mapping in snapshot.repositories if mapping.repo_id == repo_id
    )
    path_matches = tuple(
        mapping
        for mapping in snapshot.repositories
        if mapping.repository_path == repository
    )
    if len(id_matches) != 1 or id_matches[0].repository_path != repository:
        raise repository_resolution_error(
            "repository identity is not registered for this path"
        )
    if len(path_matches) != 1 or path_matches[0].repo_id != repo_id:
        raise repository_resolution_error(
            "repository path has conflicting registrations"
        )



def _registry_entries(snapshot: RegistrySnapshot) -> RegistryEntries:
    entries: RegistryEntries = {}
    for mapping in snapshot.repositories:
        if not isinstance(mapping, RegistryMapping):
            raise _error("repository registry snapshot is invalid")
        repo_id = _canonical_repository_id(mapping.repo_id)
        repository_path = _canonical_repository_path(mapping.repository_path)
        if repo_id in entries:
            raise _error("repository registry contains a duplicate ID")
        entries[repo_id] = repository_path
    return entries


def replace_registry_mapping(
    snapshot: RegistrySnapshot,
    repo_id: RepositoryId,
    repository_path: RepositoryPath,
) -> RegistrySnapshot:
    """Return one snapshot with exactly one mapping for the ID and path."""
    selected_id = _canonical_repository_id(repo_id)
    selected_path = _canonical_repository_path(repository_path)
    repositories = {
        mapped_id: mapped_path
        for mapped_id, mapped_path in _registry_entries(snapshot).items()
        if mapped_path != selected_path
    }
    repositories[selected_id] = selected_path
    return registry_snapshot(repositories)


def remove_registry_mapping(
    snapshot: RegistrySnapshot,
    repo_id: RepositoryId,
) -> RegistrySnapshot:
    """Return a canonical snapshot without the supplied repository ID."""
    repositories = _registry_entries(snapshot)
    repositories.pop(_canonical_repository_id(repo_id), None)
    return registry_snapshot(repositories)



def _registry_file_kind(path: Path) -> PathKind:
    try:
        kind = path_kind(path)
    except FileSystemOperationError as exc:
        raise _error(f"cannot inspect repository registry: {exc.cause}") from exc
    if kind not in {PathKind.MISSING, PathKind.REGULAR_FILE}:
        raise _error("repository registry must be a regular file")
    return kind


def _parse_registry(content: bytes) -> RegistrySnapshot:
    try:
        text = content.decode("utf-8", errors="strict")
        document = parse_json_value(text)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise _error(f"cannot read repository registry: {exc}") from exc
    if (
        type(document) is not dict
        or type(document.get("format_version")) is not int
        or document["format_version"] != 1
        or type(document.get("repositories")) is not dict
        or set(document) != {"format_version", "repositories"}
    ):
        raise _error("repository registry has an invalid structure")

    entries: RegistryEntries = {}
    for raw_id, raw_path in document["repositories"].items():
        if not isinstance(raw_id, str) or not isinstance(raw_path, str):
            raise _error("repository registry entry is invalid")
        try:
            repo_id = RepositoryId(raw_id)
            repository_path = RepositoryPath(Path(raw_path))
        except ValueError as exc:
            raise _error(f"repository registry entry is invalid: {exc}") from exc
        entries[repo_id] = repository_path
    return registry_snapshot(entries)


def load_registry_state(paths: RegistrationUserPaths) -> RegistryFileState:
    """Read one validated registry snapshot and retain its exact prior bytes."""
    path = paths.registry_path
    if _registry_file_kind(path) is PathKind.MISSING:
        return RegistryFileState(snapshot=registry_snapshot({}), content=None)
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise _error(f"cannot read repository registry: {exc}") from exc
    return RegistryFileState(snapshot=_parse_registry(content), content=content)


def load_registry(paths: RegistrationUserPaths) -> RegistrySnapshot:
    """Read and validate one complete central registry snapshot."""
    return load_registry_state(paths).snapshot


def _encoded_registry(snapshot: RegistrySnapshot) -> bytes:
    canonical = registry_snapshot(_registry_entries(snapshot))
    document = {
        "format_version": 1,
        "repositories": {
            str(mapping.repo_id): str(mapping.repository_path)
            for mapping in canonical.repositories
        },
    }
    return (
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")


def write_registry(
    paths: RegistrationUserPaths,
    snapshot: RegistrySnapshot,
) -> None:
    """Publish one complete immutable snapshot through atomic replacement."""
    encoded = _encoded_registry(snapshot)
    _registry_file_kind(paths.registry_path)
    try:
        atomic_replace_bytes(paths.registry_path, encoded)
    except FileSystemOperationError as exc:
        raise _error(f"cannot update repository registry: {exc.cause}") from exc


def restore_registry_state(
    paths: RegistrationUserPaths,
    state: RegistryFileState,
) -> None:
    """Restore the exact registry bytes or absence captured before mutation."""
    kind = _registry_file_kind(paths.registry_path)
    if state.content is None:
        if kind is PathKind.REGULAR_FILE:
            try:
                paths.registry_path.unlink()
            except OSError as exc:
                raise _error(f"cannot restore repository registry: {exc}") from exc
        return
    try:
        atomic_replace_bytes(paths.registry_path, state.content)
    except FileSystemOperationError as exc:
        raise _error(f"cannot restore repository registry: {exc.cause}") from exc
