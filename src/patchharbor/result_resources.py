"""Pin producer-owned runtime and template bytes before an Execute can mutate them."""
from __future__ import annotations


from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from typing import TYPE_CHECKING
from zipfile import ZipFile

from patchharbor.bundle_limits import exceeds_bundle_limit
from patchharbor import __version__
from patchharbor.chat_instructions import load_chat_template, load_bootstrap, load_chat_output
from patchharbor.errors import PatchHarborError, reference_bundle_error
from patchharbor.json_document import serialize_json_document
from patchharbor.resource_policy import DEFAULT_RESOURCE_POLICY, ResourcePolicy
from patchharbor.result_runtime_metadata import METADATA_PATH, UNAVAILABLE_REASONS
from patchharbor.pyz_artifact import PyzArtifact, PyzProvider, own_pyz_profile_present
from patchharbor import runtime_pyz
from patchharbor.runtime_contract import capabilities_document
from patchharbor.platform.filesystem import FileChangedDuringRead, FileReadLimitExceeded, UnsupportedFileTypeError

if TYPE_CHECKING:
    from patchharbor.bundle_handoff import BundleHandoff
    from patchharbor.repository_bundle_snapshot import RepositoryBundleSnapshot
    from patchharbor.run_report import RunReport


def _descriptor(path: str, raw: bytes) -> dict[str, object]:
    return {"path": path, "size": len(raw), "sha256": sha256(raw).hexdigest()}


@dataclass(frozen=True, slots=True)
class ReferenceRuntimePayload:
    """Immutable bytes; mutable JSON documents are created only at the boundary."""

    status: str
    reason: str | None
    metadata: bytes
    artifact_path: str | None = None
    artifact_bytes: bytes | None = None
    inner_content_bytes: int = 0

    @property
    def reference_format(self) -> int:
        return 5

    def entries(self) -> tuple[tuple[str, bytes], ...]:
        result = ((METADATA_PATH, self.metadata),)
        if self.artifact_path is not None and self.artifact_bytes is not None:
            result += ((self.artifact_path, self.artifact_bytes),)
        return result

    def document(self) -> dict[str, object]:
        descriptor = (None if self.artifact_path is None or self.artifact_bytes is None
                      else _descriptor(self.artifact_path, self.artifact_bytes))
        if descriptor is not None:
            descriptor = {'type':'pyz', **descriptor}
        return {"status":self.status, "reason":self.reason,
                "metadata":_descriptor(METADATA_PATH,self.metadata),
                "artifact":descriptor}

    def unavailable(self, reason: str) -> ReferenceRuntimePayload:
        return runtime_payload(None, reason=reason)

    @property
    def warnings(self) -> tuple[str, ...]:
        return () if self.status == "embedded" else (f"runtime unavailable: {self.reason}",)


def runtime_payload(artifact: PyzArtifact | None, *, reason: str | None = None) -> ReferenceRuntimePayload:
    """Prepare the shared Runtime-3/PYZ payload for State/Result format 5."""
    doc = {
        'marker':'patch-harbor-runtime', 'format_version':3,
        'status':'unavailable', 'reason':reason, 'distribution':'patchharbor',
        'version':__version__, 'requires_python':'>=3.10', 'profile':None,
        'content_id':None, 'content_id_algorithm':None, 'artifact':None,
        'runtime_dependencies':None, 'provenance':None, 'capabilities':None,
    }
    if artifact is None:
        if reason not in UNAVAILABLE_REASONS:
            raise ValueError('unsupported runtime unavailability reason')
        return ReferenceRuntimePayload('unavailable',reason,serialize_json_document(doc).encode())
    recipe = artifact.recipe
    path = 'runtime/' + recipe.pyz_name
    doc.update(status='embedded',reason=None,version=recipe.version,requires_python=recipe.requires_python,
               profile=runtime_pyz.PROFILE,content_id=recipe.content_id,
               content_id_algorithm=runtime_pyz.CONTENT_ALGORITHM,
               artifact=dict(type='pyz',**_descriptor(path,artifact.pyz_bytes)),runtime_dependencies=[],
               provenance=dict(mode='canonical_resources',source_commit=recipe.source_commit,recipe_format_version=1),
               capabilities=capabilities_document())
    with ZipFile(BytesIO(artifact.pyz_bytes)) as archive:
        inner_bytes = sum(info.file_size for info in archive.infolist())
    return ReferenceRuntimePayload('embedded',None,serialize_json_document(doc).encode(),
                                path,artifact.pyz_bytes,inner_bytes)


@dataclass(frozen=True, slots=True)
class PinnedReferenceResources:
    runtime: ReferenceRuntimePayload
    template: str | None
    template_error: str | None = None
    bootstrap: bytes | None = None
    chat_output: bytes | None = None

    def require_bootstrap(self) -> bytes:
        if self.bootstrap is None:
            raise reference_bundle_error(self.template_error or "pinned bootstrap is unavailable")
        return self.bootstrap

    def require_chat_output(self) -> bytes:
        if self.chat_output is None:
            raise reference_bundle_error(self.template_error or "pinned chat renderer is unavailable")
        return self.chat_output

    def require_template(self) -> str:
        if self.template is None:
            raise reference_bundle_error(self.template_error or "pinned chat template is unavailable")
        return self.template


def capture_reference_resources() -> PinnedReferenceResources:
    """Bind runtime/template to the executing producer before request mutation."""
    provider = PyzProvider()
    provision = provider.capture()
    reason = {'resources_missing':'artifact_missing','resources_invalid':'artifact_corrupt'}.get(
        provision.reason,provision.reason)
    runtime = runtime_payload(provision.artifact,reason=reason)
    try:
        if provision.artifact is not None or own_pyz_profile_present():
            template = provider.capture_required_template().decode('utf-8')
            bootstrap = provider.capture_required_bootstrap()
            chat_output = provider.capture_required_chat_output()
        else:
            # A source checkout has no prepared PYZ identity. Its
            # existing anchored mandatory template is still needed for diagnosis.
            template = load_chat_template()
            bootstrap = load_bootstrap()
            chat_output = load_chat_output()
        if not template or template.startswith('\ufeff'):
            raise runtime_pyz.RuntimeDataError('invalid pinned PYZ template')
    except (PatchHarborError, OSError, UnicodeError, runtime_pyz.RuntimeDataError,
            FileChangedDuringRead, FileReadLimitExceeded, UnsupportedFileTypeError) as exc:
        return PinnedReferenceResources(runtime,None,str(exc))
    return PinnedReferenceResources(runtime,template,bootstrap=bootstrap,chat_output=chat_output)


def runtime_fits(
    runtime: ReferenceRuntimePayload, *, manifest: dict[str, object], context_document: dict[str, object],
    handoff: BundleHandoff, run_report: RunReport, snapshot: RepositoryBundleSnapshot,
    execution_log: bytes | None, policy: ResourcePolicy = DEFAULT_RESOURCE_POLICY,
) -> bool:
    """Check the exact outer payload and the shared inner-byte budget before publication."""
    contents = [serialize_json_document(doc).encode("utf-8") for doc in
                (manifest, context_document, run_report.as_run_document())]
    contents.extend(raw for _, raw in handoff.entries())
    contents.extend((snapshot.staged_patch, snapshot.unstaged_patch))
    contents.extend(entry.content for entry in snapshot.base_entries)
    contents.extend(entry.content for entry in snapshot.untracked_entries)
    if execution_log is not None:
        contents.append(execution_log)
    contents.extend(raw for _, raw in runtime.entries())
    return (not exceeds_bundle_limit(len(contents), policy.max_zip_entries)
            and all(not exceeds_bundle_limit(len(raw), policy.max_content_bytes) for raw in contents)
            and not exceeds_bundle_limit(sum(len(raw) for raw in contents) + runtime.inner_content_bytes, policy.max_zip_total_bytes))
