"""Random trees: invariants of ``resolve_layout()`` and agreement with ``layout_report()``.

Hypothesis prints the smallest failing tree and how to repeat it.
"""

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from odl_layout import MeasuredSize, layout_report, resolve_layout

SIZES = st.tuples(st.integers(0, 60), st.integers(0, 40))
PIXELS = st.integers(0, 80) | st.floats(0, 80)
LENGTHS = PIXELS | st.integers(0, 120).map("{}%".format) | st.just("auto")
ALIGNMENTS = st.sampled_from(["start", "center", "end", "stretch"])
SHARES = st.lists(st.sampled_from(["0.25fr", "1fr", "2fr", "3.5fr"]), min_size=1, max_size=4)
SIZED = {
    **dict.fromkeys(["w", "h", "min_w", "min_h", "max_w", "max_h"], LENGTHS),
    "aspect_ratio": st.sampled_from([0.1, 0.5, 1, 1.7, 10]),
}
CHILD = {
    "flex": SIZED
    | {"grow": st.integers(0, 3) | st.floats(0, 3), "shrink": st.integers(0, 3), "align_self": ALIGNMENTS},
    "grid": SIZED | {"span": st.integers(1, 5), "row_span": st.integers(1, 3)},
    "masonry": SIZED,
}
SPACING = {
    "gap": PIXELS,
    "row_gap": PIXELS,
    "column_gap": PIXELS,
    "padding": PIXELS | st.lists(PIXELS, min_size=2, max_size=2) | st.lists(PIXELS, min_size=4, max_size=4),
}
CONTAINER = {
    "flex": SPACING
    | {
        "direction": st.sampled_from(["row", "column"]),
        "wrap": st.booleans(),
        "justify": st.sampled_from(["start", "center", "end", "space-between"]),
        "align": ALIGNMENTS,
    },
    "grid": SPACING | {"rows": st.integers(1, 4) | SHARES},
    "masonry": SPACING,
}
COLUMNS = {"flex": {}, "grid": {"columns": st.integers(1, 4) | SHARES}, "masonry": {"columns": st.integers(1, 4)}}


def numbered(tree):
    """Give every node an id, in tree order."""
    count = iter(range(10_000))

    def copy(node):
        node = {**node, "id": f"n{next(count)}"}
        if "children" in node:
            node["children"] = [copy(child) for child in node["children"]]
        return node

    return copy(tree)


@st.composite
def boxes(draw, depth, parent=None):
    """A box of any mode. Each child gets only properties that its parent accepts."""
    display = draw(st.sampled_from(["flex", "grid", "masonry"]))
    own = draw(st.fixed_dictionaries(COLUMNS[display], optional=CONTAINER[display] | CHILD.get(parent, SIZED)))
    leaf = st.builds(
        lambda content, properties: {"type": "leaf", "content": content, **properties},
        SIZES,
        st.fixed_dictionaries({}, optional=CHILD[display]),
    )
    child = leaf | boxes(depth - 1, display) if depth else leaf
    return {"type": "box", "display": display, **own, "children": draw(st.lists(child, max_size=4))}


trees = boxes(3).map(numbered)


def content_size(node, constraints):
    return MeasuredSize(*node["content"])


def walk(node):
    yield node
    for child in node.get("children", []):
        yield from walk(child)


@settings(max_examples=300, deadline=None)
@given(trees, st.integers(0, 500), st.integers(0, 500))
def test_every_node_is_placed_and_every_overflow_is_reported(tree, width, height):
    result = resolve_layout(tree, width, height, measure=content_size)

    nodes = list(walk(tree))
    assert list(result.boxes) == [node["id"] for node in nodes]
    assert all(box.w >= 0 and box.h >= 0 for box in result.boxes.values())
    assert all(overflow.excess > 0 and overflow.available >= 0 for overflow in result.overflows)
    assert resolve_layout(tree, width, height, measure=content_size) == result

    reported = {(overflow.node_id, overflow.axis) for overflow in result.overflows if overflow.code == "children"}
    for node in nodes:
        box = result.boxes[node["id"]]
        for child in node.get("children", []):
            inner = result.boxes[child["id"]]
            if inner.x < box.x or inner.x1 > box.x1:
                assert (node["id"], "width") in reported
            if inner.y < box.y or inner.y1 > box.y1:
                assert (node["id"], "height") in reported


tilings = st.recursive(
    st.just({"type": "leaf", "content": (0, 0), "grow": 1}),
    lambda children: st.builds(
        lambda direction, grow, kids: {
            "type": "box",
            "display": "flex",
            "direction": direction,
            "grow": grow,
            "children": kids,
        },
        st.sampled_from(["row", "column"]),
        st.floats(1, 5),
        st.lists(children, min_size=1, max_size=7),
    ),
    max_leaves=30,
)


@settings(max_examples=300, deadline=None)
@given(tilings, st.integers(1, 2000), st.integers(1, 2000))
def test_tiles_without_gaps_cover_every_pixel_once(tiling, width, height):
    tree = numbered({"type": "box", "display": "flex", "children": [tiling]})
    result = resolve_layout(tree, width, height, measure=content_size)

    assert result.overflows == []
    for node in walk(tree):
        if "children" not in node:
            continue
        box = result.boxes[node["id"]]
        column = node.get("direction") == "column"
        edge = box.y if column else box.x
        for child in node["children"]:
            inner = result.boxes[child["id"]]
            assert (inner.y if column else inner.x) == edge
            assert (inner.x, inner.w) == (box.x, box.w) if column else (inner.y, inner.h) == (box.y, box.h)
            edge = inner.y1 if column else inner.x1
        assert edge == (box.y1 if column else box.x1)


grid_children = st.lists(
    st.fixed_dictionaries({"span": st.integers(1, 5), "row_span": st.integers(1, 3)}), min_size=1, max_size=20
)


# Child 10 is the only one that starts in its row and also spans the next one, so its own row has no height.
ROW_WITHOUT_HEIGHT = [{"span": 1, "row_span": 1} for _ in range(12)]
ROW_WITHOUT_HEIGHT[8] = {"span": 2, "row_span": 2}
ROW_WITHOUT_HEIGHT[10] = {"span": 1, "row_span": 2}


def start_rows(children, columns):
    """Return the row in which each child starts: at the first free place after the start of the child before it."""
    taken, rows, row, column = set(), [], 0, 0
    for child in children:
        span = min(child["span"], columns)
        while True:
            cells = {(row + down, column + right) for down in range(child["row_span"]) for right in range(span)}
            if column + span <= columns and not cells & taken:
                break
            row, column = (row, column + 1) if column + span < columns else (row + 1, 0)
        taken |= cells
        rows.append(row)
    return rows


@settings(max_examples=300, deadline=None)
@example(ROW_WITHOUT_HEIGHT, 3, 0, 1, 0)
@example(ROW_WITHOUT_HEIGHT, 3, 0, 300, 0)
@given(grid_children, st.integers(1, 5) | SHARES, st.integers(0, 9), st.integers(0, 900), st.integers(0, 900))
def test_grid_children_never_overlap_and_keep_their_order(children, columns, gap, width, height):
    leaves = [{"type": "leaf", "content": (4, 4), **child} for child in children]
    tree = numbered({"type": "box", "display": "grid", "columns": columns, "gap": gap, "children": leaves})
    result = resolve_layout(tree, width, height, measure=content_size)

    placed = [result.boxes[node["id"]] for node in tree["children"]]
    for index, box in enumerate(placed):
        assert all(
            box.x >= other.x1 or other.x >= box.x1 or box.y >= other.y1 or other.y >= box.y1 for other in placed[:index]
        )
    rows = start_rows(children, columns if isinstance(columns, int) else len(columns))
    starts = [(row, box.x) for row, box in zip(rows, placed, strict=True)]
    assert starts == sorted(starts)
    # A row can have no height, and then the next one starts at the same place.
    tops = sorted({(row, box.y) for row, box in zip(rows, placed, strict=True)})
    assert len(tops) == len(set(rows))
    assert [top for _, top in tops] == sorted(top for _, top in tops)


@settings(max_examples=300, deadline=None)
@given(
    st.lists(st.integers(0, 90), min_size=1, max_size=30),
    st.integers(1, 7),
    st.integers(0, 9),
    st.integers(100, 900),
)
def test_masonry_puts_each_child_into_the_shortest_column(heights, columns, gap, width):
    leaves = [{"type": "leaf", "content": (0, height)} for height in heights]
    tree = numbered({"type": "box", "display": "masonry", "columns": columns, "gap": gap, "children": leaves})
    result = resolve_layout(tree, width, 300, measure=content_size)

    # Of equally short columns it takes the next one after the last child, starting again at the left.
    ends, next_column = [0] * columns, 0
    column_width = (width - gap * (columns - 1)) / columns
    for node, height in zip(tree["children"], heights, strict=True):
        shortest = [column for column in range(columns) if ends[column] == min(ends)]
        column = next((column for column in shortest if column >= next_column), shortest[0])
        next_column = column + 1
        box = result.boxes[node["id"]]
        assert (box.y, box.h) == (ends[column], height)
        assert abs(box.x - column * (column_width + gap)) <= 0.51
        assert abs(box.x1 - column * (column_width + gap) - column_width) <= 0.51
        ends[column] += height + gap


# -- agreement with layout() -------------------------------------------------
#
# These differences are meant, so the trees below avoid them or allow for them:
# - layout() cuts every size to whole pixels and gives the last growing child the rest. resolve_layout()
#   rounds edges, so growing children can differ by a pixel per sibling.
# - layout() never shrinks a child with a size. In a box it shrinks unless it has `shrink: 0`.
# - layout() ignores the content of a growing child. In a box the child gets a share on top of its content.
# - layout() starts at the left or top when aligned children do not fit. In a box they hang out on both
#   sides with `center`, and at the start with `end`.
# - layout() reports what the children need and have without the gaps between them, resolve_layout()
#   with the gaps. The excess is the same.
# - layout() centers the children of a row unless told otherwise. A box stretches them.


def as_box(node, in_box=False):
    """Translate a row, column or leaf for ``layout()`` to a tree for ``resolve_layout()``."""
    fixed = {"shrink": 0} if in_box else {}
    if "children" not in node:
        return {
            "type": "leaf",
            "content": (0, 0),
            **{key: node[key] for key in node.keys() - {"type", "fill"}},
            **fixed,
        }
    own = {key: value for key, value in node.items() if key not in ("type", "children")}
    children = [as_box(child, True) for child in node["children"]]
    direction = "column" if node["type"] == "stack" else node["type"]
    return {"type": "box", "display": "flex", "direction": direction, **own, **fixed, "children": children}


def both(tree, width=400, height=300):
    return (
        layout_report([tree], width, height),
        resolve_layout(as_box(tree), width, height, measure=content_size),
    )


def tile(node_id, **properties):
    return {"type": "rectangle", "fill": "black", "id": node_id, **properties}


@pytest.mark.parametrize("kind", ["row", "column"])
@pytest.mark.parametrize("justify", ["start", "center", "end", "space-between"])
@pytest.mark.parametrize("align", ["start", "center", "end", "stretch"])
def test_fixed_and_growing_tiles_match_layout(kind, justify, align):
    tree = {
        "type": kind,
        "id": "root",
        "padding": [5, 10],
        "gap": 10,
        "justify": justify,
        "align": align,
        "children": [
            tile("a", w=40, h=30),
            tile("b", w=60, h=20),
            {
                "type": "column",
                "id": "c",
                "w": 100,
                "h": 80,
                "gap": 4,
                "align": "stretch",
                "children": [tile("d", h=8)],
            },
        ],
    }
    report, geometry = both(tree)
    assert geometry.boxes == report.boxes

    # 380 - 200 - 30 = 150 pixels in a row and 290 - 130 - 30 = 130 in a column, for weights 1 and 4.
    tree["children"].insert(1, tile("one", w="auto", h="auto", grow=1, align_self="stretch"))
    tree["children"].append(tile("four", grow=4, align_self="stretch"))
    tree["gap"] = 5
    report, geometry = both(tree)
    assert geometry.boxes == report.boxes
    assert geometry.overflows == [] and report.overflows == []


def test_a_stack_with_one_child_matches_a_box():
    tree = {"type": "stack", "id": "root", "padding": 7, "children": [tile("a", grow=1)]}
    report, geometry = both(tree)
    assert geometry.boxes == report.boxes


fixed_tiles = st.builds(lambda w, h: {"type": "rectangle", "fill": "black", "w": w, "h": h}, *[st.integers(0, 90)] * 2)
fixed_trees = st.recursive(
    fixed_tiles,
    lambda children: st.builds(
        lambda kind, gap, padding, w, h, kids: {
            "type": kind,
            "gap": gap,
            "padding": padding,
            "w": w,
            "h": h,
            "align": "start",
            "children": kids,
        },
        st.sampled_from(["row", "column"]),
        st.integers(0, 9),
        st.integers(0, 9),
        st.integers(20, 300),
        st.integers(20, 300),
        st.lists(children, min_size=1, max_size=4),
    ),
    max_leaves=12,
).filter(lambda tree: "children" in tree)


@settings(max_examples=300, deadline=None)
@given(fixed_trees.map(numbered))
def test_fixed_trees_match_layout_with_the_same_overflow(tree):
    report, geometry = both(tree)

    assert geometry.boxes == report.boxes
    along = {node["id"]: "width" if node["type"] == "row" else "height" for node in walk(tree)}
    assert [(o.node_id, o.needed - o.available) for o in report.overflows] == [
        (o.node_id, o.excess) for o in geometry.overflows if o.code == "children" and o.axis == along[o.node_id]
    ]
