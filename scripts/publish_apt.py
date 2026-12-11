"""Stage and deploy only public, verified release bytes as a signed APT site."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from urllib.parse import urljoin
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from scripts.apt_repository import SigningKey, create_repository
from scripts import github_branch as branch
from scripts.deb_evidence import verify_acceptance
from scripts.release_artifacts import require, verify_assets
from scripts.release_debian import previous_path
from scripts.release_runtime import compare_downloads, github

BRANCH = 'apt-repository'


def signing_key():
    return SigningKey(os.environ.get('PATCHHARBOR_APT_SIGNING_KEY', ''),
                      os.environ.get('PATCHHARBOR_APT_SIGNING_FINGERPRINT', ''),
                      os.environ.get('PATCHHARBOR_APT_SIGNING_PASSPHRASE', ''))


def configured_pages():
    pages = github('pages', missing=True)
    require(pages is not None and pages.get('build_type') == 'workflow',
            'configure GitHub Pages with the GitHub Actions source before publication')
    require(pages.get('html_url', '').startswith('https://'), 'HTTPS GitHub Pages URL required')
    return pages


def published_inputs(root):
    assets, workspace = root / 'assets', root / 'evidence'
    receipt = json.loads((workspace / 'published.json').read_bytes())
    manifest = receipt['manifest']
    require(receipt.get('download_verified') is True, 'verified public release downloads are required before APT')
    verified = verify_assets(assets, manifest['version'], manifest['source_commit'], manifest['debian']['revision'])
    require(verified == manifest, 'published and staged release identities differ')
    release = github('releases/tags/' + manifest['tag'])
    require(not release['draft'] and not release['prerelease'], 'APT requires a published stable release')
    compare_downloads(release, assets, manifest['version'], complete=True, revision=manifest['debian']['revision'])
    return assets, workspace, manifest


def site_inventory(site):
    files = {}
    for path in site.rglob('*'):
        require(not path.is_symlink(), 'APT site must not contain links')
        if path.is_file():
            files[path.relative_to(site).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return files


def stage(root, site):
    assets, workspace, manifest = published_inputs(root)
    configured_pages()
    require(not site.exists(), 'APT staging directory must be new')
    site.mkdir(parents=True)
    head, files = branch.read_branch(BRANCH)
    for name, raw in files.items():
        target = site / name
        target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(raw)
    with signing_key() as key:
        create_repository(site, assets / manifest['debian']['filename'], manifest, key)
    receipt = {'head': head, 'site_sha256': site_inventory(site), 'manifest': manifest}
    (workspace / 'apt-stage.json').write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')


def commit_site(root, site):
    _, workspace, manifest = published_inputs(root)
    receipt = json.loads((workspace / 'apt-stage.json').read_bytes())
    require(receipt['manifest'] == manifest and receipt['site_sha256'] == site_inventory(site),
            'APT staging files changed after signing')
    prepared = json.loads((workspace / 'prepared.json').read_bytes())
    previous = previous_path(workspace, prepared)
    proofs = verify_acceptance(workspace / 'apt', manifest, apt=True,
        previous_sha256=sha256(previous.read_bytes()).hexdigest() if previous else None)
    files = {name: (site / name).read_bytes() for name in receipt['site_sha256']}
    head = branch.write_branch(BRANCH, receipt['head'], files, 'Publish APT ' + manifest['debian']['version'])
    receipt.update(published_branch_commit=head, acceptance_sha256=proofs)
    (workspace / 'apt-committed.json').write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')


def verify_public(root, site):
    workspace = root / 'evidence'
    receipt = json.loads((workspace / 'apt-committed.json').read_bytes())
    require(receipt['site_sha256'] == site_inventory(site), 'deployed site differs from accepted staging')
    base = configured_pages()['html_url'].rstrip('/') + '/'
    for name, expected in receipt['site_sha256'].items():
        with urlopen(urljoin(base, name), timeout=120) as response:
            raw = response.read()
        require(sha256(raw).hexdigest() == expected, 'public APT download differs: ' + name)
    (workspace / 'apt-published.json').write_text(json.dumps({
        'url': base, 'public_downloads_verified': True, 'site_sha256': receipt['site_sha256'],
        'debian': receipt['manifest']['debian'], 'source_commit': receipt['manifest']['source_commit']}, indent=2) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('preflight', 'stage', 'commit-site', 'verify-public'))
    parser.add_argument('--release-root', type=Path)
    parser.add_argument('--site-dir', type=Path)
    args = parser.parse_args()
    if args.operation == 'preflight':
        configured_pages()
        with signing_key():
            pass
        return
    if not args.release_root or not args.site_dir:
        parser.error('release root and site directory are required')
    {'stage': stage, 'commit-site': commit_site, 'verify-public': verify_public}[args.operation](
        args.release_root.resolve(), args.site_dir.resolve())


if __name__ == '__main__':
    main()
