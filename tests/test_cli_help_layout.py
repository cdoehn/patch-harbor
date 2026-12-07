"""Help must preserve the executable grammar and remain a read-only operation."""
import argparse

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
