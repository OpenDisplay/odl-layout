"""``resolve_layout()``: exact frames, diagnostics, errors and limits."""

import copy
import gc
import math
import sys
import threading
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


def test_every_flex_property_has_an_effect():
    """A property that validation accepts must reach the engine or be refused."""
    nodes = json_schema()["$defs"]
    names = nodes["flex_container_in_flex"]["properties"].keys() - {"display"}
    changed = {
        "direction": "column",
        "wrap": True,
        "justify": "end",
        "align": "start",
        "align_self": "end",
        "padding": 3,
        "gap": 3,
        "row_gap": 3,
        "column_gap": 3,
        "grow": 3,
        "shrink": 3,
        "aspect_ratio": 3,
        **dict.fromkeys(["w", "h", "min_w", "min_h", "max_w", "max_h"], 3),
    }
    assert names == changed.keys()
    parent = {"display": "flex"}
    plain = geometry_engine.styled_node({}, 0, parent)
    for name, value in changed.items():
        assert geometry_engine.styled_node({name: value}, 0, parent) != plain, name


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


def test_deepest_layout_fits_on_a_small_stack():
    results = []
    size = threading.stack_size(512 * 1024)
    try:
        thread = threading.Thread(target=lambda: results.append(resolve(nested(geometry.MAX_DEPTH))))
        thread.start()
        thread.join()
    finally:
        threading.stack_size(size)
    assert len(results[0].boxes) == geometry.MAX_DEPTH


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


def test_a_tree_that_makes_the_engine_repeat_itself_is_stopped():
    # Every wrapping level doubles the work for the level inside it.
    tree = leaf("leaf", 10, 10)
    for level in range(geometry.MAX_DEPTH - 1):
        direction = ["row", "column"][level % 2]
        tree = flex(f"box{level}", tree, leaf(f"leaf{level}", 5, 5), wrap=True, direction=direction)
    with pytest.raises(LayoutError, match="more than 100000 measurements"):
        resolve(tree)


def test_sizes_that_grow_with_every_level_are_refused():
    tree = flex("inner")
    for level in range(30):
        tree = flex(f"box{level}", {**tree, "w": "999%", "shrink": 0})
    with pytest.raises(LayoutError, match="extends beyond 1000000 pixels"):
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
