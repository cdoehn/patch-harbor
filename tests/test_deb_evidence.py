"""Release gates never accept stale, partial or wrong-platform package evidence."""
import json
from types import SimpleNamespace
import pytest
from scripts.deb_evidence import verify_acceptance
from scripts.debian_package import UBUNTU_PROFILES


@pytest.fixture
def evidence(tmp_path):
    manifest = {'source_commit': 'a' * 40, 'version': '2.0.5',
                'debian': {'revision': 1, 'sha256': 'b' * 64}, 'runtime': {'sha256': 'c' * 64}}
    for ubuntu, python in UBUNTU_PROFILES.items():
        document = {'schema': 1, 'success': True, 'ubuntu': ubuntu, 'python': python + '.1',
                    'architecture': 'amd64', 'source_commit': manifest['source_commit'],
                    'debian': manifest['debian'], 'watcher_not_started': True, 'user_data_preserved': True,
                    'offline_install': True, 'apt_signed_install': False, 'previous_sha256': None,
                    'upgrade': 'first_release_reinstall',
                    'normal_user_proof': {'version': '2.0.5', 'runtime_sha256': 'c' * 64,
                                         'normal_user': True, 'state_task_result': True,
                                         'api_origin': '/usr/lib/python3/dist-packages/patchharbor/api.py'}}
        (tmp_path / ('ubuntu-' + ubuntu + '.json')).write_text(json.dumps(document))
    return SimpleNamespace(root=tmp_path, manifest=manifest)


def test_requires_every_supported_lts(evidence):
    assert set(verify_acceptance(evidence.root, evidence.manifest)) == set(UBUNTU_PROFILES)
    (evidence.root / 'ubuntu-22.04.json').unlink()
    with pytest.raises(ValueError):
        verify_acceptance(evidence.root, evidence.manifest)


@pytest.mark.parametrize('field,value', [('success', False), ('schema', True), ('python', '3.13.1'),
    ('source_commit', 'd' * 40), ('debian', {}), ('watcher_not_started', False),
    ('user_data_preserved', False), ('apt_signed_install', True), ('normal_user_proof', {}),
    ('previous_sha256', 'e' * 64), ('upgrade', 'skipped')])
def test_conflicting_or_missing_proof_cannot_release(evidence, field, value):
    path = evidence.root / 'ubuntu-22.04.json'
    document = json.loads(path.read_bytes()); document[field] = value
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError):
        verify_acceptance(evidence.root, evidence.manifest)
