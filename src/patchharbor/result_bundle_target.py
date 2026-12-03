"""Resolve and revalidate the physical target of one reference bundle."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from patchharbor.bundle_names import append_bundle_suffix
from patchharbor.configuration import (
    RepositoryConfigurationPaths,
    load_configuration,
    revalidate_exchange_directory,
)
from patchharbor.configuration_context import configuration_paths_for_id
from patchharbor.errors import (
    PatchHarborError,
    configuration_error,
    reference_bundle_error,
)
from patchharbor.exchange_paths import (
    ExchangePathPolicyError,
    require_exchange_outside_registry,
)
from patchharbor.models import RegistrySnapshot
from patchharbor.platform.filesystem import PathKind, path_kind
from patchharbor.platform.paths import (
    is_physically_within,
    physically_canonicalize,
)


@dataclass(frozen=True, slots=True)
class ReferenceBundleTarget:
    """One physically resolved output directory and final bundle path."""

    directory: Path
    final_path: Path
    uses_exchange_directory: bool
    bundle_suffix: str = ""
    exchange_directory: Path | None = None
    configuration_paths: RepositoryConfigurationPaths | None = None

    def __post_init__(self) -> None:
        if self.final_path.parent != self.directory:
            raise ValueError(
                "reference bundle path must be inside its target directory"
            )


def _require_outside_registered_repositories(
    directory: Path,
    snapshot: RegistrySnapshot,
    *,
    directory_must_exist: bool,
) -> None:
    for mapping in snapshot.repositories:
        if is_physically_within(
            directory,
            mapping.repository_path.value,
            candidate_must_exist=directory_must_exist,
            root_must_exist=False,
        ):
            raise reference_bundle_error(
                "reference bundle directory overlaps a registered repository"
            )


def _require_exchange_allowed(
    directory: Path,
    snapshot: RegistrySnapshot,
    *,
    directory_must_exist: bool,
) -> None:
    try:
        require_exchange_outside_registry(
            directory,
            snapshot,
            exchange_must_exist=directory_must_exist,
        )
    except ExchangePathPolicyError as exc:
        raise configuration_error(str(exc)) from exc


def _require_directory(path: Path) -> None:
    if path_kind(path) is not PathKind.DIRECTORY:
        raise reference_bundle_error("reference bundle path is not a directory")


def _resolve_reference_output_directory(
    requested_directory: Path | None,
    paths: RepositoryConfigurationPaths,
) -> tuple[Path, bool, str, Path | None]:
    # An explicit destination can bypass an unset/unavailable Exchange, never
    # a missing/corrupt configuration document or another repository's settings.
    configuration = load_configuration(paths, validate_directory=False)
    if requested_directory is not None:
        return requested_directory, False, configuration.bundle_suffix, configuration.exchange_directory
    revalidate_exchange_directory(configuration)
    assert configuration.exchange_directory is not None
    return configuration.exchange_directory, True, configuration.bundle_suffix, configuration.exchange_directory


def prepare_reference_bundle_target(
    requested_directory: Path | None,
    snapshot: RegistrySnapshot,
    paths: RepositoryConfigurationPaths,
    *,
    filename: str,
) -> ReferenceBundleTarget:
    """Resolve output using only the target repository's local settings."""
    directory_request, uses_exchange_directory, bundle_suffix, exchange_directory = _resolve_reference_output_directory(
        requested_directory,
        paths,
    )
    try:
        candidate = physically_canonicalize(
            directory_request,
            must_exist=uses_exchange_directory,
        )
        if uses_exchange_directory:
            _require_exchange_allowed(
                candidate,
                snapshot,
                directory_must_exist=True,
            )
        else:
            _require_outside_registered_repositories(
                candidate,
                snapshot,
                directory_must_exist=False,
            )
            candidate.mkdir(parents=True, exist_ok=True)

        directory = physically_canonicalize(candidate, must_exist=True)
        _require_directory(directory)
        if uses_exchange_directory:
            _require_exchange_allowed(
                directory,
                snapshot,
                directory_must_exist=True,
            )
        else:
            _require_outside_registered_repositories(
                directory,
                snapshot,
                directory_must_exist=True,
            )
        return ReferenceBundleTarget(
            directory=directory,
            final_path=directory / append_bundle_suffix(filename, bundle_suffix),
            uses_exchange_directory=uses_exchange_directory,
            bundle_suffix=bundle_suffix,
            exchange_directory=exchange_directory,
            configuration_paths=paths,
        )
    except PatchHarborError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise reference_bundle_error(
            "cannot create the reference bundle directory"
        ) from exc


def revalidate_reference_bundle_target(
    target: ReferenceBundleTarget,
    snapshot: RegistrySnapshot,
) -> None:
    """Reject a target whose physical directory or configuration changed."""
    try:
        paths = target.configuration_paths
        if paths is None or configuration_paths_for_id(paths.repo_id, snapshot) != paths:
            raise configuration_error("reference bundle target has no valid repository configuration binding")
        current = physically_canonicalize(target.directory, must_exist=True)
        if current != target.directory:
            raise reference_bundle_error(
                "reference bundle directory changed after validation"
            )
        _require_directory(current)

        if target.uses_exchange_directory:
            configuration = revalidate_exchange_directory(
                load_configuration(paths)
            )
            if configuration.exchange_directory != current:
                raise configuration_error(
                    "exchange directory changed during reference bundle preparation"
                )
            if configuration.bundle_suffix != target.bundle_suffix:
                raise configuration_error(
                    "bundle suffix changed during reference bundle preparation"
                )
            _require_exchange_allowed(
                current,
                snapshot,
                directory_must_exist=True,
            )
        else:
            configuration = load_configuration(paths, validate_directory=False)
            suffix = configuration.bundle_suffix
            exchange = configuration.exchange_directory
            if suffix != target.bundle_suffix:
                raise configuration_error(
                    "bundle suffix changed during reference bundle preparation"
                )
            if exchange != target.exchange_directory:
                raise configuration_error(
                    "exchange directory changed during reference bundle preparation"
                )
            _require_outside_registered_repositories(
                current,
                snapshot,
                directory_must_exist=True,
            )

        if target.final_path.parent != current:
            raise reference_bundle_error("reference bundle destination changed")
    except PatchHarborError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise reference_bundle_error(
            "cannot revalidate the reference bundle directory"
        ) from exc
