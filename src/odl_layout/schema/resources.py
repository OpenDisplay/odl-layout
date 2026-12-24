"""Access to the schema files shipped in this package."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any


def definitions_yaml() -> str:
    """Return the text of ``layout.yml``, the authored property definitions."""
    return _read("layout.yml")


def json_schema() -> dict[str, Any]:
    """Return a new copy of the generated JSON Schema (draft 2020-12)."""
    schema: dict[str, Any] = json.loads(_read("layout.schema.json"))
    return schema


def schema_version() -> str:
    """Return the version of the layout schema, which is independent of the package version."""
    return str(json_schema()["$id"]).rpartition(":")[2]


def _read(name: str) -> str:
    return files(__package__).joinpath(name).read_text(encoding="utf-8")
