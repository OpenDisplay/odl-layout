"""Fixed grids: equal cells, row spans and items that find no room."""

import pytest

from odl_layout import Box, LayoutError, layout_report
from tests.conftest import rect


def _grid(children, **extra):
    return [{"type": "grid", "cols": 4, "rows": 2, "children": children, **extra}]


def _tile(name, **extra):
    return rect(id=name, **extra)


def test_cells_are_equal_and_spans_cover_blocks():
    report = layout_report(
        _grid([_tile("a", span=2, row_span=2), _tile("b"), _tile("c"), _tile("d", span=2)]), 400, 200
    )
    assert report.boxes == {
        "a": Box(0, 0, 200, 200),
        "b": Box(200, 0, 100, 100),
        "c": Box(300, 0, 100, 100),
        "d": Box(200, 100, 200, 100),
    }
    assert report.dropped == []


def test_gap_is_inside_spanned_blocks():
    report = layout_report(_grid([_tile("a", span=2, row_span=2), _tile("b")], gap=10), 430, 210)
    # Two 100px cells plus one 10px gap, each way.
    assert report.boxes["a"] == Box(0, 0, 210, 210)
    assert report.boxes["b"] == Box(220, 0, 100, 100)


def test_item_without_room_is_dropped_and_later_small_item_still_fits():
    children = [_tile("a", span=4), _tile("b", span=3), _tile("big", span=2, row_span=2), _tile("c")]
    report = layout_report(_grid(children), 400, 200)
    assert report.dropped == ["big"]
    assert report.boxes["c"] == Box(300, 100, 100, 100)
    assert "big" not in report.boxes


def test_spans_larger_than_the_grid_are_clamped():
    report = layout_report(_grid([_tile("a", span=9, row_span=9), _tile("b")]), 400, 200)
    assert report.boxes["a"] == Box(0, 0, 400, 200)
    assert report.dropped == ["b"]


def test_row_span_without_rows_is_an_error():
    payload = [{"type": "grid", "cols": 2, "children": [_tile("a", row_span=2)]}]
    with pytest.raises(LayoutError, match="row_span needs a grid with rows"):
        layout_report(payload, 100, 100)


def test_rows_below_one_is_an_error():
    with pytest.raises(LayoutError, match="rows"):
        layout_report([{"type": "grid", "cols": 2, "rows": 0, "children": [_tile("a")]}], 100, 100)


def test_emitted_elements_carry_no_row_span():
    report = layout_report(_grid([_tile("a", row_span=2)]), 400, 200)
    assert all("row_span" not in e for e in report.elements)


def test_fixed_grid_takes_the_space_its_siblings_leave():
    payload = [{"type": "column", "children": [rect(h=40), *_grid([_tile("a")])]}]
    report = layout_report(payload, 400, 200)
    assert report.boxes["a"] == Box(0, 40, 100, 80)
    assert report.overflows == []


def test_fixed_grid_without_room_drops_its_children():
    payload = [{"type": "column", "children": _grid([_tile("a"), _tile("b")], h=0)}]
    report = layout_report(payload, 400, 200)
    assert report.dropped == ["a", "b"]
    assert report.boxes == {}
    assert report.elements == []


def test_dropping_a_child_without_id_is_logged(caplog):
    report = layout_report(_grid([_tile("a", span=4, row_span=2), rect()]), 400, 200)
    assert report.dropped == []
    assert "grid has no free cells" in caplog.text


def test_dropped_ids_are_checked_for_duplicates():
    children = [_tile("a", span=4, row_span=2), _tile("b"), _tile("b")]
    with pytest.raises(LayoutError, match="'b'"):
        layout_report(_grid(children), 400, 200)
