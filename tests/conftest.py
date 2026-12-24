"""Shared fixtures and helpers."""

from __future__ import annotations

import inspect
from typing import Any

import pytest
from odl_renderer import measure_text


def rect(w: Any = None, h: Any = None, **extra: Any) -> dict[str, Any]:
    """Fixed-size rectangle leaf (no font metrics involved)."""
    element: dict[str, Any] = {"type": "rectangle", "fill": "black", **extra}
    if w is not None:
        element["w"] = w
    if h is not None:
        element["h"] = h
    return element


def box(element: dict[str, Any]) -> tuple[int, int, int, int]:
    """(x, y, w, h) of an emitted rectangle-like element."""
    return (
        element["x_start"],
        element["y_start"],
        element["x_end"] - element["x_start"] + 1,
        element["y_end"] - element["y_start"] + 1,
    )


needs_exact_layout = pytest.mark.skipif(
    "exact_layout" not in inspect.signature(measure_text).parameters,
    reason="the installed odl-renderer has no exact_layout; needs studio_v2 or the release after 0.5.19",
)
