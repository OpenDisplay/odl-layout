"""ODL Layout.

Layout compiler for the OpenDisplay Language: containers in, positioned ODL elements out.
"""

from __future__ import annotations

from typing import Any

from .engine import CONTAINERS, Engine
from .errors import LayoutError
from .geometry import GeometryOverflow, LayoutGeometry, UnplacedNode, UnplacedReason, resolve_layout
from .measure import Constraints, ContentSize, MeasuredSize, MeasureLeaf
from .report import FrameOverflow, LayoutReport, Overflow, OverflowCode
from .text import TextCache, TextFit, TextMeasurer, TextOverflow
from .units import Box, Scale

__version__ = "0.1.2"

__all__ = [
    "CONTAINERS",
    "Box",
    "Constraints",
    "ContentSize",
    "FrameOverflow",
    "GeometryOverflow",
    "LayoutError",
    "LayoutGeometry",
    "LayoutReport",
    "MeasureLeaf",
    "MeasuredSize",
    "Overflow",
    "OverflowCode",
    "Scale",
    "TextCache",
    "TextFit",
    "TextMeasurer",
    "TextOverflow",
    "UnplacedNode",
    "UnplacedReason",
    "layout",
    "layout_report",
    "resolve_layout",
]


def layout(
    payload: list[dict[str, Any]],
    width: int,
    height: int,
    font_dirs: list[str] | None = None,
    *,
    diagonal_in: float | None = None,
) -> list[dict[str, Any]]:
    """Expand layout containers in an ODL payload into positioned ODL elements.

    Plain ODL elements pass through unchanged (canvas-absolute). Containers
    (``row``, ``column``, ``stack``, ``grid``, ``list``) are replaced in place by
    the elements they lay out, so payload order stays paint order.

    The function is synchronous but loads font files; async callers should run
    it in an executor.

    Args:
        payload: ODL element list, optionally containing layout containers.
        width: Canvas width in pixels (after rotation).
        height: Canvas height in pixels (after rotation).
        font_dirs: Extra font directories, as passed to ``generate_image``.
        diagonal_in: Physical diagonal of the display in inches. When given, text and icon size
            tokens never resolve below 7 points on that display.

    Returns:
        A flat ODL element list for ``odl_renderer.generate_image``.

    Raises:
        LayoutError: If the layout configuration is invalid.
    """
    return Engine(width, height, font_dirs, diagonal_in).run(payload)


def layout_report(
    payload: list[dict[str, Any]],
    width: int,
    height: int,
    font_dirs: list[str] | None = None,
    *,
    diagonal_in: float | None = None,
) -> LayoutReport:
    """Lay out a payload like :func:`layout` and also report what the engine found.

    Give a node an ``id`` to get the box it was placed in. The report also lists
    what did not fit and nodes that were left out.

    Args:
        payload: ODL element list, optionally containing layout containers.
        width: Canvas width in pixels (after rotation).
        height: Canvas height in pixels (after rotation).
        font_dirs: Extra font directories, as passed to ``generate_image``.
        diagonal_in: Physical diagonal of the display in inches. When given, text and icon size
            tokens never resolve below 7 points on that display.

    Returns:
        The elements together with boxes, overflows, dropped ids and every frame that is too small.

    Raises:
        LayoutError: If the layout configuration is invalid or an ``id`` is used twice.
    """
    engine = Engine(width, height, font_dirs, diagonal_in, check_frames=True)
    elements = engine.run(payload)
    return LayoutReport(elements, engine.boxes, engine.overflows, engine.dropped, engine.frame_overflows)
