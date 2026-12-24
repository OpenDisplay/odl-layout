"""What a layout run found out besides the elements it emitted."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from .units import Box


@dataclass(frozen=True)
class Overflow:
    """Content that needed more room than its container had along one axis."""

    node_id: str | None
    """``id`` of the container that overflowed, if it has one."""
    container: str
    """Container type: ``"row"``, ``"column"`` or ``"grid"``."""
    needed: int
    """Pixels the content wanted."""
    available: int
    """Pixels it had."""

    @property
    def axis(self) -> Literal["width", "height"]:
        """The axis it was too small along."""
        return "width" if self.container == "row" else "height"


class OverflowCode(StrEnum):
    """What hangs out of what."""

    CHILDREN = "children"
    """The children of a container need more than its space inside the padding."""
    CONTENT = "content"
    """What is drawn of a leaf, such as a text, is larger than its frame. For :func:`odl_layout.resolve_layout` that is
    what ``measure`` returns for the final frame. There a child can also be larger than its cell in ``grid``, or
    than its column in ``masonry``, and cover the next one. ``available`` is then the size of that cell."""
    ROOT = "root"
    """The top-level box is larger than the size passed to :func:`odl_layout.resolve_layout`. Only that gives this."""


@dataclass(frozen=True)
class FrameOverflow:
    """A frame that is too small along one axis. Nothing is moved, cut or left out because of it."""

    node_id: str | None
    """``id`` of the container or leaf whose frame is too small, if it has one."""
    node_type: str
    """Its ``type``, such as ``"row"`` or ``"text"``."""
    code: OverflowCode
    axis: Literal["width", "height"]
    available: int
    """Pixels there are."""
    required: int
    """Pixels it would take."""

    @property
    def excess(self) -> int:
        """Pixels that hang out."""
        return self.required - self.available


@dataclass(frozen=True)
class LayoutReport:
    """Result of :func:`odl_layout.layout_report`."""

    elements: list[dict[str, Any]]
    """Flat ODL element list, identical to what :func:`odl_layout.layout` returns."""
    boxes: dict[str, Box]
    """Outer box of every placed node that carries an ``id``."""
    overflows: list[Overflow]
    """Rows, columns and grids too small for their children along the direction they place them in."""
    dropped: list[str]
    """``id`` of every node that was left out because it did not fit, in payload order."""
    frame_overflows: list[FrameOverflow] = field(default_factory=list)
    """Every frame that is too small, on both axes and including text, in payload order."""
