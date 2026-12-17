"""A readable minimum for text tokens, from the display's physical size."""

import pytest

from odl_layout import LayoutError, Scale, layout


def test_no_diagonal_keeps_token_sizes():
    scale = Scale.for_canvas(296, 128)
    assert scale.min_text == 0
    assert scale.text("xs") == 9


def test_small_dense_tag_floors_small_tokens():
    scale = Scale.for_canvas(296, 128, 2.9)  # about 111 ppi
    assert scale.min_text == 11
    assert scale.text("xs") == 11
    assert scale.text("lg") == 21  # already above the floor


def test_medium_panel_floor():
    scale = Scale.for_canvas(800, 480, 7.5)  # about 124 ppi
    assert scale.min_text == 13
    assert scale.text("xs") == 13
    assert scale.text("sm") == 16


def test_layout_applies_the_floor_to_token_text_only():
    payload = [
        {
            "type": "column",
            "children": [
                {"type": "text", "value": "a", "size": "xs"},
                {"type": "text", "value": "b", "size": 6},
            ],
        }
    ]
    elements = layout(payload, 296, 128, diagonal_in=2.9)
    assert [e["size"] for e in elements] == [11, 6]


@pytest.mark.parametrize("diagonal", [0, -1.5])
def test_non_positive_diagonal_is_an_error(diagonal):
    with pytest.raises(LayoutError, match="diagonal"):
        layout([], 296, 128, diagonal_in=diagonal)
