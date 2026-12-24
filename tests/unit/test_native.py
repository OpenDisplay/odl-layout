"""The private native module loads and Taffy returns the expected geometry."""

from __future__ import annotations

import odl_layout
from odl_layout import _native


def test_grid_splits_columns_and_aligns_rows() -> None:
    rects = _native.place_in_columns(400, 3, 8, [50, 20, 30, 10])

    assert rects == [(0, 0, 128, 50), (136, 0, 128, 20), (272, 0, 128, 30), (0, 58, 128, 10)]


def test_masonry_stacks_into_the_shortest_column() -> None:
    rects = _native.place_in_columns(400, 3, 8, [50, 20, 30, 10], masonry=True)

    assert rects == [(0, 0, 128, 50), (136, 0, 128, 20), (272, 0, 128, 30), (136, 28, 128, 10)]


def test_native_module_is_not_public() -> None:
    assert not any("native" in name for name in odl_layout.__all__)
