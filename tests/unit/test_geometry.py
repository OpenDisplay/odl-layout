"""``resolve_layout()``: exact frames, diagnostics, errors and limits."""

import copy
import gc
import math
import sys
import threading
import time
import weakref
from concurrent.futures import ThreadPoolExecutor

import pytest
from odl_renderer import FontManager

from odl_layout import (
    Box,
    Constraints,
    ContentSize,
    GeometryOverflow,
    LayoutError,
    MeasuredSize,
    OverflowCode,
    TextMeasurer,
    UnplacedNode,
    UnplacedReason,
    geometry,
    geometry_engine,
    layout,
    resolve_layout,
)
from odl_layout.schema import json_schema
from tests.conftest import needs_exact_layout


def flex(node_id, *children, **properties):
    return {"type": "box", "id": node_id, "display": "flex", **properties, "children": list(children)}


def leaf(node_id, width=0, height=0, **properties):
    """A leaf whose content always has the given size."""
    return {"type": "leaf", "id": node_id, "content": (width, height), **properties}


def content_size(node, constraints):
    return MeasuredSize(*node["content"])


def resolve(tree, width=400, height=300, measure=content_size):
    return resolve_layout(tree, width, height, measure=measure)


def frames(tree, width=400, height=300):
    return {key: (box.x, box.y, box.w, box.h) for key, box in resolve(tree, width, height).boxes.items()}


# -- frames -----------------------------------------------------------------


def test_nested_padding_and_gaps_add_up_from_the_request_root():
    tree = flex(
        "root",
        flex("inner", leaf("a", w=20, h=10), leaf("b", w=30, h=10), padding=[1, 2, 3, 4], gap=5),
        leaf("c", w=40),
        padding=10,
        gap=7,
    )
    assert frames(tree) == {
        "root": (0, 0, 400, 300),
        "inner": (10, 10, 61, 280),
        "a": (14, 11, 20, 10),
        "b": (39, 11, 30, 10),
        "c": (78, 10, 40, 280),
    }


def test_thirds_of_an_odd_width_share_their_edges():
    children = [leaf(name, grow=1) for name in "abc"]
    assert frames(flex("root", *children), 100, 10) == {
        "root": (0, 0, 100, 10),
        "a": (0, 0, 33, 10),
        "b": (33, 0, 34, 10),
        "c": (67, 0, 33, 10),
    }


def test_half_pixels_are_rounded_once_across_levels():
    # The edge between the halves is at 50.5 for the boxes and for the leaves inside them.
    halves = [flex(name, leaf(f"{name}-leaf", grow=1), grow=1) for name in ("left", "right")]
    result = frames(flex("root", *halves), 101, 10)
    assert result["left"] == result["left-leaf"] == (0, 0, 51, 10)
    assert result["right"] == result["right-leaf"] == (51, 0, 50, 10)


@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        ({}, (400, 300)),
        ({"w": 150}, (150, 300)),
        ({"w": "50%", "h": "10%"}, (200, 30)),
        ({"max_w": 90, "min_h": "150%"}, (90, 450)),
        ({"w": 0, "h": 0, "padding": 6}, (12, 12)),
    ],
)
def test_top_level_box_fills_the_request_or_takes_its_own_size(properties, expected):
    assert frames(flex("root", **properties)) == {"root": (0, 0, *expected)}


@pytest.mark.parametrize("properties", [{}, {"min_w": 1}, {"max_w": 1}, {"w": 0}, {"align_self": "center"}])
def test_a_box_is_never_smaller_than_its_padding(properties):
    tree = flex("root", flex("inner", leaf("a"), padding=6, **properties), direction="column")
    assert frames(tree, 5, 5)["inner"][2:] == (12, 12)


def test_padding_that_does_not_fit_is_reported():
    """With a percentage as minimum size, Taffy can make a box smaller than its padding."""
    tree = flex("root", flex("inner", leaf("a"), padding=1, min_w="0%", max_w=0))
    result = resolve(tree, 100, 50)

    assert (result.boxes["inner"].w, result.boxes["a"].x) == (0, 1)
    assert result.overflows == [GeometryOverflow("inner", OverflowCode.CHILDREN, "width", 0, 1)]


@pytest.mark.parametrize(
    ("justify", "expected"),
    [("start", [0, 50]), ("center", [150, 200]), ("end", [300, 350]), ("space-between", [0, 350])],
)
def test_justify(justify, expected):
    result = frames(flex("root", leaf("a", w=50), leaf("b", w=50), justify=justify))
    assert [result["a"][0], result["b"][0]] == expected


@pytest.mark.parametrize(
    ("align", "expected"), [("start", (0, 20)), ("center", (140, 20)), ("end", (280, 20)), ("stretch", (0, 300))]
)
def test_align_and_align_self(align, expected):
    result = frames(flex("root", leaf("a", 10, 20), align=align))
    assert (result["a"][1], result["a"][3]) == expected
    result = frames(flex("root", leaf("a", 10, 20, align_self=align), align="end"))
    assert (result["a"][1], result["a"][3]) == expected


def test_column_with_grow_weights():
    tree = flex("root", leaf("a", h=60), leaf("b", grow=1), leaf("c", grow=3), direction="column")
    assert frames(tree) == {
        "root": (0, 0, 400, 300),
        "a": (0, 0, 400, 60),
        "b": (0, 60, 400, 60),
        "c": (0, 120, 400, 180),
    }


def test_wrap_starts_a_new_line_and_uses_both_gaps():
    children = [leaf(name, w=150, h=20) for name in "abc"]
    result = frames(flex("root", *children, wrap=True, align="start", gap=10, row_gap=4, h=44))
    assert [result[name][:2] for name in "abc"] == [(0, 0), (160, 0), (0, 24)]


def test_children_shrink_by_weight_but_not_below_their_minimum():
    tree = flex("root", leaf("a", w=300), leaf("b", w=300, shrink=3), leaf("c", w=100, min_w=100))
    result = frames(tree)
    assert [result[name][2] for name in "abc"] == [225, 75, 100]


def test_automatic_minimum_is_the_min_content_width():
    def measure(node, constraints):
        limit = constraints.width if constraints.width is not None else constraints.available_width
        if limit is ContentSize.MIN_CONTENT:
            return MeasuredSize(80, 20)
        return MeasuredSize(500 if limit is ContentSize.MAX_CONTENT else max(80, limit), 20)

    result = resolve(flex("root", leaf("long"), leaf("fixed", w=350, shrink=0)), measure=measure)
    assert result.boxes["long"].w == 80
    assert result.boxes["fixed"] == Box(80, 0, 350, 300)


@pytest.mark.parametrize("display", ["flex", "grid", "masonry"])
def test_every_property_has_an_effect(display):
    """A property that validation accepts must reach the engine."""
    changed = {
        **dict.fromkeys(["gap", "row_gap", "column_gap", "padding", "aspect_ratio"], 3),
        **dict.fromkeys(["w", "h", "min_w", "min_h", "max_w", "max_h"], 3),
        "columns": 3,
    }
    if display == "flex":
        del changed["columns"]
        changed |= {"direction": "column", "wrap": True, "justify": "end", "align": "start"}
        changed |= {"align_self": "end", "grow": 3, "shrink": 3}
    elif display == "grid":
        changed |= {"rows": 3, "span": 2, "row_span": 2}
    names = json_schema()["$defs"][f"{display}_container_in_{display}"]["properties"].keys()
    assert names - {"display"} == changed.keys()

    parent = {"display": display, "columns": 4}
    plain = geometry_engine.styled_node({"display": display}, 0, parent)
    for name, value in changed.items():
        assert geometry_engine.styled_node({"display": display, name: value}, 0, parent) != plain, name


# -- grid and masonry -------------------------------------------------------


def columns_of(display, *children, **properties):
    return {"type": "box", "id": "root", "display": display, **properties, "children": list(children)}


def test_grid_shares_columns_and_rows():
    children = [leaf(name) for name in "abcd"]
    assert frames(columns_of("grid", *children, columns=3, rows=2, gap=8)) == {
        "root": (0, 0, 400, 300),
        "a": (0, 0, 128, 146),
        "b": (136, 0, 128, 146),
        "c": (272, 0, 128, 146),
        "d": (0, 154, 128, 146),
    }


def test_masonry_stacks_into_the_shortest_column():
    children = [leaf(name, 0, height) for name, height in zip("abcd", (50, 20, 30, 10))]
    result = frames(columns_of("masonry", *children, columns=3, gap=8))
    assert result["d"] == (136, 28, 128, 10)


def test_span_is_limited_to_the_columns():
    tree = columns_of("grid", leaf("a", span=9), leaf("b", row_span=2), leaf("c"), columns=2, rows=3)
    result = frames(tree)
    assert result["a"] == (0, 0, 400, 100)
    assert result["b"] == (0, 100, 200, 200)
    assert result["c"] == (200, 100, 200, 100)


def test_grids_and_masonry_inside_padded_boxes_add_up_from_the_request_root():
    masonry = columns_of(
        "masonry", leaf("a", 0, 30), leaf("b", 0, 10), leaf("c", 0, 7), columns=2, padding=[1, 2, 3, 4]
    )
    grid = columns_of("grid", masonry | {"id": "masonry", "span": 2}, leaf("d"), columns=3, padding=5, gap=4)
    result = frames(flex("top", flex("left", w=20), grid | {"grow": 1}, padding=10))
    assert result["root"] == (30, 10, 360, 280)
    assert result["masonry"] == (35, 15, 232, 270)
    assert (result["a"], result["b"]) == ((39, 16, 113, 30), (152, 16, 113, 10))
    assert result["c"] == (152, 26, 113, 7)
    assert result["d"] == (271, 15, 114, 270)


@pytest.mark.parametrize("display", ["grid", "masonry"])
def test_columns_share_their_edges_in_an_odd_width(display):
    result = frames(columns_of(display, *[leaf(name, 0, 10) for name in "abcdefg"], columns=7), 297)
    edges = [result[name][0] for name in "abcdefg"] + [297]
    assert edges == [0, 42, 85, 127, 170, 212, 255, 297]
    assert [result[name][2] for name in "abcdefg"] == [end - start for start, end in zip(edges, edges[1:])]


def test_rows_grow_with_their_content_and_share_what_is_left():
    children = [leaf("a", 0, 50), leaf("b", 0, 20), leaf("c", 0, 10)]
    result = frames(columns_of("grid", *children, columns=2), 400, 100)
    assert (result["a"], result["b"], result["c"]) == ((0, 0, 200, 70), (200, 0, 200, 70), (0, 70, 200, 30))
    assert frames(columns_of("grid", *children, columns=2, rows=2), 400, 100)["c"] == (0, 50, 200, 50)


@pytest.mark.parametrize("display", ["grid", "masonry"])
@pytest.mark.parametrize(("properties", "axis", "required"), [({"w": 500}, "width", 500), ({"h": 450}, "height", 450)])
def test_overflow_of_grids_and_masonry_on_both_axes(display, properties, axis, required):
    result = resolve(columns_of(display, leaf("a", **properties), columns=1))
    assert [getattr(result.boxes["a"], side) for side in ("x", "y")] == [0, 0]
    available = {"width": 400, "height": 300}[axis]
    of_child = [GeometryOverflow("a", OverflowCode.CONTENT, axis, available, required)] if axis == "width" else []
    assert result.overflows == [GeometryOverflow("root", OverflowCode.CHILDREN, axis, available, required), *of_child]


@pytest.mark.parametrize("display", ["grid", "masonry"])
def test_content_wider_than_its_column_is_reported_and_moves_nothing(display):
    result = resolve(columns_of(display, leaf("a", 250, 20), leaf("b", 10, 20), columns=2))
    assert (result.boxes["a"].w, result.boxes["b"].x) == (200, 200)
    assert result.overflows == [GeometryOverflow("a", OverflowCode.CONTENT, "width", 200, 250)]


@pytest.mark.parametrize("display", ["grid", "masonry"])
@pytest.mark.parametrize("child", [leaf("a", 10, 10, w=250), {**flex("a", leaf("b", 10, 10)), "w": 250}])
def test_a_child_larger_than_its_cell_is_reported(display, child):
    result = resolve(columns_of(display, child, leaf("neighbor", 10, 10), columns=2, gap=20))
    assert (result.boxes["a"].w, result.boxes["neighbor"].x) == (250, 210)
    assert result.overflows == [GeometryOverflow("a", OverflowCode.CONTENT, "width", 190, 250)]


def test_a_child_higher_than_its_row_is_reported():
    children = [leaf("a", w=150), leaf("b", h=90), leaf("c", h=300, row_span=2), leaf("d", h=50), leaf("e", h=51)]
    result = resolve(columns_of("grid", *children, columns=3, rows=["1fr", "1fr", "1fr"], padding=5, gap=10), 400, 180)
    assert result.boxes["b"] == Box(138, 5, 124, 90)
    assert result.overflows == [
        GeometryOverflow("root", OverflowCode.CHILDREN, "height", 170, 300),
        GeometryOverflow("a", OverflowCode.CONTENT, "width", 123, 150),
        GeometryOverflow("b", OverflowCode.CONTENT, "height", 50, 90),
        GeometryOverflow("c", OverflowCode.CONTENT, "height", 110, 300),
        GeometryOverflow("e", OverflowCode.CONTENT, "height", 50, 51),
    ]


def test_a_child_and_its_content_larger_than_the_cell_give_one_entry():
    result = resolve(columns_of("grid", leaf("a", 270, 10, w=250), leaf("b", 210, 10, w=150), columns=2))
    assert result.overflows == [
        GeometryOverflow("a", OverflowCode.CONTENT, "width", 200, 270),
        GeometryOverflow("b", OverflowCode.CONTENT, "width", 150, 210),
    ]


@pytest.mark.parametrize("display", ["grid", "masonry"])
@pytest.mark.parametrize("columns", [3, 7, 9])
@pytest.mark.parametrize("width", [100, 101, 296, 400])
def test_a_rounded_cell_gives_no_entry(display, columns, width):
    rounding = {"rows": 7} if display == "grid" else {}
    spans = [{"span": 2}, {"span": columns}, {"row_span": 2}] if display == "grid" else []
    kinds = [{}, {"w": "100%"}, {"w": "100%", "aspect_ratio": 3}, *spans]
    children = [leaf(f"n{i}", **kinds[i % len(kinds)]) for i in range(11)]
    boxed = {**columns_of(display, *children, columns=columns, gap=1.3, **rounding), "id": "inner", "w": "33.3%"}
    result = resolve(flex("root", boxed, padding=0.7), width, 1000)
    assert [overflow for overflow in result.overflows if overflow.axis == "width"] == []


@pytest.mark.parametrize("display", ["grid", "masonry"])
def test_hidden_children_leave_no_cell(display):
    a, b, c = (leaf(name, 5, 10) for name in "abc")
    gone = resolve(columns_of(display, a, {**b, "visible": False}, c, columns=2))
    assert gone.boxes == resolve(columns_of(display, a, c, columns=2)).boxes
    assert gone.unplaced == [UnplacedNode("b", UnplacedReason.HIDDEN)]


@pytest.mark.parametrize("display", ["grid", "masonry"])
def test_grids_without_size_or_children(display):
    assert frames(columns_of(display, columns=3, padding=2)) == {"root": (0, 0, 400, 300)}
    result = resolve(columns_of(display, leaf("a", 3, 4), leaf("b"), columns=2, gap=6), 0, 0)
    assert result.boxes["root"] == Box(0, 0, 0, 0)
    assert result.boxes["b"].w == 0
    assert {overflow.node_id for overflow in result.overflows} == {"root", "a"}


@pytest.mark.parametrize("display", ["flex", "grid", "masonry"])
def test_the_order_of_the_keys_and_earlier_layouts_change_nothing(display):
    children = [leaf(f"n{i}", 5, 10 + i % 3) for i in range(9)]
    tree = columns_of(display, *children, gap=3, padding=4, **({"wrap": True} if display == "flex" else {"columns": 4}))
    expected = resolve(tree)
    resolve(columns_of(display, *reversed(children), **({} if display == "flex" else {"columns": 3})))
    backwards = dict(reversed(tree.items())) | {"children": [dict(reversed(child.items())) for child in children]}
    assert resolve(tree) == resolve(backwards) == expected


# -- aspect ratio -----------------------------------------------------------


@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        ({}, (400, 200)),
        ({"h": 50}, (100, 50)),
        ({"w": "50%"}, (200, 100)),
        ({"max_h": 50}, (100, 50)),
        ({"min_h": 250}, (500, 250)),
        ({"w": 30, "h": 40}, (30, 40)),
    ],
)
def test_a_ratio_takes_precedence_over_filling_the_request(properties, expected):
    assert frames(flex("root", aspect_ratio=2, **properties), 400, 400)["root"] == (0, 0, *expected)


# What the ratio of 2 makes of content of 100 by 10 pixels in a box of 400 by 300.
FILLED = {
    ("flex", "row", "stretch"): (600, 300),
    ("flex", "row", "start"): (100, 50),
    ("flex", "column", "stretch"): (400, 200),
    ("flex", "column", "center"): (100, 50),
    ("grid",): (200, 100),
    ("masonry",): (200, 100),
}


@pytest.mark.parametrize("parent", FILLED, ids=" ".join)
@pytest.mark.parametrize("kind", ["leaf", "flex", "grid", "masonry"])
@pytest.mark.parametrize(
    ("properties", "height"),
    [
        ({}, None),
        ({"w": 100}, 50),
        ({"h": 40}, 40),
        ({"max_w": 60}, 30),
        ({"max_h": 25}, 25),
        ({"max_w": 60, "max_h": 50}, 30),
        ({"min_w": 700}, 350),
        ({"min_h": 320}, 320),
        ({"w": 100, "max_h": 20}, 20),
        ({"h": 40, "max_w": 50}, 25),
    ],
)
def test_a_ratio_holds_in_every_parent(parent, kind, properties, height):
    display, *directions = parent
    content = leaf("content", 100, 10)
    child = {**content, "id": "child"} if kind == "leaf" else {**columns_of(kind, content), "id": "child"}
    if kind in ("grid", "masonry"):
        child["columns"] = 1
    child |= {"aspect_ratio": 2, **properties}
    if display == "flex":
        direction, align = directions
        tree = flex("root", child | {"shrink": 0}, direction=direction, align=align)
    else:
        tree = columns_of(display, child, columns=2)
    height = height or FILLED[parent][1]
    assert frames(tree)["child"][2:] == (2 * height, height)


def child_with_ratio(kind, **properties):
    if kind == "leaf":
        return leaf("a", 30, 10, aspect_ratio=2, **properties)
    return {**columns_of(kind, leaf("content", 30, 10)), "id": "a", "aspect_ratio": 2, **properties}


@pytest.mark.parametrize("kind", ["leaf", "flex"])
@pytest.mark.parametrize("align", ["stretch", "center"])
@pytest.mark.parametrize(
    ("direction", "size", "properties", "expected"),
    [
        ("row", (400, 400), {"w": 900}, (400, 200)),
        ("row", (400, 400), {"w": 40, "grow": 1}, (400, 200)),
        ("row", (400, 100), {"grow": 1}, (400, 200)),
        ("row", (400, 100), {"grow": 1, "max_h": 50}, (100, 50)),
        ("row", (400, 400), {"grow": 1, "max_h": "10%"}, (80, 40)),
        ("row", (400, 400), {"w": 100, "max_h": "10%"}, (80, 40)),
        ("row", (400, 400), {"w": 900, "max_w": "100%"}, (400, 200)),
        ("row", (400, 400), {"grow": 1, "min_h": 250}, (500, 250)),
        ("column", (400, 100), {"h": 900}, (200, 100)),
        ("column", (400, 100), {"h": 40, "grow": 1}, (200, 100)),
        ("column", (400, 100), {"grow": 1, "max_w": 90}, (90, 45)),
        ("column", (400, 100), {"h": 40, "max_w": "10%"}, (40, 20)),
        # The size across is set and stays.
        ("row", (400, 400), {"h": 40, "grow": 1}, (400, 40)),
        ("row", (400, 400), {"h": 900}, (400, 900)),
        ("column", (400, 100), {"w": 40, "grow": 1}, (40, 100)),
        ("column", (400, 100), {"w": 900}, (900, 100)),
    ],
)
def test_a_ratio_holds_after_growing_and_shrinking(kind, align, direction, size, properties, expected):
    tree = flex("root", child_with_ratio(kind, **properties), direction=direction, align=align)
    assert frames(tree, *size)["a"][2:] == expected


@pytest.mark.parametrize("kind", ["leaf", "flex", "grid", "masonry"])
@pytest.mark.parametrize(
    ("direction", "size", "expected"),
    [("row", (400, 400), (400, 200)), ("column", (400, 100), (200, 100))],
)
def test_a_stretched_ratio_follows_the_size_it_shrinks_to(kind, direction, size, expected):
    child = child_with_ratio(kind, **({} if kind in ("leaf", "flex") else {"columns": 1}))
    result = resolve(flex("root", child, direction=direction), *size)
    assert (result.boxes["a"].w, result.boxes["a"].h) == expected
    assert not result.overflows


@pytest.mark.parametrize("kind", ["leaf", "flex"])
@pytest.mark.parametrize("align", ["stretch", "start"])
@pytest.mark.parametrize("direction", ["row", "column"])
@pytest.mark.parametrize("outer", ["row", "column"])
def test_a_box_that_follows_its_content_fits_a_ratio(kind, align, direction, outer):
    box = flex("box", child_with_ratio(kind), direction=direction, align=align)
    boxes = frames(flex("root", box, direction=outer, align="start"))
    assert boxes["box"] == boxes["a"] == (0, 0, 30, 15)


@pytest.mark.parametrize("kind", ["leaf", "flex"])
def test_a_box_that_wraps_does_not_stretch_a_ratio(kind):
    tree = flex("root", child_with_ratio(kind), wrap=True)
    assert frames(tree)["a"] == (0, 0, 30, 15)


def test_padding_wins_over_a_ratio():
    box = {**flex("a"), "h": 5, "aspect_ratio": 4, "padding": 3}
    assert frames(columns_of("masonry", box, columns=1))["a"] == (0, 0, 20, 6)


# -- measuring --------------------------------------------------------------


def test_known_zero_and_unknown_sizes_reach_the_callback():
    seen = {}

    def measure(node, constraints):
        seen.setdefault(node["id"], []).append(constraints)
        return MeasuredSize(30, 10)

    children = [leaf("zero", w=0), leaf("free"), leaf("fixed", w=50, h=40)]
    result = resolve(flex("root", *children, align="start"), measure=measure)

    assert result.boxes["zero"].w == 0
    assert 0 in {c.width for c in seen["zero"]}
    assert all(c.width is None or c.width > 0 for c in seen["free"])
    assert None in {c.width for c in seen["free"]}
    assert ContentSize.MAX_CONTENT in {c.available_width for c in seen["free"]}
    # The last call asks for the content in the final frame.
    assert seen["free"][-1] == Constraints(available_width=30, available_height=10)
    assert seen["fixed"][-1] == Constraints(available_width=50, available_height=40)


def test_sizes_are_never_negative_in_the_callback():
    seen = []

    def measure(node, constraints):
        seen.append(constraints)
        return MeasuredSize(30, 10)

    inner = flex("inner", leaf("a", h="50%"), max_h=5, padding=[20, 0, 0, 40])
    resolve(flex("root", flex("row", inner), direction="column"), measure=measure)
    sizes = [size for c in seen for size in (c.width, c.height, c.available_width, c.available_height)]
    assert 0 in sizes
    assert all(size >= 0 for size in sizes if isinstance(size, float))


def test_fractional_content_is_kept_until_the_edges_are_rounded():
    tree = flex("root", leaf("a", 10.4, 1), leaf("b", 10.4, 1), leaf("c", 10.4, 1), align="start")
    result = frames(tree)
    assert [(result[name][0], result[name][2]) for name in "abc"] == [(0, 10), (10, 11), (21, 10)]


def test_wrapped_text_pushes_what_follows_down():
    """With real font widths, which differ with and without FriBidi, on every platform."""
    font = FontManager().get_font("ppb.ttf", 20)

    def lines(text, limit):
        rows = [""]
        for word in text.split():
            joined = f"{rows[-1]} {word}".strip()
            if rows[-1] and font.getlength(joined) > limit:
                rows.append(word)
            else:
                rows[-1] = joined
        return rows

    def measure(node, constraints):
        if node["type"] != "text":
            return content_size(node, constraints)
        available = constraints.width if constraints.width is not None else constraints.available_width
        limit = {ContentSize.MIN_CONTENT: 0, ContentSize.MAX_CONTENT: math.inf}.get(available, available)
        rows = lines(node["value"], limit)
        return MeasuredSize(max(map(font.getlength, rows)), 24 * len(rows))

    text = {"type": "text", "id": "text", "value": "AVATAR To 11:11 waits at the window until the rain has stopped"}
    result = resolve(flex("root", text, leaf("next", h=5), direction="column", padding=8), 160, 400, measure)

    height = 24 * len(lines(text["value"], 144))
    assert height > 24
    assert result.boxes["text"] == Box(8, 8, 144, height)
    assert result.boxes["next"].y == 8 + height
    assert result.overflows == []


@needs_exact_layout
def test_text_measurer_is_a_callback():
    text = {"type": "text", "id": "text", "value": "The heating is on until seven", "size": 20}
    measurer = TextMeasurer()
    result = resolve(flex("root", text, direction="column"), 120, 400, measurer.measure)

    expected = measurer.measure(text, Constraints(available_width=120))
    assert result.boxes["text"] == Box(0, 0, 120, expected.height)
    assert result.overflows == []

    narrow = resolve(flex("root", text, direction="column"), 20, 20, measurer.measure)
    assert {(o.node_id, o.code, o.axis) for o in narrow.overflows} >= {("text", OverflowCode.CONTENT, "width")}


@needs_exact_layout
@pytest.mark.parametrize(("height", "missing"), [(28, 0), (21, 0), (20, 1), (15, 6)])
def test_text_overflows_where_its_letters_end(height, missing):
    # The line is 28 pixels high, but the letters end 21 pixels below its top.
    text = {"type": "text", "id": "text", "value": "ABC", "size": 20, "h": height}
    result = resolve(flex("root", text, align="start"), measure=TextMeasurer().measure)
    assert result.boxes["text"].h == height
    assert [(o.axis, o.available, o.required) for o in result.overflows] == (
        [("height", height, 21)] if missing else []
    )


@needs_exact_layout
@pytest.mark.parametrize("align", ["start", "center", "end", "stretch"])
def test_a_row_wraps_its_text_however_the_column_aligns_it(align):
    text = {"type": "text", "id": "text", "value": "The heating is on until seven", "size": 20}
    row = flex("row", flex("icon", w=24, h=24, shrink=0), text, gap=6)
    result = resolve(
        flex("root", row, flex("next", h=5), direction="column", align=align), 160, 200, TextMeasurer().measure
    )
    assert result.overflows == []
    assert result.boxes["row"].x == 0
    assert result.boxes["row"].w == 160
    assert result.boxes["text"].h > 40


# -- hidden nodes -----------------------------------------------------------


def test_hidden_nodes_take_no_space_and_say_why_they_have_no_box():
    hidden = flex("hidden", leaf("child"), visible=False)
    tree = flex("root", leaf("a", w=10), hidden, leaf("b", w=10), gap=5)
    result = resolve(tree, measure=lambda node, constraints: MeasuredSize(0, 0))

    assert result.boxes.keys() == {"root", "a", "b"}
    assert result.boxes["b"].x == 15
    assert result.unplaced == [
        UnplacedNode("hidden", UnplacedReason.HIDDEN),
        UnplacedNode("child", UnplacedReason.HIDDEN),
    ]
    assert result.overflows == []


def test_hidden_top_level_box():
    result = resolve(flex("root", leaf("a"), visible="false"))
    assert result.boxes == {}
    assert [node.node_id for node in result.unplaced] == ["root", "a"]


# -- overflow ---------------------------------------------------------------


def test_children_that_do_not_fit_stay_and_are_reported_on_both_axes():
    tree = flex("root", leaf("a", w=300, h=350, shrink=0), leaf("b", w=200, shrink=0), padding=10, gap=5)
    result = resolve(tree)
    assert result.boxes["a"] == Box(10, 10, 300, 350)
    assert result.boxes["b"] == Box(315, 10, 200, 280)
    assert result.overflows == [
        GeometryOverflow("root", OverflowCode.CHILDREN, "width", available=380, required=505),
        GeometryOverflow("root", OverflowCode.CHILDREN, "height", available=280, required=350),
    ]
    assert [overflow.excess for overflow in result.overflows] == [125, 70]
    assert result.unplaced == []


def test_centered_children_hang_out_on_both_sides():
    result = resolve(flex("root", leaf("a", w=500, shrink=0), justify="center"))
    assert result.boxes["a"] == Box(-50, 0, 500, 300)
    assert result.overflows == [GeometryOverflow("root", OverflowCode.CHILDREN, "width", 400, 500)]


def test_content_larger_than_its_frame():
    result = resolve(flex("root", leaf("a", 70, 184, w=100, h=160)))
    assert result.overflows == [GeometryOverflow("a", OverflowCode.CONTENT, "height", 160, 184)]


def test_drawn_pixels_decide_the_report_but_not_the_frames():
    def lay_out(drawn):
        tree = flex("root", leaf("a", w=20, h=10), leaf("b"), align="start")
        return resolve(tree, measure=lambda node, constraints: MeasuredSize(30, 25, drawn))

    unknown = lay_out(None)
    assert unknown.overflows == [
        GeometryOverflow("a", OverflowCode.CONTENT, "width", 20, 30),
        GeometryOverflow("a", OverflowCode.CONTENT, "height", 10, 25),
    ]
    assert lay_out((20.4, 10)).overflows == []
    assert lay_out((0, 0)).overflows == []
    assert lay_out((19, 12)).overflows == [GeometryOverflow("a", OverflowCode.CONTENT, "height", 10, 12)]
    assert lay_out((19, 12)).boxes == lay_out((900, 900)).boxes == unknown.boxes


def test_top_level_box_larger_than_the_request():
    result = resolve(flex("root", w=500))
    assert result.boxes["root"] == Box(0, 0, 500, 300)
    assert result.overflows == [GeometryOverflow("root", OverflowCode.ROOT, "width", 400, 500)]


def test_fractions_of_a_pixel_are_no_overflow():
    result = resolve(flex("root", *[leaf(f"n{i}", w="14.2857143%", shrink=0) for i in range(7)]), 401, 10)
    assert result.overflows == []


# -- invalid input ----------------------------------------------------------


def nested(depth):
    tree = leaf("leaf")
    for level in range(depth - 1):
        tree = flex(f"box{level}", tree)
    return tree


@pytest.mark.parametrize(
    ("tree", "message"),
    [
        ([], "The layout must be an object, got list"),
        ({"type": "box", "display": "flex"}, "The layout needs an id"),
        (flex(""), "The layout needs an id"),
        (flex("root", {"type": "text"}), "root: every child needs an id"),
        (flex("root", "text"), "root: every child must be an object, got str"),
        (flex("root", leaf("a"), flex("b", leaf("a"))), "Duplicate id 'a'"),
        (flex("root", leaf("a", visible=False), leaf("a")), "Duplicate id 'a'"),
        (flex("root", {"id": "a"}), "a: type is required"),
        (leaf("a"), 'a: The top-level node must have type "box"'),
        (flex("root", {"type": "row", "id": "a"}), "a: row cannot be used in resolve_layout"),
        ({**flex("root"), "children": {}}, "root: children must be a list, got dict"),
        ({"type": "box", "id": "root"}, "root: display is required"),
        (flex("root", grow=1), "root: grow is only allowed inside a box"),
        (flex("root", flex("inner", gab=1)), "inner: Unknown layout property: 'gab'"),
        (flex("root", leaf("a", w="50% - 8")), "a: w must be .*arithmetic is not supported"),
        (flex("root", leaf("a", span=2)), "a: span is only allowed inside a box with display: grid"),
        (flex("root", leaf("a", w=math.nan)), "a: w must be"),
        (flex("root", padding=math.inf), "root: padding must be"),
        (flex("root", gap=10**400), "root: gap must be"),
        # The rest of the schema follows with L3.3a.
        ({"type": "box", "id": "root", "display": "grid"}, "root: columns is required with display: grid"),
    ],
)
def test_invalid_trees_name_the_node_and_field(tree, message):
    with pytest.raises(LayoutError, match=message):
        resolve(tree)


@pytest.mark.parametrize("size", [-1, 10_001, math.nan, math.inf, 10**400, True, "400", None])
def test_invalid_request_size(size):
    with pytest.raises(LayoutError, match="^width must be"):
        resolve(flex("root"), size, 300)
    with pytest.raises(LayoutError, match="^height must be"):
        resolve(flex("root"), 400, size)


def test_measure_must_be_callable():
    with pytest.raises(LayoutError, match="measure must be callable, got NoneType"):
        resolve(flex("root"), measure=None)


@pytest.mark.parametrize(
    ("size", "message"),
    [
        (None, "a: measure must return a MeasuredSize, got NoneType"),
        ((10, 10), "a: measure must return a MeasuredSize, got tuple"),
        (MeasuredSize("10", 10), "a: measured width must be a number, got str"),
        (MeasuredSize(True, 10), "a: measured width must be a number, got bool"),
        (MeasuredSize(10, -1), "a: measured height must be from 0 to 1000000, got -1"),
        (MeasuredSize(math.nan, 10), "a: measured width must be from 0 to 1000000, got nan"),
        (MeasuredSize(10, math.inf), "a: measured height must be from 0 to 1000000, got inf"),
        (MeasuredSize(10, 10, 5), "a: drawn must be a pair of numbers, got 5"),
        (MeasuredSize(10, 10, (1, 2, 3)), "a: drawn must be a pair of numbers"),
        (MeasuredSize(10, 10, (-1, 2)), "a: measured drawn width must be from 0 to 1000000, got -1"),
        (MeasuredSize(10, 10, (1, None)), "a: measured drawn height must be a number, got NoneType"),
        (MeasuredSize(10**5000, 10), "a: measured width must be from 0 to 1000000"),
    ],
)
def test_invalid_measured_sizes_name_the_leaf(size, message):
    with pytest.raises(LayoutError, match=message):
        resolve(flex("root", leaf("a")), measure=lambda node, constraints: size)


class Interrupted(BaseException):
    pass


@pytest.mark.parametrize("error", [KeyError("missing"), Interrupted()])
def test_exceptions_in_the_callback_reach_the_caller_unchanged(error):
    calls = []

    def measure(node, constraints):
        calls.append(node["id"])
        raise error

    with pytest.raises(type(error)) as caught:
        resolve(flex("root", leaf("a"), leaf("b")), measure=measure)
    assert caught.value is error
    assert calls == ["a"], "the layout stops at once"


def test_layout_does_not_take_a_box():
    with pytest.raises(LayoutError):
        layout([{"type": "column", "children": [flex("root")]}], 400, 300)


# -- limits -----------------------------------------------------------------


@pytest.mark.parametrize("display", ["flex", "grid", "masonry"])
def test_deepest_layout_fits_on_a_small_stack(display):
    tree = leaf("leaf", 5, 5)
    for level in range(geometry.MAX_DEPTH - 1):
        columns = {} if display == "flex" else {"columns": 2}
        tree = {**columns_of(display, tree, **columns), "id": f"box{level}"}
    results = []
    size = threading.stack_size(512 * 1024)
    try:
        thread = threading.Thread(target=lambda: results.append(resolve(tree)))
        thread.start()
        thread.join()
    finally:
        threading.stack_size(size)
    assert len(results[0].boxes) == geometry.MAX_DEPTH


def test_grids_with_too_many_rows_are_refused():
    def rows(count, span):
        return columns_of("grid", *[leaf(f"n{i}", 1, 1, row_span=span) for i in range(count)], columns=1)

    result = resolve(rows(99, 100), 10, 9900)
    assert result.boxes["n98"] == Box(0, 9800, 10, 100)
    with pytest.raises(LayoutError, match="root: The row_span of all children can add up to at most 9999"):
        resolve(rows(100, 100))
    nothing_visible = rows(100, 100)
    for child in nothing_visible["children"]:
        child["visible"] = False
    assert len(resolve(nothing_visible).unplaced) == 100


@pytest.mark.parametrize("display", ["grid", "masonry"])
def test_grids_inside_boxes_that_wrap_are_stopped_too(display):
    big = {} if display == "masonry" else {"rows": 100}
    children = [columns_of(display, leaf(f"in{i}", 1, 1), columns=100, **big) | {"id": f"grid{i}"} for i in range(1000)]
    for level in range(29):
        direction = ["row", "column"][level % 2]
        children = [flex(f"box{level}", *children, wrap=True, direction=direction, max_w="70%", grow=1)]
    started = time.thread_time()
    with pytest.raises(LayoutError, match="needs too much work"):
        resolve(flex("root", *children))
    # At most about one second everywhere. The rest is for slow or busy machines.
    assert time.thread_time() - started < 5


def test_every_column_in_masonry_counts_as_work(monkeypatch):
    # With 1000 columns a masonry box takes as long as one with hundreds of children, above all with musl.
    monkeypatch.setattr("odl_layout.geometry_engine.MAX_WORK", 900)
    resolve(columns_of("masonry", leaf("a"), columns=100))
    with pytest.raises(LayoutError, match="needs too much work"):
        resolve(columns_of("masonry", leaf("a"), columns=1000))


def test_too_deep_too_many_and_endless_trees_are_refused():
    with pytest.raises(LayoutError, match="nested at most 32 levels"):
        resolve(nested(geometry.MAX_DEPTH + 1))
    with pytest.raises(LayoutError, match="nested at most 32 levels"):
        resolve(nested(100_000))
    with pytest.raises(LayoutError, match="at most 5000 nodes"):
        resolve(flex("root", *[leaf(f"n{i}") for i in range(geometry.MAX_NODES)]))

    endless = flex("root")
    endless["children"].append(endless)
    with pytest.raises(LayoutError, match="Duplicate id"):
        resolve(endless)


def test_largest_layout():
    tree = flex("root", *[leaf(f"n{i}", 7, 5) for i in range(geometry.MAX_NODES - 1)], wrap=True)
    assert len(resolve(tree, 1000, 1000).boxes) == geometry.MAX_NODES


def repeating(depth, width, wrap=True):
    """Boxes that make the engine lay out the ``width`` boxes in the middle again and again."""
    row = {"direction": "row", "wrap": wrap, "max_w": "70%", "grow": 1, "gap": 3}
    column = {"direction": "column", "wrap": wrap, "min_w": "30%", "max_w": "70%", "grow": 1, "shrink": 0.5}
    children = [flex(f"n{i}", h=1, max_w=50) for i in range(width)]
    for level in range(depth):
        beside = [flex(f"beside{level}", h=1)] if level % 2 else []
        properties = {**column, "padding": 2} if level % 2 else row
        children = [flex(f"box{level}", *children, **properties), *beside]
    return flex("root", *children)


@pytest.mark.parametrize(("depth", "width"), [(20, 1000), (30, 1000), (30, 4900)])
def test_a_tree_that_makes_the_engine_repeat_itself_is_refused(depth, width):
    tree = repeating(depth, width)
    started = time.thread_time()
    with pytest.raises(LayoutError, match="needs too much work, use fewer nodes or fewer boxes inside boxes that wrap"):
        resolve(tree, 800, 480)
    assert time.thread_time() - started < 5  # about 0.2 seconds, but CI machines are slow


def test_calls_of_the_callback_count_as_work():
    calls = []

    def measure(node, constraints):
        calls.append(node)
        return MeasuredSize(5, 5)

    children = [leaf(f"n{i}") for i in range(4000)]
    for level in range(30):
        children = [
            flex(f"box{level}", *children, leaf(f"leaf{level}"), wrap=True, direction=["row", "column"][level % 2])
        ]
    with pytest.raises(LayoutError, match="too much work"):
        resolve(flex("root", *children), measure=measure)
    assert len(calls) <= geometry_engine.MAX_WORK / 5


def test_the_limit_counts_work_and_not_time(monkeypatch):
    def works(limit, seconds=0):
        def measure(node, constraints):
            time.sleep(seconds)
            return MeasuredSize(30, 10)

        monkeypatch.setattr(geometry_engine, "MAX_WORK", limit)
        try:
            resolve(flex("top", repeating(4, 3), leaf("a")), measure=measure)
        except LayoutError:
            return False
        return True

    enough = next(limit for limit in range(1, 10_000) if works(limit))
    assert enough > 50
    assert works(enough, seconds=0.01)
    assert not works(enough - 1)


@pytest.mark.parametrize("wrap", [False, True])
@pytest.mark.parametrize("align", ["stretch", "center"])
def test_ordinary_trees_of_every_size_are_far_from_the_limit(monkeypatch, wrap, align):
    monkeypatch.setattr(geometry_engine, "MAX_WORK", geometry_engine.MAX_WORK // 3)
    rows = [
        flex(f"row{y}", *[leaf(f"n{x}-{y}", 7, 5, grow=1) for x in range(6)], gap=2, padding=1, wrap=wrap)
        for y in range(700)
    ]
    cards = [flex(f"card{i}", *rows[i : i + 7], direction="column") for i in range(0, 700, 7)]
    tree = flex("root", *cards[:98], direction="column", align=align)
    assert len(resolve(tree, 800, 480).boxes) == 1 + 98 + 98 * 7 * 7


def test_sizes_that_grow_with_every_level_are_refused():
    tree = flex("inner")
    for level in range(30):
        tree = flex(f"box{level}", {**tree, "w": "999%", "shrink": 0})
    with pytest.raises(LayoutError, match="extends beyond 1000000 pixels"):
        resolve(tree)


def test_sizes_that_become_infinite_are_refused_with_the_name_of_the_leaf():
    def grown(node, ratio):
        return {**node, "min_w": "999%", "min_h": "999%", "aspect_ratio": ratio}

    tree = grown(leaf("leaf", 5, 5), 100)
    for level in range(20):
        box = columns_of("masonry", tree, columns=1) if level % 3 else flex("box", tree)
        tree = grown({**box, "id": f"box{level}"}, 0.01 if level % 2 else 100)
    with pytest.raises(LayoutError, match="leaf: The layout extends beyond 1000000 pixels"):
        resolve(tree)


# -- running it often, at once and inside itself -----------------------------


def example():
    return flex(
        "root",
        flex("left", leaf("a", 33.3, 10), leaf("b", 12, 7.7, grow=2), direction="column", gap=3, grow=1),
        flex("right", *[leaf(f"r{i}", 41.7, 9.1) for i in range(7)], wrap=True, padding=5, grow=2),
        gap=9,
    )


def test_result_is_repeatable_and_the_tree_is_not_changed():
    tree = example()
    before = copy.deepcopy(tree)
    first = resolve(tree, 397, 211)
    assert all(resolve(tree, 397, 211) == first for _ in range(20))
    assert tree == before


def test_several_threads_at_once():
    expected = resolve(example(), 397, 211)
    barrier = threading.Barrier(4, timeout=30)

    def run(_):
        barrier.wait()
        return [resolve(example(), 397, 211) for _ in range(50)]

    with ThreadPoolExecutor(4) as pool:
        assert all(result == expected for results in pool.map(run, range(4)) for result in results)


def test_a_layout_can_run_while_another_waits_in_its_callback():
    inside, finished = threading.Event(), threading.Event()

    def wait(node, constraints):
        inside.set()
        assert finished.wait(30)
        return MeasuredSize(1, 1)

    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(resolve, flex("root", leaf("a")), 400, 300, wait)
        assert inside.wait(30)
        resolve(example())
        finished.set()
        assert waiting.result(30).boxes["a"] == Box(0, 0, 1, 300)


def test_the_callback_can_resolve_a_layout_itself():
    def measure(node, constraints):
        if node["id"] != "nested":
            return content_size(node, constraints)
        inner = resolve(flex("root", leaf("x", 20, 10), leaf("y", 30, 5), align="start", w=60))
        return MeasuredSize(inner.boxes["y"].x1, 12)

    result = resolve(flex("root", leaf("nested"), leaf("b", 10, 10), align="start"), measure=measure)
    assert result.boxes["nested"] == Box(0, 0, 50, 12)
    assert result.boxes["b"].x == 50


def test_a_callback_that_never_stops_calling_is_refused_and_leaves_nothing_behind():
    def measure(node, constraints):
        resolve(flex("root", leaf("a")), measure=measure)
        return MeasuredSize(1, 1)

    with pytest.raises(LayoutError, match="nested at most 32 levels"):
        resolve(flex("root", leaf("a")), measure=measure)
    assert len(resolve(nested(geometry.MAX_DEPTH)).boxes) == geometry.MAX_DEPTH


def test_nothing_is_kept_after_a_layout():
    def failing(node, constraints):
        raise ValueError

    class Measure:
        def __call__(self, node, constraints):
            return MeasuredSize(1, 1)

    measure = Measure()
    reference = weakref.ref(measure)
    resolve(example(), measure=measure)
    with pytest.raises(ValueError):
        resolve(example(), measure=failing)
    del measure
    gc.collect()
    assert reference() is None


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no resource module")
def test_memory_does_not_grow_over_many_layouts():
    import resource

    unit = 1 if sys.platform == "darwin" else 1024
    tree = flex("root", *[flex(f"b{i}", *[leaf(f"n{i}-{j}", 9, 9) for j in range(9)]) for i in range(40)], wrap=True)
    for _ in range(50):
        resolve(tree)
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit
    for _ in range(1000):
        resolve(tree)
    # 400 nodes over 1000 layouts: a leak of 12 bytes per node would show.
    assert resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit - before < 4 * 1024 * 1024
