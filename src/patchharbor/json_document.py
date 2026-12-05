"""Strict data decoding and serialization of closed PatchHarbor JSON documents."""

from __future__ import annotations

from collections.abc import Mapping
import json
import math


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


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"non-finite JSON number: {value}")
    return number


def parse_json_value(text: str, *, reject_non_finite: bool = True) -> object:
    """Decode unique JSON values; normalize input nesting failures for adapters."""
    try:
        return json.loads(
            text, object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant if reject_non_finite else None,
            parse_float=_finite_float if reject_non_finite else float,
        )
    except RecursionError as exc:
        raise ValueError("JSON document nesting is too deep") from exc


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
