"""Bind every installed-package proof to the original prepared bytes and commit."""
from hashlib import sha256
import json
from scripts.debian_package import UBUNTU_PROFILES, require


def verify_acceptance(directory, manifest, *, apt=False, previous_sha256=None):
    expected = {'ubuntu-' + version + '.json' for version in UBUNTU_PROFILES}
    require({p.name for p in directory.iterdir()} == expected, 'all three Ubuntu DEB proofs are required')
    proofs = {}
    for ubuntu, python in UBUNTU_PROFILES.items():
        path = directory / ('ubuntu-' + ubuntu + '.json')
        require(path.is_file() and not path.is_symlink(), 'DEB proof must be a regular file')
        proof = json.loads(path.read_bytes())
        require(type(proof.get('schema')) is int and proof['schema'] == 1 and proof.get('success') is True,
                'DEB acceptance did not succeed')
        require(proof.get('ubuntu') == ubuntu and proof.get('python', '').startswith(python + '.')
                and proof.get('architecture') == 'amd64', 'DEB acceptance host differs')
        require(proof.get('source_commit') == manifest['source_commit'] and proof.get('debian') == manifest['debian'],
                'DEB proof is for another commit or package')
        for field in ('watcher_not_started', 'user_data_preserved', 'offline_install'):
            require(proof.get(field) is True, 'missing DEB proof: ' + field)
        require(proof.get('apt_signed_install') is apt, 'APT acceptance mode differs')
        require(proof.get('previous_sha256') == previous_sha256, 'upgrade proof refers to another package')
        require(proof.get('upgrade') == ('previous_package' if previous_sha256 else 'first_release_reinstall'),
                'upgrade evidence is ambiguous')
        require(previous_sha256 is not None or manifest['debian']['revision'] == 1,
                'packaging revisions need a real older-package upgrade')
        normal = proof.get('normal_user_proof', {})
        require(normal.get('normal_user') is True and normal.get('state_task_result') is True
                and normal.get('version') == manifest['version']
                and normal.get('runtime_sha256') == manifest['runtime']['sha256']
                and normal.get('api_origin', '').startswith('/usr/lib/python3/dist-packages/'),
                'installed ordinary-user proof is incomplete')
        proofs[ubuntu] = sha256(path.read_bytes()).hexdigest()
    return proofs
