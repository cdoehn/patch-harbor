"""Run generated completion scripts with native Bash and unchanged byte input."""
import os
from pathlib import Path
import shutil
import subprocess

from tests.platform_support import IS_WINDOWS


def find_native_bash():
    """Resolve an absolute Bash executable, excluding Windows' WSL launcher."""
    found = shutil.which('bash')
    if not IS_WINDOWS:
        return Path(found).resolve() if found else None
    candidates = []
    git = shutil.which('git')
    if git:
        directory = Path(git).resolve().parent
        for root in (directory, *list(directory.parents)[:2]):
            candidates.extend((root / 'bin/bash.exe', root / 'usr/bin/bash.exe', root / 'bash.exe'))
    if found:
        candidates.append(Path(found))
    candidates.extend(Path(directory) / 'bash.exe' for directory in os.get_exec_path() if directory)
    for candidate in dict.fromkeys(candidates):
        if not candidate.is_file():
            continue
        candidate = candidate.resolve()
        # Git for Windows' bin/bash.exe delegates to usr/bin; Cygwin and MSYS
        # also ship Bash directly beside their runtime DLL. WSL has neither.
        runtime_dirs = (candidate.parent, candidate.parent.parent / 'usr/bin')
        if any((directory / dll).is_file() for directory in runtime_dirs
               for dll in ('msys-2.0.dll', 'cygwin1.dll')):
            return candidate
    return None


def run_bash(script):
    """Preserve UTF-8/LF input and retain process diagnostics on a failed proof."""
    if not isinstance(script, bytes):
        raise TypeError('Bash script input must be bytes to preserve line endings')
    executable = find_native_bash()
    assert executable is not None, 'Native Bash is required for the completion proof; use Git Bash on Windows'
    result = subprocess.run([str(executable), '--noprofile', '--norc', '-s'], input=script,
                            capture_output=True, check=False)
    assert result.returncode == 0, (f'{executable} exited {result.returncode}\n'
                                   + result.stdout.decode('utf-8', errors='replace')
                                   + result.stderr.decode('utf-8', errors='replace'))
    return result.stdout.decode('utf-8')
