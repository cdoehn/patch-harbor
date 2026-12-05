"""Strict data decoding and serialization of closed PatchHarbor JSON documents."""

from __future__ import annotations

from collections.abc import Mapping
import json


class DuplicateJsonKey(ValueError):
    """An object repeats a key, including inside nested JSON values."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJsonKey(key)
        result[key] = value
    return result


def _invalid_constant(value: str) -> object:
    raise ValueError(f"non-finite JSON number: {value}")


def parse_json_value(text: str, *, reject_non_finite: bool = True) -> object:
    """Decode one JSON value with unique keys; callers validate its schema.

    The registry rejects non-finite values in its own schema validation so its
    existing diagnostics remain specific to the invalid field or structure.
    """
    return json.loads(
        text, object_pairs_hook=_unique_object,
        parse_constant=_invalid_constant if reject_non_finite else None,
    )


def parse_json_document(content: bytes) -> dict[str, object]:
    """Decode a UTF-8 object without BOM, duplicate keys or non-finite literals.

    Callers own resource limits, exact fields and semantic validation.
    """
    if content.startswith(b"\xef\xbb\xbf"):
        raise ValueError("bundle JSON has a BOM")
    result = parse_json_value(content.decode("utf-8"))
    if type(result) is not dict:
        raise ValueError("bundle JSON is not an object")
    return result


def serialize_json_document(document: Mapping[str, object]) -> str:
    """Return one JSON document terminated by a line feed."""
    return (
        json.dumps(
            document,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
        + "\n"
    )
