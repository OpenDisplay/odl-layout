"""Validation of layout properties against the generated JSON Schema.

This reads only the schema keywords that ``scripts/generate_schema.py`` emits, which keeps a
general JSON Schema library out of the runtime dependencies and lets errors name the field.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from typing import Any

from ..errors import LayoutError
from .resources import json_schema

_TYPES: dict[str, type | tuple[type, ...]] = {
    "array": list,
    "boolean": bool,
    "integer": (int, float),
    "number": (int, float),
    "string": str,
}

_ARITHMETIC = re.compile(r"\b(calc|min|max|clamp)\s*\(|[\d)]\s*(%|px|fr)?\s*[-+*/]\s*[\w(]")


def validate_container(properties: Mapping[str, Any], parent: str | None = None) -> None:
    """Check the layout properties of a ``box``.

    Args:
        properties: Only the layout properties of the box, without fields such as ``type``,
            ``id`` or ``children``. Templates must already be evaluated.
        parent: ``display`` of the box it is placed in, or ``None`` for a top-level box.

    Raises:
        LayoutError: If a property is unknown, missing, not allowed here or has an invalid value.
    """
    _require_mapping(properties)
    if "display" not in properties:
        raise LayoutError("display is required")
    mode = _mode(properties["display"], "display")
    suffix = "" if parent is None else f"_in_{_mode(parent, 'parent')}"
    _validate(properties, f"{mode}_container{suffix}", mode)


def validate_child(properties: Mapping[str, Any], parent: str) -> None:
    """Check the layout properties of an element that is not a ``box`` but is placed in one.

    Args:
        properties: Only the layout properties of the element. Templates must already be evaluated.
        parent: ``display`` of the box it is placed in.

    Raises:
        LayoutError: If a property is unknown, not allowed here or has an invalid value.
    """
    _require_mapping(properties)
    _validate(properties, f"{_mode(parent, 'parent')}_child", None)


@cache
def _definitions() -> dict[str, Any]:
    definitions: dict[str, Any] = json_schema()["$defs"]
    return definitions


def _require_mapping(properties: Any) -> None:
    if not isinstance(properties, Mapping):
        raise LayoutError(f"Layout properties must be an object, got {type(properties).__name__}")


def _mode(value: Any, name: str) -> str:
    _check_value(name, value, _definitions()["display"])
    return str(value)


def _validate(properties: Mapping[str, Any], node: str, mode: str | None) -> None:
    schema = _definitions()[node]
    for name, value in properties.items():
        if name not in schema["properties"]:
            raise LayoutError(_not_allowed(name, mode))
        _check_value(name, value, schema["properties"][name])
    for name in schema.get("required", []):
        if name not in properties:
            raise LayoutError(f"{name} is required with display: {mode}")


def _not_allowed(name: Any, mode: str | None) -> str:
    definitions = _definitions()
    modes = definitions["display"]["enum"]
    if parents := [m for m in modes if name in definitions[f"{m}_child"]["properties"]]:
        return f"{name} is only allowed inside a box with display: {_join(parents)}"
    if own := [m for m in modes if name in definitions[f"{m}_container"]["properties"]]:
        if mode is None:
            return f"{name} is only allowed on a box"
        return f"{name} is not allowed with display: {mode}, only with display: {_join(own)}"
    return f"Unknown layout property: {name!r}"


def _check_value(name: str, value: Any, schema: dict[str, Any]) -> None:
    if _matches(value, schema):
        return
    message = f"{name} must be {_expected(schema)}, got {value!r}"
    if isinstance(value, str) and _ARITHMETIC.search(value):
        message += " (arithmetic is not supported)"
    raise LayoutError(message)


def _matches(value: Any, schema: dict[str, Any]) -> bool:
    if "$ref" in schema:
        return _matches(value, _resolve(schema))
    if "anyOf" in schema:
        return any(_matches(value, option) for option in schema["anyOf"])
    kind = schema["type"]
    if not _has_type(value, kind):
        return False
    if kind == "array":
        in_range = schema["minItems"] <= len(value) <= schema["maxItems"]
        return in_range and all(_matches(item, schema["items"]) for item in value)
    if kind == "string":
        if "enum" in schema:
            return value in schema["enum"]
        return re.fullmatch(schema["pattern"], value) is not None
    if kind in ("integer", "number"):
        # The comparison is false for NaN. As in JSON Schema, 2.0 counts as an integer.
        in_range = schema["minimum"] <= value <= schema["maximum"]
        return bool(in_range and (kind == "number" or value == int(value)))
    return True


def _has_type(value: Any, kind: str) -> bool:
    if isinstance(value, bool):
        return kind == "boolean"
    return isinstance(value, _TYPES[kind])


def _expected(schema: dict[str, Any]) -> str:
    """Describe the values a schema accepts."""
    if "$ref" in schema:
        return _expected(_resolve(schema))
    if "anyOf" in schema:
        return _join([_expected(option) for option in schema["anyOf"]])
    if "enum" in schema:
        return _join([f'"{word}"' for word in schema["enum"]])
    return str(schema["description"])


def _resolve(schema: dict[str, Any]) -> dict[str, Any]:
    target: dict[str, Any] = _definitions()[schema["$ref"].rpartition("/")[2]]
    return target


def _join(words: list[str]) -> str:
    if len(words) == 1:
        return words[0]
    return f"{', '.join(words[:-1])} or {words[-1]}"
