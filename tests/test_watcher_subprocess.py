from __future__ import annotations

import json
import os
from pathlib import Path
import sys

from patchharbor_watcher.execute_boundary import (
    DEFAULT_EXECUTE_COMMAND,
    delegate_to_automatic_execute,
)


def _write_stub(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")


def test_default_execute_boundary_uses_the_current_installation() -> None:
    assert DEFAULT_EXECUTE_COMMAND == (
        sys.executable,
        "-m",
        "patchharbor_watcher.worker",
    )


def test_public_execute_boundary_supports_only_parameterless_exchange_discovery(
    tmp_path: Path,
) -> None:
    stub = tmp_path / "stub.py"
    _write_stub(
        stub,
        """\
import json
import sys
print(json.dumps({"argv": sys.argv[1:]}))
raise SystemExit(9)
""",
    )

    completion = delegate_to_automatic_execute(
        execute_command=(sys.executable, os.fspath(stub)),
    )

    assert completion.process_exit_code == 9
    assert completion.execute_result is None
    assert json.loads(completion.invalid_response_text) == {"argv": []}
    assert completion.validated is None


def test_public_execute_boundary_preserves_non_object_response_as_invalid(
    tmp_path: Path,
) -> None:
    stub = tmp_path / "stub.py"
    _write_stub(
        stub,
        """\
import sys
sys.stdout.buffer.write(b"not-json\\xff")
sys.stderr.buffer.write(b"diagnostic\\xff")
raise SystemExit(4)
""",
    )

    completion = delegate_to_automatic_execute(
        execute_command=(sys.executable, os.fspath(stub)),
    )

    assert completion.process_exit_code == 4
    assert completion.execute_result is None
    assert completion.invalid_response_text is not None
    assert completion.stderr_text
