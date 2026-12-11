"""Keep GnuPG and its agent tools in one installation and adapt typed path arguments."""
from pathlib import Path, PurePath
import shutil
import subprocess

from scripts.debian_package import require


class GnuPG:
    """Use native paths normally, and the matching cygpath for MSYS/Cygwin tools."""

    def __init__(self):
        executable = shutil.which('gpg')
        require(executable is not None, 'GnuPG is required for APT signing')
        self.executable = Path(executable).resolve()
        windows = self.executable.suffix.lower() == '.exe'
        self.configuration = self.executable.with_name('gpgconf.exe' if windows else 'gpgconf')
        require(self.configuration.is_file(), 'gpgconf must belong to the same GnuPG installation')
        directory = self.executable.parent
        posix_runtime = windows and any((directory / dll).is_file() for dll in ('msys-2.0.dll', 'cygwin1.dll'))
        self.converter = directory / 'cygpath.exe' if posix_runtime else None
        require(self.converter is None or self.converter.is_file(), 'MSYS/Cygwin GnuPG requires its own cygpath')

    def argument(self, value):
        """Convert only path objects; option values, identities and input stay intact."""
        if not isinstance(value, PurePath):
            return value
        if self.converter is None:
            return str(value)
        done = subprocess.run([str(self.converter), '--unix', '--', str(value)],
                              capture_output=True, timeout=10)
        require(done.returncode == 0, 'GnuPG path conversion failed')
        path = done.stdout.decode('utf-8').rstrip('\r\n')
        require(path.startswith('/') and not any(c in path for c in '\0\r\n'), 'Invalid GnuPG path conversion')
        return path

    def run(self, *args, input=None):
        return subprocess.run([str(self.executable), *(self.argument(arg) for arg in args)],
                              input=input, capture_output=True, timeout=120)

    def stop_agent(self, home):
        return subprocess.run([str(self.configuration), '--homedir', self.argument(home), '--kill', 'gpg-agent'],
                              capture_output=True, timeout=10)
