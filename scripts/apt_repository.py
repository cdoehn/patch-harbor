"""Create a signed APT repository with immutable, SHA-256-bound package files."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

from scripts.debian_package import deb_name, read_deb, require

INDEX = 'dists/stable/patchharbor-packages.json'
POOL = 'pool/main/p/patchharbor/'


class SigningKey:
    """Use a dedicated ephemeral keyring; never read or alter the user's keyring."""
    def __init__(self, armored, fingerprint, passphrase=''):
        require(isinstance(armored, str) and armored.strip(), 'APT_SIGNING_KEY is required')
        require(re.fullmatch(r'(?:[A-F0-9]{40}|[A-F0-9]{64})', fingerprint or ''),
                'APT_SIGNING_FINGERPRINT must be the full uppercase primary fingerprint')
        # Leave room for GPG's agent socket names on Windows as well as Unix.
        self.directory = tempfile.TemporaryDirectory(prefix='ph-apt-')
        self.home = Path(self.directory.name); self.home.chmod(0o700)
        self.fingerprint, self.passphrase = fingerprint, passphrase
        try:
            self.run('--import', input=armored.encode())
            listing = self.run('--with-colons', '--fingerprint', '--list-secret-keys').decode()
            primary, expect = [], False
            for line in listing.splitlines():
                columns = line.split(':')
                if columns[0] == 'sec':
                    expect = True
                elif columns[0] == 'fpr' and expect:
                    primary.append(columns[9]); expect = False
            require(primary == [fingerprint], 'APT signing key fingerprint differs or multiple primary keys supplied')
        except BaseException:
            self.close()
            raise

    def run(self, *args, input=None):
        done = subprocess.run(['gpg', '--homedir', str(self.home), '--batch', '--yes', *args],
                              input=input, capture_output=True, timeout=120)
        # Never include key material, passphrases or process input in diagnostics.
        require(done.returncode == 0, 'APT signing or signature verification failed')
        return done.stdout

    def close(self):
        try:
            subprocess.run(['gpgconf', '--homedir', str(self.home), '--kill', 'gpg-agent'],
                           capture_output=True, timeout=10)
        finally:
            self.directory.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def public_key(self):
        return self.run('--armor', '--export', self.fingerprint)

    def sign(self, source, output, *, clear=False):
        self.run('--pinentry-mode', 'loopback', '--passphrase-fd', '0', '--local-user', self.fingerprint,
                 '--digest-algo', 'SHA256', '--output', str(output),
                 '--clearsign' if clear else '--detach-sign', str(source),
                 input=(self.passphrase + '\n').encode())

    def verify(self, signature, data=None):
        self.run('--verify', str(signature), *([] if data is None else [str(data)]))


def _digest(raw):
    return sha256(raw).hexdigest()


def _signed_files(site, key):
    release = site / 'dists/stable/Release'
    key.verify(site / 'dists/stable/Release.gpg', release)
    key.verify(site / 'dists/stable/InRelease')
    cleartext = key.run('--decrypt', str(site / 'dists/stable/InRelease'))
    require(cleartext == release.read_bytes(), 'APT detached and clear signatures bind different releases')
    text = release.read_text(encoding='ascii')
    require('\nSHA256:\n' in text, 'signed APT release has no SHA256 inventory')
    files = {}
    for line in text.split('\nSHA256:\n', 1)[1].splitlines():
        digest, size, relative = line.split()
        path = Path(relative)
        require(not path.is_absolute() and '..' not in path.parts, 'unsafe signed index path')
        raw = (site / 'dists/stable' / path).read_bytes()
        require(len(raw) == int(size) and _digest(raw) == digest, 'signed APT index changed')
        files[relative] = raw
    require('patchharbor-packages.json' in files, 'signed package inventory missing')
    return json.loads(files['patchharbor-packages.json'])


def _check_pool(site, inventory):
    require(inventory.get('schema') == 1 and isinstance(inventory.get('packages'), list), 'APT inventory differs')
    expected = {}
    for package in inventory['packages']:
        name = package['debian']['filename']
        facts = package['debian']
        require(name == deb_name(package['version'], facts['revision']) and name not in expected,
                'ambiguous APT package identity')
        raw = (site / POOL / name).read_bytes()
        require(_digest(raw) == facts['sha256'] and len(raw) == facts['size'], 'immutable APT pool file changed')
        fields, _ = read_deb(site / POOL / name)
        require(fields['Version'] == facts['version'] and fields['Architecture'] == 'amd64', 'APT package control differs')
        expected[name] = package
    pool = site / POOL
    actual = {p.name for p in pool.iterdir()} if pool.exists() else set()
    require(actual == set(expected), 'untracked or missing package in APT pool')
    return expected


def create_repository(site, candidate, manifest, key, *, date=None):
    """Extend a previously signed site; collisions must be a byte-identical retry."""
    site = site.resolve()
    index = site / INDEX
    if index.exists():
        inventory = _signed_files(site, key)
        require((site / 'patchharbor.asc').read_bytes() == key.public_key(), 'APT public key changed')
    else:
        require(not site.exists() or not any(site.iterdir()), 'refusing an unrecognized APT site')
        inventory = {'schema': 1, 'packages': []}
    packages = _check_pool(site, inventory)
    facts = manifest['debian']
    require(candidate.name == deb_name(manifest['version'], facts['revision']), 'candidate DEB name differs')
    raw = candidate.read_bytes()
    require(_digest(raw) == facts['sha256'] and len(raw) == facts['size'], 'candidate bytes differ from release')
    require(facts['runtime_sha256'] == manifest['runtime']['sha256'], 'APT/PYZ binding differs')
    package = {'version': manifest['version'], 'source_commit': manifest['source_commit'],
               'tag': manifest['tag'], 'debian': facts}
    previous = packages.get(candidate.name)
    if previous is not None:
        require(previous == package and (site / POOL / candidate.name).read_bytes() == raw,
                'APT identity already exists with different bytes; use a new packaging revision')
        return inventory
    if facts['revision'] > 1:
        earlier = [p for p in packages.values() if p['version'] == manifest['version']]
        require(any(p['debian']['revision'] == facts['revision'] - 1 for p in earlier),
                'preceding Debian revision is missing')
        require(all(p['debian']['runtime_sha256'] == facts['runtime_sha256'] for p in earlier),
                'packaging-only revision changed the canonical product runtime')
    pool = site / POOL; pool.mkdir(parents=True, exist_ok=True)
    with (pool / candidate.name).open('xb') as stream:
        stream.write(raw)
    packages[candidate.name] = package
    inventory = {'schema': 1, 'packages': [packages[name] for name in sorted(packages)]}
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_bytes((json.dumps(inventory, sort_keys=True, indent=2) + '\n').encode('utf-8'))
    entries = []
    for name, package in sorted(packages.items()):
        fields, _ = read_deb(pool / name)
        fields.update(Filename=POOL + name, Size=str(package['debian']['size']), SHA256=package['debian']['sha256'])
        entries.append(''.join(k + ': ' + v + '\n' for k, v in fields.items()))
    data = ('\n'.join(entries) + '\n').encode()
    directory = site / 'dists/stable/main/binary-amd64'; directory.mkdir(parents=True, exist_ok=True)
    (directory / 'Packages').write_bytes(data)
    (directory / 'Packages.gz').write_bytes(gzip.compress(data, mtime=0))
    names = ('main/binary-amd64/Packages', 'main/binary-amd64/Packages.gz', 'patchharbor-packages.json')
    date = date or datetime.now(timezone.utc)
    release = ('Origin: PatchHarbor\nLabel: PatchHarbor\nSuite: stable\nCodename: stable\n'
               'Architectures: amd64\nComponents: main\nDescription: Verified PatchHarbor releases\n'
               'Date: ' + format_datetime(date, usegmt=True) + '\nSHA256:\n')
    for name in names:
        content = (site / 'dists/stable' / name).read_bytes()
        release += f' {_digest(content)} {len(content)} {name}\n'
    target = site / 'dists/stable/Release'
    # Signed bytes must not depend on the host's default text newline conversion.
    target.write_bytes(release.encode('ascii'))
    key.sign(target, target.with_name('InRelease'), clear=True)
    key.sign(target, target.with_name('Release.gpg'))
    (site / 'patchharbor.asc').write_bytes(key.public_key())
    (site / 'index.html').write_text('<!doctype html><meta charset="utf-8"><title>PatchHarbor APT</title>'
        '<h1>PatchHarbor APT repository</h1><p>Installation: <code>patchharbor help installation</code>.</p>'
        '<p><a href="patchharbor.asc">Signing key</a> · '
        '<a href="https://github.com/cdoehn/patchharbor/releases">Verified releases</a></p>\n', encoding='utf-8')
    require(_signed_files(site, key) == inventory, 'signed repository self-verification failed')
    _check_pool(site, inventory)
    return inventory
