"""A badge may only be green for its displayed SHA after every actual CI lane."""
from copy import deepcopy
import pytest
from scripts.update_test_badge import JOBS, evaluate, svg

COMMIT = 'a' * 40


def successful(commit=COMMIT, *, number=1):
    run = {'id': number, 'run_number': number, 'run_attempt': 1, 'head_sha': commit,
           'head_branch': 'main', 'event': 'workflow_dispatch', 'status': 'completed',
           'conclusion': 'success', 'html_url': 'https://github.com/cdoehn/patchharbor/actions/runs/' + str(number)}
    jobs = [{'name': name, 'head_sha': commit, 'status': 'completed', 'conclusion': 'success'} for name in sorted(JOBS)]
    return run, jobs


def test_previous_green_commit_cannot_color_new_main_green():
    result = evaluate(COMMIT, [successful('b' * 40)])
    assert result['status'] == 'not tested'
    raw = svg(result).decode()
    assert 'main aaaaaaa' in raw and 'not tested' in raw
    assert '#2ea44f' not in raw


@pytest.mark.parametrize('fault', ['missing', 'duplicate', 'failed', 'skipped', 'commit'])
def test_overall_green_without_every_lane_is_not_green(fault):
    run, jobs = successful()
    if fault == 'missing': jobs.pop()
    elif fault == 'duplicate': jobs.append(deepcopy(jobs[0]))
    elif fault == 'commit': jobs[0]['head_sha'] = 'b' * 40
    else: jobs[0]['conclusion'] = 'failure' if fault == 'failed' else 'skipped'
    assert evaluate(COMMIT, [(run, jobs)])['status'] != 'passed'


def test_release_preparation_does_not_replace_actual_test_status():
    run, jobs = successful(number=2)
    for job in jobs: job['conclusion'] = 'skipped'
    assert evaluate(COMMIT, [successful(), (run, jobs)])['status'] == 'passed'
    assert evaluate(COMMIT, [(run, jobs)])['status'] == 'not tested'


def test_latest_attempt_and_live_state_take_precedence():
    run, jobs = successful(number=2)
    run['run_attempt'] = 2; run['status'] = 'in_progress'; run['conclusion'] = None
    assert evaluate(COMMIT, [successful(), (run, jobs)])['status'] == 'running'
    run['status'] = 'completed'; run['conclusion'] = 'failure'
    assert evaluate(COMMIT, [successful(), (run, jobs)])['status'] == 'failed'
    assert evaluate(COMMIT, [successful()])['status'] == 'passed'


def test_metadata_workflow_never_dispatches_tests_or_checks_out_a_pr():
    from tests.platform_support import PROJECT_ROOT
    workflow = (PROJECT_ROOT / '.github/workflows/test-status.yml').read_text()
    assert 'ref: main' in workflow and 'branches: [main]' in workflow
    assert 'run_tests.py' not in workflow and 'workflow run' not in workflow
    assert 'pull_request' not in workflow
