"""Validation of layout properties against the generated JSON Schema.

This reads only the schema keywords that ``scripts/generate_schema.py`` emits, which keeps a
general JSON Schema library out of the runtime dependencies and lets errors name the field.
"""

from __future__ import annotations

import re
import reprlib
from collections.abc import Mapping
from difflib import get_close_matches
from typing import Any

from ..errors import LayoutError
from .resources import SCHEMA

_TYPES: dict[str, type | tuple[type, ...]] = {
    "array": list,
    "boolean": bool,
    "integer": (int, float),
    "number": (int, float),
    "string": str,
}

_DEFINITIONS: dict[str, Any] = SCHEMA["$defs"]

# Matched against text with single spaces. Between words, an operator needs a space on both sides.
_ARITHMETIC = re.compile(
    r"\b(?:calc|min|max|clamp) ?\(|[\w%)] [-+*/] [-\w(.]|[\d%)](?:px|fr)? ?[-+*/] ?[-\d(.]",
)
_DATE = re.compile(r"\d+([-/])\d+\1\d+\b")

_SHOWN = reprlib.Repr()
_SHOWN.maxstring = _SHOWN.maxother = _SHOWN.maxlong = 80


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


def _require_mapping(properties: Any) -> None:
    if not isinstance(properties, Mapping):
        raise LayoutError(f"Layout properties must be an object, got {type(properties).__name__}")


def _mode(value: Any, name: str) -> str:
    _check_value(name, value, _DEFINITIONS["display"])
    return str(value)


def _validate(properties: Mapping[str, Any], node: str, mode: str | None) -> None:
    schema = _DEFINITIONS[node]
    for name, value in properties.items():
        if name not in schema["properties"]:
            raise LayoutError(_not_allowed(name, mode))
        _check_value(name, value, schema["properties"][name])
    for name in schema.get("required", []):
        if name not in properties:
            raise LayoutError(f"{name} is required with display: {mode}")


def _not_allowed(name: Any, mode: str | None) -> str:
    modes = _DEFINITIONS["display"]["enum"]
    if parents := [m for m in modes if name in _DEFINITIONS[f"{m}_child"]["properties"]]:
        return f"{name} is only allowed inside a box with display: {_join(parents)}"
    if own := [m for m in modes if name in _DEFINITIONS[f"{m}_container"]["properties"]]:
        if mode is None:
            return f"{name} is only allowed on a box"
        return f"{name} is not allowed with display: {mode}, only with display: {_join(own)}"
    message = f"Unknown layout property: {show_value(name)}"
    if isinstance(name, str) and len(name) <= 30:
        known = [key for key, definition in _DEFINITIONS.items() if definition["x-kind"] == "property"]
        if matches := get_close_matches(name.lower(), known, n=1, cutoff=0.7):
            message += f", did you mean {matches[0]}?"
    return message


def _check_value(name: str, value: Any, schema: dict[str, Any]) -> None:
    kinds = _kinds(schema)
    if any(_matches(value, kind) for kind in kinds):
        return
    if isinstance(value, list):
        for kind in kinds:
            if kind["type"] == "array" and _has_valid_length(value, kind):
                for index, item in enumerate(value):
                    _check_value(f"{name}[{index}]", item, kind["items"])
    message = f"{name} must be {_join([_describe(kind) for kind in kinds])}, got {show_value(value)}"
    if isinstance(value, str) and _is_arithmetic(value):
        message += " (arithmetic is not supported)"
    raise LayoutError(message)


def _kinds(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the alternatives a schema accepts, with references resolved."""
    if "$ref" in schema:
        return _kinds(_DEFINITIONS[schema["$ref"].rpartition("/")[2]])
    if "anyOf" in schema:
        return [kind for option in schema["anyOf"] for kind in _kinds(option)]
    return [schema]


def _matches(value: Any, schema: dict[str, Any]) -> bool:
    kind = schema["type"]
    if not _has_type(value, kind):
        return False
    if kind == "array":
        (item_kind,) = _kinds(schema["items"])
        return _has_valid_length(value, schema) and all(_matches(item, item_kind) for item in value)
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


def _has_valid_length(value: list[Any], schema: dict[str, Any]) -> bool:
    return bool(schema["minItems"] <= len(value) <= schema["maxItems"])


def _is_arithmetic(value: str) -> bool:
    text = " ".join(value[:200].split())
    return _DATE.match(text) is None and _ARITHMETIC.search(text) is not None


def _describe(schema: dict[str, Any]) -> str:
    if "enum" in schema:
        return _join([f'"{word}"' for word in schema["enum"]])
    return str(schema["description"])


def show_value(value: Any) -> str:
    """Return a short text for a value of any size."""
    if isinstance(value, list):
        return f"a list of {len(value)}"
    try:
        return _SHOWN.repr(value)
    except ValueError:
        # Python refuses to convert integers with thousands of digits to text.
        return f"a value of type {type(value).__name__} that is too long to show"


def _join(words: list[str]) -> str:
    if len(words) == 1:
        return words[0]
    return f"{', '.join(words[:-1])} or {words[-1]}"
