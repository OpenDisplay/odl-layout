"""What a layout run found out besides the elements it emitted."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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


@dataclass(frozen=True)
class LayoutReport:
    """Result of :func:`odl_layout.layout_report`."""

    elements: list[dict[str, Any]]
    """Flat ODL element list, identical to what :func:`odl_layout.layout` returns."""
    boxes: dict[str, Box]
    """Outer box of every placed node that carries an ``id``."""
    overflows: list[Overflow]
    """Containers whose content did not fit."""
    dropped: list[str]
    """``id`` of every node that was left out because it did not fit, in payload order."""
