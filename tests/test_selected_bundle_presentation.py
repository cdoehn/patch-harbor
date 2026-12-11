"""Only the chosen artifact receives a distinct, terminal-safe human accent."""
from io import StringIO

import pytest
from patchharbor.presentation import StreamingConsole, _COLORS
from patchharbor.progress import ActivityEvent, activity, observe_activity


class Terminal(StringIO):
    def isatty(self):
        return True


@pytest.mark.parametrize('plain,color', [(False, True), (False, False), (True, True)])
def test_selected_name_has_its_own_color_only_when_enabled(monkeypatch, plain, color):
    monkeypatch.delenv('NO_COLOR', raising=False)
    monkeypatch.setenv('TERM', 'xterm-256color')
    out = Terminal()
    console = StreamingConsole(out, color_enabled=color, plain=plain)
    try:
        console.observe(ActivityEvent('SELECT', 'Selected bundle: chosen.zip from 3 matches',
                                      'success', selected_file='chosen.zip'))
    finally:
        console.close()
    rendered = out.getvalue()
    assert 'chosen.zip' in rendered and 'from 3 matches' in rendered
    if color and not plain:
        assert _COLORS['selected'] + 'chosen.zip\x1b[0m' in rendered
        assert _COLORS['selected'] != _COLORS['success']
    else:
        assert '\x1b' not in rendered


def test_selected_fact_is_neutral_and_keeps_complete_name():
    events = []
    with observe_activity(events.append):
        activity('SELECT', 'Selected: long-bundle-name.zip', 'success', selected_file='long-bundle-name.zip')
    assert events[0].selected_file == 'long-bundle-name.zip'
    assert '\x1b' not in events[0].message


def test_candidate_list_is_not_confused_with_selected_artifact(monkeypatch):
    monkeypatch.delenv('NO_COLOR', raising=False)
    monkeypatch.setenv('TERM', 'xterm')
    out = Terminal()
    console = StreamingConsole(out, color_enabled=True, verbose=True)
    try:
        console.observe(ActivityEvent('SELECT', 'Evaluate candidate: unselected.zip'))
        console.observe(ActivityEvent('SELECT', 'Selected: safe\x1b[31m.zip', 'success', selected_file='safe\x1b[31m.zip'))
    finally:
        console.close()
    lines = out.getvalue().splitlines()
    assert _COLORS['selected'] not in next(line for line in lines if 'unselected.zip' in line)
    assert _COLORS['selected'] + 'safe.zip\x1b[0m' in out.getvalue()
