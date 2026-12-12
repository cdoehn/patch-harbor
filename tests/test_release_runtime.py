"""Fail-closed release metadata and publication sequencing; never publish test releases."""
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest
from scripts import release_artifacts as assets, release_runtime as release

COMMIT='a'*40


@pytest.fixture
def candidate(tmp_path,monkeypatch):
    version='2.7.3'
    root=tmp_path/'assets';root.mkdir()
    required=assets.release_asset_names(version)
    for n in required[:4]:(root/n).write_bytes(('synthetic '+n).encode())
    raw=(root/required[0]).read_bytes()
    proof={'runtime':{'distribution_version':version,'size':len(raw),'sha256':sha256(raw).hexdigest(),
        'profile':'patchharbor-core-no-watcher-v1','requires_python':'>=3.10','content_id':'b'*64},
        'capabilities':{'contract_version':2,'snapshot_contract_version':2,'guarded_execute_contract_version':2,
                        'safe_reference_contract_version':1},
        'host':{'system':'Linux','machine':'x86_64','python':'3.14.4','implementation':'CPython'}}
    monkeypatch.setattr(assets,'_audit_release_artifacts',lambda *a:None)
    monkeypatch.setattr(assets,'_wheel_contract',lambda *a:SimpleNamespace(version=version))
    monkeypatch.setattr(assets,'canonical_pyz_from_wheel',lambda *a:(SimpleNamespace(version=version,content_id='b'*64,requires_python='>=3.10'),raw))
    def verify_deb(path, wheel, requested, revision=1):
        return {'filename':path.name,'version':requested+'-'+str(revision),'revision':revision,
                'architecture':'amd64','size':path.stat().st_size,'sha256':sha256(path.read_bytes()).hexdigest(),
                'runtime_sha256':sha256(raw).hexdigest()}
    monkeypatch.setattr(assets,'verify_deb',verify_deb)
    manifest=assets.write_manifest(root,version,COMMIT,proof)
    work=tmp_path/'work';work.mkdir()
    (work/'prepared.json').write_text(json.dumps({'version':version,'commit':COMMIT,'acceptance_run_id':123,
        'manifest_sha256':sha256((root/'runtime-manifest.json').read_bytes()).hexdigest()}))
    monkeypatch.setattr(release,'verify_for_publication',lambda *a:None)
    return SimpleNamespace(root=root,version=version,manifest=manifest,work=work)


def test_future_version_has_exact_complete_asset_contract(candidate):
    c=candidate
    assert assets.verify_assets(c.root,c.version,COMMIT)==c.manifest
    lines=(c.root/'SHA256SUMS').read_text().splitlines()
    assert len(lines)==5 and not any(line.endswith('  SHA256SUMS') for line in lines)


@pytest.mark.parametrize('fault',['missing','unexpected','hash','commit','version','tag','size','capability','host','self_checksum'])
def test_incomplete_or_conflicting_assets_are_rejected(candidate,fault):
    c=candidate;p=c.root/'runtime-manifest.json';doc=json.loads(p.read_bytes())
    if fault=='missing':(c.root/assets.release_asset_names(c.version)[0]).unlink()
    elif fault=='unexpected':(c.root/'private.log').write_bytes(b'do not release')
    elif fault=='hash':(c.root/assets.release_asset_names(c.version)[0]).write_bytes(b'changed')
    elif fault in ('commit','version','tag'):doc[{'commit':'source_commit'}.get(fault,fault)]='wrong'
    elif fault=='size':doc['runtime']['size']=True
    elif fault=='capability':doc['integration_capabilities']['snapshot_contract_version']=True
    elif fault=='host':doc['capability_host']={}
    else:(c.root/'SHA256SUMS').write_text('0'*64+'  SHA256SUMS\n')
    p.write_text(json.dumps(doc))
    with pytest.raises(ValueError):assets.verify_assets(c.root,c.version,COMMIT)


@pytest.mark.parametrize('value',['1.8','v1.8.0','../1.8.0','1.8.0\n','1.8.0;run',None,
                                 '2.0.0.dev0','2.0.0.dev17','2.0.0rc1'])
def test_release_version_cannot_select_paths_or_commands(value):
    with pytest.raises(ValueError):assets.release_asset_names(value)


@pytest.mark.parametrize('value',['../2.0.0.dev0','2.0.0.dev0/other','2.0.0.dev0\n',
                                 '2.0.0.dev0;run','2.0.0.dev','2.0.0.dev-1',None])
def test_invalid_distribution_version_stops_before_io(tmp_path,monkeypatch,value):
    workspace=tmp_path/'installation'
    monkeypatch.setattr(assets,'run',lambda *a:pytest.fail('invalid version reached process execution'))
    with pytest.raises(ValueError):
        assets.verify_distributions(tmp_path/'absent-artifacts',value,workspace)
    assert not workspace.exists()


@pytest.mark.parametrize('operation',['prepare','publish'])
def test_development_version_cannot_enter_release_pipeline(tmp_path,monkeypatch,operation):
    monkeypatch.setattr(release,'github',lambda *a,**k:pytest.fail('development release reached GitHub'))
    monkeypatch.setattr(release.subprocess,'check_output',lambda *a,**k:pytest.fail('development release reached Git'))
    output,workspace=tmp_path/'assets',tmp_path/'work'
    with pytest.raises(ValueError):
        if operation=='prepare':
            release.prepare('2.0.0.dev0',COMMIT,output,workspace)
        else:
            release.publish('2.0.0.dev0',COMMIT,123,output,workspace)
    assert not output.exists() and not workspace.exists()


def test_exact_commit_ci_and_every_lane_required(monkeypatch):
    good={'head_sha':COMMIT,'head_branch':'dev','workflow_id':1,'event':'workflow_dispatch',
          'status':'completed','conclusion':'success','run_attempt':1}
    jobs=[{'name':n,'head_sha':COMMIT,'status':'completed','conclusion':'success'} for n in release.ci.JOBS]
    jobs += [{'name': name, 'head_sha': COMMIT, 'status': 'completed', 'conclusion': 'skipped'}
             for name in ('Prepare verified runtime release', 'Publish verified runtime release',
                          'DEB release gate - Ubuntu ${{ matrix.ubuntu }}')]
    monkeypatch.setattr(release.ci,'pages',lambda *a:deepcopy(jobs))
    monkeypatch.setattr(release,'github',lambda route: {'id':1} if 'workflows/' in route else deepcopy(good))
    assert release.require_accepted_run(COMMIT,123)==good
    for key,value in [('head_sha','b'*40),('conclusion','failure'),('status','in_progress'),('event','push')]:
        old=good[key];good[key]=value
        with pytest.raises(ValueError):release.require_accepted_run(COMMIT,123)
        good[key]=old
    jobs.pop(0)
    with pytest.raises(ValueError):release.require_accepted_run(COMMIT,123)


@pytest.mark.parametrize('fault', [
    None, 'dispatch', 'commit', 'branch', 'event', 'workflow', 'pending', 'failed',
    'job-missing', 'job-duplicate', 'job-failed', 'job-commit',
    'asset-missing', 'asset-duplicate', 'asset-expired',
])
def test_preparation_requires_approved_dispatch_attempt_job_and_artifact(monkeypatch, fault):
    run = {'head_sha': COMMIT, 'head_branch': release.ci.BRANCH, 'workflow_id': 9,
           'event': 'workflow_dispatch', 'status': 'completed', 'conclusion': 'success',
           'run_attempt': 7}
    jobs = [{'name': 'Prepare verified runtime release', 'conclusion': 'success',
             'head_sha': COMMIT}]
    jobs += [{'name':'DEB release gate - Ubuntu '+u,'conclusion':'success','head_sha':COMMIT}
             for u in release.UBUNTU_PROFILES]
    artifacts = [{'name': 'patchharbor-prepared-release', 'expired': False}]
    artifacts += [{'name':'patchharbor-deb-ubuntu-'+u,'expired':False} for u in release.UBUNTU_PROFILES]
    run_faults = {
        'commit': ('head_sha', 'b' * 40), 'branch': ('head_branch', 'other'),
        'event': ('event', 'push'), 'workflow': ('workflow_id', 10),
        'pending': ('status', 'in_progress'), 'failed': ('conclusion', 'failure'),
    }
    if fault in run_faults:
        key, value = run_faults[fault]
        run[key] = value
    elif fault == 'job-missing':
        jobs.clear()
    elif fault == 'job-duplicate':
        jobs.append(deepcopy(jobs[0]))
    elif fault == 'job-failed':
        jobs[0]['conclusion'] = 'failure'
    elif fault == 'job-commit':
        jobs[0]['head_sha'] = 'b' * 40
    elif fault == 'asset-missing':
        artifacts.clear()
    elif fault == 'asset-duplicate':
        artifacts.append(deepcopy(artifacts[0]))
    elif fault == 'asset-expired':
        artifacts[0]['expired'] = True
    monkeypatch.setenv('DISPATCH_COMMIT', 'b' * 40 if fault == 'dispatch' else COMMIT)
    calls = []

    def github(route):
        calls.append(route)
        if route == 'actions/workflows/' + release.ci.WORKFLOW:
            return {'id': 9}
        assert route == 'actions/runs/321'
        return deepcopy(run)

    def pages(route, key):
        calls.append(route)
        if key == 'jobs':
            assert route == 'actions/runs/321/attempts/7/jobs'
            return deepcopy(jobs)
        assert key == 'artifacts' and route == 'actions/runs/321/artifacts'
        return deepcopy(artifacts)

    monkeypatch.setattr(release, 'github', github)
    monkeypatch.setattr(release.ci, 'pages', pages)
    if fault is None:
        release.verify_preparation(COMMIT, 321)
        assert calls[-1] == 'actions/runs/321/artifacts'
    else:
        with pytest.raises(ValueError):
            release.verify_preparation(COMMIT, 321)
        if fault == 'dispatch':
            assert not calls
        elif fault in run_faults:
            assert all('/jobs' not in route and '/artifacts' not in route for route in calls)
        elif fault.startswith('job-'):
            assert all('/artifacts' not in route for route in calls)


@pytest.mark.parametrize('existing',[None,COMMIT,'b'*40])
def test_tag_check_is_readonly_and_never_overwrites_conflicting_ref(monkeypatch,existing):
    calls=[]
    def github(route,**kw):
        calls.append((route,kw))
        if kw.get('method')=='POST':return {'object':{'type':'commit','sha':kw['body']['sha']}}
        return None if existing is None else {'object':{'type':'commit','sha':existing}}
    monkeypatch.setattr(release,'github',github)
    if existing not in (None,COMMIT):
        with pytest.raises(ValueError):release.check_tag('2.7.3',COMMIT)
    else:release.check_tag('2.7.3',COMMIT)
    assert all(kw.get('method','GET')=='GET' for _,kw in calls)


@pytest.mark.parametrize('fault',['red_ci','missing_asset','changed_preparation'])
def test_publication_stops_before_tag_or_draft_when_gates_fail(candidate,monkeypatch,fault):
    c=candidate;calls=[]
    monkeypatch.setattr(release,'validate_published_release_checkout',lambda *a:None)
    def accepted(*a):
        if fault=='red_ci':raise ValueError('CI failed')
        return {'html_url':'https://example.invalid/acceptance'}
    monkeypatch.setattr(release,'require_accepted_run',accepted)
    monkeypatch.setattr(release,'github',lambda *a,**k:calls.append((a,k)))
    if fault=='missing_asset':(c.root/assets.release_asset_names(c.version)[0]).unlink()
    if fault=='changed_preparation':(c.work/'prepared.json').write_text('{}')
    with pytest.raises((ValueError,KeyError)):
        release.publish(c.version,COMMIT,123,c.root,c.work)
    assert not calls


@pytest.mark.parametrize('bad_download',[False,True])
def test_draft_upload_download_publish_and_redownload(candidate,monkeypatch,bad_download):
    c=candidate;calls=[];state={'tag':{'object':{'type':'commit','sha':COMMIT}},'release':None};downloads=[]
    monkeypatch.setattr(release,'validate_published_release_checkout',lambda *a:None)
    monkeypatch.setattr(release,'require_accepted_run',lambda *a:{'html_url':'https://example.invalid/acceptance','run_attempt':1})
    monkeypatch.setattr(release.ci,'run',lambda *a,**kw:{'status':'success','artifacts':[
        {'build':{'version':c.version,'artifacts':[{'name':assets.release_asset_names(c.version)[0],
        'sha256':c.manifest['runtime']['sha256']}]}}]})
    def github(route,**kw):
        calls.append((route,kw.get('method','GET')))
        if route.startswith('git/ref/'):return state['tag']
        if route=='git/refs':
            state['tag']={'object':{'type':'commit','sha':kw['body']['sha']}};return state['tag']
        if route.startswith('releases/tags/'):return deepcopy(state['release'])
        if route=='releases':
            state['release']={'id':4,**kw['body'],'assets':[]};return deepcopy(state['release'])
        if route=='releases/4':
            if kw.get('method')=='PATCH':state['release'].update(kw['body'])
            return deepcopy(state['release'])
        if route.startswith('releases/assets/'):
            asset=next(a for a in state['release']['assets'] if a['id']==int(route.rsplit('/',1)[1]))
            downloads.append((asset['name'],state['release']['draft']))
            return b'corrupt' if bad_download else (c.root/asset['name']).read_bytes()
        pytest.fail(route)
    def upload(command,**kw):
        assert command[:3]==['gh','release','upload'] and '--clobber' not in command
        assert state['release']['draft']
        from pathlib import Path
        p=Path(command[4]);state['release']['assets'].append({'id':len(state['release']['assets'])+1,
            'name':p.name,'size':p.stat().st_size,'state':'uploaded'})
    monkeypatch.setattr(release,'github',github);monkeypatch.setattr(release.subprocess,'run',upload)
    if bad_download:
        with pytest.raises(ValueError):release.publish(c.version,COMMIT,123,c.root,c.work)
        assert state['release']['draft']
    else:
        result=release.publish(c.version,COMMIT,123,c.root,c.work)
        assert not result['draft'] and len(downloads)==12
        assert {draft for _,draft in downloads}=={False,True}
        calls.clear()
        (c.work/'published.json').unlink()
        assert not release.publish(c.version,COMMIT,123,c.root,c.work)['draft']
        assert all(method=='GET' for _,method in calls)
        assert json.loads((c.work/'published.json').read_bytes())['download_verified']


@pytest.mark.parametrize('fault',['version','missing','hash'])
def test_ci_canonical_bytes_must_equal_prepared_candidate(fault):
    build={'version':'2.7.3','artifacts':[{'name':'patchharbor-2.7.3.pyz','sha256':'c'*64}]}
    review={'artifacts':[{'build':build}]}
    release.verify_ci_builds(review,'2.7.3','c'*64)
    if fault=='version':build['version']='2.7.4'
    elif fault=='missing':build['artifacts']=[]
    else:build['artifacts'][0]['sha256']='d'*64
    with pytest.raises(ValueError):release.verify_ci_builds(review,'2.7.3','c'*64)


def test_publication_requires_existing_tag_before_any_write(candidate,monkeypatch):
    c=candidate;calls=[]
    monkeypatch.setattr(release,'validate_published_release_checkout',lambda *a:None)
    monkeypatch.setattr(release,'require_accepted_run',lambda *a:{'run_attempt':1})
    monkeypatch.setattr(release.ci,'run',lambda *a,**kw:{'status':'success','artifacts':[]})
    def github(route,**kw):
        calls.append(kw.get('method','GET'))
        return None
    monkeypatch.setattr(release,'github',github)
    with pytest.raises(ValueError):release.publish(c.version,COMMIT,123,c.root,c.work)
    assert calls and set(calls)=={'GET'}


def test_prepare_builds_and_checks_without_ci_or_tag(candidate,monkeypatch,tmp_path):
    c=candidate;calls=[];output=tmp_path/'prepared-assets'
    monkeypatch.setattr(release,'validate_published_release_checkout',lambda *a:calls.append('checkout'))
    monkeypatch.setattr(release,'check_tag',lambda *a:None)
    monkeypatch.setattr(release,'require_accepted_run',lambda *a:pytest.fail('CI before candidate'))
    def build(out):
        import shutil
        for name in assets.release_asset_names(c.version)[:3]:shutil.copy2(c.root/name,out/name)
        calls.append('build')
    proof={'runtime':{'sha256':c.manifest['runtime']['sha256']}}
    monkeypatch.setattr(release,'build_release',build)
    def package(wheel,out,revision):
        import shutil
        name=assets.release_asset_names(c.version,revision)[3]
        shutil.copy2(c.root/name,out/name)
        calls.append('deb')
    monkeypatch.setattr(release,'build_deb',package)
    monkeypatch.setattr(release,'verify_distributions',lambda *a: {'pyz':proof})
    def manifest(out,*args):
        (out/'runtime-manifest.json').write_text(json.dumps(c.manifest))
        calls.append('manifest');return c.manifest
    monkeypatch.setattr(release,'write_manifest',manifest)
    monkeypatch.setattr(release,'capture_previous',lambda *a:None)
    monkeypatch.setattr(release.subprocess,'run',lambda *a,**kw:SimpleNamespace(stdout='{}'))
    release.prepare(c.version,COMMIT,output,c.work)
    assert calls==['checkout','build','deb','manifest','checkout']
    assert json.loads((c.work/'prepared.json').read_bytes())['commit']==COMMIT
