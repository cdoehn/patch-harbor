"""Regression coverage for native shell selection and byte-preserving transport."""
import subprocess

import pytest

from tests import bash_support as bash

pytestmark = pytest.mark.packaging


@pytest.mark.parametrize('git_location', ['cmd/git.exe', 'bin/git.exe', 'mingw64/bin/git.exe'])
def test_git_bash_is_selected_even_when_path_bash_is_the_wsl_launcher(tmp_path, monkeypatch, git_location):
    root = (tmp_path / 'Git with spaces').resolve()
    git, native = root / git_location, root / 'bin/bash.exe'
    for path in (git, native, root / 'usr/bin/msys-2.0.dll'):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    wsl = tmp_path / 'Windows/System32/bash.exe'
    wsl.parent.mkdir(parents=True)
    wsl.touch()
    monkeypatch.setattr(bash, 'IS_WINDOWS', True)
    monkeypatch.setattr(bash.shutil, 'which', lambda name: str(git if name == 'git' else wsl))
    monkeypatch.setattr(bash.os, 'get_exec_path', lambda: [str(wsl.parent)])
    assert bash.find_native_bash() == native


def test_native_bash_on_path_is_found_behind_a_wsl_launcher(tmp_path, monkeypatch):
    wsl, native = (tmp_path / 'System32/bash.exe').resolve(), (tmp_path / 'cygwin/bin/bash.exe').resolve()
    for path in (wsl, native, native.with_name('cygwin1.dll')):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    monkeypatch.setattr(bash, 'IS_WINDOWS', True)
    monkeypatch.setattr(bash.shutil, 'which', lambda name: str(wsl) if name == 'bash' else None)
    monkeypatch.setattr(bash.os, 'get_exec_path', lambda: [str(wsl.parent), str(native.parent)])
    assert bash.find_native_bash() == native


def test_a_wsl_launcher_alone_never_executes_or_silently_skips_the_proof(tmp_path, monkeypatch):
    wsl = tmp_path / 'System32/bash.exe'
    wsl.parent.mkdir()
    wsl.touch()
    monkeypatch.setattr(bash, 'IS_WINDOWS', True)
    monkeypatch.setattr(bash.shutil, 'which', lambda name: str(wsl) if name == 'bash' else None)
    monkeypatch.setattr(bash.os, 'get_exec_path', lambda: [str(wsl.parent)])
    calls = []
    monkeypatch.setattr(bash.subprocess, 'run', lambda *args, **kwargs: calls.append(args))
    with pytest.raises(AssertionError, match='Native Bash is required'):
        bash.run_bash(b'printf proof\n')
    assert not calls


def test_posix_bash_is_resolved_without_windows_runtime_files(tmp_path, monkeypatch):
    native = (tmp_path / 'bash').resolve()
    native.touch()
    monkeypatch.setattr(bash, 'IS_WINDOWS', False)
    monkeypatch.setattr(bash.shutil, 'which', lambda name: str(native))
    assert bash.find_native_bash() == native


def test_script_transport_preserves_utf8_and_lf(tmp_path, monkeypatch):
    executable = (tmp_path / 'native bash').resolve()
    monkeypatch.setattr(bash, 'find_native_bash', lambda: executable)
    script = 'probe() {\n  printf "Grüße\\n"\n}\nprobe\n'.encode('utf-8')
    calls = []

    def invoke(command, **kwargs):
        calls.append((command, kwargs))
        assert kwargs['input'] == script and not kwargs.get('text') and 'encoding' not in kwargs
        assert b'\r' not in kwargs['input']
        return subprocess.CompletedProcess(command, 0, 'Grüße\n'.encode(), b'')

    monkeypatch.setattr(bash.subprocess, 'run', invoke)
    assert bash.run_bash(script) == 'Grüße\n'
    assert calls[0][0] == [str(executable), '--noprofile', '--norc', '-s']


def test_failed_native_completion_reports_the_actual_shell_error(tmp_path, monkeypatch):
    monkeypatch.setattr(bash, 'find_native_bash', lambda: tmp_path / 'bash')
    monkeypatch.setattr(bash.subprocess, 'run', lambda command, **kwargs:
                        subprocess.CompletedProcess(command, 2, b'probe output\n', b'actual syntax error\n'))
    with pytest.raises(AssertionError, match='actual syntax error') as error:
        bash.run_bash(b'invalid script\n')
    assert 'exited 2' in str(error.value) and 'probe output' in str(error.value)


def test_text_input_is_rejected_before_starting_a_shell(monkeypatch):
    calls = []
    monkeypatch.setattr(bash, 'find_native_bash', lambda: calls.append('resolved'))
    with pytest.raises(TypeError, match='must be bytes'):
        bash.run_bash('text input\n')
    assert not calls
