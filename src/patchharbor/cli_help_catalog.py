"""Read help from argparse's grammar in one place, without duplicating commands."""
from __future__ import annotations

import argparse
from dataclasses import dataclass


@dataclass(frozen=True)
class HelpEntry:
    name: str
    label: str
    description: str


@dataclass(frozen=True)
class HelpDocument:
    program: str
    description: str
    usage: str
    commands: tuple[HelpEntry, ...]
    arguments: tuple[HelpEntry, ...]
    options: tuple[HelpEntry, ...]
    epilog: str


def _command_entries(parser):
    entries = []
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction) or action.help == argparse.SUPPRESS:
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
            entries.append(HelpEntry(name, label, description))
    return sorted(entries, key=lambda row: row.name.casefold())



def _option_description(action, formatter):
    description = formatter._expand_help(action) if action.help else ''
    if not action.option_strings:
        return description
    traits = ['Required.' if action.required else 'Optional.']
    if isinstance(action, (argparse._AppendAction, argparse._AppendConstAction, argparse._CountAction)):
        traits.append('Repeatable.')
    if (action.nargs != 0 and action.default is not None and action.default != argparse.SUPPRESS
            and isinstance(action.default, (str, int, float)) and not isinstance(action.default, bool)
            and 'default:' not in description.lower()):
        traits.append(f'Default: {action.default}.')
    return ' '.join([description, *traits]).strip()


def parser_help_document(parser: argparse.ArgumentParser, width: int) -> HelpDocument:
    """Preserve aliases, constraints, metavars, defaults and suppressed actions."""
    formatter = parser.formatter_class(prog=parser.prog, width=width)
    formatter.add_usage(parser.usage, parser._actions, parser._mutually_exclusive_groups, prefix='')
    arguments, options = [], []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction) or action.help == argparse.SUPPRESS:
            continue
        entry = HelpEntry(action.dest, formatter._format_action_invocation(action),
                          _option_description(action, formatter))
        (options if action.option_strings else arguments).append(entry)
    return HelpDocument(parser.prog, parser.description or '', formatter.format_help().strip(),
                        tuple(_command_entries(parser)), tuple(arguments), tuple(options), parser.epilog or '')
