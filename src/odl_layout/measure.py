"""What a layout engine asks of a leaf: its size under given constraints."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

from .errors import LayoutError


class ContentSize(Enum):
    """Available space that depends on the content instead of a pixel limit."""

    MIN_CONTENT = "min-content"
    """As small as the content gets without cutting it, e.g. the longest word of a text."""
    MAX_CONTENT = "max-content"
    """As large as the content wants to be, e.g. a text without wrapping."""


@dataclass(frozen=True)
class Constraints:
    """Known size of a leaf and the space available to it, in pixels.

    A known size or available space of 0 is a real size. ``None`` means that the size is not known.
    """

    available_width: float | ContentSize = ContentSize.MAX_CONTENT
    available_height: float | ContentSize = ContentSize.MAX_CONTENT
    width: float | None = None
    height: float | None = None

    def __post_init__(self) -> None:
        for name in ("available_width", "available_height", "width", "height"):
            value = getattr(self, name)
            if isinstance(value, (int, float)) and not math.isfinite(value):
                raise LayoutError(f"{name} must be finite, got {value!r}")


@dataclass(frozen=True)
class MeasuredSize:
    """Size of a leaf in pixels, finite and never negative."""

    width: float
    height: float


MeasureLeaf = Callable[[dict[str, Any], Constraints], MeasuredSize]
"""``measure(leaf, constraints)``: synchronous, and may be called again with other constraints."""
