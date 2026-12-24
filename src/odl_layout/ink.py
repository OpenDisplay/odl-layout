"""Where drawn text and icons leave ink. Letters use less than the line that a font reserves for them."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from odl_renderer.elements import icons

from .units import Box

# Drawing a larger line to find its ink would take too much memory. Its box is close enough then.
_MAX_PIXELS = 4_000_000
_VISIBLE = [0] * 128 + [255] * 128


def text_ink(font: Any, text: str, x: int, y: int, *, anchor: str = "la", stroke_width: int = 0) -> Box | None:
    """Return the pixels that one line drawn at ``(x, y)`` covers, stroke included, or None if there are none."""
    if len(text) * sum(font.getmetrics()) ** 2 > _MAX_PIXELS:
        left, top, right, bottom = font.getbbox(text, mode="1", stroke_width=stroke_width, anchor=anchor)
        return Box(x + int(left), y + int(top), int(right - left), int(bottom - top))
    # The edges of a stroke are smooth. Their light half turns into the background on the display.
    mask, (left, top) = font.getmask2(
        text, mode="1", stroke_width=stroke_width, anchor=anchor, stroke_filled=stroke_width > 0
    )
    ink = mask.point(_VISIBLE, "L").getbbox()
    return ink and Box(x + left + ink[0], y + top + ink[1], ink[2] - ink[0], ink[3] - ink[1])


def lines_ink(
    font: Any, lines: Iterable[tuple[str, int, int]], *, anchor: str = "la", stroke_width: int = 0
) -> Box | None:
    """Return the smallest box around the ink of several lines, each with its own ``x`` and ``y``."""
    found = [text_ink(font, line, x, y, anchor=anchor, stroke_width=stroke_width) for line, x, y in lines]
    return union([ink for ink in found if ink is not None])


def icon_ink(name: Any, size: int, x: int, y: int, *, anchor: str, stroke_width: int = 0) -> Box | None:
    """Return the pixels that an icon drawn at ``(x, y)`` covers.

    None if this library cannot know them: for an icon that does not exist or comes from a set the caller adds.
    """
    prefix, _, short_name = str(name).rpartition(":")
    if prefix not in ("", "mdi"):
        return None
    codepoint = icons._get_mdi_index().get(short_name)
    if codepoint is None:
        return None
    character = chr(int(codepoint, 16))
    return text_ink(icons._get_mdi_font(size), character, x, y, anchor=anchor, stroke_width=stroke_width)


def union(boxes: Sequence[Box]) -> Box | None:
    """Return the smallest box around ``boxes``, or None without any."""
    if not boxes:
        return None
    x, y = min(box.x for box in boxes), min(box.y for box in boxes)
    return Box(x, y, max(box.x1 for box in boxes) - x, max(box.y1 for box in boxes) - y)


def intersection(first: Box, second: Box) -> Box | None:
    """Return what both boxes cover, or None if that is nothing."""
    x, y = max(first.x, second.x), max(first.y, second.y)
    width, height = min(first.x1, second.x1) - x, min(first.y1, second.y1) - y
    return Box(x, y, width, height) if width > 0 and height > 0 else None
