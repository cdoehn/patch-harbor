"""Registry identity comes only from the current exact JSON contract."""
import pytest

from patchharbor.errors import ErrorKind, PatchHarborError
from patchharbor.registry import _parse_registry


@pytest.mark.parametrize('version', ['true', 'false', '1.0', '"1"', 'null', '0', '2', 'NaN', 'Infinity'])
def test_registry_version_requires_current_integer(version):
    with pytest.raises(PatchHarborError) as caught:
        _parse_registry(('{"format_version":' + version + ',"repositories":{}}').encode())
    assert caught.value.error_kind is ErrorKind.REGISTRY_ERROR


def test_current_empty_registry_is_valid():
    assert not _parse_registry(b'{"format_version":1,"repositories":{}}').repositories
