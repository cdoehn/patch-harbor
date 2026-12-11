"""The standalone renderer exposes complete schemas and never invents success."""
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest
from tools import chat_output as tool


def invoke(arguments, document=None):
    out, err = StringIO(), StringIO()
    code = tool.main(arguments, stdin=StringIO(json.dumps(document)), stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize('command', ['warning', 'stop', 'ready'])
def test_json_help_describes_every_input_and_exit_code(command):
    code, raw, err = invoke([command, '--help', '--json'])
    doc = json.loads(raw)
    assert code == 0 and not err and '\x1b' not in raw
    help = doc['result']
    assert help['commands'][command]['input_schema'] == tool.SCHEMAS[command]
    assert set(help['exit_codes']) == {'0', '2'}
    assert help['commands'][command]['examples']


def test_warning_and_stop_repeat_only_the_requested_contract():
    facts = {'code': 'PLAN_NOT_FOUND', 'explanation': 'Choose the active plan.'}
    code, raw, err = invoke(['stop', '--input', '-', '--json'], facts)
    text = json.loads(raw)['result']['rendered']
    assert code == 0 and not err and text.count('🟥🟥 PATCHHARBOR STOP 🟥🟥') == 2
    assert 'PATCH BEREIT' not in text and 'PATCHHARBOR-BUNDLE-NR' not in text


@pytest.mark.parametrize('arguments,facts', [
    (['unknown', '--json'], {}), (['ready', '--json'], {}),
    (['warning', '--input', '-', '--json'], {'code': 'invented', 'explanation': 'No proof'}),
    (['stop', '--input', '-', '--json'], {'code': 'PLAN_NOT_FOUND', 'explanation': 'Reason', 'extra': True}),
])
def test_invalid_inputs_are_single_machine_readable_errors(arguments, facts):
    code, raw, err = invoke(arguments, facts)
    doc = json.loads(raw)
    assert code == 2 and not err and not doc['success'] and doc['result'] is None
    assert doc['error']['code'] in tool.ERRORS and 'PATCH BEREIT' not in raw


def ready_facts(tmp_path):
    bundle = tmp_path / 'task.zip.txt'
    with ZipFile(bundle, 'w') as archive:
        archive.writestr('example', 'data')
    return {'bundle_number': 149, 'bundle_path': str(bundle), 'sha256': sha256(bundle.read_bytes()).hexdigest(),
            'download_url': 'sandbox:/task.zip.txt', 'validation_evidence': 'Native validate: success, reference bound.',
            'plan': 'plan.md', 'spec': 'spec.md', 'commits': [{'kind': 'W', 'id': 'W1', 'message': 'Add renderer',
            'plan_position': '1', 'planned_tests': ['full Apply suite']}], 'changes': ['Change ' + str(i) for i in range(5)],
            'remaining': [], 'warnings': [{'code': 'REDUCED_TEST_SCOPE', 'explanation': 'Only static development checks.'}],
            'delivery': {'chat_link': {'status': 'confirmed', 'evidence': 'File link available'},
                         'drive_backup': {'status': 'not_requested', 'evidence': ''},
                         'email': {'status': 'not_requested', 'evidence': ''}}}


def test_ready_binds_actual_zip_and_preserves_delivery_order(tmp_path):
    facts = ready_facts(tmp_path)
    result = tool.render('ready', facts)
    assert result == tool.render('ready', facts)
    text = result['rendered']
    assert text.endswith('[Patch herunterladen](<sandbox:/task.zip.txt>)\n')
    assert text.count('🟩🟩 PATCH BEREIT 🟩🟩') == 2
    assert text.index('PATCHHARBOR WARNUNG') < text.rindex('PATCH BEREIT')
    assert 'PATCHHARBOR-BUNDLE-NR: 149' in text and 'Vorgesehene Tests:' in text
    assert result['checks']['sha256_matches']


@pytest.mark.parametrize('fault', ['hash', 'missing', 'unconfirmed', 'evidence', 'boolean'])
def test_ready_rejects_unproven_or_mismatched_facts(tmp_path, fault):
    facts = ready_facts(tmp_path)
    if fault == 'hash': facts['sha256'] = '0' * 64
    if fault == 'missing': facts['bundle_path'] = str(tmp_path / 'absent.zip')
    if fault == 'unconfirmed': facts['delivery']['chat_link']['status'] = 'pending'
    if fault == 'evidence': facts['delivery']['chat_link']['evidence'] = ''
    if fault == 'boolean': facts['bundle_number'] = True
    code, raw, err = invoke(['ready', '--input', '-', '--json'], facts)
    assert code == 2 and not err and not json.loads(raw)['success']


def test_standalone_help_runs_without_installation_or_current_directory_imports(tmp_path):
    script = tmp_path / 'chat_output.py'
    script.write_bytes(Path(tool.__file__).read_bytes())
    (tmp_path / 'patchharbor.py').write_text('raise AssertionError("foreign import")\n')
    done = subprocess.run([sys.executable, '-I', '-S', '-B', str(script), '--help', '--json'],
                          cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0 and not done.stderr
    assert set(json.loads(done.stdout)['result']['commands']) == {'warning', 'stop', 'ready'}


def test_chat_contract_references_tool_instead_of_copying_masks():
    from tests.platform_support import PROJECT_ROOT
    instructions = (PROJECT_ROOT / 'docs/development/templates/CHAT_INSTRUCTIONS.md').read_text(encoding='utf-8')
    assert 'tools/chat_output.py' in instructions and '--help --json' in instructions
    assert '🟩🟩 PATCH BEREIT' not in instructions
    assert '🟥🟥 PATCHHARBOR STOP' not in instructions
    assert '🟨🟨 PATCHHARBOR WARNUNG' not in instructions


def test_invalid_unicode_has_a_machine_error_instead_of_encoding_failure():
    code, raw, err = invoke(['warning', '--input', '-', '--json'],
                            {'code': 'NON_BLOCKING_ASSUMPTION', 'explanation': '\ud800'})
    assert code == 2 and not err
    assert json.loads(raw)['error']['code'] == 'INVALID_INPUT'


def test_machine_help_specifies_rendered_and_error_output_types():
    document = tool.help_document('ready')
    properties = document['output_schema']['properties']
    assert properties['result']['oneOf'][1]['properties']['rendered']['type'] == 'string'
    assert properties['error']['oneOf'][1]['properties']['code']['enum'] == list(tool.ERRORS)
