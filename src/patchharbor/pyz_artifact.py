"""Request-owned, installation-free capture of the loaded PYZ producer profile."""
from __future__ import annotations


from dataclasses import dataclass
from io import BytesIO
from threading import Lock
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from patchharbor.bundle_limits import bundle_read_size, exceeds_bundle_limit
from patchharbor import __version__, _pyz_resource_id
from patchharbor.platform.filesystem import (
    FileChangedDuringRead, FileReadLimitExceeded, UnsupportedFileTypeError,
    PathKind, path_kind,
)
from patchharbor.resource_policy import DEFAULT_RESOURCE_POLICY
from patchharbor.runtime_pyz import (
    CHAT_PATH, DOC_PATH, LICENSE_PATH, BOOTSTRAP_PATH, CHAT_OUTPUT_PATH, RECIPE_PATH, MAX_RECIPE_BYTES,
    MAX_PYZ_BYTES, MAX_CONTENT_BYTES, PyzRecipe, RuntimeDataError, RuntimeLimitError,
    build_pyz_bytes, parse_recipe, producer_id, read_pyz, sha256,
)
from patchharbor.runtime_sources import ZipResources, own_resources
from patchharbor.runtime_zip import preflight_zip_directory


def own_pyz_profile_present() -> bool:
    """A missing loaded identity cannot silently select a source fallback.

    Clean source trees have no prepared PYZ recipe.
    ZIP execution is always explicit and must satisfy its selected profile.
    """
    if _pyz_resource_id is not None:
        return True
    source = own_resources()
    return (isinstance(source, ZipResources)
            or path_kind(source.root / RECIPE_PATH) is not PathKind.MISSING)


@dataclass(frozen=True, slots=True)
class PyzArtifact:
    recipe: PyzRecipe
    pyz_bytes: bytes
    pyz_sha256: str
    chat_template: bytes
    api_documentation: bytes
    license: bytes
    bootstrap: bytes
    chat_output: bytes


@dataclass(frozen=True, slots=True)
class PyzProvision:
    status: str
    reason: str | None
    artifact: PyzArtifact | None


class PyzProvider:
    """Capture once; neither build nor cache nor extract while handling a request."""

    def __init__(self) -> None:
        self._producer_id = _pyz_resource_id
        self._lock = Lock()
        self._provision: PyzProvision | None = None

    def capture(self) -> PyzProvision:
        with self._lock:
            if self._provision is None:
                self._provision = self._capture()
            return self._provision

    def capture_required_template(self) -> bytes:
        """Keep a verified mandatory template when an optional artifact cannot form.

        This narrower fallback checks only this loaded producer's pinned recipe
        and template entry. It never claims a complete runtime or Result proof.
        """
        return self._capture_required_resource(CHAT_PATH)

    def capture_required_bootstrap(self) -> bytes:
        """Pin the helper as data; importing it is never a capture side effect."""
        return self._capture_required_resource(BOOTSTRAP_PATH)

    def capture_required_chat_output(self) -> bytes:
        """Capture the pinned standalone renderer without executing it."""
        return self._capture_required_resource(CHAT_OUTPUT_PATH)

    def _capture_required_resource(self, name: str) -> bytes:
        provision = self.capture()
        if provision.artifact is not None:
            raw = {CHAT_PATH: provision.artifact.chat_template,
                   BOOTSTRAP_PATH: provision.artifact.bootstrap,
                   CHAT_OUTPUT_PATH: provision.artifact.chat_output}[name]
            if raw is None:
                raise RuntimeDataError('required helper missing from own producer')
            return raw
        if self._producer_id is None:
            raise RuntimeDataError('no prepared PYZ template identity')
        source = own_resources()
        try:
            if isinstance(source, ZipResources):
                raw = source.capture(MAX_PYZ_BYTES)
                try:
                    preflight_zip_directory(raw, DEFAULT_RESOURCE_POLICY)
                except ValueError as exc:
                    raise RuntimeDataError("invalid own ZIP directory") from exc
                with ZipFile(BytesIO(raw)) as archive:
                    infos = archive.infolist()
                    if len({info.filename for info in infos}) != len(infos):
                        raise RuntimeDataError('ambiguous own ZIP template inventory')
                    def read(member, maximum):
                        info = archive.getinfo(member)
                        if (info.filename != info.orig_filename or info.is_dir()
                                or exceeds_bundle_limit(info.file_size, maximum) or info.compress_type != ZIP_STORED
                                or info.file_size != info.compress_size or info.flag_bits
                                or info.external_attr != 0o100644 << 16):
                            raise RuntimeDataError('invalid own ZIP template resource')
                        with archive.open(info) as stream:
                            data = stream.read(bundle_read_size(maximum))
                        if len(data) != info.file_size or exceeds_bundle_limit(len(data), maximum):
                            raise RuntimeDataError('own ZIP template size mismatch')
                        return data
                    return self._checked_template(read, name)
            return self._checked_template(source.read, name)
        except FileReadLimitExceeded as exc:
            raise RuntimeLimitError('own required PYZ resource exceeds read budget') from exc
        except (BadZipFile, KeyError) as exc:
            raise RuntimeDataError('cannot verify own required PYZ template') from exc

    def _checked_template(self, read, name=CHAT_PATH) -> bytes:
        recipe = parse_recipe(read(RECIPE_PATH, MAX_RECIPE_BYTES))
        if recipe.version != __version__ or producer_id(recipe) != self._producer_id:
            raise RuntimeDataError('required template belongs to another producer')
        entry = next((item for item in recipe.entries if item.path == name), None)
        if entry is None:
            raise RuntimeDataError('required helper missing from pinned recipe')
        if not (0 < entry.size and not exceeds_bundle_limit(entry.size, 128 * 1024)):
            raise RuntimeLimitError('required template exceeds document budget')
        raw = read(entry.source, entry.size)
        if len(raw) != entry.size or sha256(raw) != entry.sha256:
            raise RuntimeDataError('required template differs from pinned recipe')
        return raw

    def _capture(self) -> PyzProvision:
        if self._producer_id is None:
            return PyzProvision('unavailable', 'source_not_prepared', None)
        try:
            source = own_resources()
            if isinstance(source, ZipResources):
                raw = source.capture(MAX_PYZ_BYTES)
                recipe = read_pyz(raw, policy=DEFAULT_RESOURCE_POLICY,
                                  remaining_bytes=MAX_CONTENT_BYTES)
            else:
                recipe = parse_recipe(source.read(RECIPE_PATH, MAX_RECIPE_BYTES))
                raw = None
            if recipe.version != __version__:
                raise RuntimeDataError('producer version and PYZ recipe differ')
            if producer_id(recipe) != self._producer_id:
                return PyzProvision('unavailable', 'source_changed', None)
            if raw is None:
                raw = build_pyz_bytes(recipe, source.read)
            # At this point both input forms have passed the complete same data
            # profile. Read the exact documents from these pinned canonical bytes.
            with ZipFile(BytesIO(raw)) as archive:
                documents = tuple(archive.read(name) for name in (CHAT_PATH, DOC_PATH, LICENSE_PATH))
                bootstrap = archive.read(BOOTSTRAP_PATH)
                chat_output = archive.read(CHAT_OUTPUT_PATH)
            return PyzProvision('embedded', None,
                                PyzArtifact(recipe, raw, sha256(raw), *documents, bootstrap, chat_output))
        except FileNotFoundError:
            return PyzProvision('unavailable', 'resources_missing', None)
        except (RuntimeLimitError, FileReadLimitExceeded):
            return PyzProvision('unavailable', 'resource_limit', None)
        except (OSError, RuntimeDataError, FileChangedDuringRead, UnsupportedFileTypeError):
            return PyzProvision('unavailable', 'resources_invalid', None)
