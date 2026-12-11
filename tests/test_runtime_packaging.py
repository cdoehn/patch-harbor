"""Installed offline roundtrips, without relying on a retained build wheel."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from importlib import metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts.build_release import _copy_release_inputs
from tests.runtime_permissions import readonly_tree
from tests.task_inspection_support import write_package
from tests.registration_support import create_repository
from tests.runtime_installation_support import _run, _venv

pytestmark = pytest.mark.packaging


def _install_builder(python, outside, environment):
    site = Path(_run([str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                     outside, environment).strip())
    distribution = metadata.distribution("setuptools")
    shutil.copytree(distribution.locate_file("setuptools"), site / "setuptools")
    shutil.copytree(distribution.locate_file("_distutils_hack"), site / "_distutils_hack")
    info = next(path for path in distribution.files if str(path).endswith(".dist-info/METADATA"))
    shutil.copytree(distribution.locate_file(info).parent, site / info.parent.name)
    if sys.version_info < (3, 11):
        parser = metadata.distribution("tomli")
        shutil.copytree(parser.locate_file("tomli"), site / "tomli")
        info = next(path for path in parser.files if str(path).endswith(".dist-info/METADATA"))
        shutil.copytree(parser.locate_file(info).parent, site / info.parent.name)


@contextmanager
def _readonly_installation(python, outside, environment):
    site = Path(_run([str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                     outside, environment).strip())
    with readonly_tree(site, owner=outside.parent, environment=environment) as permissions:
        if os.name == "nt":
            assert permissions == {"enforced": True, "method": "windows_dacl"}
        yield


@pytest.mark.proof('installation.three-generations', parameter='route')
@pytest.mark.parametrize("route", ["wheel", "source", "sdist"])
def test_standard_installation_and_three_offline_canonical_generations(tmp_path, route):
    source, output, outside = tmp_path / "source", tmp_path / "dist", tmp_path / "outside"
    source.mkdir(); outside.mkdir()
    _copy_release_inputs(source)
    environment = {key:value for key,value in os.environ.items() if key not in ('PYTHONHOME','PYTHONPATH')}
    environment.update(PIP_NO_INDEX='1',PIP_DISABLE_PIP_VERSION_CHECK='1',PIP_CACHE_DIR=str(tmp_path/'installer-cache'))
    _run([sys.executable,'-m','build','--wheel','--sdist','--no-isolation','--outdir',str(output)],source,environment)
    install_input={'wheel':next(output.glob('*.whl')),'source':source,'sdist':next(output.glob('*.tar.gz'))}[route]
    python=_venv(tmp_path/'installed-0',outside,environment)
    if route!='wheel':_install_builder(python,outside,environment)
    _run([sys.executable,'-m','pip','--python',str(python),'install','--no-index','--no-deps',
          '--no-cache-dir','--no-build-isolation','--no-compile',str(install_input)],outside,environment)
    shutil.rmtree(source);shutil.rmtree(output)
    shutil.rmtree(tmp_path/'installer-cache',ignore_errors=True)
    cache=tmp_path/'blocked-cache';cache.write_bytes(b'not a writable cache directory')
    environment['XDG_CACHE_HOME']=environment['PIP_CACHE_DIR']=str(cache)
    fingerprints=[];previous=None;current=None
    patch=outside/'patch.zip';write_package(patch)
    for generation in range(3):
        destination=outside/f'generation-{generation}';destination.mkdir()
        runtime_argument='-' if current is None else str(current)
        active_python=str(python) if current is None else sys.executable
        script=r'''
import hashlib,json,os,socket,subprocess,sys
from pathlib import Path
if sys.argv[3]!='-':sys.path.insert(0,sys.argv[3])
from patchharbor.pyz_artifact import PyzProvider
from patchharbor.chat_instructions import load_chat_template
from patchharbor import api
def forbidden(*args,**kwargs):raise AssertionError('provider attempted external work')
socket.socket=subprocess.run=subprocess.Popen=forbidden
os.environ['PATH']=''
provider=PyzProvider();provision=provider.capture()
assert provision.status=='embedded',provision
artifact=provision.artifact
assert artifact is not None and artifact.recipe.source_commit is None
assert provider.capture() is provision
assert artifact.chat_template.decode().replace('\r\n','\n')==load_chat_template()
patch=Path(sys.argv[2]);inspection=api.inspect_task(patch)
assert inspection.package_sha256==hashlib.sha256(patch.read_bytes()).hexdigest()
assert api.validate_task(patch).inspection==inspection
assert 'patchharbor_watcher' not in sys.modules
if sys.argv[3]!='-':assert api.__file__.startswith(sys.argv[3]+os.sep)
target=Path(sys.argv[1])/artifact.recipe.pyz_name;target.write_bytes(artifact.pyz_bytes)
print(json.dumps({'sha256':artifact.pyz_sha256,'size':len(artifact.pyz_bytes),
                  'content_id':artifact.recipe.content_id,'requires_python':artifact.recipe.requires_python}))
'''
        permissions=(_readonly_installation(python,outside,environment) if current is None else
                     readonly_tree(current.parent,owner=outside.parent,environment=environment))
        with permissions:
            proof=json.loads(_run([active_python,'-I','-B','-c',script,str(destination),str(patch),runtime_argument],outside,environment))
            cli_prefix=([str(python),'-I','-B','-m','patchharbor.cli'] if current is None else
                        [sys.executable,'-I','-S','-B',str(current)])
            cli=json.loads(_run([*cli_prefix,'validate','--json',str(patch)],outside,environment))
            repository=create_repository(outside/f'foreign-repository-{generation}')
            target=next(destination.glob('*.pyz'))
            produced=json.loads(_run([active_python,'-I','-B','-c',r'''
import hashlib,io,json,socket,sys,tracemalloc
from pathlib import Path
from zipfile import ZipFile
if sys.argv[3]!='-':sys.path.insert(0,sys.argv[3])
from patchharbor import api
from patchharbor.reference_reader import read_reference
def forbidden(*args,**kwargs):raise AssertionError('Result attempted Python networking')
socket.socket=forbidden
repo=Path(sys.argv[1]);api.register(repo)
api.configure_exchange_directory(repo.parent/(repo.name+'-results'),repository=repo)
tracemalloc.start();bundle=api.bundle(repo);peak=tracemalloc.get_traced_memory()[1];tracemalloc.stop()
facts,digest=read_reference(bundle.path)
assert facts.format_version==5 and facts.runtime.status=='embedded'
assert facts.runtime.result_formats==(5,)
assert not facts.warnings and facts.context.repository_path==str(repo)
with ZipFile(bundle.path) as archive:
    raw=archive.read(facts.runtime.artifact.path)
    helper=archive.read('tools/pyz_bootstrap.py')
    renderer=archive.read('tools/chat_output.py')
    environment=json.loads(archive.read('environment.json'))
    assert environment['format_version']==3
    assert environment['bootstrap']['sha256']==hashlib.sha256(helper).hexdigest()
    assert environment['chat_output']['sha256']==hashlib.sha256(renderer).hexdigest()
    with ZipFile(io.BytesIO(raw)) as inner:
        assert inner.read('patchharbor/_runtime/tools/pyz_bootstrap.py')==helper
        assert inner.read('patchharbor/_runtime/tools/chat_output.py')==renderer
    assert len(raw)==facts.runtime.artifact.size and hashlib.sha256(raw).hexdigest()==facts.runtime.artifact.sha256
    assert not any(n.startswith('runtime/') and n.endswith('.whl') for n in archive.namelist())
    baseline=io.BytesIO()
    with ZipFile(baseline,'w') as prior:
        for info in archive.infolist():
            if info.filename.startswith('runtime/'):continue
            content=archive.read(info)
            if info.filename=='manifest.json':
                manifest=json.loads(content);manifest.pop('runtime');manifest['format_version']=1
                content=(json.dumps(manifest,ensure_ascii=True,indent=2)+'\n').encode()
            prior.writestr(info,content)
    compressed_addition=bundle.path.stat().st_size-len(baseline.getvalue())
# The next generation consumes this actual Result's PYZ, with no installation.
Path(sys.argv[2]).write_bytes(raw)
measurement={'pyz_sha256':facts.runtime.artifact.sha256,'size':len(raw),'peak_python_bytes':peak,
             'compressed_addition':compressed_addition,'result_sha256':digest,'result':str(bundle.path)}
(repo.parent/(repo.name+'-metrics.json')).write_text(json.dumps(measurement))
print(json.dumps(measurement))
''',str(repository),str(target),runtime_argument],outside,environment))
            assert produced['pyz_sha256']==proof['sha256'] and produced['size']==proof['size']
            assert 0<produced['compressed_addition']<2*1024*1024
            assert 0<produced['peak_python_bytes']<128*1024*1024
        assert cli['result']['scope']=='package'
        assert not (outside/'SHOULD_NOT_EXIST').exists()
        assert proof['requires_python']=='>=3.10'
        fingerprints.append(proof)
        raw=target.read_bytes()
        if previous is not None:assert raw==previous
        previous=raw;current=target
    assert fingerprints[0]==fingerprints[1]==fingerprints[2]


@pytest.mark.parametrize("pin_before_update", [False, True])
def test_same_version_reinstallation_is_bound_to_loaded_producer(tmp_path, pin_before_update):
    source, outside = tmp_path / "source", tmp_path / "outside"
    source.mkdir(); outside.mkdir()
    _copy_release_inputs(source)
    environment = {key: value for key, value in os.environ.items() if key not in ("PYTHONHOME", "PYTHONPATH")}
    environment.update(PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    wheels = []
    content_ids = []
    for generation in range(2):
        output = tmp_path / f"dist-{generation}"
        if generation:
            template = source / "docs/development/templates/CHAT_INSTRUCTIONS.md"
            template.write_bytes(template.read_bytes() + b"\nUpdated producer.\n")
        _run([sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", str(output)], source, environment)
        wheel = next(output.glob("*.whl"))
        wheels.append(wheel)
        with ZipFile(wheel) as archive:
            content_ids.append(json.loads(archive.read("patchharbor/_runtime/pyz-recipe.json"))["content_id"])
    assert wheels[0].name == wheels[1].name and content_ids[0] != content_ids[1]
    python = _venv(tmp_path / "installed", outside, environment)
    install = [sys.executable, "-m", "pip", "--python", str(python), "install", "--no-index", "--no-deps",
               "--no-cache-dir", "--no-compile", "--force-reinstall"]
    _run([*install, str(wheels[0])], outside, environment)
    script = '''
import json, sys
import patchharbor
if sys.argv[1] == 'True':
    from patchharbor.pyz_artifact import PyzProvider
    provider = PyzProvider()
    pinned = provider.capture()
    assert pinned.status == 'embedded'
else:
    assert 'patchharbor.pyz_artifact' not in sys.modules
print('READY', flush=True)
assert sys.stdin.readline() == 'capture\\n'
from patchharbor.pyz_artifact import PyzProvider
current = PyzProvider().capture()
assert current.status == 'unavailable' and current.reason == 'source_changed', current
if sys.argv[1] == 'True':
    assert provider.capture() is pinned
    assert pinned.artifact.recipe.content_id == sys.argv[2]
print(json.dumps({'reason': current.reason, 'producer_id': patchharbor._pyz_resource_id}))
'''
    process = subprocess.Popen([str(python), "-I", "-B", "-u", "-c", script, str(pin_before_update), content_ids[0]],
                               cwd=outside, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            ready = pool.submit(process.stdout.readline)
            try:
                assert ready.result(timeout=120).strip() == "READY"
            except BaseException:
                process.kill()
                raise
        _run([*install, str(wheels[1])], outside, environment)
        stdout, stderr = process.communicate("capture\n", timeout=300)
        assert process.returncode == 0, stdout + stderr
        assert json.loads(stdout)["reason"] == "source_changed"
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate()
    fresh = _run([str(python), "-I", "-B", "-c",
                  "from patchharbor.pyz_artifact import PyzProvider; "
                  "p = PyzProvider().capture(); assert p.status == 'embedded', p; "
                  "print(p.artifact.recipe.content_id)"], outside, environment).strip()
    assert fresh == content_ids[1]


def test_editable_installation_never_claims_prepared_runtime(tmp_path):
    source, outside = tmp_path / "source", tmp_path / "outside"
    source.mkdir(); outside.mkdir()
    _copy_release_inputs(source)
    environment = {key: value for key, value in os.environ.items() if key not in ("PYTHONHOME", "PYTHONPATH")}
    environment.update(PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    python = _venv(tmp_path / "editable", outside, environment)
    _install_builder(python, outside, environment)
    _run([sys.executable, "-m", "pip", "--python", str(python), "install", "--no-index", "--no-deps",
          "--no-cache-dir", "--no-build-isolation", "--editable", str(source)], outside, environment)
    script = ("from patchharbor.pyz_artifact import PyzProvider; "
              "p = PyzProvider().capture(); assert p.status == 'unavailable' and "
              "p.reason == 'source_not_prepared' and p.artifact is None, p")
    _run([str(python), "-I", "-B", "-c", script], outside, environment)
    code = source / "src/patchharbor/runtime_pyz.py"
    code.write_bytes(code.read_bytes() + b"\n# editable change\n")
    _run([str(python), "-I", "-B", "-c", script], outside, environment)


def test_source_build_ignores_stale_build_outputs_and_preserves_prepared_metadata(tmp_path):
    source, output = tmp_path / "source", tmp_path / "dist"
    source.mkdir(); output.mkdir()
    _copy_release_inputs(source)
    stale = source / "build/lib/patchharbor/api.py"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"raise AssertionError('stale code must never ship')\n")
    os.utime(stale, (2_000_000_000, 2_000_000_000))
    (stale.parent / "extra.py").write_bytes(b"raise AssertionError('stale module')\n")
    generated = source / "src/patchharbor/_runtime_identity.py"
    generated.write_bytes(b"raise AssertionError('stale generated identity')\n")
    resource = source / "src/patchharbor/_runtime/pyz-recipe.json"
    resource.parent.mkdir()
    resource.write_bytes(b"stale generated recipe")
    assert not (source / ".git").exists()
    script = '''
from pathlib import Path
import build_backend
metadata = Path('prepared-metadata')
metadata.mkdir()
info = build_backend.prepare_metadata_for_build_wheel(str(metadata))
original = (metadata / info / 'METADATA').read_bytes()
name = build_backend.build_wheel('../dist', metadata_directory=str(metadata / info))
from zipfile import ZipFile
with ZipFile(Path('../dist') / name) as wheel:
    assert wheel.read(info + '/METADATA') == original
'''
    _run([sys.executable, "-B", "-c", script], source, os.environ.copy())
    wheel = next(output.glob("*.whl"))
    first = wheel.read_bytes()
    with ZipFile(wheel) as archive:
        assert archive.read("patchharbor/api.py") == (source / "src/patchharbor/api.py").read_bytes()
        assert "patchharbor/extra.py" not in archive.namelist()
        assert "patchharbor/_runtime_identity.py" not in archive.namelist()
        assert archive.read("patchharbor/_pyz_identity.py") != generated.read_bytes()
    assert resource.read_bytes() == b"stale generated recipe"
    assert stale.read_bytes() == b"raise AssertionError('stale code must never ship')\n"
    outside = tmp_path / "outside"
    foreign = outside / "patchharbor"
    foreign.mkdir(parents=True)
    (foreign / "__init__.py").write_bytes(b"raise AssertionError('foreign CWD package imported')\n")
    (foreign / "runtime_wheel.py").write_bytes(b"raise AssertionError('foreign generator imported')\n")
    script = '''
import os, sys
sys.path.insert(0, sys.argv[1])
import build_backend
os.chdir(sys.argv[2])
sys.path.insert(0, sys.argv[2])
build_backend.build_wheel(sys.argv[3])
assert 'patchharbor' not in sys.modules
'''
    _run([sys.executable, "-I", "-B", "-c", script, str(source), str(outside), str(output)],
         outside, os.environ.copy())
    assert wheel.read_bytes() == first
