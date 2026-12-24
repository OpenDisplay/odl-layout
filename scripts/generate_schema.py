"""Generate the layout JSON Schema from its YAML definitions.

Run ``uv run python scripts/generate_schema.py`` after editing ``layout.yml``.
With ``--check`` nothing is written and stale output is an error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

SCHEMA_DIR = Path(__file__).parent.parent / "src" / "odl_layout" / "schema"
DEFINITIONS = SCHEMA_DIR / "layout.yml"
OUTPUT = SCHEMA_DIR / "layout.schema.json"


def _ref(name: str) -> dict[str, Any]:
    return {"$ref": f"#/$defs/{name}"}


def _value(definition: dict[str, Any]) -> dict[str, Any]:
    schema: dict[str, Any] = {"x-kind": "value"}
    if "unit" in definition:
        schema["x-unit"] = definition["unit"]
    schema |= {key: value for key, value in definition.items() if key != "unit"}
    if "items" in definition:
        schema["items"] = _ref(definition["items"])
    return schema


def _property(definition: dict[str, Any], mode: str | None = None) -> dict[str, Any]:
    """Schema of a property, or of its variant in one ``mode`` where that accepts other values."""
    schema: dict[str, Any] = {
        "x-kind": "property",
        "x-roles": definition["roles"],
        "x-modes": definition["modes"],
        "description": definition["description"],
    }
    if "fallback" in definition:
        schema["x-fallback"] = definition["fallback"]
    if "enum" in definition:
        schema |= {"type": "string", "enum": definition["enum"]}
    else:
        refs = [_ref(name) for name in definition.get("values_by_mode", {}).get(mode, definition["values"])]
        schema |= refs[0] if len(refs) == 1 else {"anyOf": refs}
    if "default" in definition:
        schema["default"] = definition["default"]
    return schema


def _node(definitions: dict[str, Any], description: str, mode: str | None, parent: str | None) -> dict[str, Any]:
    """Schema of a box with ``display: mode``, of a child of a ``parent`` box, or of a node that is both."""
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, definition in definitions.items():
        applies_to = {"container": mode, "child": parent}
        used_in = [applies_to[role] for role in definition["roles"] if applies_to[role] in definition["modes"]]
        if not used_in:
            continue
        if name == "display":
            properties[name] = {**_property(definition), "enum": [mode]}
        elif used_in[0] in definition.get("values_by_mode", {}):
            properties[name] = _property(definition, used_in[0])
        else:
            properties[name] = _ref(name)
        if definition.get("required"):
            required.append(name)
    schema: dict[str, Any] = {"x-kind": "node"}
    if mode:
        schema["x-display"] = mode
    if parent:
        schema["x-parent"] = parent
    schema |= {"description": description, "type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return {**schema, "additionalProperties": False}


def generate(source: dict[str, Any]) -> dict[str, Any]:
    """Return the JSON Schema for parsed YAML definitions."""
    properties = source["properties"]
    modes = properties["display"]["enum"]
    groups: list[dict[str, Any]] = [
        {name: _value(definition) for name, definition in source["values"].items()},
        {name: _property(definition) for name, definition in properties.items()},
        {f"{m}_container": _node(properties, f"A top-level box with display: {m}.", m, None) for m in modes},
        {f"{p}_child": _node(properties, f"An element inside a box with display: {p}.", None, p) for p in modes},
        {
            f"{m}_container_in_{p}": _node(properties, f"A {m} box inside a box with display: {p}.", m, p)
            for m in modes
            for p in modes
        },
    ]
    definitions: dict[str, Any] = {}
    for group in groups:
        if duplicates := definitions.keys() & group.keys():
            raise ValueError(f"Names used twice: {sorted(duplicates)}")
        definitions |= group
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"urn:opendisplay:odl-layout:layout-schema:{source['version']}",
        "$comment": "Generated from layout.yml by scripts/generate_schema.py. Do not edit.",
        "x-version": source["version"],
        "title": "ODL layout properties",
        "description": "Layout properties of a top-level box. See $defs for children and nested boxes.",
        "anyOf": [_ref(f"{mode}_container") for mode in modes],
        "$defs": definitions,
    }


def render(source_text: str) -> str:
    """Return the JSON Schema file content for the text of ``layout.yml``."""
    return json.dumps(generate(yaml.safe_load(source_text)), indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed schema is stale")
    args = parser.parse_args(argv)

    content = render(DEFINITIONS.read_text(encoding="utf-8"))
    if not args.check:
        OUTPUT.write_text(content, encoding="utf-8", newline="\n")
        return 0
    if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != content:
        print(f"{OUTPUT.name} is stale. Run: uv run python scripts/generate_schema.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
