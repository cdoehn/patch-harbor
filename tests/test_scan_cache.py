"""SQLite reuse preserves full content reads, native admission and replay evidence."""
from contextlib import closing
from hashlib import sha256
import json
import os
import sqlite3

import pytest

from patchharbor.errors import PatchHarborError

from patchharbor import exchange, scan_cache
from patchharbor.bundle_limits import bundle_size_scope
from patchharbor.resource_policy import DEFAULT_RESOURCE_POLICY, ResourcePolicy
from patchharbor.user_paths import registration_user_paths
from tests.registration_support import set_isolated_user_environment
from tests.exchange_support import _write_package


@pytest.fixture
def world(tmp_path, monkeypatch):
    set_isolated_user_environment(monkeypatch, tmp_path / 'user')
    paths = registration_user_paths()
    directory = tmp_path / 'exchange'
    directory.mkdir()
    task = directory / 'task.zip'
    _write_package(task, {'repo_id': 'a3f9c2e1-7b4d-4a91-9d2e-5c6f8a1b2c3d',
                        'base_commit': 'f4e9c2a7b8c9d01234567890abcdef1234567890',
                        'state_fingerprint': 'a1b2c3d4e5f67890'})
    return paths, directory, task


def test_second_scan_hashes_again_but_reuses_sqlite_facts(world, monkeypatch):
    paths, directory, task = world
    first, = exchange.scan_exchange_directory(directory, paths=paths)
    observed = []
    native_read = exchange._read_exchange_file
    def read(*args, **kwargs):
        observed.append(args[0])
        return native_read(*args, **kwargs)
    monkeypatch.setattr(exchange, '_read_exchange_file', read)
    def forbidden(*args, **kwargs):
        pytest.fail('unchanged current bytes were decompressed again')
    monkeypatch.setattr(exchange, '_classify_content', forbidden)
    second, = exchange.scan_exchange_directory(directory, paths=paths)
    assert observed == [task] and second.identity == first.identity
    assert second.selection == first.selection and second.package is None
    assert second.execute_status is None


def test_native_capture_passes_existing_sha256(world, monkeypatch):
    paths, directory, task = world
    def forbidden(*args, **kwargs):
        pytest.fail('the same captured package was hashed a second time')
    monkeypatch.setattr(exchange, 'sha256', forbidden)
    artifact, = exchange.scan_exchange_directory(directory, paths=paths)
    package = exchange.materialize_exchange_task(artifact, directory=directory)
    assert package.package_sha256 == sha256(task.read_bytes()).hexdigest()


def test_same_size_and_restored_mtime_cannot_reuse_content(world):
    paths, directory, task = world
    first, = exchange.scan_exchange_directory(directory, paths=paths)
    metadata = task.stat()
    original = task.read_bytes()
    task.write_bytes(b'X' * len(original))
    os.utime(task, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
    second, = exchange.scan_exchange_directory(directory, paths=paths)
    assert second.identity != first.identity and second.kind is exchange.ExchangeArtifactKind.OTHER
    with pytest.raises(PatchHarborError, match='changed during automatic discovery'):
        exchange.materialize_exchange_task(first, directory=directory)


def test_cache_is_separate_from_replay_and_survives_new_cache_instance(world):
    paths, directory, task = world
    artifact, = exchange.scan_exchange_directory(directory, paths=paths)
    before = paths.exchange_state_path.read_bytes()
    cache = scan_cache.ScanCache(paths, DEFAULT_RESOURCE_POLICY)
    row = cache.get(artifact.identity.sha256)
    assert row['kind'] == 'task_bundle' and set(row) == {'kind', 'selection'}
    assert not any(key in row for key in ('execute_status', 'attempt_run_id', 'completed_commit'))
    assert paths.exchange_state_path.read_bytes() == before


def test_version_build_policy_and_force_have_distinct_cache_namespaces(world, monkeypatch):
    paths, _, _ = world
    original = scan_cache.namespace(DEFAULT_RESOURCE_POLICY)
    monkeypatch.setattr(scan_cache, '_BUILD', 'another-build')
    assert scan_cache.namespace(DEFAULT_RESOURCE_POLICY) != original
    original = scan_cache.namespace(DEFAULT_RESOURCE_POLICY)
    monkeypatch.setattr(scan_cache.bundle_version, '__version__', '99.0.0')
    assert scan_cache.namespace(DEFAULT_RESOURCE_POLICY) != original
    original = scan_cache.namespace(DEFAULT_RESOURCE_POLICY)
    assert scan_cache.namespace(ResourcePolicy(max_zip_entries=100)) != original
    with bundle_size_scope(True):
        assert scan_cache.namespace(DEFAULT_RESOURCE_POLICY) != original


@pytest.mark.parametrize('fault', ['corrupt_database', 'invalid_document', 'future_schema', 'sqlite_absent'])
def test_cache_failure_falls_back_without_resetting_replay(world, monkeypatch, fault):
    paths, directory, task = world
    first, = exchange.scan_exchange_directory(directory, paths=paths)
    cache = scan_cache.ScanCache(paths, DEFAULT_RESOURCE_POLICY)
    before = paths.exchange_state_path.read_bytes()
    if fault == 'corrupt_database':
        cache.path.write_bytes(b'not a sqlite database')
    elif fault == 'sqlite_absent':
        monkeypatch.setattr(scan_cache, 'sqlite3', None)
    else:
        with closing(sqlite3.connect(cache.path)) as connection, connection:
            if fault == 'future_schema':
                connection.execute('PRAGMA user_version=999')
            else:
                connection.execute('UPDATE facts SET document=?', ('{}',))
    current, = exchange.scan_exchange_directory(directory, paths=paths)
    assert current.identity == first.identity and current.package is not None
    assert paths.exchange_state_path.read_bytes() == before


@pytest.mark.parametrize('fault', ['busy', 'invalid_shape', 'wrong_checksum', 'future_kind', 'deep_json'])
def test_invalid_or_busy_cache_does_not_change_admission(world, monkeypatch, fault):
    paths, directory, task = world
    first, = exchange.scan_exchange_directory(directory, paths=paths)
    cache = scan_cache.ScanCache(paths, DEFAULT_RESOURCE_POLICY)
    connection = sqlite3.connect(cache.path)
    try:
        if fault == 'busy':
            connection.execute('BEGIN EXCLUSIVE')
        else:
            value = {'kind': 'task_bundle', 'selection': None} if fault == 'invalid_shape' else {'kind': 'future', 'selection': None}
            raw = '[' * 1200 + ']' * 1200 if fault == 'deep_json' else json.dumps(value)
            digest = '0' * 64 if fault == 'wrong_checksum' else sha256(raw.encode()).hexdigest()
            connection.execute('UPDATE facts SET document=?,checksum=?', (raw, digest))
            connection.commit()
        current, = exchange.scan_exchange_directory(directory, paths=paths)
        assert current.identity == first.identity and current.selection == first.selection
        assert current.package is not None
    finally:
        connection.close()


def test_same_prepared_build_namespace_reuses_sqlite_across_processes(world, monkeypatch):
    import subprocess
    import sys
    paths, directory, task = world
    monkeypatch.setattr(scan_cache, '_BUILD', 'pyz:' + 'b' * 64)
    first, = exchange.scan_exchange_directory(directory, paths=paths)
    script = """
import json,sys
from patchharbor import scan_cache
from patchharbor.resource_policy import DEFAULT_RESOURCE_POLICY
from patchharbor.user_paths import registration_user_paths
scan_cache._BUILD = 'pyz:' + 'b' * 64
value = scan_cache.ScanCache(registration_user_paths(), DEFAULT_RESOURCE_POLICY).get(sys.argv[1])
print(json.dumps(value))
"""
    result = subprocess.run([sys.executable, '-B', '-c', script, first.identity.sha256],
                            capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)['selection']['repo_id'] == str(first.selection.repo_id)


@pytest.mark.skipif(os.name != 'posix', reason='POSIX mode/link boundary')
@pytest.mark.parametrize('fault', ['database_link', 'sidecar_link', 'public_directory', 'hardlink'])
def test_unsafe_cache_paths_are_not_followed_or_repaired(world, fault):
    paths, directory, task = world
    first, = exchange.scan_exchange_directory(directory, paths=paths)
    cache = scan_cache.ScanCache(paths, DEFAULT_RESOURCE_POLICY)
    external = directory.parent / 'unrelated'
    external.write_bytes(b'keep these bytes')
    if fault == 'database_link':
        cache.path.unlink()
        cache.path.symlink_to(external)
    elif fault == 'sidecar_link':
        cache.path.with_name(cache.path.name + '-journal').symlink_to(external)
    elif fault == 'public_directory':
        cache.root.chmod(0o755)
    else:
        cache.path.unlink()
        os.link(external, cache.path)
    current, = exchange.scan_exchange_directory(directory, paths=paths)
    assert current.identity == first.identity and current.package is not None
    assert external.read_bytes() == b'keep these bytes'
    if fault == 'public_directory':
        assert cache.root.stat().st_mode & 0o777 == 0o755


def test_cache_eviction_does_not_remove_execution_history(world, monkeypatch):
    paths, directory, task = world
    first, = exchange.scan_exchange_directory(directory, paths=paths)
    history = paths.exchange_state_path.read_bytes()
    cache = scan_cache.ScanCache(paths, DEFAULT_RESOURCE_POLICY)
    monkeypatch.setattr(scan_cache, 'MAX_ROWS', 2)
    for value in ('a', 'b', 'c'):
        cache.put(value * 64, {'kind': 'other', 'selection': None})
    assert cache.get('a' * 64) is None and cache.get('c' * 64) is not None
    assert paths.exchange_state_path.read_bytes() == history


def test_interrupt_is_not_hidden_by_cache_fallback(world, monkeypatch):
    paths, _, _ = world
    cache = scan_cache.ScanCache(paths, DEFAULT_RESOURCE_POLICY)
    def interrupted():
        raise KeyboardInterrupt
    monkeypatch.setattr(cache, '_open', interrupted)
    with pytest.raises(KeyboardInterrupt):
        cache.get('a' * 64)


@pytest.mark.parametrize('directory_name', [
    'ordinary', 'cache % # caf\u00e9',
    pytest.param('cache ? mode=memory&cache=shared',
                 marks=pytest.mark.skipif(os.name == 'nt', reason='POSIX filename characters')),
    pytest.param(os.fsdecode(b'cache-\xff') if os.name != 'nt' else 'not-applicable',
                 marks=pytest.mark.skipif(os.name == 'nt', reason='POSIX filesystem byte path')),
])
def test_real_sqlite_preserves_native_paths_without_network_imports(tmp_path, directory_name):
    """Use a fresh interpreter: preloaded urllib/SSL must not hide a regression."""
    import subprocess
    import sys
    from tests.platform_support import PROJECT_ROOT

    state = tmp_path / directory_name
    state.mkdir()
    program = '''
import sys
from pathlib import Path
from types import SimpleNamespace

class DenyNetworkImports:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'urllib', 'http', 'ssl', 'socket'}:
            raise AssertionError('local SQLite imported a network module: ' + fullname)

sys.meta_path.insert(0, DenyNetworkImports())
sys.path.insert(0, sys.argv[1])
from patchharbor import scan_cache
from patchharbor.resource_policy import DEFAULT_RESOURCE_POLICY

root = Path(sys.argv[2]).resolve()
cache = scan_cache.ScanCache(SimpleNamespace(state_directory=root), DEFAULT_RESOURCE_POLICY)
facts = {'kind': 'other', 'selection': None}
cache.put('a' * 64, facts)
assert cache.path.is_file() and cache.get('a' * 64) == facts
assert cache.path.parent.parent == root
assert {path.name for path in cache.root.iterdir()} == {'classifications-v1.sqlite3'}

# Retain existing-file-only opening; query characters in native paths cannot
# change SQLite options or cause an absent file to be created implicitly.
missing = root / 'missing.sqlite3'
try:
    connection = scan_cache.sqlite3.connect(scan_cache._readwrite_database_uri(missing), uri=True)
except scan_cache.sqlite3.OperationalError:
    assert not missing.exists()
else:
    connection.close()
    raise AssertionError('mode=rw unexpectedly created an absent database')
print('cache-roundtrip-and-existing-file-boundary-confirmed')
'''
    completed = subprocess.run(
        [sys.executable, '-I', '-S', '-B', '-c', program,
         str(PROJECT_ROOT / 'src'), str(state)],
        capture_output=True, text=True, timeout=30,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
