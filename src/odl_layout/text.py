"""Measure and fit text exactly as the renderer draws it.

Everything here uses the renderer's ``exact_layout`` option, which makes ``measure_text()`` and the
``text`` and ``multiline`` elements share one line layout. The elements returned for drawing carry the
option and the settings they were measured with.
"""

from __future__ import annotations

import inspect
import math
import os
import sys
import threading
from collections import OrderedDict
from collections.abc import Hashable
from dataclasses import dataclass, fields, is_dataclass, replace
from typing import Any, Literal

import odl_renderer
from odl_renderer import FontManager, TextMetrics, line_pitch, measure_text
from odl_renderer.coordinates import coerce_number
from PIL import ImageFont

from .errors import LayoutError
from .ink import lines_ink
from .measure import Constraints, ContentSize, MeasuredSize
from .units import coerce_bool

DEFAULT_CACHE_BYTES = 8 * 1024 * 1024

_DEFAULT_FONT = "ppb.ttf"
_DEFAULT_SIZE = 20

# Taffy computes in 32-bit floats and may return a hair less than the size that was measured.
_ROUNDING_TOLERANCE = 1 / 64

FontVersion = tuple[int, int, int]


@dataclass(frozen=True)
class TextOverflow:
    """Text that is larger than the space it was given along one axis."""

    axis: Literal["width", "height"]
    available: int
    """Pixels the text had."""
    required: int
    """Pixels the text needs."""

    @property
    def excess(self) -> int:
        """Pixels that hang out."""
        return self.required - self.available


@dataclass(frozen=True)
class TextFit:
    """Result of :meth:`TextMeasurer.fit`."""

    element: dict[str, Any]
    """Copy of the element that draws exactly what was measured. It has ``exact_layout``, the chosen ``size`` and
    the width limit as ``max_width``. Position, anchor and all other fields are kept."""
    size: int
    """Font size in pixels."""
    metrics: TextMetrics
    """The renderer's measurement at that size."""
    shortened: bool
    """Whether ``max_lines`` or ``truncate`` cut the text."""
    overflows: tuple[TextOverflow, ...]
    """The axes on which the text hangs out of its space."""

    @property
    def fits(self) -> bool:
        """Whether the drawn text stays inside its space. It may still be :attr:`shortened`."""
        return not self.overflows


class TextCache:
    """Least recently used text measurements, limited by the memory they take. Safe to share between threads."""

    def __init__(self, max_bytes: int = DEFAULT_CACHE_BYTES) -> None:
        self.max_bytes = max_bytes
        self._entries: OrderedDict[Hashable, tuple[TextMetrics, int]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def size_bytes(self) -> int:
        """Approximate memory held by the entries."""
        return self._bytes

    def get(self, key: Hashable) -> TextMetrics | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            self._entries.move_to_end(key)
            return entry[0]

    def put(self, key: Hashable, metrics: TextMetrics) -> None:
        """Store a measurement and drop the oldest ones over the limit. One larger than the limit is not stored."""
        cost = _entry_bytes(key, metrics)
        with self._lock:
            if key in self._entries or cost > self.max_bytes:
                return
            self._entries[key] = (metrics, cost)
            self._bytes += cost
            while self._bytes > self.max_bytes:
                _, (_, freed) = self._entries.popitem(last=False)
                self._bytes -= freed

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._bytes = 0


_SHARED_CACHE = TextCache()


@dataclass(frozen=True, slots=True)
class _Settings:
    """The fields of a text element that decide its lines and size, coerced to one form."""

    value: str
    font: str
    size: int
    stroke_width: int
    parse_colors: bool
    max_width: int | None = None
    max_lines: int | None = None
    truncate: bool = False
    spacing: int = 5
    offset_y: int | None = None
    """Distance between the lines of a ``multiline`` element; ``None`` for ``text``."""

    @classmethod
    def of(cls, element: dict[str, Any]) -> _Settings:
        element_type = element.get("type")
        if element_type not in ("text", "multiline"):
            raise LayoutError(f"Only text and multiline elements can be measured as text, got {element_type!r}")
        if "value" not in element:
            raise LayoutError(f"{element_type}: value is missing")
        font = element.get("font", _DEFAULT_FONT)
        if not isinstance(font, str):
            raise LayoutError(f"{element_type}: exact_layout needs a font name or path, got {type(font).__name__}")
        value = str(element["value"])
        size = _pixels(element.get("size", _DEFAULT_SIZE), f"{element_type}: size")
        stroke_width = max(0, _integer(element.get("stroke_width"), 0))
        parse_colors = coerce_bool(element.get("parse_colors", False))
        if element_type == "multiline":
            # As the renderer does: only the delimiter breaks lines, and they never wrap.
            lines = value.replace("\r\n", "").replace("\n", "").split(_delimiter(element))
            value = "\n".join(line.replace("\r", "") for line in lines)
            return cls(value, font, size, stroke_width, parse_colors, offset_y=_integer(element.get("offset_y"), 0))
        max_width = element.get("max_width")
        max_lines = _integer(element.get("max_lines"), 0)
        return cls(
            value,
            font,
            size,
            stroke_width,
            parse_colors,
            max_width=None if max_width is None else _pixels(max_width, "text: max_width", minimum=0),
            max_lines=max_lines if max_lines >= 1 else None,
            truncate=coerce_bool(element.get("truncate", False)),
            spacing=_integer(element.get("spacing"), 5),
        )

    def limited(self, width: int | None) -> _Settings:
        """These settings with the text also limited to ``width``."""
        if width is None or self.offset_y is not None:
            return self
        return replace(self, max_width=width if self.max_width is None else min(self.max_width, width))

    def uncut(self) -> _Settings:
        """These settings without anything that replaces text by an ellipsis."""
        max_width = None if self.truncate else self.max_width
        return replace(self, max_width=max_width, max_lines=None, truncate=False)

    def apply_to(self, element: dict[str, Any]) -> dict[str, Any]:
        """Return a copy of ``element`` that the renderer draws with these settings."""
        out = {
            **element,
            "font": self.font,
            "size": self.size,
            "stroke_width": self.stroke_width,
            "parse_colors": self.parse_colors,
            "exact_layout": True,
        }
        if self.offset_y is not None:
            out.update(delimiter=_delimiter(element), offset_y=self.offset_y)
            return out
        out.update(spacing=self.spacing, truncate=self.truncate)
        for key, limit in (("max_width", self.max_width), ("max_lines", self.max_lines)):
            if limit is None:
                out.pop(key, None)
            else:
                out[key] = limit
        return out


class TextMeasurer:
    """Measures and fits ``text`` and ``multiline`` elements as the renderer draws them with ``exact_layout``.

    Sizes and limits are in pixels, without size tokens or percentages. Creating a measurer is cheap. It
    remembers which file a font name stands for, so create one per render to notice a font that was added to a
    directory. A font file that is replaced is noticed at the next measurement.

    An instance can be used from several threads. It reads font files, so call it from an executor in async code.

    Args:
        font_dirs: Extra font directories, as passed to ``generate_image``.
        cache: Where measurements are kept. By default all measurers share one cache of 8 MiB.
    """

    def __init__(self, font_dirs: list[str] | None = None, *, cache: TextCache | None = None) -> None:
        self._font_dirs = font_dirs
        self._cache = _SHARED_CACHE if cache is None else cache
        self._font_paths: dict[str, str] = {}

    def measure(self, leaf: dict[str, Any], constraints: Constraints) -> MeasuredSize:
        """Return the size of a text element under ``constraints``, without changing its font size.

        The text wraps at the known or available width. Its min-content width is the longest word, or what
        is left of it with ``truncate``. A height never changes the text.

        Text that is larger than its space also gets :attr:`MeasuredSize.drawn`, because the letters of the last
        line often end well above its bottom.

        Raises:
            LayoutError: If the element is invalid or the installed renderer has no ``exact_layout``.
            ValueError: If the font cannot be loaded, or not at this size.
        """
        settings = _Settings.of(leaf)
        available = constraints.available_width if constraints.width is None else constraints.width
        if available is ContentSize.MIN_CONTENT:
            limit: int | None = self._min_content_width(settings)
        elif isinstance(available, ContentSize):
            limit = None
        else:
            if constraints._pixel_width is not None:
                available = constraints._pixel_width
            limit = _whole(available)
        settings = settings.limited(limit)
        metrics = self._metrics(settings)
        height = constraints.available_height if constraints.height is None else constraints.height
        return MeasuredSize(
            max(0, metrics.width if constraints.width is None else constraints.width),
            max(0, metrics.height if constraints.height is None else constraints.height),
            # Finding the drawn pixels is slow, and text that fits needs none.
            None
            if _fits(metrics.width, available) and _fits(metrics.height, height)
            else self._reach(settings, metrics, _line_align(leaf)),
            _wrap_width=limit if settings.offset_y is None else None,
        )

    def fit(
        self,
        element: dict[str, Any],
        width: float | None = None,
        height: float | None = None,
        *,
        min_size: int | None = None,
    ) -> TextFit:
        """Search for a large font size, from the element's ``size`` down to ``min_size``, whose text fits.

        Text fits when all of it is visible within ``width`` and ``height``, and for ``text`` also within its
        own ``max_width`` and ``max_lines``. Only text that is still too large at ``min_size`` is cut, if it has
        ``max_lines`` or ``truncate``. Without ``min_size`` the size stays as it is. A ``size`` below
        ``min_size`` stays too. As in the renderer, ``multiline`` never wraps and ignores ``max_width``,
        ``max_lines`` and ``truncate``.

        The search is binary, so it finds the largest size that fits only if text takes no less room at a
        larger size. That held for every font tried, but nothing guarantees it. With another font the result
        can be smaller than possible.

        The number of measurements grows with the logarithm of the size range: at most 11 for sizes up to 256.

        Args:
            element: A ``text`` or ``multiline`` element with its ``size`` in pixels.
            width: Available width in pixels, or ``None`` for no limit.
            height: Available height in pixels, or ``None`` for no limit.
            min_size: Smallest readable font size in pixels.

        Raises:
            LayoutError: If a value is invalid or the installed renderer has no ``exact_layout``.
            ValueError: If the font cannot be loaded, or not at this size.
        """
        max_height = None if height is None else _whole(height)
        settings = _Settings.of(element).limited(None if width is None else _whole(width))
        max_width = settings.max_width
        if max_width is None and width is not None:
            max_width = _whole(width)  # multiline does not wrap, but can still be too wide

        def fits(size: int) -> bool:
            metrics = self._metrics(replace(settings, size=size).uncut())
            enough_lines = settings.max_lines is None or len(metrics.lines) <= settings.max_lines
            return enough_lines and not _overflows(metrics, max_width, max_height)

        smallest = settings.size if min_size is None else min(settings.size, _pixels(min_size, "min_size"))
        size = settings.size
        if smallest < size and not fits(size):
            # Assumes that a larger size takes at least as much room, see above.
            largest = size - 1
            size = smallest
            while size < largest:
                middle = (size + largest + 1) // 2
                if fits(middle):
                    size = middle
                else:
                    largest = middle - 1
        chosen = replace(settings, size=size)
        metrics = self._metrics(chosen)
        return TextFit(
            element=chosen.apply_to(element),
            size=size,
            metrics=metrics,
            shortened=metrics.lines != self._metrics(chosen.uncut()).lines,
            overflows=_overflows(metrics, max_width, max_height),
        )

    def _min_content_width(self, settings: _Settings) -> int | None:
        """Smallest width that does not cut words, or that leaves an ellipsis if the text may be truncated."""
        if settings.offset_y is not None:
            return None
        narrowest = self._metrics(replace(settings, max_width=0, max_lines=None)).width
        if settings.truncate:
            narrowest = min(narrowest, self._metrics(settings.uncut()).width)
        return int(narrowest)

    def _reach(self, settings: _Settings, metrics: TextMetrics, align: str) -> tuple[int, int]:
        """Return how far the drawn pixels reach from the top left corner of the text."""
        path = self._font_paths[settings.font]
        version = _file_version(path)
        key = (path, version, settings, align)
        ink = None if version is None else self._cache.get(key)
        if ink is None:
            font = self._load_font(settings)
            width, height = self._drawn_reach(settings, metrics, align, font)
            ink = TextMetrics(width, height, lines=())  # the cache holds metrics
            if version is not None and _path(font) == path:
                self._cache.put(key, ink)
        return ink.width, ink.height

    @staticmethod
    def _drawn_reach(
        settings: _Settings, metrics: TextMetrics, align: str, font: ImageFont.FreeTypeFont
    ) -> tuple[int, int]:
        stroke_width = settings.stroke_width
        pitch = settings.offset_y
        if pitch is None:
            pitch = line_pitch(font, settings.spacing, stroke_width)

        def start(line: str) -> int:
            if align == "left":
                return stroke_width
            right = int(font.getbbox(line, mode="1", stroke_width=stroke_width, anchor="ls")[2]) if line else 0
            spare: int = metrics.width - right - stroke_width
            return stroke_width + (spare // 2 if align == "center" else spare)

        lines = ((line, start(line), metrics.baseline + index * pitch) for index, line in enumerate(metrics.lines))
        ink = lines_ink(font, lines, anchor="ls", stroke_width=stroke_width)
        return (0, 0) if ink is None else (max(0, ink.x1), max(0, ink.y1))

    def _metrics(self, settings: _Settings) -> TextMetrics:
        path = self._font_paths.get(settings.font)
        version = None if path is None else _file_version(path)
        if version is not None:
            metrics = self._cache.get((path, version, settings))
            if metrics is not None:
                return metrics

        if path is None:
            _require_exact_layout()
        font = self._load_font(settings)
        if _path(font) != path:
            # The name is new here, or its file is gone or broken and the renderer fell back to another.
            path = self._font_paths[settings.font] = _path(font)
            version = _file_version(path)
            font = self._load_font(settings)  # after reading the version, so the font is not older than it
        try:
            metrics = _measure(settings, font)
        except OSError as err:
            raise ValueError(f"Cannot measure font {settings.font!r} at size {settings.size}: {err}") from err
        if version is not None and _path(font) == path:
            self._cache.put((path, version, settings), metrics)
        return metrics

    def _load_font(self, settings: _Settings) -> ImageFont.FreeTypeFont:
        """Load a font as ``generate_image`` does: a new ``FontManager`` notices files that changed."""
        font: ImageFont.FreeTypeFont = FontManager(self._font_dirs).get_font(settings.font, settings.size)
        return font


def _measure(settings: _Settings, font: ImageFont.FreeTypeFont) -> TextMetrics:
    spacing = settings.spacing
    if settings.offset_y is not None:
        spacing = settings.offset_y - line_pitch(font, 0, settings.stroke_width)
    metrics = measure_text(
        settings.value,
        font,
        settings.max_width,
        truncate=settings.truncate,
        max_lines=settings.max_lines,
        spacing=spacing,
        stroke_width=settings.stroke_width,
        parse_colors=settings.parse_colors,
        exact_layout=True,
    )
    if len(metrics.lines) > 1 and spacing < 0 and line_pitch(font, spacing, settings.stroke_width) < 0:
        field = "multiline: offset_y" if settings.offset_y is not None else "text: spacing"
        raise LayoutError(f"{field} makes the distance between baselines negative")
    return metrics


def _overflows(metrics: TextMetrics, max_width: int | None, max_height: int | None) -> tuple[TextOverflow, ...]:
    found = []
    if max_width is not None and metrics.width > max_width:
        found.append(TextOverflow("width", max_width, metrics.width))
    if max_height is not None and metrics.height > max_height:
        found.append(TextOverflow("height", max_height, metrics.height))
    return tuple(found)


def _require_exact_layout() -> None:
    if "exact_layout" not in inspect.signature(measure_text).parameters:
        installed = getattr(odl_renderer, "__version__", "unknown")
        raise LayoutError(
            "exact_layout needs a newer odl-renderer: measure_text() of the installed version "
            f"({installed}) has no exact_layout option"
        )


def _path(font: ImageFont.FreeTypeFont) -> str:
    return str(font.path)  # FontManager loads fonts by a string path


def _file_version(path: str) -> FontVersion | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size, stat.st_ino


# -- small helpers ----------------------------------------------------------


def _entry_bytes(key: Hashable, metrics: TextMetrics) -> int:
    """Approximate memory of one cache entry, rounded up."""
    return _deep_size(key) + _deep_size(metrics) + 256  # dictionary slot, link and entry tuple


def _deep_size(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return 0  # shared by the whole process
    size = sys.getsizeof(value)
    if hasattr(value, "__dict__"):
        size += sys.getsizeof(value.__dict__)
    if isinstance(value, tuple):
        return size + sum(_deep_size(item) for item in value)
    if is_dataclass(value):
        return size + sum(_deep_size(getattr(value, field.name)) for field in fields(value))
    return size


def _fits(size: int, space: float | ContentSize) -> bool:
    return isinstance(space, ContentSize) or size <= _whole(space)


def _whole(pixels: float) -> int:
    """Whole pixels within ``pixels``, forgiving rounding errors.

    Layout engines may report negative space for a full container.
    """
    if not math.isfinite(pixels):
        raise LayoutError(f"Available space must be finite, got {pixels!r}")
    return max(0, math.floor(pixels + _ROUNDING_TOLERANCE))


def _line_align(element: dict[str, Any]) -> str:
    """Where the renderer puts lines that are narrower than the text. A ``multiline`` follows its anchor."""
    if element["type"] == "multiline":
        return {"m": "center", "r": "right"}.get(str(element.get("anchor") or "")[:1], "left")
    align = element.get("align")
    return align if align in ("center", "right") else "left"


def _delimiter(element: dict[str, Any]) -> str:
    """Text that separates the lines of a ``multiline``; without one it is a single line."""
    delimiter = element.get("delimiter")
    return "\n" if delimiter is None or delimiter == "" else str(delimiter)


def _integer(value: Any, default: int) -> int:
    number = coerce_number(value, default)
    return int(number) if math.isfinite(number) else default


def _pixels(value: Any, name: str, *, minimum: int = 1) -> int:
    number = coerce_number(value, math.nan)
    if not math.isfinite(number) or number < minimum:
        raise LayoutError(f"{name} must be at least {minimum} px, got {value!r}")
    return int(number)
