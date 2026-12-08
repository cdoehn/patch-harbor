"""Render the actual CLI grammar as a readable, alphabetic command register."""
from __future__ import annotations

from itertools import groupby
import os
import re
import shutil
from textwrap import fill

from patchharbor.cli_style import interactive, paint
from patchharbor.cli_help_catalog import parser_help_document
from patchharbor.presentation import sanitize_visible_text


_SHELL_TOKEN = re.compile(
    r"--?[A-Za-z][\w-]*|\b(?:patchharbor(?:-watcher)?|python3?|pipx|uv|systemctl|journalctl)\b"
)


def _terminal_columns(stream):
    try:
        return os.get_terminal_size(stream.fileno()).columns
    except (AttributeError, OSError, TypeError, ValueError):
        return shutil.get_terminal_size((80, 24)).columns


def _unicode_supported(stream):
    if not interactive(stream) or os.environ.get('TERM') == 'dumb':
        return False
    try:
        '─├└│'.encode(getattr(stream, 'encoding', None) or 'utf-8')
    except (LookupError, UnicodeEncodeError):
        return False
    return True


class HelpLayout:
    """Lay out uncolored text first, then decorate its semantic roles."""

    def __init__(self, stream=None):
        self.stream = stream
        self.width = max(24, min(100, _terminal_columns(stream) - 2))
        self.unicode = _unicode_supported(stream)
        self.lines: list[str] = []

    def tone(self, text: str, role: str) -> str:
        if os.environ.get('TERM') == 'dumb':
            return sanitize_visible_text(text)
        return paint(text, self.stream, 'help_' + role)

    def shell(self, text: str) -> str:
        text = sanitize_visible_text(text)
        parts, start = [], 0
        for token in _SHELL_TOKEN.finditer(text):
            parts.append(text[start:token.start()])
            role = 'option' if token.group().startswith('-') else 'literal'
            parts.append(self.tone(token.group(), role))
            start = token.end()
        parts.append(text[start:])
        return ''.join(parts)

    def heading(self, title: str) -> None:
        self.lines.append('')
        rule = ('─' if self.unicode else '-') * max(0, min(42, self.width - len(title) - 2))
        self.lines.append(self.tone(title, 'heading') + (self.tone('  ' + rule, 'rule') if rule else ''))

    def paragraph(self, text: str, *, prefix: str = '') -> None:
        clean = sanitize_visible_text(text)
        wrapped = fill(clean, width=self.width, initial_indent=prefix,
                       subsequent_indent=prefix, break_long_words=False, break_on_hyphens=False)
        self.lines.extend(self.shell(line) for line in wrapped.splitlines())

    def prose(self, text: str) -> None:
        for index, paragraph in enumerate(text.strip().split('\n\n')):
            if index:
                self.lines.append('')
            # Keep explicit shell examples, code and lists on separate lines.
            if any(line.startswith('  ') for line in paragraph.splitlines()):
                for line in paragraph.splitlines():
                    indent = len(line) - len(line.lstrip())
                    self.paragraph(line.strip(), prefix=' ' * indent)
            else:
                self.paragraph(paragraph)

    def manual(self, text: str) -> None:
        """Retain the installed manual's sections, code lines and indentation."""
        paragraph = []
        for line in text.splitlines():
            if line and not line[0].isspace() and line.isupper():
                if paragraph:
                    self.prose('\n'.join(paragraph))
                    paragraph = []
                self.heading(line.title())
            else:
                paragraph.append(line)
        if paragraph:
            self.prose('\n'.join(paragraph))

    def entry(self, label: str, description: str, *, last: bool = True,
              tree: bool = False, role: str = 'command') -> None:
        branch = ('└─ ' if last else '├─ ') if self.unicode else ('`- ' if last else '+- ')
        lead = branch if tree else ''
        label = fill(sanitize_visible_text(label), width=self.width - len(lead),
                     break_long_words=False, break_on_hyphens=False)
        for index, line in enumerate(label.splitlines()):
            self.lines.append(self.tone(lead if index == 0 else ' ' * len(lead), 'rule')
                              + self.tone(line, role))
        if description:
            continuation = ('   ' if last else ('│  ' if self.unicode else '|  ')) if tree else ''
            self.paragraph(description, prefix=continuation + '  ')

    def finish(self) -> str:
        text = '\n'.join(self.lines).strip() + '\n'
        encoding = getattr(self.stream, 'encoding', None)
        return text.encode(encoding, errors='backslashreplace').decode(encoding) if encoding else text


def render_parser_help(parser, stream=None) -> str:
    """Render help without invoking commands, reading a repo or changing its parser."""
    layout = HelpLayout(stream)
    document = parser_help_document(parser, layout.width)
    layout.lines.append(layout.tone(document.program + ' / help', 'heading'))
    layout.lines.append(layout.tone(('─' if layout.unicode else '-') * min(88, layout.width), 'rule'))
    if document.description:
        layout.prose(document.description)
    layout.heading('Usage')
    layout.lines.extend(layout.shell(line) for line in document.usage.splitlines())
    commands = document.commands
    if commands:
        layout.heading('Commands')
        for letter, rows in groupby(commands, key=lambda row: row.name[0].upper()):
            layout.lines.append('')
            layout.lines.append(layout.tone(letter, 'heading'))
            entries = list(rows)
            for index, entry in enumerate(entries):
                layout.entry(entry.label, entry.description, last=index == len(entries) - 1, tree=True)
        layout.lines.append('')
        layout.paragraph('Next: ' + document.program + ' COMMAND --help for a command or subgroup.')
    for title, entries, role in (('Arguments', document.arguments, 'literal'),
                                 ('Options', document.options, 'option')):
        if entries:
            layout.heading(title)
        for entry in entries:
            layout.entry(entry.label, entry.description, role=role)
    if document.epilog:
        layout.heading('Details and next steps')
        layout.manual(document.epilog)
    return layout.finish()


def render_manual_help(topic: str, text: str, stream=None) -> str:
    """Use the same semantic layout for the installed English operator topics."""
    layout = HelpLayout(stream)
    layout.lines.append(layout.tone('patchharbor help ' + topic + ' / help', 'heading'))
    layout.lines.append(layout.tone(('─' if layout.unicode else '-') * min(88, layout.width), 'rule'))
    layout.manual(text)
    return layout.finish()
