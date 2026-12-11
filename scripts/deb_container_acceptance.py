"""Fresh-container acceptance: offline install, normal-user execution and removal."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess


PROFILES = {'22.04': '3.10', '24.04': '3.12', '26.04': '3.14'}


def checked(*args, **kwargs):
    result = subprocess.run(list(args), check=False, capture_output=True, text=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f'Command {args!r} exited {result.returncode}\n'
                           f'stdout:\n{result.stdout}\nstderr:\n{result.stderr}')
    return result.stdout


def inventory(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mode, sha256(p.read_bytes()).hexdigest())
            for p in root.rglob('*') if p.is_file() and not p.is_symlink()}


def no_watcher():
    for path in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args = path.read_bytes().split(b'\0')
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        assert not any(arg in (b'patchharbor_watcher.cli', b'/usr/bin/patchharbor-watcher') for arg in args), args
    for root in (Path('/etc/systemd'), Path('/home/ph-acceptance/.config/systemd')):
        assert not list(root.rglob('*patchharbor*')) if root.exists() else True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--ubuntu', choices=PROFILES, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--apt-root', type=Path)
    args = parser.parse_args()
    assert os.geteuid() == 0 and Path('/.dockerenv').exists(), 'use the isolated Docker launcher'
    release = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line)
    assert release['ID'].strip('"') == 'ubuntu' and release['VERSION_ID'].strip('"') == args.ubuntu
    assert platform.python_version().startswith(PROFILES[args.ubuntu] + '.')
    assert checked('dpkg', '--print-architecture').strip() == 'amd64'
    manifest = json.loads((args.assets / 'runtime-manifest.json').read_bytes())
    facts = manifest['debian']
    deb = args.assets / facts['filename']
    assert sha256(deb.read_bytes()).hexdigest() == facts['sha256']
    assert facts['runtime_sha256'] == manifest['runtime']['sha256']
    home = Path('/home/ph-acceptance')
    checked('useradd', '--uid', '20000', '--create-home', 'ph-acceptance')
    no_watcher()
    initial = args.previous or deb
    if args.previous:
        previous_version = checked('dpkg-deb', '--field', str(initial), 'Version').strip()
        checked('dpkg', '--compare-versions', previous_version, 'lt', facts['version'])
    else:
        assert facts['revision'] == 1, 'packaging revisions require an actual older DEB upgrade proof'
    # Minimal Ubuntu images exclude manuals through the ambient dpkg config.
    # This fixture proves the complete package, including its generated manuals.
    checked('dpkg', '--path-include=/*', '--install', str(initial))
    no_watcher()
    # Seed actual registry/repository/Exchange state with the old installation.
    probe = Path(__file__).with_name('deb_installed_probe.py')
    installed_version = checked('dpkg-query', '--showformat=${Version}', '--show', 'patchharbor').rsplit('-', 1)[0]
    old_export = checked('runuser', '-u', 'ph-acceptance', '--', '/usr/bin/python3', '-I', '-B', '-c',
        'from pathlib import Path; from patchharbor import api; p=Path.home()/"old-export"; p.mkdir(); print(api.export_runtime(p).sha256)').strip()
    checked('runuser', '-u', 'ph-acceptance', '--', '/usr/bin/python3', '-I', '-B',
            str(probe), installed_version, old_export, str(home / 'before-upgrade'))
    # Also retain a foreign application's independently owned runtime file.
    checked('runuser', '-u', 'ph-acceptance', '--', 'sh', '-c',
            'mkdir -p "$HOME/retained"; printf "keep\\n" > "$HOME/retained/application-owned.pyz"')
    before_upgrade = inventory(home)
    checked('dpkg', '--path-include=/*', '--install', str(deb))
    assert inventory(home) == before_upgrade, 'upgrade changed user-owned files'
    no_watcher()
    probe = Path(__file__).with_name('deb_installed_probe.py')
    done = checked('runuser', '-u', 'ph-acceptance', '--', '/usr/bin/python3', '-I', '-B',
                   str(probe), manifest['version'], manifest['runtime']['sha256'], str(home / 'proof'))
    proof = json.loads(done.splitlines()[-1])
    completion = checked('bash', '--noprofile', '--norc', '-c',
        'source /usr/share/bash-completion/completions/patchharbor; '
        'COMP_WORDS=(patchharbor runtime ""); COMP_CWORD=2; _patchharbor; printf "%s\\n" "${COMPREPLY[@]}"')
    assert 'export' in completion.splitlines()
    for command in ('patchharbor', 'patchharbor-watcher'):
        assert Path('/usr/share/man/man1/' + command + '.1.gz').is_file()
    before_removal = inventory(home)
    checked('dpkg', '--purge', 'patchharbor')
    assert inventory(home) == before_removal, 'removal changed user-owned registry, repositories or Exchange'
    assert not Path('/usr/bin/patchharbor').exists()
    no_watcher()
    if args.apt_root:
        # The local file: source exercises signatures and indices without network.
        if args.previous:
            checked('dpkg', '--path-include=/*', '--install', str(args.previous))
            no_watcher()
        checked('gpg', '--dearmor', '--output', '/usr/share/keyrings/patchharbor.gpg',
                str(args.apt_root / 'patchharbor.asc'))
        Path('/etc/apt/sources.list.d/patchharbor.list').write_text(
            f'deb [arch=amd64 signed-by=/usr/share/keyrings/patchharbor.gpg] file:{args.apt_root} stable main\n')
        options = ['-o', 'Dir::Etc::sourcelist=sources.list.d/patchharbor.list',
                   '-o', 'Dir::Etc::sourceparts=-', '-o', 'APT::Get::List-Cleanup=0']
        checked('apt-get', *options, 'update')
        checked('apt-get', *options, '-o', 'Dpkg::Options::=--path-include=/*',
                '--no-install-recommends', '-y', 'install', 'patchharbor=' + facts['version'])
        assert checked('dpkg-query', '--showformat=${Version}', '--show', 'patchharbor') == facts['version']
        assert inventory(home) == before_removal
        no_watcher()
        checked('apt-mark', 'hold', 'patchharbor'); checked('apt-mark', 'unhold', 'patchharbor')
        checked('dpkg', '--purge', 'patchharbor')
        assert inventory(home) == before_removal
    args.report.parent.mkdir(parents=True, exist_ok=True)
    document = {'schema': 1, 'success': True, 'ubuntu': args.ubuntu,
                'python': platform.python_version(), 'architecture': 'amd64',
                'source_commit': manifest['source_commit'], 'debian': facts,
                'normal_user_proof': proof, 'watcher_not_started': True,
                'user_data_preserved': True, 'offline_install': True,
                'upgrade': 'previous_package' if args.previous else 'first_release_reinstall',
                'previous_sha256': sha256(args.previous.read_bytes()).hexdigest() if args.previous else None,
                'apt_signed_install': args.apt_root is not None}
    args.report.write_text(json.dumps(document, indent=2) + '\n')


if __name__ == '__main__':
    main()
