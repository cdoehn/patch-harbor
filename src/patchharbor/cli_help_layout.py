"""Render the actual CLI grammar as a readable, alphabetic command register."""
from __future__ import annotations

import argparse
from itertools import groupby
import re
import shutil
from textwrap import fill

from patchharbor.cli_style import interactive, paint
from patchharbor.presentation import sanitize_visible_text


_SHELL_TOKEN = re.compile(
    r"--?[A-Za-z][\w-]*|\b(?:patchharbor(?:-watcher)?|python3?|pipx|uv|systemctl|journalctl)\b"
)


class HelpLayout:
    """Lay out uncolored text first, then decorate its semantic roles."""

    def __init__(self, stream=None):
        self.stream = stream
        self.width = max(24, min(100, shutil.get_terminal_size((80, 24)).columns - 2))
        self.unicode = interactive(stream)
        self.lines: list[str] = []

    def tone(self, text: str, role: str) -> str:
        return paint(text, self.stream, 'help_' + role)

    def shell(self, text: str) -> str:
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

    def entry(self, label: str, description: str, *, last: bool = True,
              tree: bool = False, role: str = 'command') -> None:
        branch = ('└─ ' if last else '├─ ') if self.unicode else ('`- ' if last else '+- ')
        lead = branch if tree else ''
        self.lines.append(self.tone(lead, 'rule') + self.tone(label, role))
        if description:
            continuation = ('   ' if last else ('│  ' if self.unicode else '|  ')) if tree else ''
            self.paragraph(description, prefix=continuation + '  ')

    def finish(self) -> str:
        return '\n'.join(self.lines).strip() + '\n'


def _command_entries(parser):
    entries = []
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        descriptions = {choice.dest: choice.help for choice in action._choices_actions}
        seen = set()
        for name, child in action.choices.items():
            if id(child) in seen:
                continue
            seen.add(id(child))
            description = descriptions.get(name, child.description or '')
            if description == argparse.SUPPRESS:
                continue
            aliases = [alias for alias, candidate in action.choices.items()
                       if candidate is child and alias != name]
            label = name + (' (alias: ' + ', '.join(aliases) + ')' if aliases else '')
            entries.append((name, label, description))
    return sorted(entries, key=lambda row: row[0].casefold())


def render_parser_help(parser: argparse.ArgumentParser, stream=None) -> str:
    """Render help without invoking commands, reading a repo or changing its parser."""
    layout = HelpLayout(stream)
    layout.lines.append(layout.tone(parser.prog + ' / help', 'heading'))
    layout.lines.append(layout.tone(('─' if layout.unicode else '-') * min(88, layout.width), 'rule'))
    if parser.description:
        layout.prose(parser.description)
    formatter = parser.formatter_class(prog=parser.prog, width=layout.width)
    formatter.add_usage(parser.usage, parser._actions, parser._mutually_exclusive_groups, prefix='')
    layout.heading('Usage')
    layout.lines.extend(layout.shell(line) for line in formatter.format_help().strip().splitlines())
    commands = _command_entries(parser)
    if commands:
        layout.heading('Commands')
        for letter, rows in groupby(commands, key=lambda row: row[0][0].upper()):
            layout.lines.append('')
            layout.lines.append(layout.tone(letter, 'heading'))
            entries = list(rows)
            for index, (_, label, description) in enumerate(entries):
                layout.entry(label, description, last=index == len(entries) - 1, tree=True)
    for title, optional in (('Arguments', False), ('Options', True)):
        actions = [action for action in parser._actions
                   if not isinstance(action, argparse._SubParsersAction)
                   and action.help != argparse.SUPPRESS and bool(action.option_strings) == optional]
        if actions:
            layout.heading(title)
        for action in actions:
            layout.entry(formatter._format_action_invocation(action), formatter._expand_help(action),
                         role='option' if optional else 'literal')
    if parser.epilog:
        layout.heading('Details and next steps')
        layout.prose(parser.epilog)
    return layout.finish()
