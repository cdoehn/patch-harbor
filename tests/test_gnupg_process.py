"""Exercise the native/MSYS process boundary on every host, including Linux Apply."""
from pathlib import PureWindowsPath
import subprocess

import pytest

from scripts import gnupg_process as process


def installation(tmp_path, monkeypatch, runtime=None):
    directory = (tmp_path / 'GnuPG tools').resolve()
    directory.mkdir()
    for name in ('gpg.exe', 'gpgconf.exe', *(() if runtime is None else (runtime, 'cygpath.exe'))):
        (directory / name).touch()
    monkeypatch.setattr(process.shutil, 'which', lambda name: str(directory / 'gpg.exe'))
    return directory


@pytest.mark.parametrize('runtime', ['msys-2.0.dll', 'cygwin1.dll'])
@pytest.mark.parametrize('home,converted', [
    (PureWindowsPath(r'C:\Users\runner name\keyring'), '/c/Users/runner name/keyring'),
    (PureWindowsPath(r'\\server\share\keyring'), '//server/share/keyring'),
])
def test_posix_gpg_and_its_agent_use_converted_paths(tmp_path, monkeypatch, runtime, home, converted):
    directory = installation(tmp_path, monkeypatch, runtime)
    source, output = home / 'Release', home / 'Release.gpg'
    paths = {str(home): converted, str(source): converted + '/Release', str(output): converted + '/Release.gpg'}
    calls = []

    def invoke(command, **kwargs):
        if command[0] == str(directory / 'cygpath.exe'):
            assert command[1:3] == ['--unix', '--']
            return subprocess.CompletedProcess(command, 0, (paths[command[3]] + '\n').encode(), b'')
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, b'', b'')

    monkeypatch.setattr(process.subprocess, 'run', invoke)
    tools = process.GnuPG()
    identity = r'identity\value is not a path'
    tools.run('--homedir', home, '--local-user', identity, '--output', output, '--detach-sign', source, input=b'phrase\n')
    tools.stop_agent(home)
    assert calls[0][0] == [str(directory / 'gpg.exe'), '--homedir', converted, '--local-user', identity,
                           '--output', paths[str(output)], '--detach-sign', paths[str(source)]]
    assert calls[0][1]['input'] == b'phrase\n'
    assert calls[1][0] == [str(directory / 'gpgconf.exe'), '--homedir', converted, '--kill', 'gpg-agent']


def test_native_gpg_preserves_paths_and_does_not_use_an_unrelated_converter(tmp_path, monkeypatch):
    directory = installation(tmp_path, monkeypatch)
    # A nearby helper alone is not evidence that native GnuPG uses MSYS paths.
    (directory / 'cygpath.exe').touch()
    calls = []
    monkeypatch.setattr(process.subprocess, 'run', lambda command, **kwargs: calls.append(command))
    tools = process.GnuPG()
    home = PureWindowsPath(r'C:\Users\native user\keyring')
    tools.run('--homedir', home, '--list-keys')
    tools.stop_agent(home)
    assert calls == [[str(directory / 'gpg.exe'), '--homedir', str(home), '--list-keys'],
                     [str(directory / 'gpgconf.exe'), '--homedir', str(home), '--kill', 'gpg-agent']]


@pytest.mark.parametrize('exit_code,stdout', [(2, b''), (0, b'C:/still-native'), (0, b'/valid\n/injected\n')])
def test_failed_or_invalid_conversion_never_starts_gpg(tmp_path, monkeypatch, exit_code, stdout):
    directory = installation(tmp_path, monkeypatch, 'msys-2.0.dll')
    calls = []

    def invoke(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, exit_code, stdout, b'diagnostic')

    monkeypatch.setattr(process.subprocess, 'run', invoke)
    with pytest.raises(ValueError, match='[Gg]nuPG path conversion'):
        process.GnuPG().run('--homedir', PureWindowsPath(r'C:\keyring'), '--import', input=b'private material')
    assert len(calls) == 1 and calls[0][0] == str(directory / 'cygpath.exe')


def test_agent_tools_must_come_from_the_selected_installation(tmp_path, monkeypatch):
    directory = installation(tmp_path, monkeypatch)
    (directory / 'gpgconf.exe').unlink()
    with pytest.raises(ValueError, match='same GnuPG installation'):
        process.GnuPG()
