"""Publish a badge for the exact current Main commit, never a previous green run."""
from __future__ import annotations

from html import escape
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from scripts import github_branch as github
from tools.acceptance_catalog import LANES

JOBS = {lane.name for lane in LANES}

BRANCH = 'test-status'
WORKFLOW = 'acceptance-tests.yml'
COLORS = {'passed': '#2ea44f', 'failed': '#cf222e', 'cancelled': '#6e7781',
          'running': '#8250df', 'queued': '#8250df', 'not tested': '#6e7781'}


def evaluate(commit, candidates):
    if re.fullmatch(r'[0-9a-f]{40}', commit) is None:
        raise ValueError('full Main commit required')
    result = {'schema': 1, 'branch': 'main', 'commit': commit, 'status': 'not tested', 'run_url': None}
    for run, jobs in sorted(candidates, key=lambda pair: (pair[0]['run_number'], pair[0]['run_attempt']), reverse=True):
        if run['head_sha'] != commit or run['head_branch'] != 'main' or run['event'] != 'workflow_dispatch':
            continue
        relevant = [job for job in jobs if job['name'] in JOBS]
        # Prepare/publish dispatches skip the entire ordinary acceptance matrix.
        if relevant and all(job.get('conclusion') == 'skipped' for job in relevant):
            continue
        if not relevant and run['status'] == 'completed':
            continue
        result['run_url'] = run['html_url']
        if run['status'] != 'completed':
            result['status'] = 'queued' if run['status'] in ('queued', 'requested', 'waiting', 'pending') else 'running'
        elif run['conclusion'] == 'cancelled':
            result['status'] = 'cancelled'
        elif (run['conclusion'] == 'success' and len(relevant) == len(JOBS)
              and {job['name'] for job in relevant} == set(JOBS)
              and all(job.get('head_sha') == commit and job['status'] == 'completed'
                      and job['conclusion'] == 'success' for job in relevant)):
            result['status'] = 'passed'
        else:
            result['status'] = 'failed'
        break
    return result


def svg(document):
    label = 'tests · main ' + document['commit'][:7]
    status = document['status']
    left, right = len(label) * 7 + 14, len(status) * 7 + 14
    width = left + right
    title = escape(label + ': ' + status)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="20" role="img" aria-label="{title}">'
            f'<title>{title}</title><linearGradient id="shade" x2="0" y2="100%"><stop offset="0" stop-color="#fff" '
            'stop-opacity=".1"/><stop offset="1" stop-opacity=".1"/></linearGradient>'
            f'<clipPath id="round"><rect width="{width}" height="20" rx="3"/></clipPath><g clip-path="url(#round)">'
            f'<path fill="#555" d="M0 0h{left}v20H0z"/><path fill="{COLORS[status]}" d="M{left} 0h{right}v20H{left}z"/>'
            f'<path fill="url(#shade)" d="M0 0h{width}v20H0z"/></g>'
            '<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11">'
            f'<text x="{left / 2}" y="14">{escape(label)}</text><text x="{left + right / 2}" y="14">{escape(status)}</text></g></svg>\n').encode()


def _pages(route, key):
    result, page = [], 1
    while True:
        separator = '&' if '?' in route else '?'
        document = github.api(f'{route}{separator}per_page=100&page={page}')
        rows = document[key]
        result.extend(rows)
        if len(rows) < 100:
            return result
        page += 1


def main():
    commit = github.api('git/ref/heads/main')['object']['sha']
    runs = _pages('actions/workflows/' + WORKFLOW + '/runs?branch=main&event=workflow_dispatch&head_sha=' + commit,
                  'workflow_runs')
    candidates = [(run, _pages(f'actions/runs/{run["id"]}/attempts/{run["run_attempt"]}/jobs', 'jobs')) for run in runs]
    document = evaluate(commit, candidates)
    if github.api('git/ref/heads/main')['object']['sha'] != commit:
        raise ValueError('Main changed while reading evidence; the next queued update must refresh it')
    head, previous = github.read_branch(BRANCH)
    if set(previous) - {'tests.svg', 'tests.json'}:
        raise ValueError('test-status branch contains unexpected files')
    files = {'tests.svg': svg(document), 'tests.json': (json.dumps(document, sort_keys=True, indent=2) + '\n').encode()}
    if previous != files:
        github.write_branch(BRANCH, head, files, 'Refresh Main test status for ' + commit)
    print(json.dumps(document, sort_keys=True))


if __name__ == '__main__':
    main()
