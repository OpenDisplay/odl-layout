"""Adapter between validated layout properties and the private native module."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any, NamedTuple

from . import _native
from .errors import LayoutError
from .measure import Constraints, ContentSize, MeasuredSize, MeasureLeaf
from .schema.resources import SCHEMA
from .schema.validation import show_value

# Children that boxes lay out, where a call of `measure` counts as five, and eight tracks of a grid or one
# column in masonry as one. Boxes inside boxes that wrap are laid out again and again, up to twice as often per
# level, so the size of a tree says little about its work.
MAX_WORK = 3_000_000

# A thousand times larger than a large display. Above this, 32-bit numbers no longer hold tenths of a pixel.
MAX_COORDINATE = 1_000_000

_DEFAULTS = {name: entry["default"] for name, entry in SCHEMA["$defs"].items() if "default" in entry}


class Length(NamedTuple):
    """A size in pixels, or a share of the parent where 1.0 is all of it."""

    value: float
    is_share: bool


Tracks = int | list[float]
"""A number of equal columns or rows, or the share of each."""


Size = tuple[Length | None, Length | None]
"""Width and height, or ``None`` where a size is automatic."""


class StyledNode(NamedTuple):
    """One node with its resolved style. ``rust/geometry.rs`` reads the fields by name."""

    parent: int | None
    is_measured: bool
    display: str
    is_column: bool
    wrap: bool
    justify: str
    align: str
    align_self: str | None
    row_gap: float
    column_gap: float
    padding: tuple[float, float, float, float]
    columns: Tracks | None
    rows: Tracks | None
    size: Size
    min_size: Size
    max_size: Size
    aspect_ratio: float | None
    grow: float
    shrink: float
    column_span: int
    row_span: int


class Edges(NamedTuple):
    """Unrounded edges in pixels from the origin of the root."""

    left: float
    top: float
    right: float
    bottom: float


class Frame(NamedTuple):
    """Where a node ends up."""

    edges: Edges
    content: tuple[float, float]
    """How far the content of a measured leaf reaches from the left and top of the frame."""
    cell: Edges | None
    """Space that a grid gives the node, or the same height as the frame in masonry. ``None`` in other parents."""


Content = tuple[tuple[float, float], tuple[float, float]]
"""Size of the content of a leaf, and how far what is drawn of it reaches."""


class Leaf(NamedTuple):
    """A leaf as the caller wrote it."""

    node_id: str
    node: dict[str, Any]


class GeometryEngine:
    """Computes the frames of one styled tree."""

    def __init__(self, nodes: Sequence[StyledNode], leaves: Mapping[int, Leaf], measure: MeasureLeaf) -> None:
        self._nodes = list(nodes)
        self._leaves = leaves
        self._measure_leaf = measure

    def compute(self, width: float, height: float) -> list[Frame]:
        """Return the frame of every node, in the order given.

        Raises:
            LayoutError: If the tree needs too much work, a frame is too far away or a measured
                size is invalid.
        """
        frames = _native.compute(self._nodes, width, height, self._measure, MAX_WORK)
        if frames is None:
            raise LayoutError("The layout needs too much work, use fewer nodes or fewer boxes inside boxes that wrap")
        for edges, _, _ in frames:
            if not all(abs(edge) <= MAX_COORDINATE for edge in edges):  # also false for NaN
                raise LayoutError(f"The layout extends beyond {MAX_COORDINATE} pixels")
        return [Frame(Edges(*edges), content, cell and Edges(*cell)) for edges, content, cell in frames]

    def _measure(
        self,
        index: int,
        known_width: float | None,
        known_height: float | None,
        available_width: float | str,
        available_height: float | str,
    ) -> Content:
        node_id, node = self._leaves[index]
        for pixels in (known_width, known_height, available_width, available_height):
            if isinstance(pixels, float) and not math.isfinite(pixels):
                raise LayoutError(f"{node_id}: The layout extends beyond {MAX_COORDINATE} pixels")
        constraints = Constraints(
            available_width=_available(available_width),
            available_height=_available(available_height),
            width=known_width,
            height=known_height,
        )
        size = self._measure_leaf(node, constraints)
        if not isinstance(size, MeasuredSize):
            raise LayoutError(f"{node_id}: measure must return a MeasuredSize, got {type(size).__name__}")
        content = _measured(node_id, "width", size.width), _measured(node_id, "height", size.height)
        if size.drawn is None:
            return content, content
        if not isinstance(size.drawn, tuple) or len(size.drawn) != 2:
            raise LayoutError(f"{node_id}: drawn must be a pair of numbers, got {show_value(size.drawn)}")
        drawn_width, drawn_height = size.drawn
        return content, (
            _measured(node_id, "drawn width", drawn_width),
            _measured(node_id, "drawn height", drawn_height),
        )


def _available(space: float | str) -> float | ContentSize:
    return ContentSize(space) if isinstance(space, str) else space


def _measured(node_id: str, axis: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LayoutError(f"{node_id}: measured {axis} must be a number, got {type(value).__name__}")
    if not 0 <= value <= MAX_COORDINATE:  # also false for NaN
        raise LayoutError(f"{node_id}: measured {axis} must be from 0 to {MAX_COORDINATE}, got {show_value(value)}")
    return float(value)


def styled_node(
    properties: Mapping[str, Any],
    parent: int | None = None,
    parent_properties: Mapping[str, Any] | None = None,
    *,
    is_measured: bool = False,
) -> StyledNode:
    """Resolve validated layout properties to a style, with the defaults of the schema.

    Args:
        properties: Layout properties of the node.
        parent: Index of the parent, or ``None`` for the root.
        parent_properties: Layout properties of the parent, or ``None`` for the root.
        is_measured: Whether the node is a leaf.
    """

    def value(name: str) -> Any:
        return properties.get(name, _DEFAULTS.get(name))

    padding = padding_sides(value("padding"))
    size: Size = (_length(value("w")), _length(value("h")))
    min_size: Size = (_length(value("min_w")), _length(value("min_h")))
    max_size: Size = (_length(value("max_w")), _length(value("max_h")))
    ratio = value("aspect_ratio")
    align_self = value("align_self")
    column_span = int(value("span"))

    if parent_properties is None:
        size = _filled(size, ratio)
    elif parent_properties["display"] == "flex":
        align_self = align_self or parent_properties.get("align", _DEFAULTS["align"])
        if ratio is not None and align_self == "stretch" and parent_properties.get("wrap", _DEFAULTS["wrap"]):
            align_self = "start"  # the space to stretch into is not known before the lines are
    elif parent_properties["display"] == "grid":
        column_span = min(column_span, _number_of_tracks(parent_properties["columns"]))

    flex_parent = parent_properties if parent_properties and parent_properties["display"] == "flex" else None
    in_column = None if flex_parent is None else flex_parent.get("direction") == "column"
    percentage_may_be_auto = parent_properties is not None and parent_properties["display"] != "grid"
    if None not in size and not (size[1] and size[1].is_share and percentage_may_be_auto):
        ratio = None
    if ratio is not None and flex_parent is None:
        min_size = _transferred(min_size, ratio, max)
        max_size = _transferred(max_size, ratio, min)
    return StyledNode(
        parent=parent,
        is_measured=is_measured,
        display=properties.get("display", "flex"),
        is_column=value("direction") == "column",
        wrap=value("wrap"),
        justify=value("justify"),
        align=value("align"),
        align_self=align_self,
        row_gap=properties.get("row_gap", value("gap")),
        column_gap=properties.get("column_gap", value("gap")),
        padding=padding,
        columns=_tracks(value("columns")),
        rows=_tracks(value("rows")),
        size=size,
        min_size=_floored_by_padding(min_size, padding, in_column=in_column),
        max_size=max_size,
        aspect_ratio=ratio,
        grow=value("grow"),
        shrink=value("shrink"),
        column_span=column_span,
        row_span=int(value("row_span")),
    )


def padding_sides(padding: float | list[float]) -> tuple[float, float, float, float]:
    """Return a validated padding as top, right, bottom and left."""
    if not isinstance(padding, list):
        return (padding, padding, padding, padding)
    if len(padding) == 2:
        vertical, horizontal = padding
        return (vertical, horizontal, vertical, horizontal)
    top, right, bottom, left = padding
    return (top, right, bottom, left)


def _filled(size: Size, ratio: float | None) -> Size:
    """Let automatic sizes of the root fill the space passed to resolve_layout(), which is its parent."""
    width, height = size
    if ratio is None:
        return width or Length(1, True), height or Length(1, True)
    return (Length(1, True), None) if width is None and height is None else size


def _transferred(limits: Size, ratio: float, stricter: Callable[[float, float], float]) -> Size:
    """Apply each limit to the other side too, so that a limited size keeps its aspect ratio.

    Taffy does this only if one side has a limit. For the children of a flex box, ``rust/tree.rs`` does it, also
    with percentages. Those cannot be combined here.

    Args:
        limits: Smallest or largest size.
        ratio: Width divided by height.
        stricter: ``max`` for the smallest size and ``min`` for the largest.
    """
    width, height = limits
    if any(limit is not None and limit.is_share for limit in limits):
        return limits
    from_width = None if width is None else width.value / ratio
    from_height = None if height is None else height.value * ratio
    if from_width is not None:
        height = Length(from_width if height is None else stricter(from_width, height.value), False)
    if from_height is not None:
        width = Length(from_height if width is None else stricter(from_height, width.value), False)
    return width, height


def _floored_by_padding(minimum: Size, padding: tuple[float, float, float, float], *, in_column: bool | None) -> Size:
    """Keep a box from getting smaller than its padding, which Taffy 0.17.0 allows when a flex box stretches it.

    Along the direction of the parent an automatic minimum also depends on the content, and Taffy gets that
    right. A minimum that is a share cannot be combined with pixels here and stays as it is.
    """
    top, right, bottom, left = padding
    width, height = minimum
    return (
        _at_least(width, left + right, across=in_column is True),
        _at_least(height, top + bottom, across=in_column is False),
    )


def _at_least(minimum: Length | None, padding: float, *, across: bool) -> Length | None:
    if minimum is None:
        return Length(padding, False) if across and padding else None
    return minimum if minimum.is_share else Length(max(minimum.value, padding), False)


def _tracks(tracks: Any) -> Tracks | None:
    if isinstance(tracks, list):
        return [float(share.removesuffix("fr")) for share in tracks]
    return None if tracks is None else int(tracks)


def _number_of_tracks(tracks: Any) -> int:
    return len(tracks) if isinstance(tracks, list) else int(tracks)


def _length(size: Any) -> Length | None:
    if size == "auto":
        return None
    if isinstance(size, str):
        return Length(float(size.removesuffix("%")) / 100, True)
    return Length(size, False)
