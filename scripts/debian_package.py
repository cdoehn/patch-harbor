"""Build and verify an offline Debian package from one audited full wheel.

The archive has no maintainer scripts, service activation, pip invocation or user
state. Its two launchers use Ubuntu's system Python; the API is in dist-packages.
"""
from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.build_release import _wheel_contract, canonical_pyz_from_wheel

ARCHITECTURE = 'amd64'
UBUNTU_PROFILES = {'22.04': '3.10', '24.04': '3.12', '26.04': '3.14'}


def require(value, message):
    if not value:
        raise ValueError(message)


def debian_version(version, revision=1):
    require(isinstance(version, str) and re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version),
            'a stable product version is required')
    require(type(revision) is int and revision >= 1, 'Debian revision must be a positive integer')
    return f'{version}-{revision}'


def deb_name(version, revision=1):
    return f'patchharbor_{debian_version(version, revision)}_{ARCHITECTURE}.deb'


def release_tag(version, revision=1):
    debian_version(version, revision)
    return 'v' + version + ('' if revision == 1 else f'-deb.{revision}')


def _tar(entries):
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode='w', format=tarfile.GNU_FORMAT) as archive:
        # dpkg creates files only after their explicit directory entries exist.
        # tar extraction alone creates missing parents and cannot prove this.
        for name in sorted(_parent_directories(entries), key=lambda path: (path.count('/'), path)):
            entry = tarfile.TarInfo('./' + name)
            entry.type, entry.mode, entry.mtime = tarfile.DIRTYPE, 0o755, 0
            entry.uid = entry.gid = 0
            entry.uname = entry.gname = 'root'
            archive.addfile(entry)
        for name, (raw, mode) in sorted(entries.items()):
            entry = tarfile.TarInfo('./' + name)
            entry.size, entry.mode, entry.mtime = len(raw), mode, 0
            entry.uid = entry.gid = 0
            entry.uname = entry.gname = 'root'
            archive.addfile(entry, BytesIO(raw))
    return gzip.compress(buffer.getvalue(), mtime=0)


def _ar(members):
    raw = bytearray(b'!<arch>\n')
    for name, value in members:
        header = f'{name + "/":<16}{0:<12}{0:<6}{0:<6}{"100644":<8}{len(value):<10}`\n'
        require(len(header) == 60, 'Debian archive member header overflow')
        raw.extend(header.encode('ascii')); raw.extend(value)
        if len(value) % 2:
            raw.extend(b'\n')
    return bytes(raw)


def _safe_name(name):
    path = PurePosixPath(name)
    require(name and not path.is_absolute() and '\\' not in name
            and all(part not in ('', '.', '..') for part in name.split('/')),
            'unsafe package member: ' + name)
    return path


def _parent_directories(names):
    return {parent.as_posix() for name in names for parent in _safe_name(name).parents
            if parent != PurePosixPath('.')}


def wheel_files(wheel):
    contract = _wheel_contract(wheel)
    require(contract.name == 'patchharbor', 'unexpected wheel name')
    require(dict(contract.scripts) == {'patchharbor': 'patchharbor.cli:main',
                                      'patchharbor-watcher': 'patchharbor_watcher.cli:main'},
            'full CLI and watcher wheel required')
    files = {}
    with ZipFile(wheel) as archive:
        for item in archive.infolist():
            if item.is_dir():
                continue
            path = _safe_name(item.filename)
            require(item.filename not in files and not stat.S_ISLNK(item.external_attr >> 16),
                    'duplicate or symlink wheel member')
            files[path.as_posix()] = archive.read(item)
    return contract.version, files


def generated_cli_files(wheel_files):
    with tempfile.TemporaryDirectory(prefix='patchharbor-deb-help-') as name:
        staging = Path(name)
        source = staging / 'wheel'; source.mkdir()
        for name, raw in wheel_files.items():
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        output = staging / 'cli-assets.json'
        subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'scripts/generate_cli_assets.py'),
                        '--source-root', str(source), '--output-json', str(output)],
                       check=True, capture_output=True, timeout=120)
        return {name: bytes.fromhex(raw) for name, raw in json.loads(output.read_bytes()).items()}


def package_payload(wheel):
    version, files = wheel_files(wheel)
    payload = {}
    prefix = f'patchharbor-{version}.data/data/'
    for name, raw in files.items():
        if name.startswith(prefix):
            relative = name[len(prefix):]
            require(relative.startswith('share/patchharbor/'), 'unexpected wheel data location')
            target = 'usr/' + relative
        else:
            require('.data/' not in name and name.split('/')[0] in
                    ('patchharbor', 'patchharbor_watcher', f'patchharbor-{version}.dist-info'),
                    'unexpected wheel module location')
            # RECORD describes the wheel installation, not its new Debian paths.
            if name.endswith('.dist-info/RECORD'):
                continue
            target = 'usr/lib/python3/dist-packages/' + name
        require(target not in payload, 'colliding installed paths')
        payload[target] = (raw, 0o644)
    license_files = [raw for name, raw in files.items() if name.endswith(('.dist-info/licenses/LICENSE', '.dist-info/LICENSE'))]
    require(len(license_files) == 1, 'wheel must contain the MIT license')
    payload['usr/share/doc/patchharbor/copyright'] = (license_files[0], 0o644)
    for command, module in (('patchharbor', 'patchharbor.cli'), ('patchharbor-watcher', 'patchharbor_watcher.cli')):
        raw = f'#!/usr/bin/python3 -I\nfrom {module} import main\nraise SystemExit(main())\n'.encode()
        payload['usr/bin/' + command] = (raw, 0o755)
    for name, raw in generated_cli_files(files).items():
        require(name.startswith(('usr/share/man/man1/', 'usr/share/bash-completion/completions/'))
                and name not in payload, 'unexpected generated CLI asset')
        _safe_name(name)
        payload[name] = (raw, 0o644)
    return version, payload


def control_fields(version, revision, payload):
    size = (sum(len(raw) for raw, _ in payload.values()) + 1023) // 1024
    return {'Package': 'patchharbor', 'Version': debian_version(version, revision),
            'Architecture': ARCHITECTURE, 'Section': 'devel', 'Priority': 'optional',
            'Maintainer': 'PatchHarbor maintainers <noreply@github.com>',
            'Depends': 'python3 (>= 3.10), git', 'Recommends': 'bash-completion',
            'Installed-Size': str(size), 'Homepage': 'https://github.com/cdoehn/patchharbor',
            'Description': 'Exchange repository state and execute reviewed task bundles\n'
                           ' Includes the Python API, CLI and optional watcher. Installation never\n'
                           ' starts or enables the watcher and performs no Python downloads.'}


def build_deb(wheel, output, revision=1):
    version, payload = package_payload(wheel)
    fields = control_fields(version, revision, payload)
    control = ''.join(key + ': ' + value + '\n' for key, value in fields.items()).encode()
    raw = _ar([('debian-binary', b'2.0\n'), ('control.tar.gz', _tar({'control': (control, 0o644)})),
               ('data.tar.gz', _tar(payload))])
    target = output / deb_name(version, revision)
    output.mkdir(parents=True, exist_ok=True)
    if target.exists():
        require(target.is_file() and not target.is_symlink() and target.read_bytes() == raw,
                'existing DEB has different bytes; use a new packaging revision')
    else:
        with target.open('xb') as stream:
            stream.write(raw)
    return target


def read_deb(path):
    raw = path.read_bytes()
    require(raw.startswith(b'!<arch>\n'), 'invalid DEB archive')
    offset, members = 8, {}
    for expected in ('debian-binary', 'control.tar.gz', 'data.tar.gz'):
        header = raw[offset:offset + 60]
        require(len(header) == 60 and header[58:] == b'`\n', 'invalid ar header')
        name = header[:16].decode('ascii').strip().removesuffix('/')
        size = int(header[48:58].decode('ascii').strip())
        require(name == expected and size >= 0 and offset + 60 + size <= len(raw), 'invalid ar inventory')
        members[name] = raw[offset + 60:offset + 60 + size]
        offset += 60 + size + size % 2
    require(offset == len(raw) and members['debian-binary'] == b'2.0\n', 'unexpected DEB inventory')
    result = []
    for name in ('control.tar.gz', 'data.tar.gz'):
        entries, directories = {}, set()
        with tarfile.open(fileobj=BytesIO(members[name]), mode='r:gz') as archive:
            for item in archive:
                name = item.name.removeprefix('./')
                _safe_name(name)
                require(item.uid == item.gid == 0 and name not in entries and name not in directories,
                        'nonregular, nonroot or duplicate DEB entry')
                require(_parent_directories([name]) <= directories, 'DEB entry is missing preceding parent directories')
                if item.isdir():
                    require(item.mode == 0o755 and item.size == 0, 'invalid DEB directory metadata')
                    directories.add(name)
                    continue
                require(item.isfile(), 'nonregular DEB entry')
                entries[name] = (archive.extractfile(item).read(), item.mode)
        require(directories == _parent_directories(entries), 'unexpected DEB directory inventory')
        result.append(entries)
    require(set(result[0]) == {'control'}, 'DEB must not install maintainer scripts or triggers')
    fields = {}
    key = None
    for line in result[0]['control'][0].decode('utf-8').splitlines():
        if line.startswith(' '):
            require(key is not None, 'control continuation has no field')
            fields[key] += '\n' + line
        else:
            key, value = line.split(': ', 1)
            require(key not in fields, 'duplicate control field')
            fields[key] = value
    return fields, result[1]


def verify_deb(path, wheel, version, revision=1):
    require(path.name == deb_name(version, revision), 'DEB filename mismatch')
    fields, payload = read_deb(path)
    wheel_version, expected = package_payload(wheel)
    require(wheel_version == version and payload == expected, 'DEB contents differ from the approved wheel')
    require(fields == control_fields(version, revision, payload), 'DEB control differs')
    recipe, canonical = canonical_pyz_from_wheel(wheel)
    require(recipe.version == version, 'DEB canonical runtime version mismatch')
    raw = path.read_bytes()
    return {'filename': path.name, 'version': fields['Version'], 'revision': revision,
            'architecture': ARCHITECTURE, 'size': len(raw), 'sha256': sha256(raw).hexdigest(),
            'runtime_sha256': sha256(canonical).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wheel', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--revision', type=int, default=1)
    args = parser.parse_args()
    print(build_deb(args.wheel, args.output_dir, args.revision))


if __name__ == '__main__':
    main()
