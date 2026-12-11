"""Read and atomically update a generated-file branch through GitHub's Git API."""
from __future__ import annotations

import base64
from hashlib import sha1
import json
from pathlib import PurePosixPath
import subprocess

REPOSITORY = 'cdoehn/patchharbor'


def api(route, *, method='GET', body=None, missing=False):
    command = ['gh', 'api', '--hostname', 'github.com', '--method', method,
               'repos/' + REPOSITORY + '/' + route]
    if body is not None:
        command += ['--input', '-']
    done = subprocess.run(command, input=None if body is None else json.dumps(body).encode(),
                          capture_output=True, timeout=180)
    if missing and done.returncode and b'(HTTP 404)' in done.stderr:
        return None
    if done.returncode:
        raise ValueError('GitHub metadata operation failed: ' + done.stderr.decode(errors='replace'))
    return json.loads(done.stdout) if done.stdout.strip() else None


def read_branch(branch):
    ref = api('git/ref/heads/' + branch, missing=True)
    if ref is None:
        return None, {}
    head = ref['object']['sha']
    commit = api('git/commits/' + head)
    tree = api('git/trees/' + commit['tree']['sha'] + '?recursive=1')
    if tree.get('truncated'):
        raise ValueError('generated branch tree is truncated')
    files = {}
    for node in tree['tree']:
        if node['type'] == 'tree':
            continue
        path = PurePosixPath(node['path'])
        if node['type'] != 'blob' or node['mode'] != '100644' or path.is_absolute() or '..' in path.parts:
            raise ValueError('unexpected generated branch member')
        blob = api('git/blobs/' + node['sha'])
        if blob['encoding'] != 'base64':
            raise ValueError('unexpected Git blob encoding')
        files[node['path']] = base64.b64decode(blob['content'])
    return head, files


def write_branch(branch, expected_head, files, message):
    # A new commit always has the observed head as its only parent. GitHub's
    # non-force ref update rejects any intervening writer; it cannot overwrite it.
    current = api('git/ref/heads/' + branch, missing=True)
    if (None if current is None else current['object']['sha']) != expected_head:
        raise ValueError('generated branch changed; refresh its input before retrying')
    tree = []
    for name, raw in sorted(files.items()):
        path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or '\\' in name:
            raise ValueError('unsafe generated file path')
        blob = api('git/blobs', method='POST', body={'encoding': 'base64', 'content': base64.b64encode(raw).decode()})
        expected = sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if blob['sha'] != expected:
            raise ValueError('uploaded Git blob differs')
        tree.append({'path': name, 'mode': '100644', 'type': 'blob', 'sha': blob['sha']})
    created = api('git/trees', method='POST', body={'tree': tree})
    commit = api('git/commits', method='POST', body={'message': message, 'tree': created['sha'],
        'parents': [] if expected_head is None else [expected_head]})
    if expected_head is None:
        api('git/refs', method='POST', body={'ref': 'refs/heads/' + branch, 'sha': commit['sha']})
    else:
        api('git/refs/heads/' + branch, method='PATCH', body={'sha': commit['sha'], 'force': False})
    return commit['sha']
