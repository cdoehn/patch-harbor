"""Shared parser output boundary; parsing never performs a product operation."""
from __future__ import annotations

import argparse
import sys

from patchharbor.cli_help_layout import render_parser_help
from patchharbor.cli_style import paint


class HelpArgumentParser(argparse.ArgumentParser):
    """Keep exact parsing and route styled help to the caller's actual stream."""

    def bind_output(self, stdout, stderr):
        """Use the caller's streams for help, version output and usage errors."""
        self._help_stdout, self._help_stderr = stdout, stderr
        for action in self._actions:
            if isinstance(action, argparse._SubParsersAction):
                for child in dict.fromkeys(action.choices.values()):
                    child.bind_output(stdout, stderr)

    def format_help(self):
        return render_parser_help(self)

    def print_help(self, file=None):
        stream = getattr(self, '_help_stdout', sys.stdout) if file is None else file
        stream.write(render_parser_help(self, stream))

    def _print_message(self, message, file=None):
        stream = sys.stderr if file is None else file
        if stream is sys.stderr:
            stream = getattr(self, '_help_stderr', stream)
        elif stream is sys.stdout:
            stream = getattr(self, '_help_stdout', stream)
        if message:
            role = 'error' if stream is getattr(self, '_help_stderr', sys.stderr) else 'heading'
            super()._print_message(paint(message, stream, role), stream)

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('allow_abbrev', False)
        # argparse's own 3.14 colors must not bypass the shared output policy.
        if sys.version_info >= (3, 14):
            kwargs.setdefault('color', False)
        super().__init__(*args, **kwargs)
        self.add_argument('--plain', action='store_true', default=argparse.SUPPRESS,
                          help='use undecorated, colorless output')
        self.add_argument('--no-color', action='store_true', default=argparse.SUPPRESS,
                          help='disable console colors')
