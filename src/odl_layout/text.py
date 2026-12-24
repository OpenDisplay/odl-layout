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
from functools import lru_cache
from typing import Any, Literal

import odl_renderer
from odl_renderer import FontManager, TextMetrics, line_pitch, measure_text
from odl_renderer import fonts as renderer_fonts
from odl_renderer.coordinates import coerce_number
from PIL import ImageFont

from .errors import LayoutError
from .measure import Constraints, ContentSize, MeasuredSize
from .units import coerce_bool

DEFAULT_CACHE_BYTES = 8 * 1024 * 1024

_DEFAULT_FONT = "ppb.ttf"
_DEFAULT_SIZE = 20

# A loaded font takes about 0.2 MB and fitting tries many sizes, so only a few are kept.
_LOADED_FONTS = 32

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
            lines = value.replace("\r\n", "").replace("\n", "").split(str(element.get("delimiter") or "\n"))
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
            out["offset_y"] = self.offset_y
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
    looks up each font name once, so create one per render to notice a font that was added to a directory. A
    font file that is replaced is noticed at the next measurement.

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

        Raises:
            LayoutError: If the element is invalid or the installed renderer has no ``exact_layout``.
            ValueError: If the font cannot be loaded.
        """
        settings = _Settings.of(leaf)
        available = constraints.available_width if constraints.width is None else constraints.width
        if available is ContentSize.MIN_CONTENT:
            limit: int | None = self._min_content_width(settings)
        elif isinstance(available, ContentSize):
            limit = None
        else:
            limit = _whole(available)
        metrics = self._metrics(settings.limited(limit))
        return MeasuredSize(
            max(0, metrics.width if constraints.width is None else constraints.width),
            max(0, metrics.height if constraints.height is None else constraints.height),
        )

    def fit(
        self,
        element: dict[str, Any],
        width: float | None = None,
        height: float | None = None,
        *,
        min_size: int | None = None,
    ) -> TextFit:
        """Find the largest font size, from the element's ``size`` down to ``min_size``, whose text fits.

        Text fits when all of it is visible within ``width``, ``height`` and its own ``max_width`` and
        ``max_lines``. Only text that is still too large at ``min_size`` is cut, if it has ``max_lines`` or
        ``truncate``. Without ``min_size`` the size stays as it is. A ``size`` below ``min_size`` stays too.

        The number of measurements grows with the logarithm of the size range: at most 11 for sizes up to 256.

        Args:
            element: A ``text`` or ``multiline`` element with its ``size`` in pixels.
            width: Available width in pixels, or ``None`` for no limit.
            height: Available height in pixels, or ``None`` for no limit.
            min_size: Smallest readable font size in pixels.

        Raises:
            LayoutError: If a value is invalid or the installed renderer has no ``exact_layout``.
            ValueError: If the font cannot be loaded.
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
            # A larger size never needs less room, so binary-search the largest one that fits.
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

    def _metrics(self, settings: _Settings) -> TextMetrics:
        path, version = self._font_file(settings.font)
        key = (path, version, settings)
        metrics = self._cache.get(key)
        if metrics is None:
            metrics = _measure(settings, _load_font(path, version, settings.size))
            self._cache.put(key, metrics)
        return metrics

    def _font_file(self, name: str) -> tuple[str, FontVersion]:
        """Return the file the renderer uses for a font name, and what identifies its content."""
        path = self._font_paths.get(name)
        version = None if path is None else _file_version(path)
        if path is None or version is None:
            _require_exact_layout()
            path = os.fspath(FontManager(self._font_dirs).get_font(name, _DEFAULT_SIZE).path)
            version = _file_version(path)
            if version is None:
                raise LayoutError(f"Font file not found: {path}")
            self._font_paths[name] = path
        _forget_replaced_font(path, version)
        return path, version


def _measure(settings: _Settings, font: ImageFont.FreeTypeFont) -> TextMetrics:
    spacing = settings.spacing
    if settings.offset_y is not None:
        spacing = settings.offset_y - line_pitch(font, 0, settings.stroke_width)
    return measure_text(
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


# -- fonts ------------------------------------------------------------------

# The version of each font file that the renderer's own cache was last known to hold.
_renderer_versions: dict[str, FontVersion] = {}
_renderer_versions_lock = threading.Lock()


def _file_version(path: str) -> FontVersion | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size, stat.st_ino


@lru_cache(maxsize=_LOADED_FONTS)
def _load_font(path: str, version: FontVersion, size: int) -> ImageFont.FreeTypeFont:
    """Load a font for measuring.

    Not through ``FontManager``, which keeps every size for good: fitting would leave tens of
    megabytes of fonts that are never drawn.
    """
    return ImageFont.truetype(path, size)


def _forget_replaced_font(path: str, version: FontVersion) -> None:
    """Make the renderer load a font file again when it changed.

    The renderer keeps loaded fonts by path only. Without this it would draw a replaced file with the old
    glyphs until the process ends, while the text is measured with the new ones.
    """
    if _renderer_versions.get(path) == version:
        return
    with _renderer_versions_lock:
        loaded = getattr(renderer_fonts, "_truetype_cache", {})
        for key in [key for key in list(loaded) if key[0] == path]:
            loaded.pop(key, None)
        _renderer_versions[path] = version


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


def _whole(pixels: float) -> int:
    """Whole pixels within ``pixels``; layout engines may report negative space for a full container."""
    if not math.isfinite(pixels):
        raise LayoutError(f"Available space must be finite, got {pixels!r}")
    return max(0, math.floor(pixels))


def _integer(value: Any, default: int) -> int:
    number = coerce_number(value, default)
    return int(number) if math.isfinite(number) else default


def _pixels(value: Any, name: str, *, minimum: int = 1) -> int:
    number = coerce_number(value, math.nan)
    if not math.isfinite(number) or number < minimum:
        raise LayoutError(f"{name} must be at least {minimum} px, got {value!r}")
    return int(number)
