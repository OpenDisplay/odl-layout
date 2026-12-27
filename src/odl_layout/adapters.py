"""Leaf adapters: intrinsic size of an ODL element and its placement into a box.

Each supported renderer element type gets two operations:

- ``intrinsic(element, max_w)``: preferred ``(width, height)`` when at most ``max_w`` pixels wide.
- ``emit(element, box)``: the element with its geometry fields filled in for ``box``.

Field names and defaults mirror the handlers in ``odl_renderer.elements``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from math import ceil
from typing import Any, Callable

import qrcode
from odl_renderer import FontManager, TextMetrics, measure_text
from odl_renderer.coordinates import coerce_number
from odl_renderer.elements import text as text_element
from odl_renderer.measure import line_pitch
from odl_renderer.types import TextSegment

from .errors import LayoutError
from .ink import arc_ink, icon_ink, lines_ink, union
from .text import TextFit, TextMeasurer
from .units import Box, Scale, coerce_bool, resolve_length

_LOGGER = logging.getLogger(__name__)

# Keys that only mean something to the layout engine; never passed to the renderer.
LAYOUT_KEYS = frozenset({"id", "w", "h", "grow", "span", "row_span", "position", "align_self", "clamp"})

_DEFAULT_FONT = "ppb.ttf"

_TEXT_TYPES = frozenset({"text", "multiline"})
# Drawn around the middle of their box, so they need their own size and not a distance from its corner.
_CENTERED_TYPES = frozenset({"icon", "qrcode", "line"})

Size = tuple[int, int]


@dataclass(frozen=True, slots=True)
class PlacedLeaf:
    """A leaf in its box."""

    element: dict[str, Any]
    """The element as the renderer gets it."""
    box: Box
    metrics: TextMetrics | None = None
    """What a text was placed with, so that nobody wraps it again. A ``multiline`` without ``exact_layout`` has none."""


@lru_cache(maxsize=64)
def _qr_side(data: str, boxsize: int, border: int) -> int:
    """Pixel side length of a QR code, using the renderer's QR settings."""
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=boxsize, border=border)
    qr.add_data(data)
    qr.make(fit=True)
    return int((qr.modules_count + 2 * border) * boxsize)


class Leaves:
    """Sizes and places renderer elements for one canvas."""

    def __init__(self, canvas: Box, scale: Scale, fonts: FontManager, texts: TextMeasurer) -> None:
        self.canvas = canvas
        self.scale = scale
        self.fonts = fonts
        self.texts = texts
        self._handlers: dict[str, tuple[Callable[[dict[str, Any], int | None], Size], Callable[..., Any]]] = {
            "text": (self._text_size, self._place_text),
            "multiline": (self._multiline_size, self._place_text),
            "icon": (self._icon_size, self._icon_emit),
            "icon_sequence": (self._icon_sequence_size, self._icon_sequence_emit),
            "qrcode": (self._qrcode_size, self._qrcode_emit),
            "dlimg": (self._dlimg_size, self._dlimg_emit),
            "rectangle": (self._zero_size, self._span_emit),
            "ellipse": (self._zero_size, self._span_emit),
            "progress_bar": (self._zero_size, self._span_emit),
            "plot": (self._zero_size, self._span_emit),
            "line": (self._line_size, self._line_emit),
            "circle": (self._round_size, self._round_emit),
            "arc": (self._round_size, self._round_emit),
            "polygon": (self._polygon_size, self._polygon_emit),
        }

    # -- public -------------------------------------------------------------

    def supports(self, element_type: str) -> bool:
        return element_type in self._handlers

    def intrinsic(self, element: dict[str, Any], max_w: int | None) -> Size:
        size_fn, _ = self._handler(element)
        return size_fn(element, max_w)

    def emit(self, element: dict[str, Any], box: Box) -> PlacedLeaf:
        _, emit_fn = self._handler(element)
        placed, metrics = emit_fn(dict(element), box), None
        if element["type"] in _TEXT_TYPES:
            placed, metrics = placed
        return PlacedLeaf({k: v for k, v in placed.items() if k not in LAYOUT_KEYS}, box, metrics)

    def _place_text(self, out: dict[str, Any], box: Box) -> tuple[dict[str, Any], TextMetrics | None]:
        if _is_exact(out):
            return self._exact_text_emit(out, box)
        return self._text_emit(out, box) if out["type"] == "text" else (self._multiline_emit(out, box), None)

    # -- what is drawn ------------------------------------------------------

    def drawn_box(self, leaf: PlacedLeaf) -> Box | None:
        """Return the pixels a placed leaf covers, or None if that is nothing or cannot be known."""
        element, box = leaf.element, leaf.box
        if _has_icon_of_the_caller(element):
            # Its ink is unknown, but none of it comes before its frame.
            return Box(box.x, box.y, 1, 1)
        match element["type"]:
            case "text" | "multiline":
                return self._drawn_text(leaf)
            case "icon":
                stroke_width = _stroke_width(element)
                x, y = element["x"], element["y"]
                return icon_ink(element["value"], element["size"], x, y, anchor="mm", stroke_width=stroke_width)
            case "icon_sequence":
                return self._drawn_icons(element)
            case "qrcode":
                side, _ = self._qrcode_size(element, None)
                return Box(element["x"], element["y"], side, side)
            case "polygon":
                return union([Box(x, y, 1, 1) for x, y in element["points"]])
            case "circle":
                # Pillow includes both endpoints of the diameter.
                radius = element["radius"]
                side = 2 * radius + 1
                return Box(element["x"] - radius, element["y"] - radius, side, side)
            case "arc":
                return arc_ink(element)
            case "line":
                thickness = int(coerce_number(element.get("width", 1), 1))
                if element["x_start"] == element["x_end"]:
                    if element["y_start"] == element["y_end"]:
                        # Pillow draws a point regardless of the stroke width.
                        if element.get("dashed") and int(coerce_number(element.get("dash_length", 5), 5)) <= 0:
                            return None
                        return Box(element["x_start"], element["y_start"], 1, 1)
                    return Box(element["x_start"] - thickness // 2, box.y, thickness, box.h)
                return Box(box.x, element["y_start"] - thickness // 2, box.w, thickness)
        return box if box.w > 0 and box.h > 0 else None

    @staticmethod
    def surely_fits(leaf: PlacedLeaf) -> bool:
        """Return whether a text fits by the size it was placed with. Its ink is no larger, and finding that is slow."""
        if _is_drawn_in_parts(leaf.element) and leaf.element.get("align", "left") != "left":
            # The renderer cuts off fractions of a pixel, so a line can end 1 px after the widest one.
            return False
        return leaf.metrics is not None and leaf.metrics.width <= leaf.box.w and leaf.metrics.height <= leaf.box.h

    def required_size(self, leaf: PlacedLeaf, drawn: Box) -> Size:
        """Return the size the box of a leaf that covers ``drawn`` would need.

        What hangs out at the left or top does not count, except for leaves that grow in that direction.
        """
        element, box = leaf.element, leaf.box
        if element["type"] in _CENTERED_TYPES:
            return drawn.w, drawn.h
        width, height = drawn.x1 - box.x, drawn.y1 - box.y
        if element["type"] == "icon_sequence" and element.get("direction") == "left":
            width = box.x1 - drawn.x
        elif element["type"] == "icon_sequence" and element.get("direction") == "up":
            height = box.y1 - drawn.y
        if width > box.w and self._lines_were_fitted(leaf):
            width = box.w
        return width, height

    def _drawn_text(self, leaf: PlacedLeaf) -> Box | None:
        element = leaf.element
        if _is_drawn_in_parts(element):
            return self._drawn_parts(element)
        font, stroke_width = self._font(element), _stroke_width(element)
        x, y, anchor = element["x"], element["y"], "la"
        if _is_exact(element):
            # The renderer keeps room for the stroke on all sides of such a text.
            x, y, anchor = x + stroke_width, y + font.getmetrics()[0] + stroke_width, "ls"
        if element["type"] == "multiline":
            pitch = int(coerce_number(element.get("offset_y", 0), 0))
        else:
            pitch = line_pitch(font, int(coerce_number(element.get("spacing", 5), 5)), stroke_width)
        texts = leaf.metrics.lines if leaf.metrics else self._multiline_lines(element)
        # Alignment moves only lines that are shorter than the widest one, so all of them can start at the left.
        lines = ((line, x, y + index * pitch) for index, line in enumerate(texts))
        return lines_ink(font, lines, anchor=anchor, stroke_width=stroke_width)

    def _drawn_parts(self, element: dict[str, Any]) -> Box | None:
        """Return what a text with colors covers. The renderer puts the ink of every part at the top of its line."""
        font, stroke_width = self._font(element), _stroke_width(element)
        if element["type"] == "multiline":
            offset_y = int(coerce_number(element.get("offset_y", 0), 0))
            lines = [text_element.parse_colored_text(line) for line in self._multiline_lines(element)]
            tops = [index * offset_y for index in range(len(lines))]
        else:
            lines = _colored_lines(element)
            spacing = int(coerce_number(element.get("spacing", 5), 5))
            tops, _ = text_element.calculate_multiline_positions(lines, font, spacing)
        drawn = []
        for parts, top in zip(lines, tops):
            text_element.calculate_segment_positions(parts, font, element["x"], element.get("align", "left"), "la")
            drawn += [(part.text, part.start_x, element["y"] + top) for part in parts]
        return lines_ink(font, drawn, anchor="lt", stroke_width=stroke_width)

    def _drawn_icons(self, element: dict[str, Any]) -> Box | None:
        size, spacing, _ = self._icon_sequence_metrics(element)
        step = size + spacing
        step_x, step_y = {"left": (-step, 0), "up": (0, -step), "down": (0, step)}.get(
            element.get("direction", "right"), (step, 0)
        )
        x, y = element["x"], element["y"]
        found = []
        for name in element.get("icons") or []:
            ink = icon_ink(name, size, x, y, anchor="lt", stroke_width=_stroke_width(element))
            if ink is None:
                return None
            found.append(ink)
            x, y = x + step_x, y + step_y
        return union(found)

    def _lines_were_fitted(self, leaf: PlacedLeaf) -> bool:
        """Return whether the renderer wrapped or shortened every line to the box, by its own measure.

        It adds up the advance of the letters. Without FriBidi that can be some pixels less than it draws. More
        room would only move the break, so such a line does not count as too wide.
        """
        element = leaf.element
        if element["type"] != "text" or _is_exact(element) or _stroke_width(element) or leaf.metrics is None:
            return False
        if _is_drawn_in_parts(element):
            return False
        font = self._font(element)
        return all(font.getlength(line) <= leaf.box.w for line in leaf.metrics.lines)

    def _handler(self, element: dict[str, Any]) -> tuple[Callable[..., Size], Callable[..., Any]]:
        element_type = element.get("type")
        if element_type not in self._handlers:
            raise LayoutError(
                f"Element type {element_type!r} cannot be placed inside a layout container "
                "(use it at the top level of the payload instead)"
            )
        return self._handlers[element_type]

    # -- helpers ------------------------------------------------------------

    def _text_px(self, value: Any, default: str) -> int:
        """Resolve a text/icon size: token, px, or % of canvas height (renderer semantics)."""
        px = resolve_length(default if value is None else value, self.canvas.h, self.scale, kind="text")
        return max(1, px or 1)

    def _font(self, element: dict[str, Any]) -> Any:
        return self.fonts.get_font(element.get("font", _DEFAULT_FONT), self._text_px(element.get("size"), "md"))

    # -- text ---------------------------------------------------------------

    def _exact_text(self, element: dict[str, Any], max_w: int | None) -> TextFit:
        """Measure an element with ``exact_layout``, for which measuring and drawing agree."""
        resolved = {**element, "size": self._text_px(element.get("size"), "md")}
        if element.get("max_width") is not None:
            resolved["max_width"] = resolve_length(element["max_width"], self.canvas.w, self.scale)
        if "clamp" in element:
            resolved["max_lines"] = element["clamp"]
        return self.texts.fit(resolved, max_w)

    def _exact_text_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        metrics = self._exact_text(element, max_w).metrics
        return metrics.width, metrics.height

    def _exact_text_emit(self, element: dict[str, Any], box: Box) -> tuple[dict[str, Any], TextMetrics]:
        _warn_geometry(element, ("x", "y", "start_y"))
        measured = self._exact_text(element, box.w)
        out = measured.element
        x = box.x
        if element["type"] == "text":
            align = {"middle": "center", "end": "right"}.get(str(out.get("align")), out.get("align", "left"))
            x += _align_offset(align, box.w - measured.metrics.width)
            out["align"] = align if align in ("center", "right") else "left"
        for key in ("start_y", "y_padding"):
            out.pop(key, None)
        out.update(x=x, y=box.y, anchor="la")
        return out, measured.metrics

    def _text_metrics(self, element: dict[str, Any], max_w: int | None) -> TextMetrics:
        font = self._font(element)
        kwargs = {
            "spacing": int(coerce_number(element.get("spacing", 5), 5)),
            "stroke_width": int(coerce_number(element.get("stroke_width", 0), 0)),
        }
        clamp = element.get("clamp")
        max_lines = int(coerce_number(clamp, 0)) or None if clamp is not None else None

        if coerce_bool(element.get("parse_colors", False)):
            # Markup is kept verbatim for the renderer, so the text cannot be pre-wrapped.
            return measure_text(element["value"], font, parse_colors=True, **kwargs)

        limit = max_w
        if element.get("max_width") is not None:
            explicit = resolve_length(element["max_width"], self.canvas.w, self.scale)
            limit = explicit if limit is None or explicit is None else min(limit, explicit)

        unwrapped = measure_text(element["value"], font, max_lines=max_lines, **kwargs)
        if limit is None or unwrapped.width <= limit:
            return unwrapped
        truncate = coerce_bool(element.get("truncate", False))
        return measure_text(element["value"], font, limit, truncate=truncate, max_lines=max_lines, **kwargs)

    def _text_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        if _is_exact(element):
            return self._exact_text_size(element, max_w)
        metrics = self._text_metrics(element, max_w)
        return metrics.width, metrics.height

    def _text_emit(self, out: dict[str, Any], box: Box) -> tuple[dict[str, Any], TextMetrics]:
        metrics = self._text_metrics(out, box.w)
        _warn_geometry(out, ("x", "y"))
        x = box.x + _align_offset(out.get("align", "left"), box.w - metrics.width)
        if not coerce_bool(out.get("parse_colors", False)):
            out["value"] = metrics.text
        for key in ("max_width", "truncate", "y_padding"):
            out.pop(key, None)
        out.update(x=x, y=box.y, anchor="la", size=self._text_px(out.get("size"), "md"))
        if _is_drawn_in_parts(out):
            self._align_colored_text(out)
        return out, metrics

    def _align_colored_text(self, out: dict[str, Any]) -> None:
        """Make the renderer draw a text with colors where it draws one without, given ``x`` of the left edge.

        For plain text, ``align`` only places the shorter lines, and ``x`` is the left edge. With colors, the renderer
        ends every line at ``x`` for ``right``, and centers it there for ``center``.
        """
        share = {"center": 0.5, "right": 1}.get(str(out.get("align")).lower())
        if share is None:
            return
        lines = _colored_lines(out)
        if len(lines) < 2:
            out["align"] = "left"
            return
        font = self._font(out)
        widest = max(sum(font.getlength(part.text) for part in parts) for parts in lines)
        # The renderer cuts off fractions, so round up for the widest line to start at the left edge.
        out["x"] += ceil(share * widest)

    # -- multiline ----------------------------------------------------------

    def _multiline_lines(self, element: dict[str, Any]) -> list[str]:
        return str(element["value"]).replace("\n", "").split(element.get("delimiter", "\n") or "\n")

    def _multiline_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        if _is_exact(element):
            return self._exact_text_size(element, max_w)
        font = self._font(element)
        lines = self._multiline_lines(element)
        offset_y = int(coerce_number(element.get("offset_y", 0), 0))
        ascent, descent = font.getmetrics()
        width = measure_text("\n".join(lines), font).width
        return width, (len(lines) - 1) * offset_y + ascent + descent

    def _multiline_emit(self, out: dict[str, Any], box: Box) -> dict[str, Any]:
        _warn_geometry(out, ("x", "y", "start_y"))
        out.pop("start_y", None)
        out.pop("y_padding", None)
        out.update(x=box.x, y=box.y, anchor="la", size=self._text_px(out.get("size"), "md"))
        if _is_drawn_in_parts(out) and "align" in out:
            # Only with colors does the renderer use it. Then it would draw the lines left of the box.
            out["align"] = "left"
        return out

    # -- icons --------------------------------------------------------------

    def _icon_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        side = self._text_px(element.get("size"), "md")
        return side, side

    def _icon_emit(self, out: dict[str, Any], box: Box) -> dict[str, Any]:
        _warn_geometry(out, ("x", "y"))
        out.update(x=box.x + box.w // 2, y=box.y + box.h // 2, anchor="mm", size=self._text_px(out.get("size"), "md"))
        return out

    def _icon_sequence_metrics(self, element: dict[str, Any]) -> tuple[int, int, int]:
        size = self._text_px(element.get("size"), "md")
        spacing = int(coerce_number(element.get("spacing", size // 4), size // 4))
        return size, spacing, len(element.get("icons") or [])

    def _icon_sequence_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        size, spacing, count = self._icon_sequence_metrics(element)
        length = max(0, count * size + (count - 1) * spacing)
        if element.get("direction", "right") in ("down", "up"):
            return size, length
        return length, size

    def _icon_sequence_emit(self, out: dict[str, Any], box: Box) -> dict[str, Any]:
        _warn_geometry(out, ("x", "y"))
        size, _, _ = self._icon_sequence_metrics(out)
        direction = out.get("direction", "right")
        # Icons step away from (x, y); reversed directions start at the far end of the box.
        x = box.x1 - size if direction == "left" else box.x
        y = box.y1 - size if direction == "up" else box.y
        out.update(x=x, y=y, anchor="lt", size=size)
        return out

    # -- media --------------------------------------------------------------

    def _qrcode_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        border = int(coerce_number(element.get("border", 1), 1))
        boxsize = int(coerce_number(element.get("boxsize", 2), 2))
        side = _qr_side(str(element["data"]), boxsize, border)
        return side, side

    def _qrcode_emit(self, out: dict[str, Any], box: Box) -> dict[str, Any]:
        _warn_geometry(out, ("x", "y"))
        side, _ = self._qrcode_size(out, None)
        out.update(x=box.x + max(0, box.w - side) // 2, y=box.y + max(0, box.h - side) // 2)
        return out

    def _dlimg_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        w = resolve_length(element.get("xsize"), self.canvas.w, self.scale) or 0
        h = resolve_length(element.get("ysize"), self.canvas.h, self.scale) or 0
        return w, h

    def _dlimg_emit(self, out: dict[str, Any], box: Box) -> dict[str, Any]:
        _warn_geometry(out, ("x", "y"))
        out.update(x=box.x, y=box.y, xsize=box.w, ysize=box.h)
        return out

    # -- shapes -------------------------------------------------------------

    @staticmethod
    def _zero_size(element: dict[str, Any], max_w: int | None) -> Size:
        return 0, 0

    @staticmethod
    def _span_emit(out: dict[str, Any], box: Box) -> dict[str, Any]:
        _warn_geometry(out, ("x_start", "y_start", "x_end", "y_end"))
        out.update(x_start=box.x, y_start=box.y, x_end=box.x1 - 1, y_end=box.y1 - 1)
        return out

    @staticmethod
    def _line_size(element: dict[str, Any], max_w: int | None) -> Size:
        thickness = int(coerce_number(element.get("width", 1), 1))
        return (thickness, 0) if coerce_bool(element.get("vertical", False)) else (0, thickness)

    @staticmethod
    def _line_emit(out: dict[str, Any], box: Box) -> dict[str, Any]:
        _warn_geometry(out, ("x_start", "y_start", "x_end", "y_end"))
        out.pop("y_padding", None)
        if coerce_bool(out.pop("vertical", False)):
            cx = box.x + box.w // 2
            out.update(x_start=cx, x_end=cx, y_start=box.y, y_end=box.y1 - 1)
        else:
            cy = box.y + box.h // 2
            out.update(x_start=box.x, x_end=box.x1 - 1, y_start=cy, y_end=cy)
        return out

    def _round_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        radius = resolve_length(element.get("radius"), self.canvas.w, self.scale) or 0
        return 2 * radius, 2 * radius

    @staticmethod
    def _round_emit(out: dict[str, Any], box: Box) -> dict[str, Any]:
        _warn_geometry(out, ("x", "y"))
        out.update(x=box.x + box.w // 2, y=box.y + box.h // 2, radius=min(box.w, box.h) // 2)
        return out

    def _polygon_size(self, element: dict[str, Any], max_w: int | None) -> Size:
        # Points are local to the box; percentages only resolve once the box is known.
        xs = [resolve_length(p[0], None, self.scale) for p in element["points"]]
        ys = [resolve_length(p[1], None, self.scale) for p in element["points"]]
        return max((x + 1 for x in xs if x is not None), default=0), max(
            (y + 1 for y in ys if y is not None), default=0
        )

    def _polygon_emit(self, out: dict[str, Any], box: Box) -> dict[str, Any]:
        out["points"] = [
            (
                box.x + (resolve_length(px, box.w, self.scale) or 0),
                box.y + (resolve_length(py, box.h, self.scale) or 0),
            )
            for px, py in out["points"]
        ]
        return out


def _is_exact(element: dict[str, Any]) -> bool:
    return coerce_bool(element.get("exact_layout", False))


def _is_drawn_in_parts(element: dict[str, Any]) -> bool:
    # Without exact_layout, the renderer takes any text that is not empty for yes, also "false".
    return bool(element.get("parse_colors", False)) and not _is_exact(element)


def _colored_lines(element: dict[str, Any]) -> list[list[TextSegment]]:
    """Return the lines of a ``text`` with colors, split into parts of one color."""
    parts = text_element.parse_colored_text(str(element["value"]))
    lines: list[list[TextSegment]] = text_element.split_segments_by_newlines(parts)
    return lines


def _has_icon_of_the_caller(element: dict[str, Any]) -> bool:
    """Return whether an icon comes from a set that the caller passes to the renderer."""
    names = {"icon": [element.get("value")], "icon_sequence": element.get("icons") or []}.get(element["type"], [])
    return any(str(name).rpartition(":")[0] not in ("", "mdi") for name in names)


def _stroke_width(element: dict[str, Any]) -> int:
    return int(coerce_number(element.get("stroke_width", 0), 0))


def _align_offset(align: str, free: int) -> int:
    if free <= 0:
        return 0
    if align in ("center", "middle"):
        return free // 2
    if align in ("right", "end"):
        return free
    return 0


def _warn_geometry(element: dict[str, Any], keys: tuple[str, ...]) -> None:
    present = [k for k in keys if k in element]
    if present:
        _LOGGER.warning(
            "%s: %s ignored inside a layout container (position comes from the layout)",
            element.get("type"),
            ", ".join(present),
        )
