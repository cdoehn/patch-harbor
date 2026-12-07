"""Producer-bound ZIP/directory resources, immutable requests and real imports."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Barrier
from zipfile import ZipFile

import pytest

from patchharbor import pyz_artifact as provider_module, runtime_pyz as pyz
from patchharbor.pyz_artifact import PyzProvider
from tests.pack_support import request_files
from tests.runtime_pyz_support import inputs, prepared
from tests.runtime_pyz_support import provider_for


@pytest.mark.parametrize('kind', ['directory', 'zip'])
def test_resource_forms_materialize_identical_canonical_bytes_and_documents(monkeypatch, tmp_path, kind):
    provider, source, recipe, archive = provider_for(monkeypatch, tmp_path, kind=kind)
    result = provider.capture()
    assert result.status == 'embedded' and result.reason is None
    artifact = result.artifact
    assert artifact.recipe == recipe and artifact.pyz_bytes == archive
    assert artifact.pyz_sha256 == hashlib.sha256(archive).hexdigest()
    expected = inputs()
    assert artifact.chat_template == expected[pyz.CHAT_PATH]
    assert artifact.api_documentation == expected[pyz.DOC_PATH]
    assert artifact.license == expected[pyz.LICENSE_PATH]
    assert provider.capture() is result
    with pytest.raises(FrozenInstanceError): artifact.pyz_sha256 = 'forged'


@pytest.mark.parametrize('kind', ['directory', 'zip'])
def test_pinned_request_survives_update_but_old_producer_rejects_same_version_replacement(
    monkeypatch, tmp_path, kind,
):
    provider, source, old, archive = provider_for(monkeypatch, tmp_path, kind=kind)
    pinned = provider.capture(); pending = PyzProvider()
    changed = inputs(); changed[pyz.DOC_PATH] += b'updated producer data\n'
    recipe, payloads, new_archive = prepared(changed)
    if kind == 'zip': source.archive.write_bytes(new_archive)
    else:
        for name, raw in {**payloads, pyz.RECIPE_PATH: recipe.data}.items():
            if name != '__main__.py': (source.root/name).write_bytes(raw)
    assert provider.capture() is pinned and pinned.artifact.pyz_bytes == archive
    assert pending.capture().reason == 'source_changed'
    assert pending.capture().artifact is None
    monkeypatch.setattr(provider_module, '_pyz_resource_id', pyz.producer_id(recipe))
    assert PyzProvider().capture().artifact.pyz_bytes == new_archive
    assert recipe.version == old.version and recipe.content_id != old.content_id


@pytest.mark.parametrize('kind', ['directory', 'zip'])
def test_request_capture_is_once_even_with_concurrent_callers(monkeypatch, tmp_path, kind):
    provider, _, _, _ = provider_for(monkeypatch, tmp_path, kind=kind)
    original, calls = provider._capture, []
    def counted(): calls.append(1); return original()
    monkeypatch.setattr(provider, '_capture', counted)
    barrier = Barrier(4)
    def run(_): barrier.wait(timeout=30); return provider.capture()
    with ThreadPoolExecutor(4) as pool: results = list(pool.map(run, range(4)))
    assert len(calls) == 1 and all(result is results[0] for result in results)
    assert results[0].status == 'embedded'


@pytest.mark.parametrize('fault,reason', [
    ('missing', 'resources_missing'), ('recipe', 'resources_invalid'),
    ('code', 'resources_invalid'), ('identity', 'resources_invalid'),
    ('limit', 'resource_limit'), ('link', 'resources_invalid'),
])
def test_invalid_own_directory_resources_never_trigger_foreign_fallback(monkeypatch, tmp_path, fault, reason):
    provider, source, _, _ = provider_for(monkeypatch, tmp_path)
    recipe = source.root/pyz.RECIPE_PATH
    if fault == 'missing': recipe.unlink()
    elif fault == 'recipe': recipe.write_bytes(b'{}')
    elif fault == 'limit': recipe.write_bytes(b' ' * (pyz.MAX_RECIPE_BYTES+1))
    else:
        target = source.root/(pyz.IDENTITY_PATH if fault == 'identity' else 'patchharbor/api.py')
        if fault == 'link':
            backup = tmp_path/'foreign.py'; backup.write_bytes(target.read_bytes()); target.unlink()
            try: target.symlink_to(backup)
            except OSError: pytest.skip('symlink creation unavailable')
        else: target.write_bytes(b'changed resource\n')
    result = provider.capture()
    assert result.reason == reason and result.artifact is None


@pytest.mark.parametrize('fault,reason', [
    ('missing', 'resources_missing'), ('corrupt', 'resources_invalid'),
    ('suffix', 'resources_invalid'), ('limit', 'resource_limit'),
])
def test_invalid_executing_archive_has_no_directory_fallback(monkeypatch, tmp_path, fault, reason):
    provider, source, _, archive = provider_for(monkeypatch, tmp_path, kind='zip')
    if fault == 'missing': source.archive.unlink()
    elif fault == 'corrupt': source.archive.write_bytes(b'not a ZIP')
    elif fault == 'suffix': source.archive.write_bytes(archive+b'trailing')
    else: source.archive.write_bytes(b'x' * (pyz.MAX_PYZ_BYTES+1))
    assert provider.capture().reason == reason and provider.capture().artifact is None


def test_unprepared_source_does_not_scan_build_cache_or_other_installation(monkeypatch):
    monkeypatch.setattr(provider_module, '_pyz_resource_id', None)
    monkeypatch.setattr(provider_module, 'own_resources', lambda: pytest.fail('unprepared provider read resources'))
    assert PyzProvider().capture().reason == 'source_not_prepared'


@pytest.mark.parametrize('fault', [RuntimeError('bug'), ValueError('bug'), KeyboardInterrupt(), SystemExit(9)])
def test_programming_errors_and_cancellation_propagate_and_release_lock(monkeypatch, tmp_path, fault):
    provider, source, _, _ = provider_for(monkeypatch, tmp_path)
    def broken(): raise fault
    monkeypatch.setattr(provider_module, 'own_resources', broken)
    with pytest.raises(type(fault)): provider.capture()
    monkeypatch.setattr(provider_module, 'own_resources', lambda: source)
    assert provider.capture().status == 'embedded'


@pytest.mark.parametrize('kind', ['directory', 'zip'])
def test_capture_performs_no_writes_external_processes_or_network(monkeypatch, tmp_path, kind):
    import socket
    provider, _, _, _ = provider_for(monkeypatch, tmp_path, kind=kind)
    original = os.open
    def readonly(path, flags, *args, **kwargs):
        assert not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        return original(path, flags, *args, **kwargs)
    def forbidden(*args, **kwargs): pytest.fail('provider attempted external work')
    monkeypatch.setattr(os, 'open', readonly)
    monkeypatch.setattr(subprocess, 'run', forbidden)
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    monkeypatch.setattr(socket, 'socket', forbidden)
    assert provider.capture().status == 'embedded'


@pytest.mark.packaging
@pytest.mark.parametrize('kind', ['directory', 'pyz'])
def test_real_built_producer_uses_only_own_resources_for_pack_from_readonly_runtime(
    tmp_path, installed_reference_producer, request_files, kind,
):
    from tests.runtime_permissions import readonly_tree
    installed = tmp_path/'installed'; shutil.copytree(installed_reference_producer, installed)
    recipe = pyz.parse_recipe((installed/pyz.RECIPE_PATH).read_bytes())
    archive = pyz.build_pyz_bytes(recipe, lambda name, size: (installed/name).read_bytes())
    path = installed/recipe.pyz_name; path.write_bytes(archive)
    runtime = installed if kind == 'directory' else path
    outside = tmp_path/'outside'; outside.mkdir()
    (outside/'patchharbor.py').write_text('raise AssertionError("CWD import")\n')
    (outside/'CHAT_INSTRUCTIONS.md').write_bytes(b'foreign template\n')
    script = '''
import hashlib, json, os, socket, subprocess, sys
from pathlib import Path
from zipfile import ZipFile
root = Path(sys.argv[1]); sys.path.insert(0, str(root))
import patchharbor
from patchharbor import api
from patchharbor.chat_instructions import load_chat_template
from patchharbor.pyz_artifact import PyzProvider
from patchharbor.task_pack import capture_pack_template
assert str(patchharbor.__file__).startswith(str(root) + os.sep)
assert patchharbor._pyz_resource_id is not None
def forbidden(*a, **k): raise AssertionError('runtime attempted external work')
socket.socket = subprocess.run = subprocess.Popen = forbidden
os.environ['PATH'] = ''
provider = PyzProvider(); pinned = provider.capture()
assert pinned.status == 'embedded', pinned
artifact = pinned.artifact
assert artifact.pyz_sha256 == sys.argv[5]
assert artifact.chat_template.decode() == capture_pack_template()
normalized_template = artifact.chat_template.decode().replace('\\r\\n', '\\n').replace('\\r', '\\n')
assert normalized_template == load_chat_template()
assert artifact.api_documentation and artifact.license
result = api.pack_task(sys.argv[2], reference_bundle=sys.argv[3], entrypoint='run.sh',
                        output_directory=sys.argv[4])
assert result.validation.binding_matches
assert api.inspect_task(result.path).package_sha256 == result.package_sha256
assert api.validate_task(result.path, reference_bundle=sys.argv[3]).binding_matches
assert provider.capture() is pinned
assert 'patchharbor_watcher' not in sys.modules
with ZipFile(result.path) as package:
    assert package.read('PATCHHARBOR_META/CHAT_INSTRUCTIONS.md').endswith(normalized_template.encode('utf-8'))
print(json.dumps({'path': str(result.path), 'sha256': result.package_sha256}))
'''
    env = {k:v for k,v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
    with readonly_tree(installed, owner=tmp_path, environment=env):
        child = subprocess.run([sys.executable, '-I', '-S', '-B', '-c', script, str(runtime),
                                *(str(path) for path in request_files), hashlib.sha256(archive).hexdigest()],
                               cwd=outside, env=env, text=True, capture_output=True, timeout=90)
    assert child.returncode == 0, child.stdout+child.stderr
    evidence = json.loads(child.stdout)
    assert hashlib.sha256(Path(evidence['path']).read_bytes()).hexdigest() == evidence['sha256']


def test_template_rejects_linked_resource_directory(tmp_path, monkeypatch):
    from patchharbor import chat_instructions
    from patchharbor.errors import PatchHarborError
    foreign = tmp_path/'foreign'; foreign.mkdir()
    (foreign/'CHAT_INSTRUCTIONS.md').write_bytes(b'foreign template')
    linked = tmp_path/'linked'
    try: linked.symlink_to(foreign, target_is_directory=True)
    except OSError: pytest.skip('symlink creation unavailable')
    monkeypatch.setattr(chat_instructions, '_template_path', lambda: linked/'CHAT_INSTRUCTIONS.md')
    with pytest.raises(PatchHarborError): chat_instructions.load_chat_template()


@pytest.mark.parametrize('kind', ['directory', 'zip'])
def test_missing_loaded_pyz_identity_cannot_select_the_legacy_pack_provider(monkeypatch, tmp_path, kind):
    from patchharbor import task_pack
    from patchharbor.errors import FailureReason, PatchHarborError
    provider_for(monkeypatch, tmp_path, kind=kind)
    monkeypatch.setattr(provider_module, '_pyz_resource_id', None)
    def forbidden(): pytest.fail('defective own PYZ silently selected legacy runtime')
    monkeypatch.setattr(task_pack, 'read_stable_regular_file_bounded', forbidden)
    with pytest.raises(PatchHarborError) as caught: task_pack.capture_pack_template()
    assert caught.value.reason is FailureReason.PAYLOAD_PREPARATION_ERROR


@pytest.mark.parametrize('kind', ['directory', 'zip'])
def test_helper_is_pinned_and_never_executed(monkeypatch, tmp_path, kind):
    payloads = inputs()
    helper = b'raise AssertionError("helper must remain passive")\n'
    payloads[pyz.BOOTSTRAP_PATH] = helper
    provider, source, _, _ = provider_for(monkeypatch, tmp_path, kind=kind, payloads=payloads)
    assert provider.capture_required_bootstrap() == helper
    (source.archive if kind == 'zip' else source.root / pyz.BOOTSTRAP_PATH).unlink()
    assert provider.capture_required_bootstrap() == helper
    assert provider.capture().artifact.bootstrap == helper


def test_current_pyz_requires_the_separate_helper():
    payloads = inputs()
    payloads.pop(pyz.BOOTSTRAP_PATH)
    with pytest.raises(pyz.RuntimeDataError, match='incomplete PYZ inventory'):
        prepared(payloads)


@pytest.mark.parametrize('kind,replacement', [
    ('directory', b'# foreign helper\n'),
    ('directory', b'# bad helper\n'),
    ('zip', None),
])
def test_runtime_failure_still_requires_helper_from_pinned_producer(monkeypatch, tmp_path, kind, replacement):
    payloads = inputs()
    helper = b'# own helper\n'
    payloads[pyz.BOOTSTRAP_PATH] = helper
    provider, source, _, _ = provider_for(monkeypatch, tmp_path, kind=kind, payloads=payloads)
    # Corrupt only optional API documentation before capturing the provider.
    if kind == 'directory':
        (source.root / pyz.DOC_PATH).unlink()
    else:
        raw = bytearray(source.archive.read_bytes())
        with ZipFile(BytesIO(raw)) as archive:
            info = archive.getinfo(pyz.DOC_PATH)
            offset = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
        raw[offset] ^= 1
        source.archive.write_bytes(raw)
    assert provider.capture().artifact is None
    assert provider.capture_required_bootstrap() == helper
    if kind == 'directory':
        (source.root / pyz.BOOTSTRAP_PATH).write_bytes(replacement)
    else:
        source.archive.unlink()
    with pytest.raises((OSError, pyz.RuntimeDataError)):
        provider.capture_required_bootstrap()


@pytest.mark.parametrize('location', ['present', 'missing', 'docs', 'development', 'templates'])
def test_source_templates_use_own_development_directory_without_fallback(tmp_path, monkeypatch, location):
    from patchharbor import chat_instructions, runtime_sources, task_pack
    from patchharbor.errors import FailureReason, PatchHarborError

    source = tmp_path / 'producer'
    package = source / 'src/patchharbor'
    package.mkdir(parents=True)
    template = source / 'docs/development/templates/CHAT_INSTRUCTIONS.md'
    template.parent.mkdir(parents=True)
    expected = b'Canonical producer template.\n'
    template.write_bytes(expected)
    (source / 'CHAT_INSTRUCTIONS.md').write_bytes(b'Obsolete root lookalike.\n')
    outside = tmp_path / 'target'
    foreign = outside / 'docs/development/templates/CHAT_INSTRUCTIONS.md'
    foreign.parent.mkdir(parents=True)
    foreign.write_bytes(b'Foreign target template.\n')
    (outside / 'CHAT_INSTRUCTIONS.md').write_bytes(b'Foreign root template.\n')
    monkeypatch.chdir(outside)
    monkeypatch.setattr(provider_module, '_pyz_resource_id', None)
    monkeypatch.setattr(task_pack, '__file__', str(package / 'task_pack.py'))
    monkeypatch.setattr(chat_instructions, '__file__', str(package / 'chat_instructions.py'))
    # Installed-wheel runs also have a prepared recipe in their real package.
    # Bind resource discovery to the same simulated source as the consumers.
    monkeypatch.setattr(runtime_sources, '__file__', str(package / 'runtime_sources.py'))
    assert not provider_module.own_pyz_profile_present()

    if location == 'missing':
        template.unlink()
    elif location != 'present':
        relative = {'docs': 'docs', 'development': 'docs/development',
                    'templates': 'docs/development/templates'}[location]
        directory = source / relative
        moved = tmp_path / 'detached'
        directory.rename(moved)
        try:
            directory.symlink_to(moved, target_is_directory=True)
        except OSError:
            pytest.skip('directory symlink creation unavailable')

    if location == 'present':
        assert task_pack.capture_pack_template().encode('utf-8') == expected
        assert chat_instructions.load_chat_template().encode('utf-8') == expected
    else:
        with pytest.raises(PatchHarborError) as caught:
            task_pack.capture_pack_template()
        assert caught.value.reason is FailureReason.PAYLOAD_PREPARATION_ERROR
        with pytest.raises(PatchHarborError):
            chat_instructions.load_chat_template()
