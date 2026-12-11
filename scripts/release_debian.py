"""Bind installed DEB evidence, upgrade input and GitHub attestation to a release."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from scripts.debian_package import deb_name, release_tag, require
from scripts.deb_evidence import verify_acceptance

REPOSITORY = 'cdoehn/patchharbor'
WORKFLOW = REPOSITORY + '/.github/workflows/acceptance-tests.yml'


def verify_attestation(path, commit):
    require(re.fullmatch(r'[0-9a-f]{40}', commit), 'full attested source commit required')
    done = subprocess.run(['gh', 'attestation', 'verify', str(path), '--repo', REPOSITORY,
        '--signer-workflow', WORKFLOW, '--source-digest', commit, '--signer-digest', commit,
        '--source-ref', 'refs/heads/dev', '--deny-self-hosted-runners', '--format', 'json'],
        capture_output=True, text=True, timeout=180)
    require(done.returncode == 0, 'DEB attestation verification failed; a current gh CLI is required: ' + done.stderr)
    proof = json.loads(done.stdout)
    require(isinstance(proof, list) and proof, 'empty DEB attestation verification')
    return proof


def capture_previous(manifest, workspace):
    from scripts.release_runtime import github
    revision = manifest['debian']['revision']
    if revision > 1:
        previous = github('releases/tags/' + release_tag(manifest['version'], revision - 1), missing=True)
        require(previous is not None, 'preceding Debian revision must already be published')
        candidates = [previous]
    else:
        versions = []
        current = tuple(map(int, manifest['version'].split('.')))
        releases, page = [], 1
        while True:
            current_page = github(f'releases?per_page=100&page={page}')
            require(isinstance(current_page,list),'invalid release listing')
            releases.extend(current_page)
            if len(current_page)<100: break
            page += 1
        for release in releases:
            match = re.fullmatch(r'v([0-9]+)\.([0-9]+)\.([0-9]+)(?:-deb\.([0-9]+))?', release['tag_name'])
            if match and not release['draft'] and not release['prerelease']:
                product = tuple(map(int, match.groups()[:3]))
                if product < current and any(a['name'].endswith('.deb') for a in release['assets']):
                    versions.append(((*product, int(match.group(4) or 1)), release))
        candidates = [release for _, release in sorted(versions, key=lambda pair: pair[0], reverse=True)[:1]]
    if not candidates:
        return None
    release = candidates[0]
    require(not release['draft'] and not release['prerelease'], 'upgrade package is not published')
    metadata = [a for a in release['assets'] if a['name'] == 'runtime-manifest.json']
    require(len(metadata) == 1, 'previous release manifest missing or ambiguous')
    prior = json.loads(github('releases/assets/' + str(metadata[0]['id']), binary=True))
    facts = prior['debian']
    require(facts['filename'] == deb_name(prior['version'], facts['revision'])
            and prior['tag'] == release['tag_name'], 'previous package identity differs')
    if revision > 1:
        require(prior['version'] == manifest['version'] and facts['revision'] == revision - 1
                and prior['runtime']['sha256'] == manifest['runtime']['sha256'],
                'packaging-only revision changed the product runtime')
    assets = [a for a in release['assets'] if a['name'] == facts['filename']]
    require(len(assets) == 1, 'previous DEB is missing or ambiguous')
    raw = github('releases/assets/' + str(assets[0]['id']), binary=True)
    require(len(raw) == facts['size'] and sha256(raw).hexdigest() == facts['sha256'], 'previous DEB download differs')
    directory = workspace / 'previous'; directory.mkdir()
    target = directory / facts['filename']; target.write_bytes(raw)
    verify_attestation(target, prior['source_commit'])
    return {'filename': facts['filename'], 'sha256': facts['sha256'], 'version': facts['version'],
            'source_commit': prior['source_commit'], 'tag': prior['tag']}


def previous_path(workspace, prepared):
    previous = prepared.get('previous_debian')
    if previous is None:
        return None
    name = previous['filename']
    require(Path(name).name == name and name.endswith('.deb'), 'unsafe previous-package path')
    target = workspace / 'previous' / name
    require(target.is_file() and not target.is_symlink()
            and sha256(target.read_bytes()).hexdigest() == previous['sha256'], 'upgrade input changed')
    return target


def verify_for_publication(directory, workspace, manifest, prepared):
    previous = previous_path(workspace, prepared)
    digests = verify_acceptance(workspace / 'deb', manifest,
        previous_sha256=sha256(previous.read_bytes()).hexdigest() if previous else None)
    attestation = verify_attestation(directory / manifest['debian']['filename'], manifest['source_commit'])
    proof = {'debian': manifest['debian'], 'source_commit': manifest['source_commit'],
             'acceptance_sha256': digests, 'attestation': attestation}
    (workspace / 'debian-verification.json').write_text(json.dumps(proof, indent=2) + '\n')
    return proof


def main():
    import argparse
    import sys
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-root', type=Path, required=True)
    parser.add_argument('--ubuntu', required=True, choices=('22.04', '24.04', '26.04'))
    parser.add_argument('--report-dir', type=Path, required=True)
    parser.add_argument('--apt-root', type=Path)
    args = parser.parse_args()
    root = args.release_root.resolve()
    prepared = json.loads((root / 'evidence/prepared.json').read_bytes())
    previous = previous_path(root / 'evidence', prepared)
    command = [sys.executable, '-B', str(Path(__file__).with_name('run_deb_acceptance.py')),
               '--assets', str(root / 'assets'), '--ubuntu', args.ubuntu,
               '--report-dir', str(args.report_dir.resolve())]
    if previous:
        command += ['--previous', str(previous)]
    if args.apt_root:
        command += ['--apt-root', str(args.apt_root.resolve())]
    subprocess.run(command, check=True)


if __name__ == '__main__':
    main()
