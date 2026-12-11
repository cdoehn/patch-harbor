"""Generate installed Bash completions and manpages from the actual CLI parsers."""
from __future__ import annotations

import argparse
import gzip
from io import BytesIO
import json
import os
from pathlib import Path
import shlex
import sys


class PackageHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Keep generated option labels identical across supported Python versions."""

    def _format_action_invocation(self, action):
        if not action.option_strings:
            default = self._get_default_metavar_for_positional(action)
            return self._metavar_formatter(action, default)(1)[0]
        if action.nargs == 0:
            return ', '.join(action.option_strings)
        arguments = self._format_args(action, self._get_default_metavar_for_optional(action))
        return ', '.join(option + ' ' + arguments for option in action.option_strings)


def command_tree(parser, path=()):
    """Capture parser structure without parsing arguments or executing commands."""
    children = {}
    options, values, arguments = set(), {}, set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            children.update(action.choices)
        else:
            options.update(action.option_strings)
            if action.choices is not None:
                if not action.option_strings:
                    arguments.update(str(value) for value in action.choices)
                for option in action.option_strings:
                    values[option] = [str(value) for value in action.choices]
    original_formatter = parser.formatter_class
    try:
        parser.formatter_class = PackageHelpFormatter
        help_text = parser.format_help()
    finally:
        parser.formatter_class = original_formatter
    result = [{'path': list(path), 'options': sorted(options), 'values': values,
               'commands': sorted(children), 'arguments': sorted(arguments), 'help': help_text}]
    for name, child in sorted(children.items()):
        result.extend(command_tree(child, (*path, name)))
    return result


def completion(program, commands):
    """Complete command paths, options, choice arguments and ordinary filenames."""
    function = '_' + program.replace('-', '_')
    lines = [function + '() {', '  local path="" word key prev="" i',
             '  for ((i=1; i<COMP_CWORD; i++)); do', '    word=${COMP_WORDS[i]}',
             '    case "$path|$word" in']
    for node in commands:
        path = ' '.join(node['path'])
        for child in node['commands']:
            key = path + '|' + child
            new = (path + ' ' + child).strip()
            lines.append(f'      {shlex.quote(key)}) path={shlex.quote(new)} ;;')
    lines += ['    esac', '    prev=$word', '  done', '  local choices=""',
              '  case "$path|$prev" in']
    for node in commands:
        for option, values in sorted(node['values'].items()):
            key = ' '.join(node['path']) + '|' + option
            lines.append(f'    {shlex.quote(key)}) choices={shlex.quote(" ".join(values))} ;;')
    lines += ['  esac', '  if [[ -z $choices ]]; then', '    case "$path" in']
    for node in commands:
        choices = ' '.join(node['commands'] + node['options'] + node['arguments'])
        lines.append(f'      {shlex.quote(" ".join(node["path"]))}) choices={shlex.quote(choices)} ;;')
    lines += ['    esac', '  fi',
              '  mapfile -t COMPREPLY < <(compgen -W "$choices" -- "${COMP_WORDS[COMP_CWORD]}")',
              '}', f'complete -o default -F {function} {shlex.quote(program)}', '']
    return '\n'.join(lines).encode()


def manpage(program, commands, topics):
    def escape(text):
        return '\n'.join('\\&' + line.replace('\\', '\\e') for line in text.splitlines())
    lines = [f'.TH "{program.upper()}" "1" "" "PatchHarbor" "User Commands"',
             '.SH NAME', escape(program + ' - exchange and execute repository-bound bundles')]
    for node in commands:
        heading = ' '.join(node['path']).upper() or 'SYNOPSIS AND OPTIONS'
        lines += [f'.SH "{heading}"', '.nf', escape(node['help']), '.fi']
    for topic, body in sorted(topics.items()):
        lines += [f'.SH "MANUAL: {topic.upper()}"', '.nf', escape(body), '.fi']
    # gzip.compress(mtime=0) used a platform OS header byte on Python 3.11/3.12.
    # GzipFile emits the portable header on every supported interpreter.
    output = BytesIO()
    with gzip.GzipFile(filename='', mode='wb', fileobj=output, mtime=0) as compressed:
        compressed.write(('\n'.join(lines) + '\n').encode())
    return output.getvalue()


def generate(source):
    # The source is the just-audited wheel, extracted to a private build directory.
    os.environ.update(COLUMNS='100', LINES='24', TERM='dumb', NO_COLOR='1')
    sys.path.insert(0, str(source))
    from patchharbor.cli_parser import _build_parser
    from patchharbor.cli_help import TOPICS, help_topic
    from patchharbor_watcher.cli import _build_parser as watcher_parser
    documents = {}
    for program, parser in (('patchharbor', _build_parser()), ('patchharbor-watcher', watcher_parser())):
        nodes = command_tree(parser)
        topics = {topic: help_topic(topic) for topic in TOPICS} if program == 'patchharbor' else {}
        documents[f'usr/share/bash-completion/completions/{program}'] = completion(program, nodes).hex()
        documents[f'usr/share/man/man1/{program}.1.gz'] = manpage(program, nodes, topics).hex()
    return documents


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', required=True, type=Path)
    parser.add_argument('--output-json', required=True, type=Path)
    args = parser.parse_args()
    args.output_json.write_text(json.dumps(generate(args.source_root), sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
