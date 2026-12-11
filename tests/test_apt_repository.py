"""Real signature verification and immutable package identities in a private keyring."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile

import pytest
from scripts import apt_repository as apt
from scripts import debian_package as deb
from scripts import github_branch as branch


@pytest.fixture(scope='module')
def signing_key():
    if not shutil.which('gpg'):
        pytest.skip('GnuPG unavailable; installed APT acceptance is mandatory on Linux release jobs')
    # GPG agent sockets need a short path, especially on Windows. Do not nest
    # the keyring below pytest's per-worker directory (GnuPG issue T4338).
    with tempfile.TemporaryDirectory(prefix='ph-gpg-') as name:
        root = Path(name)
        root.chmod(0o700)

        def gpg(*args):
            done = subprocess.run(
                ['gpg', '--homedir', str(root), '--batch', '--pinentry-mode',
                 'loopback', '--passphrase-fd', '0', *args],
                input=b'\n', capture_output=True, timeout=120,
            )
            if done.returncode:
                # Only this disposable test key's diagnostics, never exported
                # private key bytes from stdout or a release signing secret.
                pytest.fail(f'GPG test-key command {args[0]} failed ({done.returncode}): '
                            + done.stderr.decode(errors='replace'), pytrace=False)
            return done.stdout

        try:
            gpg('--quick-generate-key', 'Package test <package@example.invalid>', 'ed25519', 'sign', '1d')
            fingerprint = next(line.split(':')[9] for line in gpg('--with-colons', '--fingerprint').decode().splitlines()
                               if line.startswith('fpr:'))
            armored = gpg('--armor', '--export-secret-keys', fingerprint).decode()
            with apt.SigningKey(armored, fingerprint) as key:
                yield key
        finally:
            subprocess.run(['gpgconf', '--homedir', str(root), '--kill', 'gpg-agent'],
                           capture_output=True, timeout=10)


def candidate(root, revision=1, runtime='b' * 64):
    path = root / deb.deb_name('2.0.5', revision)
    payload = {'usr/share/doc/patchharbor/proof': (b'fixture', 0o644)}
    fields = deb.control_fields('2.0.5', revision, payload)
    control = ''.join(k + ': ' + v + '\n' for k, v in fields.items()).encode()
    raw = deb._ar([('debian-binary', b'2.0\n'), ('control.tar.gz', deb._tar({'control': (control, 0o644)})),
                   ('data.tar.gz', deb._tar(payload))])
    path.write_bytes(raw)
    manifest = {'version': '2.0.5', 'source_commit': 'a' * 40, 'tag': deb.release_tag('2.0.5', revision),
                'runtime': {'sha256': runtime},
                'debian': {'filename': path.name, 'revision': revision, 'version': f'2.0.5-{revision}',
                    'size': len(raw), 'sha256': sha256(raw).hexdigest(), 'runtime_sha256': runtime, 'architecture': 'amd64'}}
    return path, manifest


def test_signed_repository_retries_are_identical_and_revisions_preserve_runtime(tmp_path, signing_key):
    path, manifest = candidate(tmp_path)
    site = tmp_path / 'site'
    first = apt.create_repository(site, path, manifest, signing_key)
    for relative in ('dists/stable/Release', apt.INDEX, 'dists/stable/main/binary-amd64/Packages'):
        raw = (site / relative).read_bytes()
        assert raw.endswith(b'\n') and b'\r' not in raw
    before = {p.relative_to(site): p.read_bytes() for p in site.rglob('*') if p.is_file()}
    assert apt.create_repository(site, path, manifest, signing_key) == first
    assert {p.relative_to(site): p.read_bytes() for p in site.rglob('*') if p.is_file()} == before
    second, revised = candidate(tmp_path, 2)
    apt.create_repository(site, second, revised, signing_key)
    assert (site / apt.POOL / path.name).read_bytes() == path.read_bytes()
    assert len(apt._signed_files(site, signing_key)['packages']) == 2
    third, changed = candidate(tmp_path, 3, 'c' * 64)
    with pytest.raises(ValueError, match='canonical product runtime'):
        apt.create_repository(site, third, changed, signing_key)


@pytest.mark.parametrize('fault', ['signed-index', 'pool', 'identity', 'signature'])
def test_tampering_is_rejected_before_extending_repository(tmp_path, signing_key, fault):
    path, manifest = candidate(tmp_path)
    site = tmp_path / 'site'
    apt.create_repository(site, path, manifest, signing_key)
    if fault == 'signed-index':
        (site / apt.INDEX).write_bytes(b'{}')
    elif fault == 'pool':
        (site / apt.POOL / path.name).write_bytes(b'changed')
    elif fault == 'identity':
        manifest = deepcopy(manifest); manifest['source_commit'] = 'd' * 40
    else:
        (site / 'dists/stable/InRelease').write_bytes(b'unsigned')
    with pytest.raises(ValueError):
        apt.create_repository(site, path, manifest, signing_key)


def test_missing_or_unpinned_key_never_initializes_repository():
    with pytest.raises(ValueError, match='APT_SIGNING_KEY'):
        apt.SigningKey('', 'A' * 40)
    with pytest.raises(ValueError, match='full uppercase'):
        apt.SigningKey('not a key', 'short')


def test_generated_branch_race_stops_before_writing(monkeypatch):
    calls = []
    def api(route, **kw):
        calls.append((route, kw))
        return {'object': {'sha': 'b' * 40}}
    monkeypatch.setattr(branch, 'api', api)
    with pytest.raises(ValueError, match='changed'):
        branch.write_branch('test-status', 'a' * 40, {'badge.svg': b'badge'}, 'Refresh')
    assert len(calls) == 1 and calls[0][1].get('method', 'GET') == 'GET'
