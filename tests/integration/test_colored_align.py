"""Text with ``parse_colors`` is aligned like the same text without colors."""

import asyncio

import pytest
from odl_renderer import generate_image

from odl_layout import layout, layout_report
from tests.conftest import needs_exact_layout

LEFT, TOP, WIDTH, HEIGHT = 80, 20, 300, 200
VALUES = {
    "one line": ("Hello 21.5", "[red]Hello[/red] 21.5"),
    "widest first": ("Hello world\nab", "[red]Hello[/red] world\n[red]ab[/red]"),
    "widest last": ("ab\nTjg.\nHello world", "ab\n[red]Tjg.[/red]\nHello [red]world[/red]"),
}
STYLES = [{}, {"spacing": 15}, {"stroke_width": 3, "stroke_fill": "black", "spacing": 15}, {"truncate": True}]


def draw(elements):
    image = asyncio.run(generate_image(400, 300, elements, accent_color="red")).convert("L")
    return image.point(lambda pixel: 255 if pixel < 200 else 0)


def in_column(value, **extra):
    child = {"type": "text", "id": "text", "value": value, "size": 30, "color": "black", **extra}
    return [{"type": "column", "x": LEFT, "y": TOP, "w": WIDTH, "h": HEIGHT, "children": [child]}]


def rows_of_ink(image, count):
    """Return the left and right edge of every line of text, found by the empty rows between the lines."""
    width, height = image.size
    rows = [image.crop((0, y, width, y + 1)).getbbox() for y in range(height)]
    lines, current = [], []
    for row in [*rows, None]:
        if row:
            current.append(row)
        elif current:
            lines.append((min(r[0] for r in current), max(r[2] for r in current)))
            current = []
    assert len(lines) == count
    return lines


@pytest.mark.parametrize("style", STYLES, ids=str)
@pytest.mark.parametrize("align", ["left", "center", "right"])
@pytest.mark.parametrize("name", VALUES)
def test_lines_stand_where_they_stand_without_colors(name, align, style):
    plain, colored = VALUES[name]
    count = plain.count("\n") + 1
    expected = rows_of_ink(draw(layout(in_column(plain, align=align, **style), 400, 300)), count)
    # The renderer rounds the place of every line and part to a pixel. Without colors it does so for each letter.
    for value in (plain, colored):
        image = draw(layout(in_column(value, align=align, parse_colors=True, **style), 400, 300))
        for (left, right), (expected_left, expected_right) in zip(rows_of_ink(image, count), expected, strict=True):
            assert abs(left - expected_left) <= 1
            assert abs(right - expected_right) <= 1
        assert image.getbbox()[0] == min(left for left, _ in expected)


@pytest.mark.parametrize("align", ["center", "right"])
def test_a_colored_line_moves_but_keeps_its_pixels(align):
    left, moved = (
        draw(layout(in_column(VALUES["one line"][1], align=value, parse_colors=True), 400, 300))
        for value in ("left", align)
    )
    left_ink, moved_ink = left.getbbox(), moved.getbbox()
    assert moved_ink[0] > left_ink[0]
    assert moved_ink[1::2] == left_ink[1::2]
    assert moved.crop(moved_ink).tobytes() == left.crop(left_ink).tobytes()


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_colored_text_wider_than_its_frame_starts_at_the_left_edge(align):
    """It is not wrapped, so it hangs out at the right, whatever its alignment."""
    text = "[red]A line[/red] that is far too long for this narrow column"
    payload = in_column(text, align=align, parse_colors=True)
    payload[0]["w"] = 120
    assert LEFT <= draw(layout(payload, 400, 300)).getbbox()[0] <= LEFT + 3


@pytest.mark.parametrize("align", ["Center", "RIGHT", "middle", "end"])
def test_other_spellings_stand_where_they_stand_without_colors(align):
    plain, colored = VALUES["one line"]
    expected = draw(layout(in_column(plain, align=align), 400, 300)).getbbox()
    found = draw(layout(in_column(colored, align=align, parse_colors=True), 400, 300)).getbbox()
    assert found[0] == expected[0] and abs(found[2] - expected[2]) <= 1


@needs_exact_layout
@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("style", STYLES, ids=str)
@pytest.mark.parametrize("align", ["left", "center", "right"])
@pytest.mark.parametrize("name", VALUES)
def test_exact_layout_gives_the_same_pixels(name, align, style, wrapped):
    plain, colored = (" ".join([value] * (3 if wrapped else 1)) for value in VALUES[name])
    settings = {**style, "exact_layout": True, "align": align}
    expected = draw(layout(in_column(plain, **settings), 400, 300))
    assert draw(layout(in_column(colored, parse_colors=True, **settings), 400, 300)).tobytes() == expected.tobytes()


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_multiline_ignores_the_alignment_with_colors_too(align):
    settings = {"type": "multiline", "delimiter": "|", "offset_y": 40, "align": align}
    expected = draw(layout(in_column("Hello world|ab", **settings), 400, 300))
    found = draw(layout(in_column("[red]Hello[/red] world|ab", parse_colors=True, **settings), 400, 300))
    for line, other in zip(rows_of_ink(found, 2), rows_of_ink(expected, 2), strict=True):
        assert line[0] == other[0] and abs(line[1] - other[1]) <= 1


@pytest.mark.parametrize("width", ["auto", 90, 131, 160])
@pytest.mark.parametrize("size", [17, 22, 27])
@pytest.mark.parametrize("name", VALUES)
@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_the_report_knows_where_aligned_colored_text_ends(align, name, size, width):
    text = {"type": "text", "id": "text", "value": VALUES[name][1], "size": size, "parse_colors": True, "align": align}
    row = {"type": "row", "x": LEFT, "y": TOP, "w": width, "h": HEIGHT, "children": [text]}
    report = layout_report([row], 400, 300)
    excess = draw(report.elements).getbbox()[2] - report.boxes["text"].x1
    found = [entry.excess for entry in report.frame_overflows if entry.code == "content" and entry.axis == "width"]
    assert found == ([excess] if excess > 0 else [])
