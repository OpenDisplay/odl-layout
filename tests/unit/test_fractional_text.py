"""The same text must wrap at the width of the pixels a grid actually assigns it."""

from functools import lru_cache

import pytest

from odl_layout import TextMeasurer, resolve_layout
from tests.conftest import needs_exact_layout


@needs_exact_layout
@pytest.mark.parametrize(("left", "loss"), [(0, 0), (0.49, 0), (0.5, 1), (0.501, 1)])
@pytest.mark.parametrize("shortfall", [0.5, 0.01])
def test_grid_wraps_at_the_difference_of_rounded_edges(left, loss, shortfall):
    text = {"type": "text", "id": "label", "value": "Hello world", "size": 20}
    measurer = TextMeasurer()
    line = measurer.fit(text).metrics
    expected = measurer.fit(text, line.width - loss).metrics
    assert len(expected.lines) == 1 + loss

    @lru_cache
    def measure_text(constraints):
        return measurer.measure(text, constraints)

    tree = {
        "id": "root",
        "type": "box",
        "display": "grid",
        "columns": 2,
        "padding": [0, 0, 0, left],
        "children": [text],
    }
    result = resolve_layout(
        tree,
        2 * (line.width - shortfall) + left,
        line.height,
        measure=lambda node, constraints: measure_text(constraints),
    )
    box = result.boxes["label"]
    assert box.w == line.width - loss
    assert box.h == expected.height
    assert [o.excess for o in result.overflows] == ([expected.height - line.height] if loss else [])
