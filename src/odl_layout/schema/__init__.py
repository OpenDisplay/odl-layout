"""Layout property definitions, their JSON Schema and validation.

``layout.yml`` defines the properties and ``layout.schema.json`` is generated from it.
Both ship with the package, so reading them needs no network and no source checkout.
"""

from .resources import definitions_yaml, json_schema, schema_version
from .validation import validate_child, validate_container

__all__ = ["definitions_yaml", "json_schema", "schema_version", "validate_child", "validate_container"]
