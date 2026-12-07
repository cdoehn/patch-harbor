"""Shared runtime installation fixtures and behavior probes."""
from __future__ import annotations

import os
from importlib.metadata import distribution
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from packaging.version import Version

from scripts.build_release import _copy_release_inputs


def seed_pipx_shared_environment(root: Path, workspace: Path, environment: dict[str, str]) -> None:
    """Install the declared test runner's pip into an isolated, offline pipx seed.

    CPython's bundled ensurepip can be older than pipx's required pip. Repack
    only the installed development dependency with wheel's RECORD generator;
    the installation under test still has no index or inherited site packages.
    """
    dependency = distribution('pip')
    assert Version(dependency.version) >= Version('26.2.2'), 'install the declared development dependencies'
    files = list(dependency.files or ())
    metadata_dirs = {p.parts[0] for p in files
                     if p.name == 'WHEEL' and p.parts[0].startswith('pip-')
                     and p.parts[0].endswith('.dist-info')}
    assert len(metadata_dirs) == 1, 'pip must come from an installed wheel'
    metadata_dir = metadata_dirs.pop()
    unpacked = workspace / 'pip-wheel-input'
    wheels = workspace / 'wheels'
    unpacked.mkdir(parents=True)
    wheels.mkdir()
    for member in files:
        if member.parts[0] not in {'pip', metadata_dir}:
            continue
        if '__pycache__' in member.parts or member.suffix in {'.pyc', '.pyo'}:
            continue
        if member.parts[0] == metadata_dir and member.name in {'RECORD', 'INSTALLER', 'REQUESTED', 'direct_url.json'}:
            continue
        target = unpacked.joinpath(*member.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(dependency.locate_file(member), target)
    assert (unpacked / 'pip/__init__.py').is_file()
    assert (unpacked / metadata_dir / 'entry_points.txt').is_file()
    _run([sys.executable, '-m', 'wheel', 'pack', str(unpacked), '--dest-dir', str(wheels)],
         workspace, environment)
    candidates = list(wheels.glob('pip-*.whl'))
    assert len(candidates) == 1
    python = _venv(root, workspace, environment)
    _run([sys.executable, '-m', 'pip', '--python', str(python), 'install',
          '--no-index', '--no-deps', '--no-cache-dir', '--no-compile', str(candidates[0])],
         workspace, environment)
    observed = _run([str(python), '-I', '-c', 'import pip; print(pip.__version__)'],
                    workspace, environment)
    assert observed.strip() == dependency.version


@pytest.fixture(scope='module')
def installed_producer(tmp_path_factory):
    root=tmp_path_factory.mktemp('pyz-writer-installation')
    source=root/'source';source.mkdir();outside=root/'outside';outside.mkdir()
    _copy_release_inputs(source)
    environment={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME')}
    environment.update(PIP_NO_INDEX='1',PIP_DISABLE_PIP_VERSION_CHECK='1',PIP_CONFIG_FILE=os.devnull)
    output=root/'dist'
    _run([sys.executable,'-m','build','--wheel','--no-isolation','--outdir',str(output)],source,environment)
    python=_venv(root/'venv',outside,environment)
    _run([sys.executable,'-m','pip','--python',str(python),'install','--no-index','--no-deps',
          '--no-cache-dir','--no-compile',str(next(output.glob('*.whl')))],outside,environment)
    shutil.rmtree(source);shutil.rmtree(output)
    return python


def _run(command, cwd, environment):
    # Keep temporary installers private even when the caller uses a shared-workspace
    # umask. Setting it on the child leaves the parallel test runner unaffected.
    result = subprocess.run(command, cwd=cwd, env=environment, capture_output=True, text=True, timeout=300,
                            umask=0o077 if os.name == 'posix' else -1)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def _venv(root, cwd, environment):
    _run([sys.executable, "-m", "venv", "--without-pip", str(root)], cwd, environment)
    return root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
