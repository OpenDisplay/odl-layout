"""Which frames ``layout_report()`` calls too small, and that it stays silent about the others."""

import asyncio

import pytest
from odl_renderer import generate_image

from odl_layout import FrameOverflow, Overflow, OverflowCode, layout, layout_report
from tests.conftest import needs_exact_layout, rect

LONG_WORD = "W" * 30
SENTENCE = "word " * 30


def text(value="Hi", **extra):
    return {"type": "text", "id": "text", "value": value, "size": 20, **extra}


def container(kind, *children, **extra):
    return {"type": kind, "id": kind, ("items" if kind == "list" else "children"): list(children), **extra}


def found(payload, width=100, height=100):
    """(node id, code, axis, available, required) of every entry."""
    report = layout_report([payload], width, height)
    return [(o.node_id, o.code, o.axis, o.available, o.required) for o in report.frame_overflows]


def test_an_entry_has_all_values():
    payload = {"type": "column", "id": "page", "padding": 10, "children": [rect(h=70), rect(h=40)]}
    (entry,) = layout_report([payload], 100, 100).frame_overflows
    assert entry == FrameOverflow("page", "column", OverflowCode.CHILDREN, "height", available=80, required=110)
    assert (entry.code, entry.excess) == ("children", 30)


def test_a_node_without_id_is_reported_by_its_type():
    payload = {"type": "row", "children": [rect(w=80, h=9), rect(w=80, h=9)]}
    (entry,) = layout_report([payload], 100, 100).frame_overflows
    assert (entry.node_id, entry.node_type, entry.axis) == (None, "row", "width")


@pytest.mark.parametrize(
    ("kind", "child", "axis"),
    [
        ("row", rect(w=120, h=10), "width"),
        ("row", rect(w=10, h=120), "height"),
        ("column", rect(w=10, h=120), "height"),
        ("column", rect(w=120, h=10), "width"),
        ("grid", rect(h=120), "height"),
    ],
)
def test_children_too_large_along_either_axis(kind, child, axis):
    assert found(container(kind, child)) == [(kind, "children", axis, 100, 120)]


def test_gaps_count_as_required_space():
    children = [rect(w=48, h=9), rect(w=48, h=9)]
    assert found(container("row", *children, gap=10)) == [("row", "children", "width", 100, 106)]


def test_a_stack_limits_its_children_so_their_content_is_reported():
    inner = {"type": "column", "id": "inner", "children": [rect(h=150)]}
    assert found(container("stack", inner)) == [("inner", "children", "height", 100, 150)]
    assert found(container("stack", {**inner, "w": 130, "h": 130})) == [("inner", "children", "height", 100, 150)]


def test_content_of_a_grid_cell():
    tall = {"type": "column", "id": "tall", "children": [rect(h=70)]}
    payload = container("grid", tall, rect(), cols=1, rows=2)
    assert found(payload) == [("tall", "children", "height", 50, 70)]


@pytest.mark.parametrize("kind", ["column", "row", "stack", "grid", "list"])
def test_a_word_wider_than_its_box(kind):
    entries = found(container(kind, text(LONG_WORD)))
    assert [entry[:4] for entry in entries] == [("text", "content", "width", 100)]
    assert entries[0][4] > 100


@pytest.mark.parametrize("kind", ["row", "stack"])
def test_text_higher_than_its_box(kind):
    entries = found(container(kind, text(SENTENCE, w="100%")))
    assert [entry[:4] for entry in entries] == [("text", "content", "height", 100)]


def test_text_higher_than_the_height_it_was_given():
    entries = found(container("column", text(SENTENCE, h=30)))
    assert [entry[:4] for entry in entries] == [("text", "content", "height", 30)]


@pytest.mark.parametrize(
    "leaf",
    [
        {"type": "icon", "value": "home", "size": 40},
        {"type": "icon_sequence", "icons": ["home", "home"], "size": 40, "direction": "down"},
        {"type": "qrcode", "data": "https://example.org"},
        {"type": "polygon", "points": [[0, 0], [30, 30], [0, 30]]},
        {"type": "multiline", "value": "a;b", "delimiter": ";", "offset_y": 20, "size": 20},
    ],
    ids=lambda leaf: leaf["type"],
)
def test_other_leaves_that_keep_their_size(leaf):
    entries = found(container("column", {**leaf, "id": "leaf", "h": 20}))
    assert [entry[:4] for entry in entries] == [("leaf", "content", "height", 20)]


@pytest.mark.parametrize("kind", ["rectangle", "ellipse", "progress_bar", "plot", "circle", "arc", "dlimg"])
def test_leaves_that_are_drawn_to_fit_their_box(kind):
    leaf = {"type": kind, "h": 5, "radius": 40, "xsize": 200, "ysize": 200}
    assert found(container("column", leaf)) == []


# -- no false reports -----------------------------------------------------


def test_text_that_wraps_to_fit():
    assert found(container("column", text("word " * 3))) == []
    assert found(container("row", text("word " * 3), text("word " * 3, id="other")), width=150) == []


@pytest.mark.parametrize(
    ("value", "limit"),
    [(SENTENCE, {"clamp": 1}), (SENTENCE, {"truncate": True}), (LONG_WORD, {"truncate": True})],
)
def test_shortened_text_counts_as_it_is_drawn(value, limit):
    assert found(container("column", text(value, **limit)), height=40) == []


@pytest.mark.parametrize("extra", [{}, {"truncate": True}])
def test_text_that_the_renderer_fitted_at_any_width(extra):
    """Without FriBidi, the renderer wraps and shortens a little too late."""
    value = "The quick brown fox jumps over the lazy dog again"
    for width in range(80, 300, 3):
        assert found(container("column", text(value, size=10, **extra)), width, 400) == []


def test_clamp_does_not_shorten_a_long_word():
    assert [entry[:4] for entry in found(container("column", text(LONG_WORD, clamp=1)))] == [
        ("text", "content", "width", 100)
    ]


def ink_bottom(element):
    """Return the number of rows down to the last one with ink."""
    image = asyncio.run(generate_image(400, 300, [element])).convert("L")
    return max(y + 1 for y in range(300) if min(image.crop((0, y, 400, y + 1)).tobytes()) < 128)


@pytest.mark.parametrize(
    "extra",
    [{}, {"stroke_width": 2, "stroke_fill": "black"}, pytest.param({"exact_layout": True}, marks=needs_exact_layout)],
)
@pytest.mark.parametrize("value", ["Wed", "21,5 gj", "one\ntwo\nthree", "gjp\n..."])
@pytest.mark.parametrize("size", [10, 20, 33])
def test_text_is_too_high_only_when_its_ink_leaves_the_box(size, value, extra):
    """The font leaves room below the letters. A box may be lower than that and nothing is lost."""
    element = text(value, size=size, **extra)
    (placed,) = layout([container("column", element)], 400, 300)
    ink = ink_bottom(placed)
    assert found(container("column", {**element, "h": ink + 1}), 400, 300) == []
    entries = found(container("column", {**element, "h": ink - 2}), 400, 300)
    assert [entry[:4] for entry in entries] == [("text", "content", "height", ink - 2)]
    assert abs(entries[0][4] - ink) <= 1


def test_multiline_is_too_high_only_when_its_ink_leaves_the_box():
    element = {"type": "multiline", "id": "text", "value": "a;b", "delimiter": ";", "offset_y": 20, "size": 20}
    (placed,) = layout([container("column", element)], 400, 300)
    ink = ink_bottom(placed)
    assert found(container("column", {**element, "h": ink + 1}), 400, 300) == []
    assert found(container("column", {**element, "h": ink - 2}), 400, 300) != []


@pytest.mark.parametrize("extra", [{}, pytest.param({"exact_layout": True}, marks=needs_exact_layout)])
@pytest.mark.parametrize("value", ["-", "--", "..."])
def test_the_ink_of_a_placeholder(value, extra):
    """The font reports these as reaching down to the baseline or further."""
    element = text(value, size=40, **extra)
    (placed,) = layout([container("column", element)], 400, 300)
    ink = ink_bottom(placed)
    assert found(container("column", {**element, "h": ink}), 400, 300) == []
    assert found(container("column", {**element, "h": ink - 1}), 400, 300) == [
        ("text", "content", "height", ink - 1, ink)
    ]


@pytest.mark.parametrize("kind", ["column", "row", "stack", "grid"])
def test_the_room_below_the_last_letters_is_not_needed(kind):
    ink = ink_bottom(layout([container("column", text("21.5"))], 400, 300)[0])
    inner = {"type": "column", "children": [text("21.5")]}
    for child in (text("21.5"), {"type": "row", "children": [inner]}):
        assert found(container(kind, child, h=ink), 400, 300) == []
        (entry,) = found(container(kind, child, h=ink - 1), 400, 300)
        assert entry[2:] == ("height", ink - 1, ink)


def test_a_padding_larger_than_the_container():
    entries = found(container("column", text("a"), padding=20), 10, 10)
    assert [entry[:4] for entry in entries] == [
        ("column", "children", "height", 0),
        ("text", "content", "width", 0),
    ]


def test_the_background_of_a_child_counts():
    tile = {"type": "column", "background": "red", "children": [text("21.5")]}
    ink = ink_bottom(layout([container("column", text("21.5"))], 400, 300)[0])
    assert found(container("column", tile, h=ink), 400, 300)[0][:4] == ("column", "children", "height", ink)


@pytest.mark.parametrize("last", [{"type": "spacer"}, {"type": "spacer", "h": 9}, rect(h=0), text(" ")])
def test_a_last_child_that_draws_nothing_needs_no_room(last):
    assert found(container("column", rect(h=100), last, gap=6)) == []


def test_text_with_a_stroke_that_does_not_fit_is_not_taken_for_fitted_text():
    element = text("il 21,5 Wäsche (j) (j) ... °C", size=8, font="rbm.ttf", stroke_width=4, stroke_fill="black")
    seen = 0
    for width in range(40, 90):
        report = layout_report([container("stack", element, x=50, w=width, h=200)], 400, 300)
        image = asyncio.run(generate_image(400, 300, report.elements)).convert("L")
        right = image.point(lambda pixel: 255 if pixel < 128 else 0).getbbox()[2] - 50
        excess = [entry.excess for entry in report.frame_overflows if entry.axis == "width"]
        assert excess == ([right - width] if right > width else [])
        seen += bool(excess)
    assert seen


COLORED = {"parse_colors": True, "value": "[red]21.5[/red]", "size": 33}


def ink_right_and_bottom(elements):
    """Return the last column and row of ink, counted from 1."""
    image = asyncio.run(generate_image(400, 300, elements, accent_color="red")).convert("L")
    return image.point(lambda pixel: 255 if pixel < 200 else 0).getbbox()[2:]


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"value": "[red]Tjg[/red]. [black]x[/black]\n\n[red]ab[/red]"},
        {"value": "[red]a[/red]\nb", "spacing": 20},
        {"stroke_width": 3, "stroke_fill": "black"},
        {"type": "multiline", "value": "[red]a[/red];;Tj[red]g[/red]", "delimiter": ";", "offset_y": 30},
    ],
)
def test_colored_text_counts_by_the_ink_of_its_parts(extra):
    element = {**text(), **COLORED, **extra}
    (placed,) = layout([container("stack", element)], 400, 300)
    right, bottom = ink_right_and_bottom([placed])
    assert found(container("stack", element, w=right, h=bottom), 400, 300) == []
    assert found(container("stack", element, w=right - 1, h=bottom - 1), 400, 300) == [
        ("text", "content", "width", right - 1, right),
        ("text", "content", "height", bottom - 1, bottom),
    ]


@pytest.mark.parametrize("exact", [False, pytest.param(True, marks=needs_exact_layout)])
@pytest.mark.parametrize("value", ["21.5", "[red]21.5[/red]"])
@pytest.mark.parametrize("colors", ["False", "0", "off", "true", "", 0, None, False, True])
def test_the_renderer_decides_whether_text_has_colors(colors, value, exact):
    """Without ``exact_layout`` it takes any text that is not empty for yes, also ``"False"``."""
    extra = {"parse_colors": colors, "value": value, "size": 33} | ({"exact_layout": True} if exact else {})
    payload = container("stack", text(**extra), w=40, h=20)
    right, bottom = ink_right_and_bottom(layout([payload], 400, 300))
    assert found(payload, 400, 300) == [
        ("text", "content", "width", 40, right),
        ("text", "content", "height", 20, bottom),
    ]


@pytest.mark.parametrize("plain", [True, False])
def test_lines_below_the_edge(plain):
    """The space for the lines is measured alike, with colors or without."""
    values = [f"Line {i}" if plain else f"[red]Line {i}[/red]" for i in range(5)]
    lines = [text(value, id=None, parse_colors=not plain) for value in values]
    payload = container("column", *lines, h=50)
    _, bottom = ink_right_and_bottom(layout([payload], 200, 300))
    assert bottom > 100
    assert found(payload, 200, 300) == [("column", "children", "height", 50, bottom)]


@needs_exact_layout
def test_colored_text_with_exact_layout_counts_without_its_tags():
    plain = text("21.5", size=33, exact_layout=True)
    colored = {**plain, **COLORED}
    assert found(container("stack", colored, h=20)) == found(container("stack", plain, h=20)) != []


@pytest.mark.parametrize(
    "element",
    [
        {"type": "icon", "value": "home", "size": 48},
        {"type": "icon", "value": "mdi:minus", "size": 48},
        {"type": "icon_sequence", "icons": ["home", "minus"], "size": 48, "direction": "right"},
        {"type": "icon_sequence", "icons": ["home", "minus"], "size": 48, "direction": "down"},
    ],
    ids=["home", "minus", "right", "down"],
)
def test_icons_count_by_their_ink(element):
    (placed,) = layout([container("stack", element, w=200, h=200)], 400, 300)
    image = asyncio.run(generate_image(400, 300, [placed])).convert("L")
    x0, y0, x1, y1 = image.point(lambda pixel: 255 if pixel < 128 else 0).getbbox()
    # An icon lies in the middle of its box, a sequence starts at its corner.
    ink = (x1 - x0, y1 - y0) if element["type"] == "icon" else (x1, y1)
    leaf = {**element, "id": "icon", "align_self": "stretch"}
    assert found(container("stack", leaf, w=ink[0], h=ink[1]), 400, 300) == []
    assert found(container("stack", leaf, w=ink[0] - 1, h=ink[1] - 2), 400, 300) == [
        ("icon", "content", "width", ink[0] - 1, ink[0]),
        ("icon", "content", "height", ink[1] - 2, ink[1]),
    ]


@pytest.mark.parametrize("name", ["custom:thing", "no-such-icon"])
def test_an_icon_that_only_the_caller_knows_is_unknown(name):
    assert found(container("stack", {"type": "icon", "value": name, "size": 90}, w=20, h=20)) == []


@pytest.mark.parametrize(
    ("icon", "size"),
    [
        ({"type": "icon", "value": "custom:thing"}, 30),
        ({"type": "icon_sequence", "icons": ["home", "custom:thing"]}, 30),
    ],
)
def test_an_unknown_icon_beyond_the_edge_is_lost_for_sure(icon, size):
    """How far it reaches is unknown, so only its first pixel is required."""
    payload = container("column", rect(h=100), {**icon, "size": size})
    assert found(payload) == [("column", "children", "height", 100, 101)]
    assert found(container("column", rect(h=99), {**icon, "size": size})) == []
    assert found(container("column", rect(h=100), {"type": "icon", "value": "no-such-icon"})) == []


@pytest.mark.parametrize("direction", ["left", "up"])
def test_a_reversed_icon_sequence(direction):
    icons = {"type": "icon_sequence", "id": "icons", "icons": ["home"] * 3, "size": 40, "direction": direction}
    axis, other = ("width", {"h": 40}) if direction == "left" else ("height", {"w": 40})
    (entry,) = found(container("stack", {**icons, "align_self": "stretch"}, **{axis[0]: 100}, **other), 400, 300)
    assert entry[:4] == ("icons", "content", axis, 100)


def test_circle_counts_only_its_ink_and_includes_the_last_pixel():
    circle = {"type": "circle", "id": "c", "w": 100, "h": 10}
    # The horizontal ink ends at x=55, well within the parent. The bottom pixel is at y=10.
    assert found(container("column", circle), width=80) == [("c", "content", "height", 10, 11)]
    assert found(container("column", {**circle, "w": 80, "h": 80}), width=80) == [
        ("c", "content", "width", 80, 81),
        ("c", "content", "height", 80, 81),
    ]


@pytest.mark.parametrize("style", [{}, {"fill": "black"}, {"width": "2"}])
def test_arc_counts_only_the_quadrant_drawn(style):
    arc = {"type": "arc", "id": "a", "w": 80, "h": 80, "start_angle": 180, "end_angle": 270, **style}
    assert found(container("column", arc), width=50, height=50) == []
    assert found(container("column", {**arc, "start_angle": 0, "end_angle": 90})) == [
        ("a", "content", "width", 80, 81),
        ("a", "content", "height", 80, 81),
    ]


def test_large_full_arc_needs_no_mask():
    arc = {"type": "arc", "id": "a", "w": 2000, "h": 2000, "start_angle": 0, "end_angle": 360}
    assert found(container("column", arc), width=2000, height=2000) == [
        ("a", "content", "width", 2000, 2001),
        ("a", "content", "height", 2000, 2001),
    ]


@pytest.mark.parametrize("vertical", [True, False])
def test_coincident_endpoints_draw_one_pixel(vertical):
    line = {"type": "line", "width": 10, "vertical": vertical, "w": 2 if vertical else 1, "h": 1 if vertical else 2}
    assert found(container("column", line)) == []
    assert found(container("column", rect(h=100), line)) == [
        ("column", "children", "height", 100, 101 if vertical else 102)
    ]
    assert found(container("column", rect(h=100), {**line, "dashed": True, "dash_length": 0})) == []


def test_a_line_thicker_than_its_box():
    line = {"type": "line", "id": "line", "width": 20}
    assert found(container("column", {**line, "h": 5})) == [("line", "content", "height", 5, 20)]
    assert found(container("row", {**line, "vertical": True, "w": 5, "h": 50})) == [("line", "content", "width", 5, 20)]
    assert found(container("column", {**line, "h": 20})) == []


def test_a_very_large_text_is_measured_without_drawing_it():
    entries = found(container("stack", text("W" * 9000, size=90)))
    assert [entry[:4] for entry in entries] == [("text", "content", "width", 100)]


def test_text_without_ink_is_never_too_high():
    assert found(container("column", text("", h=1), text("  ", h=1, id="blank"))) == []


def drawn_lines(element):
    """Count the bands of ink, one per line."""
    image = asyncio.run(generate_image(200, 400, [element])).convert("L")
    rows = [min(image.crop((0, y, 200, y + 1)).tobytes()) < 128 for y in range(400)]
    return sum(ink and not above for ink, above in zip(rows, [False, *rows]))


def test_max_lines_alone_shortens_nothing_in_a_container():
    """The renderer applies ``max_lines`` only when it wraps itself. It gets lines that are wrapped already."""
    payload = container("column", text(SENTENCE, max_lines=2))
    (element,) = layout([payload], 200, 60)
    assert drawn_lines(element) == element["value"].count("\n") + 1 > 2
    assert [entry[:4] for entry in found(payload, 200, 60)] == [("column", "children", "height", 60)]


@needs_exact_layout
def test_max_lines_counts_where_the_renderer_applies_it():
    payload = container("column", text(SENTENCE, max_lines=2, exact_layout=True))
    (element,) = layout([payload], 200, 60)
    assert drawn_lines(element) == 2
    assert found(payload, 200, 60) == []


@pytest.mark.parametrize("width", range(90, 111))
@pytest.mark.parametrize("count", [3, 7])
def test_no_entry_because_of_rounding(width, count):
    share = f"{100 / count}%"
    for payload in (
        container("row", *[rect(w=share) for _ in range(count)]),
        container("row", *[rect(grow=1) for _ in range(count)], gap=3),
        container("column", *[rect(h=share) for _ in range(count)]),
        container("grid", *[rect() for _ in range(count)], cols=count, rows=2, gap=1),
        container("stack", *[text("Hi", id=str(i), align_self="center") for i in range(count)]),
    ):
        assert found(payload, width, width) == []


def test_nodes_that_were_left_out():
    cells = [text(LONG_WORD, id=str(i), truncate=True) for i in range(3)]
    report = layout_report([container("grid", *cells, cols=1, rows=2)], 100, 100)
    assert (report.dropped, report.frame_overflows) == (["2"], [])
    items = [rect(h=40, id=str(i)) for i in range(9)]
    assert found(container("list", *items)) == []
    assert found(container("column", rect(h=900, visible=False))) == []


def test_an_absolute_child_may_be_placed_over_the_edge():
    assert found(container("stack", rect(w=50, h=50, position="absolute", x=80, y=-10))) == []


@pytest.mark.parametrize(
    "element",
    [
        {"type": "multiline", "value": "a;b", "delimiter": ";", "offset_y": "inf", "w": 20, "h": 20},
        {"type": "multiline", "value": "a;b", "delimiter": ";", "offset_y": 9, "stroke_width": "inf", "w": 9, "h": 9},
        {"type": "icon", "value": "home", "size": 20, "stroke_width": "inf", "w": 9, "h": 9},
        {"type": "icon", "value": None, "w": 9, "h": 9},
        {"type": "line", "width": "inf", "w": 9, "h": 9},
        {"type": "polygon", "points": [], "w": 9, "h": 9},
    ],
)
def test_the_report_never_fails_where_the_layout_works(element):
    payload = [container("stack", element)]
    assert layout_report(payload, 100, 100).elements == layout(payload, 100, 100)
    assert found(payload[0]) == []


def test_an_element_that_cannot_be_measured_changes_nothing():
    payload = container("stack", {"type": "multiline", "w": 10, "h": 10})
    assert layout_report([payload], 100, 100).elements == layout([payload], 100, 100)
    assert found(payload) == []


# -- existing users -------------------------------------------------------


def test_overflows_keeps_its_entries_and_says_its_axis():
    payload = container("column", container("row", rect(w=80, h=9), rect(w=80, h=9)), text(LONG_WORD), rect(h=100))
    report = layout_report([payload], 100, 100)
    assert [(o.container, o.axis) for o in report.overflows] == [("column", "height"), ("row", "width")]
    assert report.overflows[1] == Overflow("row", "row", needed=160, available=100)
    entries = [(o.node_id, o.axis) for o in report.frame_overflows]
    assert entries == [("column", "height"), ("row", "width"), ("text", "width")]


def test_layout_does_not_look_for_what_does_not_fit(monkeypatch):
    monkeypatch.setattr("odl_layout.adapters.Leaves.drawn_box", lambda *args: pytest.fail("measured for the report"))
    layout([container("column", text(LONG_WORD))], 100, 100)
