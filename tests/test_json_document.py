"""Strict shared JSON syntax; callers retain their own closed semantic schemas."""
import pytest

from patchharbor.json_document import DuplicateJsonKey, parse_json_value


@pytest.mark.parametrize('text', ['NaN', 'Infinity', '-Infinity', '1e9999', '-1e9999',
    '{"nested":[NaN]}', '{"number":1e9999}'])
def test_non_finite_numbers_are_invalid_at_every_depth(text):
    with pytest.raises(ValueError, match='non-finite'):
        parse_json_value(text)


def test_backend_recursion_failure_becomes_a_validation_error(monkeypatch):
    from types import SimpleNamespace
    import patchharbor.json_document as documents
    failure = RecursionError('backend nesting limit')
    def limited(*args, **kwargs):
        raise failure
    # Replace this module's backend reference, never global json.loads.
    monkeypatch.setattr(documents, 'json', SimpleNamespace(loads=limited))
    with pytest.raises(ValueError, match='nesting') as caught:
        documents.parse_json_value('[]')
    assert caught.value.__cause__ is failure


def test_valid_deep_json_preserves_values_or_reports_backend_nesting_failure():
    # Python backends differ in their recursion limits; depth alone is not a schema.
    depth = 2000
    try:
        value = parse_json_value('[' * depth + '0' + ']' * depth)
    except ValueError as error:
        assert isinstance(error.__cause__, RecursionError)
    else:
        for _ in range(depth):
            assert type(value) is list and len(value) == 1
            value = value[0]
        assert type(value) is int and value == 0


def test_duplicate_nested_keys_are_not_last_value_wins():
    with pytest.raises(DuplicateJsonKey):
        parse_json_value('{"outer":[{"status":"failed","status":"succeeded"}]}')


def test_valid_finite_json_preserves_values_for_schema_validation():
    assert parse_json_value('{"text":"Größe", "number":1.25, "flag":true, "empty":null}') == {
        'text': 'Größe', 'number': 1.25, 'flag': True, 'empty': None,
    }
