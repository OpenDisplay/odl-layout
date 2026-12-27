"""Automatic layout: resolves a tree of boxes to rectangles, without drawing."""

from __future__ import annotations

import math
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from odl_renderer import should_show_element
from odl_taffy import StyledNode

from .engine import CONTAINERS
from .errors import LayoutError
from .geometry_engine import Edges, Frame, GeometryEngine, Leaf, padding_sides, styled_node
from .measure import MeasureLeaf
from .report import OverflowCode
from .schema.resources import SCHEMA
from .schema.validation import validate_child, validate_container
from .units import Box

# Far more than a display can show. It limits the memory, to a few megabytes. How long a layout takes depends
# more on how its boxes are nested than on their number, and `MAX_WORK` limits that.
MAX_NODES = 5000

# The engine calls itself for every level. At this depth it needs less than 320 KiB of stack, while the
# smallest thread stacks in use are 512 KiB. `MAX_WORK` limits the work of deep trees. Layouts started inside
# `measure` share the limit, because they share the stack.
MAX_DEPTH = 32

# Taffy ends a grid after 10000 rows and would place the rest on top of each other.
MAX_ROW_SPANS = 9999

# The limit of the schema for a size in pixels.
MAX_SIZE: int = SCHEMA["$defs"]["pixels"]["maximum"]

_BOX_FIELDS = frozenset({"type", "id", "visible", "children"})
_CHILD_PROPERTIES = frozenset(
    name for name, entry in SCHEMA["$defs"].items() if entry["x-kind"] == "property" and "child" in entry["x-roles"]
)

# Two routes to the same edge can differ in the last digits. Moving the rounding threshold from exactly
# half a pixel to where no division of a display ends up makes them round alike.
_HALF_PIXEL = 0.5 + 1 / 256


class UnplacedReason(StrEnum):
    """Why a node has no rectangle."""

    HIDDEN = "hidden"
    """It, or a box around it, has ``visible: false``."""


@dataclass(frozen=True)
class GeometryOverflow:
    """A frame that is too small along one axis. Nothing is moved, cut or left out because of it."""

    node_id: str
    """``id`` of the box, leaf or root whose frame or cell is too small."""
    code: OverflowCode
    axis: Literal["width", "height"]
    available: int
    """Pixels there are."""
    required: int
    """Pixels it would take."""

    @property
    def excess(self) -> int:
        """Pixels that hang out, on both sides together."""
        return self.required - self.available


@dataclass(frozen=True)
class UnplacedNode:
    """A node without a rectangle."""

    node_id: str
    reason: UnplacedReason


@dataclass(frozen=True)
class LayoutGeometry:
    """Result of :func:`resolve_layout`. Everything is in the order of the tree."""

    boxes: dict[str, Box]
    """Rectangle of every placed node by ``id``, in pixels from the top left corner of the request."""
    overflows: list[GeometryOverflow]
    """Frames that are too small for what they hold. The nodes keep their rectangles."""
    unplaced: list[UnplacedNode]
    """Nodes without a rectangle."""


def resolve_layout(tree: dict[str, Any], width: float, height: float, *, measure: MeasureLeaf) -> LayoutGeometry:
    """Compute the rectangles of a tree of ``box`` containers, without drawing anything.

    Every node is a dict with a ``type`` and a unique ``id``. A node of type ``box`` has layout properties as
    defined in :mod:`odl_layout.schema` and ``children``. Any other type is a leaf. It takes the properties of
    a child, such as ``w`` or ``grow``, and its remaining fields are left to ``measure``. A node with
    ``visible: false`` takes no space. Templates must already be evaluated. The tree is never changed.

    The function is synchronous. It releases the GIL while it computes and can run in several threads at once.

    Args:
        tree: The top-level ``box``.
        width: Width available to it in pixels, from 0 to 10000.
        height: Height available to it in pixels, from 0 to 10000.
        measure: Returns the size of a leaf under given constraints, see :class:`odl_layout.Constraints`. It
            is called several times per leaf and gets the leaf from ``tree`` itself, which it must not change.
            In the last call for a leaf the available space is its final frame. A larger size is reported as
            overflow, or only what is drawn of it with :attr:`MeasuredSize.drawn`. Exceptions reach the caller
            unchanged.

    Raises:
        LayoutError: If the tree, a size or a measured size is invalid, or a limit is exceeded.
    """
    _check_size("width", width)
    _check_size("height", height)
    if not callable(measure):
        raise LayoutError(f"measure must be callable, got {type(measure).__name__}")

    with _stack_depth() as depth_in_use:
        nodes, depth = _read(tree, MAX_DEPTH - depth_in_use.levels)
        depth_in_use.levels += depth
        placed = [node for node in nodes if not node.is_hidden]
        _check_rows(placed)
        frames = _compute(placed, width, height, measure)

    boxes = {node.node_id: _round(frame.edges) for node, frame in zip(placed, frames)}
    return LayoutGeometry(
        boxes=boxes,
        overflows=_overflows(placed, frames, boxes, _round(Edges(0, 0, width, height))),
        unplaced=[UnplacedNode(node.node_id, UnplacedReason.HIDDEN) for node in nodes if node.is_hidden],
    )


# -- reading the tree -------------------------------------------------------


@dataclass
class _Node:
    node: dict[str, Any]
    node_id: str
    parent: _Node | None
    depth: int
    is_box: bool
    is_hidden: bool
    properties: dict[str, Any]


def _read(tree: dict[str, Any], max_depth: int) -> tuple[list[_Node], int]:
    """Validate a tree. Return its nodes, every parent before its children, and its depth."""
    nodes: list[_Node] = []
    ids: set[str] = set()
    count = 1
    # Not recursive, and counts before it looks at anything, so a tree of any size or shape is safe to read.
    waiting: list[tuple[Any, _Node | None]] = [(tree, None)]
    while waiting:
        raw, parent = waiting.pop()
        node = _read_node(raw, parent)
        if node.depth > max_depth:
            raise LayoutError(f"A layout can be nested at most {MAX_DEPTH} levels")
        if node.node_id in ids:
            raise LayoutError(f"Duplicate id {node.node_id!r}")
        ids.add(node.node_id)
        nodes.append(node)
        if node.is_box:
            children = node.node.get("children", [])
            if not isinstance(children, list):
                raise LayoutError(f"{node.node_id}: children must be a list, got {type(children).__name__}")
            count += len(children)
            if count > MAX_NODES:
                raise LayoutError(f"A layout can have at most {MAX_NODES} nodes")
            waiting.extend((child, node) for child in reversed(children))
    return nodes, max(node.depth for node in nodes)


def _read_node(node: Any, parent: _Node | None) -> _Node:
    place = "The layout" if parent is None else f"{parent.node_id}: every child"
    if not isinstance(node, dict):
        raise LayoutError(f"{place} must be an object, got {type(node).__name__}")
    node_id = node.get("id")
    if not isinstance(node_id, str) or not node_id:
        raise LayoutError(f"{place} needs an id, a non-empty string")
    kind = node.get("type")
    if not isinstance(kind, str) or not kind:
        raise LayoutError(f"{node_id}: type is required, a non-empty string")
    if parent is None and kind != "box":
        raise LayoutError(f'{node_id}: The top-level node must have type "box"')
    if kind in CONTAINERS:
        raise LayoutError(f'{node_id}: {kind} cannot be used in resolve_layout(), only containers of type "box"')

    is_box = kind == "box"
    if is_box:
        properties = {name: value for name, value in node.items() if name not in _BOX_FIELDS}
    else:
        properties = {name: value for name, value in node.items() if name in _CHILD_PROPERTIES}
    try:
        _validate(properties, is_box, None if parent is None else parent.properties["display"])
    except LayoutError as error:
        raise LayoutError(f"{node_id}: {error}") from None
    return _Node(
        node=node,
        node_id=node_id,
        parent=parent,
        depth=1 if parent is None else parent.depth + 1,
        is_box=is_box,
        is_hidden=(parent is not None and parent.is_hidden) or not should_show_element(node),
        properties=properties,
    )


def _validate(properties: Mapping[str, Any], is_box: bool, parent_display: str | None) -> None:
    if is_box:
        validate_container(properties, parent_display)
    elif parent_display is not None:
        validate_child(properties, parent_display)


def _check_rows(placed: list[_Node]) -> None:
    """Refuse a grid that could need more rows than the engine has. Each child starts at most one new row span."""
    rows: dict[str, int] = {}
    for node in placed:
        if node.parent is None or node.parent.properties["display"] != "grid":
            continue
        grid_id = node.parent.node_id
        rows[grid_id] = rows.get(grid_id, 0) + int(node.properties.get("row_span", 1))
        if rows[grid_id] > MAX_ROW_SPANS:
            raise LayoutError(f"{grid_id}: The row_span of all children can add up to at most {MAX_ROW_SPANS}")


def _check_size(name: str, value: Any) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LayoutError(f"{name} must be a number, got {type(value).__name__}")
    if not 0 <= value <= MAX_SIZE:  # also false for NaN
        raise LayoutError(f"{name} must be from 0 to {MAX_SIZE} pixels")


# -- computing --------------------------------------------------------------


class _StackDepth(threading.local):
    levels = 0


_depth_in_use = _StackDepth()


@contextmanager
def _stack_depth() -> Iterator[_StackDepth]:
    """Restore the depth in use on this thread when a layout is done."""
    before = _depth_in_use.levels
    try:
        yield _depth_in_use
    finally:
        _depth_in_use.levels = before


def _compute(placed: list[_Node], width: float, height: float, measure: MeasureLeaf) -> list[Frame]:
    if not placed:
        return []
    indexes = {node.node_id: index for index, node in enumerate(placed)}
    styles: list[StyledNode] = [
        styled_node(
            node.properties,
            None if node.parent is None else indexes[node.parent.node_id],
            None if node.parent is None else node.parent.properties,
            is_measured=not node.is_box,
        )
        for node in placed
    ]
    leaves = {index: Leaf(node.node_id, node.node) for index, node in enumerate(placed) if not node.is_box}
    engine = GeometryEngine(styles, leaves, measure)
    frames = engine.compute(width, height)

    # Wrapping happens before we know the left edge. Two 113.5 px columns can give
    # text 114 and 113 pixels respectively. Reflow once if this changes the limit.
    for index, limit in engine.wrap_widths.items():
        edges = frames[index].edges
        pixels = _round(edges).w
        if pixels != limit:
            engine.wrap_hints[index] = edges.right - edges.left, pixels
    if not engine.wrap_hints:
        return frames

    revised = engine.compute(width, height)
    # A changed height can affect widths (e.g. through an aspect ratio). In that
    # case restore the unhinted layout, including the callback's final measurement.
    if any(_round(revised[i].edges).w != limit for i, limit in engine.wrap_widths.items()):
        engine.wrap_hints.clear()
        return engine.compute(width, height)
    return revised


def _round_edge(edge: float) -> int:
    return math.floor(edge + _HALF_PIXEL)


def _round(edges: Edges) -> Box:
    """Round every edge on its own, so that nodes that share an edge get the same pixel."""
    left, top, right, bottom = map(_round_edge, edges)
    return Box(left, top, right - left, bottom - top)


def _overflows(placed: list[_Node], frames: list[Frame], boxes: dict[str, Box], request: Box) -> list[GeometryOverflow]:
    """Compare the rounded rectangles, so that a difference that cannot be seen is not reported."""
    children: dict[str, list[Box]] = {}
    for node in placed:
        if node.parent is not None:
            children.setdefault(node.parent.node_id, []).append(boxes[node.node_id])

    overflows: list[GeometryOverflow] = []
    for node, (edges, content, cell) in zip(placed, frames):
        node_id, box = node.node_id, boxes[node.node_id]
        if node.parent is None:
            overflows += _compare(node_id, OverflowCode.ROOT, request, [box])
        contents = [box]
        if not node.is_box:
            reach = Edges(edges.left, edges.top, edges.left + content[0], edges.top + content[1])
            contents.append(_round(reach))
        overflows += _compare(node_id, OverflowCode.CONTENT, _shared(box, cell), contents)
        if node_id in children:
            top, right, bottom, left = padding_sides(node.properties.get("padding", 0))
            # A minimum size as a percentage can leave a frame that is smaller than its padding.
            start_x, start_y = min(edges.left + left, edges.right), min(edges.top + top, edges.bottom)
            inner = Edges(start_x, start_y, max(start_x, edges.right - right), max(start_y, edges.bottom - bottom))
            overflows += _compare(node_id, OverflowCode.CHILDREN, _round(inner), children[node_id])
    return overflows


def _shared(box: Box, cell: Edges | None) -> Box:
    """Return the part of a frame inside its cell. Both start at the same corner."""
    if cell is None:
        return box
    space = _round(cell)
    return Box(box.x, box.y, min(box.w, space.w), min(box.h, space.h))


def _compare(node_id: str, code: OverflowCode, space: Box, contents: list[Box]) -> Iterator[GeometryOverflow]:
    """Report each axis on which ``contents`` leave ``space``."""
    required = space.w + _outside(space.x, space.x1, [(content.x, content.x1) for content in contents])
    if required > space.w:
        yield GeometryOverflow(node_id, code, "width", space.w, required)
    required = space.h + _outside(space.y, space.y1, [(content.y, content.y1) for content in contents])
    if required > space.h:
        yield GeometryOverflow(node_id, code, "height", space.h, required)


def _outside(start: int, end: int, contents: list[tuple[int, int]]) -> int:
    """Pixels outside ``start`` to ``end``, on both sides together."""
    before = start - min(first for first, _ in contents)
    after = max(last for _, last in contents) - end
    return max(before, 0) + max(after, 0)
