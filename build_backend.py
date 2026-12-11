"""PEP 517 backend: setuptools transport plus prepared canonical runtime data.

Resources are generated in the wheel, never in the source checkout. Editable
builds retain setuptools semantics and intentionally have no portable runtime.
"""
from __future__ import annotations

from email.parser import BytesParser
from email.policy import default as email_policy
import base64
import csv
import io
import importlib.machinery
import importlib
from types import ModuleType, SimpleNamespace
from uuid import uuid4
import os
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from setuptools import build_meta as _backend


get_requires_for_build_wheel = _backend.get_requires_for_build_wheel
get_requires_for_build_sdist = _backend.get_requires_for_build_sdist
get_requires_for_build_editable = _backend.get_requires_for_build_editable
prepare_metadata_for_build_wheel = _backend.prepare_metadata_for_build_wheel
prepare_metadata_for_build_editable = _backend.prepare_metadata_for_build_editable

_ROOT = Path(__file__).resolve().parent


def _check_bootstrap():
    # Anchor the build checker to this source tree. Compile its bytes directly
    # so a failed read-only check cannot create __pycache__ in the checkout.
    path = _ROOT / "scripts/render_chat_bootstrap.py"
    checker = ModuleType("_patchharbor_bootstrap_build_check")
    checker.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), "exec"), checker.__dict__)
    checker.check(_ROOT)


def _profile_module(module_name):
    # One anchored private namespace for all stdlib-only build data helpers.
    # Never execute patchharbor.__init__ or select a CWD/installed package.
    name = '_patchharbor_build_profiles_' + uuid4().hex
    package = ModuleType(name)
    package.__path__ = [str(_ROOT / 'src/patchharbor')]
    package.__package__ = name
    package.__spec__ = importlib.machinery.ModuleSpec(name, loader=None, is_package=True)
    sys.modules[name] = package
    try:
        return importlib.import_module(name + '.' + module_name)
    finally:
        for key in tuple(sys.modules):
            if key == name or key.startswith(name + '.'):
                del sys.modules[key]


def _pyz_recipe_module():
    return _profile_module('runtime_pyz')


def _wheel_record(inventory, record_path):
    """Serialize installation-wheel RECORD facts; no runtime resource policy."""
    record = io.StringIO(newline="")
    writer = csv.writer(record, lineterminator="\n")
    for name, digest, size in sorted(inventory):
        encoded = base64.urlsafe_b64encode(bytes.fromhex(digest)).rstrip(b"=").decode("ascii")
        writer.writerow((name, "sha256=" + encoded, size))
    writer.writerow((record_path, "", ""))
    return record.getvalue().encode("utf-8")


def _prepare_pyz_transport(transport: dict[str, bytes], *, version: str,
                           requires_python: str, chat: bytes, bootstrap: bytes, chat_output: bytes, documentation: bytes,
                           license: bytes) -> dict[str, bytes]:
    pyz = _pyz_recipe_module()
    canonical = {name: raw for name, raw in transport.items()
                 if name.startswith('patchharbor/') and not name.startswith(pyz.RESOURCE_ROOT)
                 and name not in {pyz.IDENTITY_PATH, 'patchharbor/_runtime_identity.py'}}
    canonical.update({pyz.CHAT_OUTPUT_PATH: chat_output, pyz.BOOTSTRAP_PATH: bootstrap, pyz.CHAT_PATH: chat, pyz.DOC_PATH: documentation,
                      pyz.LICENSE_PATH: license, pyz.MAIN_PATH: pyz.main_bytes(requires_python),
                      '__main__.py': pyz.main_bytes(requires_python)})
    recipe, identity = pyz.create_recipe(canonical, version=version, requires_python=requires_python)
    canonical[pyz.IDENTITY_PATH] = identity
    candidate = pyz.build_pyz_bytes(recipe, lambda name, size: canonical[name])
    checked = pyz.read_pyz(candidate,
        policy=SimpleNamespace(max_zip_entries=1000, max_content_bytes=256*1024*1024),
        remaining_bytes=pyz.MAX_CONTENT_BYTES)
    if checked != recipe:
        raise RuntimeError('built PYZ differs from its prepared recipe')
    prepared = {name:raw for name,raw in transport.items()
                if not name.startswith(pyz.RESOURCE_ROOT)
                and name not in {pyz.IDENTITY_PATH,'patchharbor/_runtime_identity.py'}}
    prepared.update({name: raw for name, raw in canonical.items()
                     if name.startswith(pyz.RESOURCE_ROOT) or name == pyz.IDENTITY_PATH})
    prepared[pyz.RECIPE_PATH] = recipe.data
    record_path = f'patchharbor-{version}.dist-info/RECORD'
    prepared[record_path] = _wheel_record(
        ((name, pyz.sha256(raw), len(raw)) for name, raw in prepared.items() if name != record_path),
        record_path)
    return prepared


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    _check_bootstrap()
    output = Path(wheel_directory).resolve()
    output.mkdir(parents=True, exist_ok=True)
    metadata_directory = str(Path(metadata_directory).resolve()) if metadata_directory else None
    with tempfile.TemporaryDirectory(prefix="patchharbor-build-") as temporary:
        # Setuptools may reuse build/lib based on timestamps. A wheel must derive
        # from current sources even after a same-version rebuild or stale cache.
        source = Path(temporary) / "source"
        source.mkdir()
        for name in ("pyproject.toml", "README.md", "LICENSE",
                     "MANIFEST.in", "build_backend.py", "setup.cfg",
                     "tools/pyz_bootstrap.py", "tools/chat_output.py", "scripts/render_chat_bootstrap.py"):
            if (_ROOT / name).is_file():
                (source / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(_ROOT / name, source / name)
        for name in ("src", "docs"):
            shutil.copytree(_ROOT / name, source / name, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", "*.pyo", "*.egg-info", "_runtime", "_runtime_identity.py", "_pyz_identity.py"))
        previous_cwd = Path.cwd()
        try:
            os.chdir(source)
            filename = _backend.build_wheel(temporary, config_settings, metadata_directory)
        finally:
            os.chdir(previous_cwd)
        with ZipFile(Path(temporary) / filename) as wheel:
            if len(wheel.namelist()) != len(set(wheel.namelist())):
                raise RuntimeError("duplicate transport wheel paths")
            transport = {info.filename: wheel.read(info) for info in wheel.infolist() if not info.is_dir()}
        metadata_names = [name for name in transport if name.endswith(".dist-info/METADATA")]
        if len(metadata_names) != 1:
            raise RuntimeError("ambiguous transport metadata")
        metadata_name = metadata_names[0]
        metadata = BytesParser(policy=email_policy).parsebytes(transport[metadata_name])
        version, requires = str(metadata["Version"]), str(metadata["Requires-Python"])
        dist_info = f"patchharbor-{version}.dist-info"
        if metadata_name != dist_info + "/METADATA" or filename != f"patchharbor-{version}-py3-none-any.whl":
            raise RuntimeError("unexpected transport identity")
        transport = _prepare_pyz_transport(
            transport, version=version, requires_python=requires,
            chat=(source / "docs/development/templates/CHAT_INSTRUCTIONS.md").read_bytes(),
            bootstrap=(source / "tools/pyz_bootstrap.py").read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n"),
            chat_output=(source / "tools/chat_output.py").read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n"),
            documentation=(source / "docs/development/python-api.md").read_bytes(),
            license=(source / "LICENSE").read_bytes(),
        )
        staged = Path(temporary) / (filename + ".prepared")
        with ZipFile(staged, "w", compression=ZIP_DEFLATED) as wheel:
            for name, raw in sorted(transport.items()):
                info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = ZIP_DEFLATED
                wheel.writestr(info, raw, compresslevel=9)
        # Frontends own the output directory; only this build's named artifact.
        (output / filename).write_bytes(staged.read_bytes())
    return filename


def build_sdist(sdist_directory, config_settings=None):
    _check_bootstrap()
    return _backend.build_sdist(sdist_directory, config_settings)


def build_editable(wheel_directory, config_settings=None, metadata_directory=None):
    _check_bootstrap()
    return _backend.build_editable(wheel_directory, config_settings, metadata_directory)
