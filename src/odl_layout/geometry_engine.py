"""Adapter between validated layout properties and the private native module."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

from . import _native
from .errors import LayoutError
from .measure import Constraints, ContentSize, MeasuredSize, MeasureLeaf
from .schema.resources import SCHEMA
from .schema.validation import show_value

# Children that boxes lay out, where a call of `measure` counts as five. Boxes inside boxes that wrap are
# laid out again and again, up to twice as often per level, so the size of a tree says little about its work.
MAX_WORK = 3_000_000

# A thousand times larger than a large display. Above this, 32-bit numbers no longer hold tenths of a pixel.
MAX_COORDINATE = 1_000_000

_DEFAULTS = {name: entry["default"] for name, entry in SCHEMA["$defs"].items() if "default" in entry}


class Length(NamedTuple):
    """A size in pixels, or a share of the parent where 1.0 is all of it."""

    value: float
    is_share: bool


class StyledNode(NamedTuple):
    """One node with its resolved style. ``rust/geometry.rs`` reads the fields by name."""

    parent: int | None
    is_measured: bool
    is_column: bool
    wrap: bool
    justify: str
    align: str
    align_self: str | None
    row_gap: float
    column_gap: float
    padding: tuple[float, float, float, float]
    size: tuple[Length | None, Length | None]
    min_size: tuple[Length | None, Length | None]
    max_size: tuple[Length | None, Length | None]
    grow: float
    shrink: float


class Edges(NamedTuple):
    """Unrounded edges in pixels from the origin of the root."""

    left: float
    top: float
    right: float
    bottom: float


Frame = tuple[tuple[float, float, float, float], tuple[float, float]]
"""Edges of a node, and for a measured leaf how far its content reaches from the left and top of that frame."""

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

    def compute(self, width: float, height: float) -> list[tuple[Edges, tuple[float, float]]]:
        """Return the frame of every node, in the order given.

        Raises:
            LayoutError: If the tree needs too much work, a frame is too far away or a measured
                size is invalid.
        """
        frames = _native.compute(self._nodes, width, height, self._measure, MAX_WORK)
        if frames is None:
            raise LayoutError("The layout needs too much work, use fewer nodes or fewer boxes inside boxes that wrap")
        for edges, _ in frames:
            if not all(abs(edge) <= MAX_COORDINATE for edge in edges):  # also false for NaN
                raise LayoutError(f"The layout extends beyond {MAX_COORDINATE} pixels")
        return [(Edges(*edges), content) for edges, content in frames]

    def _measure(
        self,
        index: int,
        known_width: float | None,
        known_height: float | None,
        available_width: float | str,
        available_height: float | str,
    ) -> Content:
        node_id, node = self._leaves[index]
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
    properties: Mapping[str, Any], parent: int | None, *, in_column: bool = False, is_measured: bool = False
) -> StyledNode:
    """Resolve validated layout properties to a style, with the defaults of the schema.

    Args:
        properties: Layout properties of the node.
        parent: Index of the parent, or ``None`` for the root.
        in_column: Whether the parent arranges its children from top to bottom.
        is_measured: Whether the node is a leaf.
    """

    def value(name: str) -> Any:
        return properties.get(name, _DEFAULTS.get(name))

    def lengths(width_name: str, height_name: str) -> tuple[Length | None, Length | None]:
        return _length(value(width_name)), _length(value(height_name))

    width, height = lengths("w", "h")
    if parent is None:
        # The space passed to resolve_layout() is the parent of the root, and an automatic size fills it.
        width, height = width or Length(1, True), height or Length(1, True)
    padding = padding_sides(value("padding"))
    top, right, bottom, left = padding
    min_width, min_height = lengths("min_w", "min_h")
    return StyledNode(
        parent=parent,
        is_measured=is_measured,
        is_column=value("direction") == "column",
        wrap=value("wrap"),
        justify=value("justify"),
        align=value("align"),
        align_self=value("align_self"),
        row_gap=properties.get("row_gap", value("gap")),
        column_gap=properties.get("column_gap", value("gap")),
        padding=padding,
        size=(width, height),
        min_size=(
            _at_least(min_width, left + right, across=parent is not None and in_column),
            _at_least(min_height, top + bottom, across=parent is not None and not in_column),
        ),
        max_size=lengths("max_w", "max_h"),
        grow=value("grow"),
        shrink=value("shrink"),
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


def _at_least(minimum: Length | None, padding: float, *, across: bool) -> Length | None:
    """Keep a box from getting smaller than its padding, which Taffy 0.17.0 allows when it stretches a child.

    Along the direction of the parent an automatic minimum also depends on the content, and Taffy gets that
    right. A minimum that is a share cannot be combined with pixels here and stays as it is.
    """
    if minimum is None:
        return Length(padding, False) if across and padding else None
    return minimum if minimum.is_share else Length(max(minimum.value, padding), False)


def _length(size: Any) -> Length | None:
    if size == "auto":
        return None
    if isinstance(size, str):
        return Length(float(size.removesuffix("%")) / 100, True)
    return Length(size, False)
