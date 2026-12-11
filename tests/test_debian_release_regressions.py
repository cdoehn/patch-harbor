"""Installed-package format and portable manual generation regressions."""
import gzip
from io import BytesIO
import sys
import tarfile
from zipfile import ZipFile

import pytest

from patchharbor.cli_parser import _build_parser
from patchharbor import api
from scripts import debian_package as deb
from scripts.deb_container_acceptance import checked
from scripts.deb_installed_probe import PROBE_TASK
from scripts.generate_cli_assets import command_tree, manpage
from tests.pack_support import request_files

pytestmark = pytest.mark.packaging


@pytest.mark.parametrize('bad_mode,missing_parent', [(0o777, False), (0o755, True)])
def test_debian_reader_rejects_invalid_or_missing_directory_entries(tmp_path, bad_mode, missing_parent):
    output = BytesIO()
    with tarfile.open(fileobj=output, mode='w', format=tarfile.GNU_FORMAT) as archive:
        if not missing_parent:
            parent = tarfile.TarInfo('./usr')
            parent.type, parent.mode = tarfile.DIRTYPE, bad_mode
            archive.addfile(parent)
        item = tarfile.TarInfo('./usr/probe')
        item.size, item.mode = 1, 0o644
        archive.addfile(item, BytesIO(b'x'))
    path = tmp_path / 'invalid.deb'
    path.write_bytes(deb._ar([('debian-binary', b'2.0\n'),
        ('control.tar.gz', deb._tar({'control': (b'Package: patchharbor\n', 0o644)})),
        ('data.tar.gz', gzip.compress(output.getvalue(), mtime=0))]))
    with pytest.raises(ValueError, match='directory|directories'):
        deb.read_deb(path)


def test_generated_manual_preserves_alias_metavars_across_python_versions():
    parser = _build_parser()
    original_formatter = parser.formatter_class
    nodes = command_tree(parser)
    polling = next(node for node in nodes if node['path'] == ['watcher', 'poll'])
    assert '-i SECONDS, --interval SECONDS, --poll-interval SECONDS' in polling['help']
    assert parser.formatter_class is original_formatter
    assert 'runtime export' in gzip.decompress(manpage('patchharbor', nodes, {})).decode()


def test_manpage_gzip_has_a_portable_header_without_host_or_timestamp():
    raw = manpage('patchharbor', [], {})
    assert raw[:10] == b'\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff'
    assert b'.SH NAME' in gzip.decompress(raw)


def test_container_failure_exposes_real_command_output_and_exit_code():
    with pytest.raises(RuntimeError, match='exited 7') as failure:
        checked(sys.executable, '-c',
                'import sys; print("unpack progress"); print("missing directory", file=sys.stderr); sys.exit(7)')
    assert 'unpack progress' in str(failure.value)
    assert 'missing directory' in str(failure.value)


def test_installed_probe_task_passes_the_actual_pack_and_validation_contract(request_files):
    contents, reference, output = request_files
    (contents / 'run.sh').write_bytes(PROBE_TASK)
    task = api.pack_task(contents, reference_bundle=reference, entrypoint='run.sh', output_directory=output)
    assert api.validate_task(task.path, reference_bundle=reference).binding_matches
    with ZipFile(task.path) as archive:
        assert archive.read('run.sh') == PROBE_TASK
