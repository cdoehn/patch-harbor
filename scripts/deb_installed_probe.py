"""Exercise only a fresh normal user's actually installed Debian package."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys


PROBE_TASK = b'#!/usr/bin/env bash\n# PATCHHARBOR\nprintf "verified\\n" > proof.txt\n'


def main():
    assert os.geteuid() != 0, 'installed probe must run as an ordinary user'
    expected_version, expected_runtime, workspace = sys.argv[1:]
    root = Path(workspace)
    root.mkdir()
    from patchharbor import __version__, api
    import patchharbor_watcher.cli
    assert __version__ == expected_version
    assert str(Path(api.__file__).resolve()).startswith('/usr/lib/python3/dist-packages/')
    assert str(Path(patchharbor_watcher.cli.__file__).resolve()).startswith('/usr/lib/python3/dist-packages/')
    for executable in ('/usr/bin/patchharbor', '/usr/bin/patchharbor-watcher'):
        subprocess.run([executable, '--help'], check=True, stdout=subprocess.DEVNULL)
    repository = root / 'repository'; repository.mkdir()
    def git(*args):
        subprocess.run(['git', *args], cwd=repository, check=True, capture_output=True)
    git('init', '-q')
    git('config', 'user.name', 'Installed package proof')
    git('config', 'user.email', 'proof@example.invalid')
    (repository / 'README.txt').write_text('Synthetic package verification.\n')
    git('add', 'README.txt'); git('commit', '-qm', 'Fixture')
    exchange = root / 'exchange'; exchange.mkdir()
    api.register(repository)
    subprocess.run(['/usr/bin/patchharbor', 'configure', 'exchange-directory', str(exchange)],
                   cwd=repository, check=True, stdout=subprocess.DEVNULL)
    reference = api.bundle(repository)
    snapshot = api.read_reference_snapshot(reference.path, expected_sha256=sha256(reference.path.read_bytes()).hexdigest())
    assert snapshot.runtime.artifact_sha256 == expected_runtime
    contents = root / 'task'; contents.mkdir()
    (contents / 'run.sh').write_bytes(PROBE_TASK)
    task = api.pack_task(contents, reference_bundle=reference.path, entrypoint='run.sh', output_directory=exchange)
    assert api.validate_task(task.path, reference_bundle=reference.path).binding_matches
    result = api.execute(task.path)
    assert result.process_exit_code == 0
    assert (repository / 'proof.txt').read_text() == 'verified\n'
    results = list(exchange.glob('*_Result*'))
    assert len(results) == 1, results
    result_snapshot = api.read_reference_snapshot(results[0], expected_sha256=sha256(results[0].read_bytes()).hexdigest())
    assert result_snapshot.effective.files['proof.txt'].content == b'verified\n'
    output = root / 'runtime'; output.mkdir()
    runtime = api.export_runtime(output)
    assert runtime.sha256 == expected_runtime
    # Application-owned runtimes and state must survive later package removal.
    (root / 'application-owned.pyz').write_bytes(runtime.path.read_bytes())
    print(json.dumps({'version': __version__, 'runtime_sha256': runtime.sha256,
                      'state_task_result': True, 'normal_user': True,
                      'api_origin': api.__file__}))


if __name__ == '__main__':
    main()
