"""Layout report: boxes of tagged nodes, overflows and dropped items."""

import pytest

from odl_layout import Box, LayoutError, Overflow, layout, layout_report
from tests.conftest import rect


def _column(*children):
    return [{"type": "column", "children": list(children)}]


def test_boxes_for_tagged_leaves():
    report = layout_report(_column(rect(h=10, id="a"), rect(h=10, id="b")), 100, 100)
    assert report.boxes == {"a": Box(0, 0, 100, 10), "b": Box(0, 10, 100, 10)}


def test_box_for_tagged_container_is_its_outer_box():
    payload = [{"type": "column", "id": "page", "padding": 8, "children": [rect(h=10, id="a")]}]
    report = layout_report(payload, 100, 100)
    assert report.boxes["page"] == Box(0, 0, 100, 100)
    assert report.boxes["a"] == Box(8, 8, 84, 10)


def test_elements_match_layout_and_carry_no_id():
    payload = _column(rect(h=10, id="a"))
    report = layout_report(payload, 100, 100)
    assert report.elements == layout(payload, 100, 100)
    assert all("id" not in e for e in report.elements)


def test_duplicate_id_is_an_error():
    with pytest.raises(LayoutError, match="'a'"):
        layout_report(_column(rect(h=10, id="a"), rect(h=10, id="a")), 100, 100)


def test_hidden_node_is_not_reported():
    report = layout_report(_column(rect(h=10, id="a", visible=False), rect(h=10, id="b")), 100, 100)
    assert set(report.boxes) == {"b"}


def test_top_level_plain_element_passes_through_with_its_id():
    element = {"type": "rectangle", "id": "raw", "x_start": 0, "y_start": 0, "x_end": 9, "y_end": 9}
    report = layout_report([element], 100, 100)
    assert report.elements == [element]
    assert report.boxes == {}


def test_column_overflow_is_reported():
    payload = [{"type": "column", "id": "page", "children": [rect(h=40), rect(h=40)]}]
    report = layout_report(payload, 100, 50)
    assert report.overflows == [Overflow(node_id="page", container="column", needed=80, available=50)]


def test_grid_overflow_is_reported_without_id():
    payload = [{"type": "grid", "cols": 1, "children": [rect(h=40), rect(h=40)]}]
    report = layout_report(payload, 100, 50)
    assert report.overflows == [Overflow(node_id=None, container="grid", needed=80, available=50)]


def test_no_overflow_when_content_fits():
    assert layout_report(_column(rect(h=10)), 100, 100).overflows == []


@pytest.mark.parametrize("bad_id", [1, True, ["a"], {"a": 1}, ""])
def test_id_must_be_a_non_empty_string(bad_id):
    with pytest.raises(LayoutError, match="id must be a non-empty string"):
        layout_report(_column(rect(h=10, id=bad_id)), 100, 100)
