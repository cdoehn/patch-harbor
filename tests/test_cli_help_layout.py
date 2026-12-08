"""Help must preserve the executable grammar and remain a read-only operation."""
import argparse
import io

import pytest

from patchharbor.cli import main
from patchharbor.cli_parser import _build_parser


def test_root_register_keeps_commands_aliases_and_guidance():
    parser = _build_parser()
    text = parser.format_help()
    assert 'Commands' in text and 'Usage' in text
    commands = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    for name in commands.choices:
        assert name in text
    assert 'execute (alias: apply)' in text
    assert text.index('bundle\n') < text.index('configure\n') < text.index('execute (alias: apply)')
    assert 'patchharbor COMMAND --help' in text


def test_nested_help_keeps_all_options_but_hides_internal_execute_mode():
    parser = _build_parser()
    commands = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    execute = commands.choices['execute'].format_help()
    assert '--automatic' not in execute
    assert all(value in execute for value in ('TASK_ZIP', '--dry-run', '--timeout', '--force', 'Next:'))
    configure = commands.choices['configure'].format_help()
    assert all(value in configure for value in ('archive-dir', 'bundle-suffix', 'exchange-directory', 'show'))
    assert '\x1b' not in configure


class Terminal(io.StringIO):
    def isatty(self):
        return True


def help_output(arguments, stream):
    with pytest.raises(SystemExit) as exited:
        main(arguments, stdout=stream, stderr=io.StringIO())
    assert exited.value.code == 0
    return stream.getvalue()


@pytest.mark.parametrize('arguments', [
    ['--help'], ['configure', '--help'], ['configure', 'archive-dir', '--help'],
    ['watcher', 'poll', '--help'], ['apply', '--help'],
])
def test_help_uses_injected_output_without_observing_repository(monkeypatch, arguments):
    import patchharbor.cli as cli
    def forbidden(*args, **kwargs):
        pytest.fail('Help must not observe or execute repository operations')
    monkeypatch.setattr(cli.api, 'repositories', forbidden)
    monkeypatch.setattr(cli.api, 'execute', forbidden)
    monkeypatch.delenv('NO_COLOR', raising=False)
    monkeypatch.setenv('TERM', 'xterm-256color')
    text = help_output(arguments, Terminal())
    assert '\x1b[' in text
    assert 'Usage' in text and 'Options' in text


@pytest.mark.parametrize('arguments', [
    ['--plain', '--help'], ['--help', '--plain'],
    ['--no-color', 'configure', '--help'], ['configure', '--help', '--no-color'],
])
def test_help_honors_output_flags_even_after_help(monkeypatch, arguments):
    monkeypatch.delenv('NO_COLOR', raising=False)
    text = help_output(arguments, Terminal())
    assert '\x1b' not in text
    if '--plain' in arguments:
        assert text.isascii()


@pytest.mark.parametrize('environment', [{'NO_COLOR': ''}, {'TERM': 'dumb'}])
def test_help_honors_colorless_terminal_environments(monkeypatch, environment):
    for key, value in environment.items():
        monkeypatch.setenv(key, value)
    assert '\x1b' not in help_output(['--help'], Terminal())


def test_redirected_help_is_plain_and_ascii_terminal_has_safe_branches(monkeypatch):
    monkeypatch.setenv('TERM', 'xterm-256color')
    class AsciiTerminal(Terminal):
        encoding = 'ascii'
    assert '\x1b' not in help_output(['--help'], io.StringIO())
    help_output(['--help'], AsciiTerminal()).encode('ascii')


def test_usage_error_is_kept_on_supplied_stderr():
    stdout, stderr = io.StringIO(), io.StringIO()
    with pytest.raises(SystemExit) as exited:
        main(['--unknown-option'], stdout=stdout, stderr=stderr)
    assert exited.value.code == 2
    assert not stdout.getvalue()
    assert 'error:' in stderr.getvalue() and 'usage:' in stderr.getvalue()


def test_narrow_help_wraps_description_without_losing_public_flags(monkeypatch):
    monkeypatch.setenv('COLUMNS', '44')
    text = help_output(['watcher', 'poll', '--help'], io.StringIO())
    assert '--poll-interval' in text and '--interval' in text and 'SECONDS' in text
    assert all(len(line) <= 42 for line in text.splitlines())


@pytest.mark.parametrize('topic', ['workflow', 'installation', 'packages', 'watcher', 'monitor', 'scripts', 'troubleshooting', 'cache'])
def test_operator_topics_share_layout_and_preserve_instructions(monkeypatch, topic):
    from patchharbor.cli_help import help_topic
    monkeypatch.setenv('COLUMNS', '160')
    stream = io.StringIO()
    assert main(['help', topic], stdout=stream, stderr=io.StringIO()) == 0
    text = stream.getvalue()
    assert 'patchharbor help ' + topic in text
    assert '\x1b' not in text
    # Case and whitespace may change for headings/wrapping; no word may disappear.
    source_words = help_topic(topic).lower().split()
    result_words = text.lower().split()
    for word in source_words:
        assert word in result_words


@pytest.mark.parametrize('arguments', [['--help'], ['poll', '--help'], ['poll', '--help', '--plain']])
def test_standalone_watcher_help_never_installs_or_runs_watcher(monkeypatch, arguments):
    from patchharbor_watcher import cli as watcher
    def forbidden(*args, **kwargs):
        pytest.fail('Help must not start or configure the watcher')
    for name in ('_install_systemd_user_unit', 'run_polling_watcher', 'run_repository_watcher'):
        monkeypatch.setattr(watcher, name, forbidden)
    monkeypatch.setattr(watcher.api, 'repositories', forbidden)
    stream = io.StringIO()
    with pytest.raises(SystemExit) as exited:
        watcher.main(arguments, stdout=stream, stderr=io.StringIO())
    assert exited.value.code == 0
    assert 'patchharbor-watcher' in stream.getvalue() and 'Usage' in stream.getvalue()
    assert '--plain' in stream.getvalue() and '--no-color' in stream.getvalue()


def command_routes(parser, route=()):
    yield route, parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, child in action.choices.items():
                yield from command_routes(child, (*route, name))


def test_every_public_command_and_alias_is_reachable_without_running_it(monkeypatch):
    monkeypatch.setenv('COLUMNS', '120')
    for route, parser in command_routes(_build_parser()):
        text = help_output([*route, '--help'], io.StringIO())
        for action in parser._actions:
            if action.help == argparse.SUPPRESS:
                assert all(flag not in text for flag in action.option_strings)
                continue
            if isinstance(action, argparse._SubParsersAction):
                assert 'Next: ' + parser.prog + ' COMMAND --help' in text
                for child in action.choices:
                    assert child in text
            else:
                for flag in action.option_strings:
                    assert flag in text, (route, flag)


def test_declared_constraints_choices_and_repeatability_survive_custom_formatting():
    from patchharbor.cli_help_parser import HelpArgumentParser
    parser = HelpArgumentParser(prog='sample')
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--left', action='store_true', help='Choose the left input.')
    selection.add_argument('--right', action='store_true', help='Choose the right input.')
    parser.add_argument('--item', action='append', required=True, help='Add one item.')
    parser.add_argument('--format', choices=['pretty', 'json'], default='pretty')
    parser.add_argument('--internal', help=argparse.SUPPRESS)
    text = parser.format_help()
    assert '--left | --right' in text
    assert 'Repeatable.' in text and 'Required.' in text
    assert '{pretty,json}' in text and 'Default: pretty.' in text
    assert '--internal' not in text


def test_suppressed_commands_and_terminal_escape_sequences_do_not_leak():
    from patchharbor.cli_help_parser import HelpArgumentParser
    parser = HelpArgumentParser(prog='sample\x1b[2J', description='Visible\x1b[0m description')
    children = parser.add_subparsers(metavar='COMMAND')
    children.add_parser('hidden', help=argparse.SUPPRESS)
    children.add_parser('visible', aliases=['alias'], help='Visible command')
    text = parser.format_help()
    assert '\x1b' not in text
    assert 'hidden' not in text
    assert 'visible (alias: alias)' in text


def test_help_output_policy_does_not_leak_to_the_next_request(monkeypatch):
    monkeypatch.setenv('TERM', 'xterm-256color')
    monkeypatch.delenv('NO_COLOR', raising=False)
    assert '\x1b' not in help_output(['--plain', '--help'], Terminal())
    assert '\x1b[' in help_output(['--help'], Terminal())
    assert '\x1b' not in help_output(['--help'], io.StringIO())
