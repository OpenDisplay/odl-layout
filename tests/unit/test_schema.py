"""Layout property definitions: Python validation and the JSON Schema agree on every example."""

import importlib.util
import json
from pathlib import Path

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from odl_layout import LayoutError
from odl_layout.schema import definitions_yaml, json_schema, schema_version, validate_child, validate_container

SCRIPT = Path(__file__).parents[2] / "scripts" / "generate_schema.py"
SCHEMA = json_schema()
DEFINITIONS = yaml.safe_load(definitions_yaml())
MODES = ("flex", "grid", "masonry")

FLEX = {"display": "flex"}
GRID = {"display": "grid", "columns": 3}
MASONRY = {"display": "masonry", "columns": 2}
CONTAINERS = {"flex": FLEX, "grid": GRID, "masonry": MASONRY}


@pytest.fixture(scope="module")
def generator():
    spec = importlib.util.spec_from_file_location("generate_schema", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def schema_accepts(properties, parent):
    """Whether the JSON Schema accepts the properties of a node, a box if it has ``display``."""
    display = properties.get("display")
    if "display" not in properties:
        node = f"{parent}_child"
    elif display not in MODES:
        return Draft202012Validator({**SCHEMA, "anyOf": [{"$ref": "#/$defs/display"}]}).is_valid(display)
    else:
        node = f"{display}_container" + (f"_in_{parent}" if parent else "")
    return Draft202012Validator({**SCHEMA, "anyOf": [{"$ref": f"#/$defs/{node}"}]}).is_valid(properties)


def validate(properties, parent):
    if "display" in properties:
        validate_container(properties, parent)
    else:
        validate_child(properties, parent)


VALID = [
    (FLEX, None),
    ({**FLEX, "direction": "column", "wrap": True, "justify": "space-between", "align": "center"}, None),
    ({**FLEX, "gap": 8, "row_gap": 0, "column_gap": 2.5, "padding": [4, 8]}, None),
    ({**FLEX, "padding": [1, 2, 3, 4]}, None),
    ({**FLEX, "w": "50%", "h": 100, "min_w": 0, "max_w": "99.5%", "min_h": "auto", "max_h": 10000}, None),
    ({"display": "grid", "columns": ["1fr", "1fr", "1fr"], "gap": 8}, None),
    ({"display": "grid", "columns": ["2fr", "0.5fr"], "rows": 2}, None),
    ({**GRID, "rows": ["1fr"], "columns": 2.0}, None),
    (MASONRY, None),
    ({**MASONRY, "columns": 100}, None),
    ({**FLEX, "grow": 1}, "flex"),
    ({**FLEX, "span": 2}, "grid"),
    ({**GRID, "h": "auto"}, "masonry"),
    ({}, "masonry"),
    ({"grow": 1, "shrink": 0, "align_self": "end"}, "flex"),
    ({"span": 2, "row_span": 3, "aspect_ratio": 1.5}, "grid"),
    ({"w": "auto", "h": 40}, "masonry"),
]

INVALID = [
    # Unknown fields
    ({**FLEX, "colour": "red"}, None, "Unknown layout property: 'colour'"),
    ({"dense": True}, "grid", "Unknown layout property: 'dense'"),
    # Modes
    ({"display": "block"}, None, 'display must be "flex", "grid" or "masonry", got \'block\''),
    ({"display": None}, None, "display must be"),
    ({"display": ["flex"]}, None, "display must be"),
    ({**GRID, "direction": "row"}, None, "direction is not allowed with display: grid, only with display: flex"),
    ({**FLEX, "columns": 2}, None, "columns is not allowed with display: flex, only with display: grid or masonry"),
    ({**MASONRY, "rows": 2}, None, "rows is not allowed with display: masonry"),
    ({**MASONRY, "columns": ["1fr", "1fr"]}, None, "columns must be a whole number from 1 to 100, got"),
    # Required fields
    ({"display": "grid"}, None, "columns is required with display: grid"),
    ({"display": "masonry"}, "flex", "columns is required with display: masonry"),
    # Roles
    ({**FLEX, "grow": 1}, None, "grow is only allowed inside a box with display: flex"),
    ({"span": 2}, "flex", "span is only allowed inside a box with display: grid"),
    ({**GRID, "span": 2}, "masonry", "span is only allowed inside a box with display: grid"),
    ({"padding": 4}, "flex", "padding is only allowed on a box"),
    # Units
    ({"w": "12px"}, "flex", "w must be pixels as a number from 0 to 10000, a percentage"),
    ({"w": "12"}, "flex", "w must be"),
    ({"w": "1fr"}, "grid", "w must be"),
    ({"w": True}, "flex", "w must be"),
    ({"w": None}, "flex", "w must be"),
    ({"w": "{{ width }}"}, "flex", "w must be"),
    ({**FLEX, "gap": "10%"}, None, "gap must be pixels as a number from 0 to 10000, got '10%'"),
    ({"display": "grid", "columns": ["1fr", 200]}, None, "columns must be"),
    ({"display": "grid", "columns": ["1fr", "auto"]}, None, "columns must be"),
    ({"display": "grid", "columns": "1fr 1fr"}, None, "columns must be"),
    ({**FLEX, "wrap": "true"}, None, "wrap must be true or false"),
    ({**FLEX, "justify": "space-around"}, None, "justify must be"),
    # Arithmetic
    ({"w": "50% - 8"}, "flex", "arithmetic is not supported"),
    ({"h": "calc(100% - 8px)"}, "flex", "arithmetic is not supported"),
    ({"aspect_ratio": "16/9"}, "flex", "arithmetic is not supported"),
    # Ranges
    ({"w": -1}, "flex", "w must be"),
    ({"w": "-5%"}, "flex", "w must be"),
    ({"w": 10001}, "flex", "w must be"),
    ({"w": "1000%"}, "flex", "w must be"),
    ({"aspect_ratio": 0}, "flex", "aspect_ratio must be width divided by height as a number from 0.01 to 100"),
    ({"grow": -1}, "flex", "grow must be a number from 0 to 1000"),
    ({"span": 0}, "grid", "span must be a whole number from 1 to 100"),
    ({"span": 1.5}, "grid", "span must be"),
    ({"span": 101}, "grid", "span must be"),
    ({"display": "grid", "columns": []}, None, "columns must be"),
    ({"display": "grid", "columns": ["0fr"]}, None, "columns must be"),
    ({"display": "grid", "columns": ["1fr"] * 101}, None, "columns must be"),
    ({**FLEX, "padding": [1, 2, 3]}, None, "padding must be"),
    ({**FLEX, "padding": [1, -2]}, None, "padding must be"),
]


@pytest.mark.parametrize(("properties", "parent"), VALID)
def test_valid_properties_pass_both_validations(properties, parent):
    validate(properties, parent)
    assert schema_accepts(properties, parent)


@pytest.mark.parametrize(("properties", "parent", "message"), INVALID)
def test_invalid_properties_fail_both_validations(properties, parent, message):
    with pytest.raises(LayoutError) as error:
        validate(properties, parent)
    assert message in str(error.value)
    assert not schema_accepts(properties, parent)


VALUES = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-2, 10_002),
    st.floats(allow_nan=False),
    st.sampled_from(["auto", "1fr", "0fr", "10%", "10px", "row", "stretch", "start", "center"]),
    st.lists(st.sampled_from([0, 4, "1fr", "10%"]), max_size=5),
)


@given(
    mode=st.sampled_from([None, *MODES]),
    parent=st.sampled_from([None, *MODES]),
    extra=st.dictionaries(st.sampled_from([*DEFINITIONS["properties"], "unknown"]), VALUES, max_size=3),
)
def test_both_validations_agree(mode, parent, extra):
    properties = {**extra, **CONTAINERS.get(mode, {})}
    if mode is None:
        properties.pop("display", None)
        parent = parent or "flex"
    try:
        validate(properties, parent)
        accepted = True
    except LayoutError:
        accepted = False
    assert accepted == schema_accepts(properties, parent)


def test_schema_is_a_valid_json_schema():
    Draft202012Validator.check_schema(SCHEMA)


def test_schema_root_accepts_a_top_level_box():
    root = Draft202012Validator(SCHEMA)
    assert root.is_valid(GRID)
    assert not root.is_valid({"w": 10})


@pytest.mark.parametrize("name", DEFINITIONS["properties"])
def test_property_is_accepted_exactly_in_its_roles_and_modes(name):
    definition = DEFINITIONS["properties"][name]
    for mode in MODES:
        for role in ("container", "child"):
            allowed = role in definition["roles"] and mode in definition["modes"]
            assert (name in SCHEMA["$defs"][f"{mode}_{role}"]["properties"]) == allowed


@pytest.mark.parametrize("name", DEFINITIONS["properties"])
def test_default_is_carried_over_and_valid(name):
    definition = DEFINITIONS["properties"][name]
    assert ("default" in SCHEMA["$defs"][name]) == ("default" in definition)
    if "default" not in definition:
        return
    default = definition["default"]
    assert SCHEMA["$defs"][name]["default"] == default
    for mode in definition["modes"]:
        if "container" in definition["roles"]:
            validate_container({**CONTAINERS[mode], name: default})
        else:
            validate_child({name: default}, mode)


def test_missing_display_and_wrong_shape_are_named():
    with pytest.raises(LayoutError, match="display is required"):
        validate_container({})
    with pytest.raises(LayoutError, match="must be an object, got list"):
        validate_child([], "flex")
    with pytest.raises(LayoutError, match="parent must be"):
        validate_child({}, "row")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "10%\n"])
def test_values_json_schema_libraries_may_let_through_are_rejected(value):
    with pytest.raises(LayoutError, match="w must be"):
        validate_child({"w": value}, "flex")


def test_version_is_declared_once_and_carried_over():
    assert schema_version() == DEFINITIONS["version"]
    assert SCHEMA["$id"].endswith(f":{DEFINITIONS['version']}")


def test_generated_schema_is_current(generator):
    assert generator.main(["--check"]) == 0


def test_check_fails_on_stale_output(generator, tmp_path, monkeypatch):
    stale = tmp_path / "layout.schema.json"
    stale.write_text(json.dumps({**SCHEMA, "title": "Old"}), encoding="utf-8")
    monkeypatch.setattr(generator, "OUTPUT", stale)
    assert generator.main(["--check"]) == 1
    assert generator.main([]) == 0
    assert generator.main(["--check"]) == 0
