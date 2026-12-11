"""Offline binary packaging, generated CLI assets and immutable revisions."""
from hashlib import sha256
import gzip
import shutil
import subprocess
import sys

import pytest
from scripts import debian_package as deb
from scripts.generate_cli_assets import command_tree, completion, manpage
from patchharbor.cli_parser import _build_parser
from tests.bash_support import run_bash
from tests.platform_support import PROJECT_ROOT

pytestmark = pytest.mark.packaging


def test_completion_uses_nested_actual_parser_and_man_contains_full_help():
    parser = _build_parser()
    nodes = command_tree(parser)
    runtime = next(node for node in nodes if node['path'] == ['runtime'])
    assert runtime['commands'] == ['export']
    raw = completion('patchharbor', nodes).decode()
    assert "'runtime|export') path='runtime export'" in raw
    page = gzip.decompress(manpage('patchharbor', nodes, {})).decode()
    assert 'runtime export' in page and '--output-dir' in page
    assert '\x1b' not in page
    command = raw + '\nCOMP_WORDS=(patchharbor runtime ""); COMP_CWORD=2; _patchharbor\nprintf "%s\\n" "${COMPREPLY[@]}"\n'
    assert 'export' in run_bash(command.encode('utf-8')).splitlines()


def test_actual_wheel_to_deb_is_repeatable_complete_and_not_autostarted(installed_reference_producer, tmp_path):
    # PEP 517 build backends initialize process-global state. Run the entire
    # real package proof in a fresh interpreter, as with the other build probes.
    wheel = next((installed_reference_producer.parent / 'dist').glob('*.whl'))
    program = """
import sys
from pathlib import Path
root = Path(sys.argv[1])
sys.path[:0] = [str(root), str(root / 'src')]
from tests.test_debian_package import _assert_complete_debian_package
_assert_complete_debian_package(Path(sys.argv[2]), Path(sys.argv[3]))
"""
    child = subprocess.run([sys.executable, '-I', '-B', '-c', program,
                            str(PROJECT_ROOT), str(wheel), str(tmp_path)],
                           cwd=tmp_path, capture_output=True, text=True, timeout=300)
    assert child.returncode == 0, child.stdout + child.stderr


def _assert_complete_debian_package(wheel, tmp_path):
    version, _ = deb.wheel_files(wheel)
    path = deb.build_deb(wheel, tmp_path)
    raw = path.read_bytes()
    facts = deb.verify_deb(path, wheel, version)
    assert facts['sha256'] == sha256(raw).hexdigest()
    assert deb.build_deb(wheel, tmp_path).read_bytes() == raw
    fields, files = deb.read_deb(path)
    assert fields['Depends'] == 'python3 (>= 3.10), git'
    assert files['usr/bin/patchharbor-watcher'][1] == 0o755
    assert files['usr/lib/python3/dist-packages/patchharbor/api.py'][0]
    assert files['usr/share/doc/patchharbor/copyright'][0]
    assert not any('systemd/' in name or name.startswith(('home/', 'etc/', 'var/')) for name in files)
    if shutil.which('dpkg-deb'):
        result = subprocess.run(['dpkg-deb', '--field', str(path), 'Version'], check=True,
                                capture_output=True, text=True)
        assert result.stdout.strip() == version + '-1'
        root = tmp_path / 'unpacked'
        subprocess.run(['dpkg-deb', '--extract', str(path), str(root)], check=True)
        assert (root / 'usr/bin/patchharbor').read_bytes() == files['usr/bin/patchharbor'][0]
    if shutil.which('dpkg'):
        # Use a private package database and installation root, never the host's.
        # Unlike tar extraction, real dpkg refuses missing directory entries.
        root = tmp_path / 'dpkg-root'
        admin = root / 'var/lib/dpkg'
        admin.mkdir(parents=True)
        (admin / 'status').touch()
        # Reproduce minimal Ubuntu's exclusion, then explicitly request every
        # file for this isolated package proof, irrespective of host defaults.
        unpack = subprocess.run(['dpkg', '--force-not-root', '--root=' + str(root),
                                 '--admindir=' + str(admin), '--log=' + str(tmp_path / 'dpkg.log'),
                                 '--path-exclude=/usr/share/man/*', '--path-include=/*',
                                 '--unpack', str(path)], capture_output=True, text=True)
        assert unpack.returncode == 0, unpack.stdout + unpack.stderr
        for name, (expected, _) in files.items():
            assert (root / name).read_bytes() == expected
    second = deb.build_deb(wheel, tmp_path, 2)
    assert second != path and deb.read_deb(second)[1] == files
    assert path.read_bytes() == raw
    path.write_bytes(b'conflicting package')
    with pytest.raises(ValueError, match='different bytes'):
        deb.build_deb(wheel, tmp_path)


@pytest.mark.parametrize('revision', [0, -1, True, '2', 1.5])
def test_invalid_revision_rejected(revision):
    with pytest.raises(ValueError):
        deb.deb_name('2.0.5', revision)


def test_product_version_and_packaging_revision_have_distinct_release_identities():
    assert deb.release_tag('2.0.5') == 'v2.0.5'
    assert deb.release_tag('2.0.5', 2) == 'v2.0.5-deb.2'
    assert deb.deb_name('2.0.5', 2) == 'patchharbor_2.0.5-2_amd64.deb'


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'x/../../y', 'x\\y', 'x//y'])
def test_package_paths_cannot_escape_installation(name):
    with pytest.raises(ValueError):
        deb._safe_name(name)
