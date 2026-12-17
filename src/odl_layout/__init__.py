"""ODL Layout.

Layout compiler for the OpenDisplay Language: containers in, positioned ODL elements out.
"""

from __future__ import annotations

from typing import Any

from .engine import CONTAINERS, Engine
from .errors import LayoutError
from .report import LayoutReport, Overflow
from .units import Box, Scale

__version__ = "0.1.1"

__all__ = ["CONTAINERS", "Box", "LayoutError", "LayoutReport", "Overflow", "Scale", "layout", "layout_report"]


def layout(
    payload: list[dict[str, Any]],
    width: int,
    height: int,
    font_dirs: list[str] | None = None,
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

    Returns:
        A flat ODL element list for ``odl_renderer.generate_image``.

    Raises:
        LayoutError: If the layout configuration is invalid.
    """
    return Engine(width, height, font_dirs).run(payload)


def layout_report(
    payload: list[dict[str, Any]],
    width: int,
    height: int,
    font_dirs: list[str] | None = None,
) -> LayoutReport:
    """Lay out a payload like :func:`layout` and also report what the engine found.

    Give a node an ``id`` to get the box it was placed in. The report also lists
    containers whose content did not fit and nodes that were left out.

    Args:
        payload: ODL element list, optionally containing layout containers.
        width: Canvas width in pixels (after rotation).
        height: Canvas height in pixels (after rotation).
        font_dirs: Extra font directories, as passed to ``generate_image``.

    Returns:
        The elements together with boxes, overflows and dropped ids.

    Raises:
        LayoutError: If the layout configuration is invalid or an ``id`` is used twice.
    """
    engine = Engine(width, height, font_dirs)
    elements = engine.run(payload)
    return LayoutReport(elements, engine.boxes, engine.overflows, engine.dropped)
