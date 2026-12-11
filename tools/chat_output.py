#!/usr/bin/env python3
"""Render PatchHarbor chat messages from explicit facts, without installing anything."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import zipfile

WARNING_CODES = ('PLAN_SPEC_MINOR_DEVIATION', 'NON_BLOCKING_ASSUMPTION', 'REDUCED_TEST_SCOPE')
STOP_CODES = ('PLAN_NOT_FOUND', 'PLAN_AMBIGUOUS', 'PLAN_POSITION_UNKNOWN', 'SPEC_AMBIGUOUS',
              'PLAN_SPEC_CONFLICT', 'REPOSITORY_STATE_INCOMPLETE', 'REQUIREMENT_AMBIGUOUS',
              'UNSAFE_OR_IMPOSSIBLE', 'PATCH_CREATION_FAILED')


def text_schema(description):
    return {'type': 'string', 'minLength': 1, 'description': description}


def object_schema(properties, required=None):
    return {'type': 'object', 'properties': properties, 'required': list(properties) if required is None else required,
            'additionalProperties': False}


def list_schema(items, description, minimum=0, maximum=None):
    result = {'type': 'array', 'items': items, 'minItems': minimum, 'description': description}
    if maximum is not None:
        result['maxItems'] = maximum
    return result


def notice_schema(codes):
    return object_schema({'code': {'type': 'string', 'enum': list(codes), 'description': 'Contract status code.'},
                          'explanation': text_schema('Reason and, when blocked, the missing decision or information.')})


WARNING_SCHEMA = notice_schema(WARNING_CODES)
STOP_SCHEMA = notice_schema(STOP_CODES)
DELIVERY_SCHEMA = object_schema({
    'status': {'type': 'string', 'enum': ['not_requested', 'pending', 'failed', 'confirmed'],
               'description': 'Only confirmed operations are displayed as successful.'},
    'evidence': {'type': 'string', 'description': 'Actual tool confirmation; required and nonempty for confirmed status.'},
})
COMMIT_SCHEMA = object_schema({
    'kind': text_schema('Commit kind, for example W, R or C.'),
    'id': text_schema('Planned step ID or observed commit ID; never invent a commit hash.'),
    'message': text_schema('Commit subject.'),
    'plan_position': text_schema('Plan position, or OFF-PLAN.'),
    'planned_tests': list_schema(text_schema('Planned test command or scope; not a passed result.'), 'Tests planned for this intermediate state.', 1),
})
READY_SCHEMA = object_schema({
    'bundle_number': {'type': 'integer', 'minimum': 1, 'description': 'Repository-specific bundle label, formatted with at least three digits.'},
    'bundle_path': text_schema('Existing canonical ZIP file in this chat environment; suffixes after .zip are allowed.'),
    'sha256': {'type': 'string', 'pattern': '^[0-9a-f]{64}$', 'description': 'Full expected SHA-256 of that exact ZIP.'},
    'download_url': text_schema('Confirmed link to this same file, using sandbox: or https:.'),
    'validation_evidence': text_schema('Actual full package validation evidence; hashing here does not replace native validation.'),
    'plan': text_schema('Active plan reference, or OFF-PLAN.'),
    'spec': text_schema('Specification reference, or not available.'),
    'commits': list_schema(COMMIT_SCHEMA, 'Ordered commit steps.', 1),
    'changes': list_schema(text_schema('One short change summary.'), 'Five to ten short change summaries.', 5, 10),
    'remaining': list_schema(text_schema('Remaining plan step.'), 'Open plan commits; use an empty array when none remain.'),
    'delivery': object_schema({name: DELIVERY_SCHEMA for name in ('chat_link', 'drive_backup', 'email')}),
    'warnings': list_schema(WARNING_SCHEMA, 'Warnings repeated immediately before the final readiness block.'),
})
SCHEMAS = {'warning': WARNING_SCHEMA, 'stop': STOP_SCHEMA, 'ready': READY_SCHEMA}
DESCRIPTIONS = {
    'warning': 'Render a nonblocking warning. Repeat it immediately before the final readiness block.',
    'stop': 'Render a blocking STOP, repeating the red block at the end. No bundle number or download link is emitted.',
    'ready': 'Render smartphone-friendly bundle delivery, after checking the actual file and its expected hash. Planned tests are not reported as passed.',
}
ERRORS = {'INVALID_ARGUMENTS': 'Invalid CLI arguments.', 'INVALID_INPUT': 'Invalid JSON or field values.',
          'FILE_ERROR': 'Input or bundle cannot be read.', 'BUNDLE_MISMATCH': 'Bundle missing, not a ZIP, or hash differs.'}


class OutputError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise OutputError('INVALID_ARGUMENTS', message)


def validate(value, schema, location='$'):
    expected = schema['type']
    types = {'object': dict, 'array': list, 'string': str, 'integer': int}
    if type(value) is not types[expected]:
        raise OutputError('INVALID_INPUT', location + ': expected ' + expected)
    if 'enum' in schema and value not in schema['enum']:
        raise OutputError('INVALID_INPUT', location + ': unsupported value')
    if expected == 'object':
        if set(value) - set(schema['properties']) or set(schema['required']) - set(value):
            raise OutputError('INVALID_INPUT', location + ': missing or unknown fields')
        for key, child in value.items():
            validate(child, schema['properties'][key], location + '.' + key)
    elif expected == 'array':
        if len(value) < schema.get('minItems', 0) or ('maxItems' in schema and len(value) > schema['maxItems']):
            raise OutputError('INVALID_INPUT', location + ': invalid item count')
        for index, child in enumerate(value):
            validate(child, schema['items'], location + '[' + str(index) + ']')
    elif expected == 'string':
        if len(value.strip()) < schema.get('minLength', 0) or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
            raise OutputError('INVALID_INPUT', location + ': empty value or control character')
        if 'pattern' in schema and re.fullmatch(schema['pattern'], value) is None:
            raise OutputError('INVALID_INPUT', location + ': invalid format')
    elif value < schema.get('minimum', value):
        raise OutputError('INVALID_INPUT', location + ': value below minimum')


def markdown(text):
    return re.sub(r'([\\`*_{}\[\]<>#!|])', r'\\\1', text)


def block(kind, data):
    title = '🟨🟨 PATCHHARBOR WARNUNG 🟨🟨' if kind == 'warning' else '🟥🟥 PATCHHARBOR STOP 🟥🟥'
    return title + '\nCODE: ' + data['code']


def render(kind, data):
    validate(data, SCHEMAS[kind])
    if kind in ('warning', 'stop'):
        output = block(kind, data) + '\n' + markdown(data['explanation'])
        if kind == 'stop':
            output += '\n\n' + block(kind, data)
        return {'kind': kind, 'facts': data, 'checks': {}, 'rendered': output + '\n'}
    path = Path(data['bundle_path'])
    if not path.is_file() or not zipfile.is_zipfile(path):
        raise OutputError('BUNDLE_MISMATCH', 'The canonical bundle must be an existing ZIP file.')
    digest = sha256()
    with path.open('rb') as stream:
        for raw in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(raw)
    if digest.hexdigest() != data['sha256']:
        raise OutputError('BUNDLE_MISMATCH', 'The canonical bundle SHA-256 differs.')
    url = data['download_url']
    if not re.fullmatch(r'(?:sandbox:/|https://)[^\s<>]+', url):
        raise OutputError('INVALID_INPUT', 'download_url must be a sandbox: or HTTPS link without whitespace or angle brackets.')
    for delivery in data['delivery'].values():
        if delivery['status'] == 'confirmed' and not delivery['evidence'].strip():
            raise OutputError('INVALID_INPUT', 'Confirmed delivery requires actual tool evidence.')
    if data['delivery']['chat_link']['status'] != 'confirmed':
        raise OutputError('INVALID_INPUT', 'Readiness requires a confirmed chat download link.')
    lines = ['🟩🟩 PATCH BEREIT 🟩🟩', '', 'Plan: ' + markdown(data['plan']), 'Spec: ' + markdown(data['spec']), '']
    for index, commit in enumerate(data['commits'], 1):
        lines += [f"{index}. {markdown(commit['kind'])} · {markdown(commit['id'])} · {markdown(commit['message'])}",
                  '   Plan: ' + markdown(commit['plan_position']),
                  '   Vorgesehene Tests: ' + '; '.join(map(markdown, commit['planned_tests']))]
    lines += ['', *('- ' + markdown(change) for change in data['changes']), '',
              'Offene Plan-Commits: ' + ('; '.join(map(markdown, data['remaining'])) or 'keine'),
              'Validierung: ' + markdown(data['validation_evidence']), '']
    for name, title in [('chat_link', 'Chat-Link'), ('drive_backup', 'Drive-Backup'), ('email', 'E-Mail')]:
        facts = data['delivery'][name]
        lines.append(title + ': ' + facts['status'] + (': ' + markdown(facts['evidence']) if facts['evidence'] else ''))
    lines += ['SHA-256: ' + data['sha256'], '']
    for warning in data['warnings']:
        lines += [block('warning', warning), markdown(warning['explanation']), '']
    lines += ['🟩🟩 PATCH BEREIT 🟩🟩', f"PATCHHARBOR-BUNDLE-NR: {data['bundle_number']:03d}",
              '[Patch herunterladen](<' + url + '>)']
    return {'kind': kind, 'facts': data, 'checks': {'file_exists': True, 'zip_file': True, 'sha256_matches': True},
            'rendered': '\n'.join(lines) + '\n'}


OUTPUT_SCHEMA = {
    '$schema': 'https://json-schema.org/draft/2020-12/schema',
    'type': 'object', 'additionalProperties': False,
    'required': ['output_version', 'success', 'result', 'error', 'process_exit_code'],
    'properties': {
        'output_version': {'type': 'integer', 'const': 1},
        'success': {'type': 'boolean'},
        'process_exit_code': {'type': 'integer', 'enum': [0, 2]},
        'error': {'oneOf': [{'type': 'null'}, object_schema({
            'code': {'type': 'string', 'enum': list(ERRORS)}, 'message': {'type': 'string'}})]},
        'result': {'oneOf': [
            {'type': 'null'},
            object_schema({'kind': {'type': 'string', 'enum': list(SCHEMAS)},
                           'facts': {'oneOf': list(SCHEMAS.values())},
                           'checks': {'type': 'object', 'additionalProperties': {'type': 'boolean'}},
                           'rendered': {'type': 'string', 'description': 'Exact chat message, including final newline.'}}),
            {'type': 'object', 'required': ['name', 'help_version', 'commands', 'output_schema'],
             'description': 'Machine help describes every command, field, option, example, error and exit code.'},
        ]},
    },
}


def help_document(topic=None):
    commands = {name: {'description': DESCRIPTIONS[name], 'input_schema': SCHEMAS[name],
                       'examples': [f'python tools/chat_output.py {name} --input facts.json --json',
                                    f'python tools/chat_output.py {name} --help --json']}
                for name in SCHEMAS if topic is None or name == topic}
    return {'name': 'patchharbor-chat-output', 'help_version': 1, 'language': 'en',
            'usage': 'python tools/chat_output.py [warning|stop|ready] --input FILE|- [--json]',
            'description': __doc__, 'commands': commands,
            'help_command': 'python tools/chat_output.py help [warning|stop|ready] [--json]',
            'options': [
                {'names': ['--input'], 'type': 'string', 'required': 'render commands', 'default': None,
                 'description': 'UTF-8 JSON object file, or - for stdin. Required fields and allowed values are in input_schema.'},
                {'names': ['--json'], 'type': 'boolean', 'required': False, 'default': False,
                 'description': 'Emit one JSON envelope on stdout, including help and errors, without ANSI or prose.'},
                {'names': ['-h', '--help'], 'type': 'boolean', 'required': False, 'default': False,
                 'description': 'Describe all commands or the selected command, without reading inputs.'}],
            'output': {'output_version': 1, 'success': 'boolean', 'result': 'help document or {kind, facts, checks, rendered}; null on error',
                       'error': '{code, message} on error; otherwise null', 'process_exit_code': 'integer'},
            'output_schema': OUTPUT_SCHEMA,
            'exit_codes': {'0': 'Rendering/help succeeded; this never means Execute or tests succeeded.',
                           '2': 'Invalid arguments, inputs or bundle facts; no readiness output.'},
            'errors': ERRORS,
            'rules': ['Facts must come from actual observations; the renderer never executes tests, commits, backups or uploads.',
                      'Hash/ZIP checks are not native Task validation or author authentication.',
                      'Unknown results remain unknown; planned tests are only labelled as planned.',
                      'A STOP repeats its final block and never includes a bundle label or link.',
                      'Readiness repeats warnings before the final block and keeps the download link last.']}


def human_help(document):
    lines = [document['description'], '', 'Usage: ' + document['usage'], document['help_command'], '']
    for option in document['options']:
        lines.append(', '.join(option['names']) + ': ' + option['description'])
    for name, command in document['commands'].items():
        lines += ['', name + ': ' + command['description'], 'Input JSON schema (all fields documented):',
                  json.dumps(command['input_schema'], ensure_ascii=False, indent=2), 'Examples:', *command['examples']]
    lines += ['', 'Output JSON envelope:', json.dumps(document['output_schema'], indent=2),
              'Exit codes: ' + json.dumps(document['exit_codes']), 'Error codes: ' + json.dumps(document['errors']),
              '', *document['rules']]
    return '\n'.join(lines) + '\n'


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise OutputError('INVALID_INPUT', 'Duplicate JSON key: ' + key)
        result[key] = value
    return result


def main(argv=None, *, stdin=None, stdout=None, stderr=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    stdin, stdout, stderr = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    json_output = '--json' in argv
    parser = Parser(add_help=False)
    parser.add_argument('command', nargs='?', choices=(*SCHEMAS, 'help'), default='help')
    parser.add_argument('topic', nargs='?', choices=tuple(SCHEMAS))
    parser.add_argument('--input')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('-h', '--help', action='store_true')
    try:
        args = parser.parse_args(argv)
        if args.topic and args.command != 'help':
            raise OutputError('INVALID_ARGUMENTS', 'A help topic is only accepted after help.')
        if args.help or args.command == 'help':
            result = help_document(args.topic if args.command == 'help' else args.command)
            rendered = human_help(result)
        else:
            if not args.input:
                raise OutputError('INVALID_ARGUMENTS', '--input FILE|- is required.')
            raw = stdin.read() if args.input == '-' else Path(args.input).read_text(encoding='utf-8')
            data = json.loads(raw, object_pairs_hook=unique_object,
                              parse_constant=lambda value: (_ for _ in ()).throw(OutputError('INVALID_INPUT', 'Non-finite JSON number: ' + value)))
            result = render(args.command, data)
            rendered = result['rendered']
        envelope = {'output_version': 1, 'success': True, 'result': result, 'error': None, 'process_exit_code': 0}
    except (OutputError, OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        code = exc.code if isinstance(exc, OutputError) else ('FILE_ERROR' if isinstance(exc, OSError) else 'INVALID_INPUT')
        envelope = {'output_version': 1, 'success': False, 'result': None,
                    'error': {'code': code, 'message': str(exc)}, 'process_exit_code': 2}
        rendered = code + ': ' + str(exc) + '\n'
    if json_output:
        stdout.write(json.dumps(envelope, ensure_ascii=True, sort_keys=True, allow_nan=False) + '\n')
    else:
        (stdout if envelope['success'] else stderr).write(rendered)
    return envelope['process_exit_code']


if __name__ == '__main__':
    raise SystemExit(main())
