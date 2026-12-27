"""Access to the schema files shipped in this package."""

from __future__ import annotations

import copy
import json
from importlib.resources import files
from typing import Any


def _read(name: str) -> str:
    return files(__package__).joinpath(name).read_text(encoding="utf-8")


# Read at import, so that validating in an event loop never touches the disk.
SCHEMA: dict[str, Any] = json.loads(_read("layout.schema.json"))


def definitions_yaml() -> str:
    """Return the text of ``layout.yml``, the authored property definitions. Reads the file on each call."""
    return _read("layout.yml")


def json_schema() -> dict[str, Any]:
    """Return a new copy of the generated JSON Schema (draft 2020-12)."""
    return copy.deepcopy(SCHEMA)


def schema_version() -> str:
    """Return the version of the layout schema, which is independent of the package version."""
    return str(SCHEMA["x-version"])
