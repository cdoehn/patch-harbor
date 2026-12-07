"""Request-local human decoration; machine and child streams remain separate."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import os

from patchharbor.presentation import sanitize_visible_text


@dataclass(frozen=True)
class HumanStyle:
    plain: bool = False
    no_color: bool = False


_STYLE = ContextVar('patchharbor_cli_style', default=HumanStyle())
COLORS = {'heading': '\x1b[1;36m', 'success': '\x1b[32m', 'error': '\x1b[31m',
          'next': '\x1b[35m', 'detail': '\x1b[90m'}
COLORS.update({
    'help_heading': '\x1b[1;38;2;255;204;136m',
    'help_command': '\x1b[1;38;2;244;183;206m',
    'help_option': '\x1b[1;38;2;195;203;255m',
    'help_literal': '\x1b[38;2;165;229;224m',
    'help_rule': '\x1b[38;2;168;132;155m',
})


@contextmanager
def human_style(arguments):
    options = list(arguments)
    if '--' in options:
        options = options[:options.index('--')]
    token = _STYLE.set(HumanStyle('--plain' in options, '--no-color' in options))
    try:
        yield
    finally:
        _STYLE.reset(token)


def interactive(stream) -> bool:
    try:
        return bool(stream.isatty()) and not _STYLE.get().plain
    except (AttributeError, OSError):
        return False


def paint(text: str, stream, role='detail') -> str:
    text = sanitize_visible_text(text)
    if interactive(stream) and not _STYLE.get().no_color and 'NO_COLOR' not in os.environ:
        return COLORS[role] + text + '\x1b[0m'
    return text


def summary_heading(text: str, stream, *, success=True) -> None:
    if interactive(stream):
        prefix = '✓ ' if success else '✗ '
        value = paint(prefix + text, stream, 'success' if success else 'error')
        encoding = getattr(stream, 'encoding', None)
        if encoding:
            value = value.encode(encoding, errors='backslashreplace').decode(encoding)
        print('\n' + value, file=stream)


def render_help(text: str, stream) -> str:
    if not interactive(stream):
        return text
    lines = []
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        role = 'heading' if stripped.startswith('usage:') or stripped.endswith(':') or stripped.isupper() else 'detail'
        if stripped.startswith(('patchharbor ', 'python ', 'systemctl ', 'journalctl ')):
            role = 'next'
        lines.append(paint(line, stream, role))
    return ''.join(lines)
