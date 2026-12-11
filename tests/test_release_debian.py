"""DEB provenance and preparation evidence are required before publication."""
from hashlib import sha256
import json
from types import SimpleNamespace
import pytest
from scripts import release_debian as deb
from scripts import release_runtime as release
from scripts import publish_apt


def test_attestation_requires_workflow_source_commit_and_hosted_runner(monkeypatch, tmp_path):
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout='[{"verified":true}]', stderr='')
    monkeypatch.setattr(deb.subprocess, 'run', run)
    path = tmp_path / 'package.deb'
    assert deb.verify_attestation(path, 'a' * 40)
    command = calls[0]
    assert command[command.index('--source-digest') + 1] == 'a' * 40
    assert command[command.index('--signer-workflow') + 1] == deb.WORKFLOW
    assert '--deny-self-hosted-runners' in command
    monkeypatch.setattr(deb.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=1, stderr='bad signature'))
    with pytest.raises(ValueError, match='attestation'):
        deb.verify_attestation(path, 'a' * 40)


def test_changed_previous_package_never_reaches_upgrade(tmp_path):
    prior = tmp_path / 'previous'; prior.mkdir()
    raw = b'approved older package'; name = 'patchharbor_2.0.5-1_amd64.deb'
    (prior / name).write_bytes(raw)
    prepared = {'previous_debian': {'filename': name, 'sha256': sha256(raw).hexdigest()}}
    assert deb.previous_path(tmp_path, prepared) == prior / name
    (prior / name).write_bytes(b'changed')
    with pytest.raises(ValueError, match='changed'):
        deb.previous_path(tmp_path, prepared)


def test_missing_deb_evidence_stops_before_attestation_or_publication(monkeypatch, tmp_path):
    monkeypatch.setattr(deb, 'verify_attestation', lambda *a: pytest.fail('attestation before installed acceptance'))
    manifest = {'source_commit': 'a' * 40, 'debian': {'filename': 'package.deb'}}
    with pytest.raises((ValueError, FileNotFoundError)):
        deb.verify_for_publication(tmp_path, tmp_path, manifest, {})


def test_first_product_release_without_a_previous_deb_is_explicit(monkeypatch, tmp_path):
    manifest = {'version': '2.0.5', 'debian': {'revision': 1}}
    monkeypatch.setattr(release, 'github', lambda *a, **k: [])
    assert deb.capture_previous(manifest, tmp_path) is None
    assert not list(tmp_path.iterdir())


def test_packaging_revision_cannot_skip_previous_release(monkeypatch, tmp_path):
    monkeypatch.setattr(release, 'github', lambda *a, **k: None)
    with pytest.raises(ValueError, match='preceding'):
        deb.capture_previous({'version': '2.0.5', 'debian': {'revision': 2}}, tmp_path)


def test_apt_requires_published_download_receipt_before_any_network(monkeypatch, tmp_path):
    work = tmp_path / 'evidence'; work.mkdir()
    (work / 'published.json').write_text(json.dumps({'manifest': {}, 'download_verified': False}))
    monkeypatch.setattr(publish_apt, 'github', lambda *a, **k: pytest.fail('APT read before published proof'))
    with pytest.raises(ValueError, match='verified public release'):
        publish_apt.published_inputs(tmp_path)


def test_missing_pages_cannot_pass_publish_preflight(monkeypatch):
    monkeypatch.setattr(publish_apt, 'github', lambda *a, **k: None)
    with pytest.raises(ValueError, match='configure GitHub Pages'):
        publish_apt.configured_pages()


def test_workflow_binds_deb_and_signed_apt_to_original_prepared_bytes():
    from tests.platform_support import PROJECT_ROOT
    workflow = (PROJECT_ROOT / '.github/workflows/acceptance-tests.yml').read_text()
    assert 'needs: release-prepare' in workflow
    assert 'ubuntu: ["22.04", "24.04", "26.04"]' in workflow
    assert 'uses: actions/attest@v4' in workflow
    assert workflow.index('publish_apt.py preflight') < workflow.index('scripts/release_runtime.py publish')
    assert workflow.index('publish_apt.py stage') < workflow.index('publish_apt.py commit-site')
    assert workflow.index('publish_apt.py commit-site') < workflow.index('uses: actions/deploy-pages@v4')
    assert 'pattern: patchharbor-deb-ubuntu-*' in workflow
    assert 'continue-on-error' not in workflow
