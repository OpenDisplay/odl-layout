"""Measuring and fitting text with the renderer's ``exact_layout``."""

import asyncio
import os
import shutil
import struct
import threading
from pathlib import Path

import odl_renderer
import pytest
from odl_renderer import FontManager, generate_image, measure_text
from PIL import ImageChops, ImageFont

from odl_layout import (
    Constraints,
    ContentSize,
    LayoutError,
    MeasuredSize,
    TextCache,
    TextMeasurer,
    TextOverflow,
    layout,
    layout_report,
    text,
)
from odl_layout.ink import lines_ink

from ..conftest import needs_exact_layout

pytestmark = needs_exact_layout

ASSETS = Path(odl_renderer.__file__).parent / "assets"
LONG = "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor"


@pytest.fixture
def cache():
    return TextCache()


@pytest.fixture
def measurer(cache):
    return TextMeasurer(cache=cache)


def label(value, size=20, **extra):
    return {"type": "text", "value": value, "size": size, **extra}


def drawn(element, size=None):
    """What the renderer draws for an element that carries ``exact_layout``."""
    assert element["exact_layout"] is True
    keys = ("truncate", "max_lines", "spacing", "stroke_width", "parse_colors", "exact_layout")
    font = FontManager().get_font(element.get("font", "ppb.ttf"), element["size"])
    options = {key: element[key] for key in keys if key in element}
    return measure_text(element["value"], font, element.get("max_width"), **options)


# -- measure ------------------------------------------------------------------


def ink_reach(element, width):
    """How far the renderer really paints to the right and down."""
    drawing = {**element, "x": 0, "y": 0, "anchor": "la", "exact_layout": True}
    image = asyncio.run(generate_image(width, 300, [drawing], background="white"))
    left, top, right, bottom = ImageChops.invert(image.convert("L")).getbbox()
    return right, bottom


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"stroke_width": 2, "stroke_fill": "red"},
        {"max_width": 60, "spacing": 9},
        {"parse_colors": True, "value": "AB[red]C[/red] yg AB"},
        {"type": "multiline", "delimiter": "|", "offset_y": 31, "value": "ABC|gj|A"},
        {"font": "rbm.ttf", "size": 33},
        {"value": "mm ABC Kitchen light on", "size": 13, "max_width": 51, "align": "right"},
        {
            "value": "mm ABC Kitchen light on",
            "size": 13,
            "max_width": 51,
            "align": "center",
            "stroke_width": 1,
            "stroke_fill": "red",
        },
        {"value": "mm ABC Kitchen light on", "size": 13, "max_width": 51, "align": "nonsense"},
    ],
)
def test_text_that_is_too_large_says_how_far_it_is_drawn(measurer, extra):
    element = label("ABC yg AB") | extra
    size = measurer.measure(element, Constraints(available_width=200, available_height=5))
    assert size.drawn == ink_reach({"offset_y": 0, **element}, 400)


def test_drawn_pixels_are_remembered(measurer, monkeypatch):
    searched = []

    def spy(font, lines, **options):
        lines = list(lines)
        searched.extend(line for line, _, _ in lines)
        return lines_ink(font, lines, **options)

    monkeypatch.setattr(text, "lines_ink", spy)

    def measure(align):
        return measurer.measure(label("ABC yg AB", max_width=60, align=align), Constraints(available_height=5)).drawn

    drawn = {align: measure(align) for align in ("left", "right")}
    assert searched == ["ABC", "yg AB"] * 2  # once for each alignment
    assert {align: measure(align) for align in drawn} == drawn
    assert len(searched) == 4


def test_only_text_that_is_too_large_has_drawn_pixels(measurer):
    whole = measurer.measure(label("ABC"), Constraints())
    assert (whole.height, whole.drawn) == (28, None)
    assert measurer.measure(label("ABC"), Constraints(available_height=28, available_width=200)).drawn is None
    assert measurer.measure(label("ABC"), Constraints(available_height=27, available_width=200)).drawn == (
        whole.width - 1,  # the letters end before the room that the font keeps for the C
        21,
    )
    assert measurer.measure(label("  "), Constraints(height=0)).drawn == (0, 0)


def test_measure_wraps_at_the_available_width(measurer):
    wide = measurer.measure(label(LONG), Constraints())
    size = measurer.measure(label(LONG), Constraints(available_width=150))
    assert size.width <= 150 < wide.width
    assert size.height > wide.height
    assert measurer.measure(label(LONG), Constraints(available_width=150.9)) == size


def test_min_content_is_the_longest_word_and_max_content_the_longest_line(measurer):
    value = "a longest b\nshort line"
    narrow = measurer.measure(label(value), Constraints(ContentSize.MIN_CONTENT))
    wide = measurer.measure(label(value), Constraints(ContentSize.MAX_CONTENT))
    assert narrow.width == measurer.measure(label("longest"), Constraints()).width
    assert wide.width == measurer.measure(label("a longest b"), Constraints()).width
    assert wide.height < narrow.height
    # Text laid out at its min-content width needs exactly that size.
    assert measurer.measure(label(value), Constraints(available_width=narrow.width)) == narrow


def test_max_lines_does_not_narrow_the_min_content_width_below_the_longest_word(measurer):
    longest = measurer.measure(label("longest"), Constraints()).width
    for max_lines in (2, None):
        size = measurer.measure(label("Hi longest", max_lines=max_lines), Constraints(ContentSize.MIN_CONTENT))
        assert size.width == longest
    # One line at that width is cut, and the size is that of the cut line.
    cut = measurer.fit(label("Hi longest", max_lines=1), longest)
    assert cut.shortened
    size = measurer.measure(label("Hi longest", max_lines=1), Constraints(ContentSize.MIN_CONTENT))
    assert size == MeasuredSize(cut.metrics.width, cut.metrics.height)


def test_truncated_text_shrinks_to_its_ellipsis(measurer):
    size = measurer.measure(label("Temperature", truncate=True), Constraints(ContentSize.MIN_CONTENT))
    assert size.width == measurer.measure(label("..."), Constraints()).width
    tiny = measurer.measure(label("i", truncate=True), Constraints(ContentSize.MIN_CONTENT))
    assert tiny == measurer.measure(label("i"), Constraints())


def test_known_size_wins_and_zero_is_a_size(measurer):
    unknown = measurer.measure(label(LONG), Constraints())
    zero = measurer.measure(label(LONG), Constraints(width=0))
    assert zero.width == 0
    assert zero.height > unknown.height  # every word on its own line
    known = measurer.measure(label("Hi"), Constraints(width=80, height=7.5))
    assert (known.width, known.height) == (80, 7.5)
    known_height = measurer.measure(label("Hi"), Constraints(height=0))
    assert (known_height.width, known_height.height) == (unknown_width(measurer, "Hi"), 0)


def unknown_width(measurer, value):
    return measurer.measure(label(value), Constraints()).width


def test_negative_space_is_zero_and_infinite_space_is_refused(measurer):
    empty = measurer.measure(label("a b"), Constraints(available_width=0))
    assert measurer.measure(label("a b"), Constraints(available_width=-4)) == empty
    for value in (float("nan"), float("inf")):
        with pytest.raises(LayoutError, match="available_width"):
            Constraints(available_width=value)


def float32(value):
    return struct.unpack("f", struct.pack("f", value))[0]


def test_width_lost_to_32_bit_arithmetic_does_not_wrap_text(measurer):
    """A layout engine with 32-bit floats returns a little less than the width that was measured."""
    size = measurer.measure(label("Living room"), Constraints())
    # Place the text at a fractional offset and subtract that offset again, as for a nested container.
    widths = [float32(float32(float32(i / 7) + size.width) - float32(i / 7)) for i in range(1, 14_000)]
    lossy = {width for width in widths if width < size.width}
    assert lossy
    for width in (*lossy, float32(size.width - 1e-5)):
        assert measurer.measure(label("Living room"), Constraints(available_width=width)) == size
        assert measurer.fit(label("Living room"), width).element["max_width"] == size.width
    assert measurer.fit(label("Living room"), size.width, size.height - 1e-3).fits
    assert not measurer.fit(label("Living room"), size.width, size.height - 0.1).fits


@pytest.mark.parametrize(
    ("element", "field"),
    [
        (label("a\nb", spacing=-60), "spacing"),
        ({"type": "multiline", "value": "a|b", "delimiter": "|", "offset_y": -30, "size": 20}, "offset_y"),
    ],
)
def test_reversed_lines_cannot_move_the_next_child_up(measurer, element, field):
    with pytest.raises(LayoutError, match=field):
        measurer.fit(element, 50, 5)
    with pytest.raises(LayoutError, match=field):
        measurer.measure(element, Constraints())
    children = [{**element, "exact_layout": True}, {"type": "rectangle", "h": 20}]
    with pytest.raises(LayoutError, match=field):
        layout_report([{"type": "column", "children": children}], 100, 100)


def test_tight_spacing_can_still_advance_lines(measurer):
    normal = measurer.fit(label("a\nb", spacing=0))
    tight = measurer.fit(label("a\nb", spacing=-2))
    assert tight.metrics.height == normal.metrics.height - 2


def test_single_line_ignores_unused_line_spacing(measurer):
    normal = measurer.fit(label("a"))
    assert measurer.fit(label("a", spacing=-60)).metrics == normal.metrics
    single = {"type": "multiline", "value": "a", "delimiter": "|", "offset_y": -30}
    assert measurer.fit(single).metrics == normal.metrics


def test_multiline_is_measured_as_it_is_drawn(measurer):
    element = {"type": "multiline", "value": "a|b\nb|ccc", "delimiter": "|", "offset_y": 40, "size": 20}
    size = measurer.measure(element, Constraints(available_width=1))
    one_line = measurer.measure(label("ccc"), Constraints())
    assert (size.width, size.height) == (one_line.width, one_line.height + 2 * 40)


# -- fit ----------------------------------------------------------------------


@pytest.mark.parametrize("value", ["12:45", LONG, "Wohnzimmer\nÜberraschung", "[red]Bring[/red] the bins out"])
@pytest.mark.parametrize("font", ["ppb.ttf", "rbm"])
@pytest.mark.parametrize("space", [(60, 60), (150, 40), (90, 200)])
def test_fit_finds_the_largest_size(measurer, value, font, space):
    element = label(value, 48, font=font, parse_colors=True)
    fitting = [size for size in range(8, 49) if measurer.fit({**element, "size": size}, *space).fits]
    fit = measurer.fit(element, *space, min_size=8)
    assert fit.size == max(fitting, default=8)
    assert fit.fits == bool(fitting)
    assert fit.metrics == drawn(fit.element)


def test_preferred_size_is_kept_when_it_fits(measurer):
    fit = measurer.fit(label("Hi", 30), 200, 100, min_size=10)
    assert (fit.size, fit.fits, fit.shortened, fit.overflows) == (30, True, False, ())


def test_failure_reports_each_axis_at_the_minimum(measurer):
    metrics = measurer.fit(label("Temperature", 16)).metrics
    fit = measurer.fit(label("Temperature", 40), 30, 10, min_size=16)
    assert not fit.fits
    assert (fit.size, fit.metrics) == (16, metrics)
    assert fit.overflows == (TextOverflow("width", 30, metrics.width), TextOverflow("height", 10, metrics.height))
    assert fit.overflows[0].excess == metrics.width - 30
    assert [o.axis for o in measurer.fit(label("Temperature", 40), 400, 10, min_size=16).overflows] == ["height"]


def test_text_shrinks_before_it_is_cut(measurer):
    width = measurer.fit(label("Living room", 20)).metrics.width
    for limit in ({"max_lines": 1}, {"truncate": True}):
        fit = measurer.fit(label("Living room", 40, **limit), width, min_size=10)
        assert (fit.metrics.lines, fit.shortened) == (("Living room",), False)
        assert fit.size >= 20
        fit = measurer.fit(label("Living room", 40, **limit), width, min_size=30)
        assert (fit.size, fit.shortened, fit.fits) == (30, True, True)
        assert fit.metrics.lines[0].endswith("...")
        assert fit.metrics == drawn(fit.element)


@pytest.mark.parametrize("max_lines", ["", "none", None, 0, -2, "0", "nan"])
def test_unusable_max_lines_is_no_limit(measurer, max_lines):
    fit = measurer.fit(label("a\nb\nc", max_lines=max_lines))
    assert fit.metrics.lines == ("a", "b", "c")
    assert "max_lines" not in fit.element


def test_size_below_the_minimum_is_neither_enlarged_nor_shrunk(measurer):
    assert measurer.fit(label("Hi", 9), 200, 100, min_size=12).size == 9
    assert measurer.fit(label("Hi", 9), 1, 1, min_size=12).size == 9


def test_elements_own_max_width_also_limits_the_text(measurer):
    own = measurer.fit(label(LONG, max_width=100), 300)
    assert own.element["max_width"] == 100
    assert own.metrics == measurer.fit(label(LONG), 100).metrics
    assert measurer.fit(label(LONG, max_width=300), 100).metrics == own.metrics


def test_number_of_measurements_is_bounded(measurer, monkeypatch):
    calls = []
    original = text._measure
    monkeypatch.setattr(text, "_measure", lambda *args: calls.append(args) or original(*args))
    for width in (1, 57, 400, 5000):
        measurer._cache.clear()
        calls.clear()
        measurer.fit(label(LONG, 256, max_lines=1), width, 100, min_size=1)
        assert len(calls) <= 11


def test_multiline_reports_its_width(measurer):
    element = {"type": "multiline", "value": "wide line|b", "delimiter": "|", "offset_y": 20, "size": 40}
    fit = measurer.fit(element, 20, min_size=30)
    assert [o.axis for o in fit.overflows] == ["width"]
    assert "max_width" not in fit.element
    fit = measurer.fit(element, 120, min_size=8)
    assert fit.fits and 8 < fit.size < 40


DELIMITERS = [("|", "|"), (None, "\n"), ("", "\n"), (1, "1")]


@pytest.mark.parametrize(("delimiter", "emitted"), DELIMITERS)
def test_multiline_emits_the_delimiter_it_was_measured_with(measurer, delimiter, emitted):
    element = {"type": "multiline", "value": "a b|c1d", "delimiter": delimiter, "offset_y": 20, "size": 20}
    assert measurer.fit(element).element["delimiter"] == emitted
    assert only([{**element, "exact_layout": True}])["delimiter"] == emitted
    del element["delimiter"], element["offset_y"]
    out = measurer.fit(element).element
    assert (out["delimiter"], out["offset_y"]) == ("\n", 0)


def test_multiline_ignores_the_limits_of_text(measurer):
    element = {"type": "multiline", "value": "wide line|b", "delimiter": "|", "offset_y": 20, "size": 20}
    fit = measurer.fit({**element, "max_width": 10, "max_lines": 1, "truncate": True})
    assert fit.metrics == measurer.fit(element).metrics
    assert fit.fits and not fit.shortened


def test_element_is_copied_and_its_other_fields_are_kept(measurer):
    element = label("Hi", "30", x=5, y=6, anchor="mm", color="red", stroke_width="1", truncate="false")
    before = dict(element)
    out = measurer.fit(element, 200).element
    assert element == before
    assert {key: out[key] for key in ("x", "y", "anchor", "color")} == {"x": 5, "y": 6, "anchor": "mm", "color": "red"}
    # The renderer reads "false" as true for this field, so it must not stay a string.
    assert (out["size"], out["truncate"], out["stroke_width"], out["max_width"]) == (30, False, 1, 200)
    assert measurer.fit(out).metrics == measurer.fit(element, 200).metrics


@pytest.mark.parametrize(
    ("element", "message"),
    [
        ({"type": "icon", "value": "home"}, "icon"),
        ({"type": "text"}, "value"),
        (label("Hi", "50%"), "size"),
        (label("Hi", 0), "size"),
        (label("Hi", max_width="wide"), "max_width"),
        (label("Hi", font=object()), "font"),
    ],
)
def test_invalid_elements_name_the_field(measurer, element, message):
    with pytest.raises(LayoutError, match=message):
        measurer.fit(element)


# -- text content -------------------------------------------------------------


def test_changing_digits_keep_height_and_baseline(measurer):
    clocks = [measurer.fit(label(value, 40)).metrics for value in ("11:11", "00:00", "23:59")]
    assert len({(m.height, m.baseline) for m in clocks}) == 1
    assert len({m.width for m in clocks}) > 1


def test_explicit_breaks_survive_a_width_limit(measurer):
    metrics = measurer.fit(label("One\n\nTwo three four five", max_width=80)).metrics
    assert metrics.lines[:2] == ("One", "")
    assert len(metrics.lines) > 3


def test_accents_do_not_change_the_height(measurer):
    assert measurer.fit(label("Ångström É")).metrics.height == measurer.fit(label("Angstrom E")).metrics.height


def test_color_markup_takes_no_room_and_stays_in_the_element(measurer):
    marked = "[red]Bring the[/red] bins [black]out[/black] tonight"
    colored = measurer.fit(label(marked, parse_colors=True), 90)
    assert colored.metrics == measurer.fit(label("Bring the bins out tonight"), 90).metrics
    assert colored.element["value"] == marked


# -- cache --------------------------------------------------------------------


def test_equal_requests_are_measured_once(measurer, monkeypatch):
    first = measurer.fit(label(LONG), 100)
    monkeypatch.setattr(text, "_measure", lambda *args: pytest.fail("measured again"))
    assert measurer.fit(label(LONG, "20", spacing=5.0, id="a", color="red"), 100.5).metrics == first.metrics


@pytest.mark.parametrize(
    "change",
    [
        {"value": LONG + "!"},
        {"font": "rbm"},
        {"size": 21},
        {"max_width": 160},
        {"max_lines": 2},
        {"truncate": True},
        {"spacing": 9},
        {"stroke_width": 2},
        {"parse_colors": True},
    ],
)
def test_every_setting_that_changes_the_shape_is_in_the_key(measurer, cache, change):
    element = label(f"[red]{LONG}[/red]", max_width=100)
    if "value" in change:
        change = {"value": f"[red]{change['value']}[/red]"}
    first = measurer.fit(element).metrics
    changed = measurer.fit({**element, **change})
    assert changed.metrics != first
    assert changed.metrics == drawn(changed.element)


def test_evicted_text_is_measured_again_correctly():
    small = TextMeasurer(cache=TextCache(3_000))
    values = [f"{i:02}:00 label" for i in range(30)]
    first = [small.fit(label(value)).metrics for value in values]
    assert 0 < len(small._cache) < 10
    assert small._cache.size_bytes <= 3_000
    assert [small.fit(label(value)).metrics for value in values] == first


@pytest.fixture
def replace_font(tmp_path):
    def replace(source):
        partial = tmp_path / "partial"
        shutil.copyfile(ASSETS / source, partial)
        os.replace(partial, tmp_path / "custom.ttf")

    replace("ppb.ttf")
    return replace


def test_replaced_font_file_changes_the_drawn_pixels(tmp_path, cache, replace_font):
    measurer = TextMeasurer([str(tmp_path)], cache=cache)

    def drawn():
        return measurer.measure(label("ABC yg", 30, font="custom"), Constraints(available_height=5)).drawn

    before = drawn()
    replace_font("rbm.ttf")
    after = drawn()
    assert after != before
    assert after == TextMeasurer().measure(label("ABC yg", 30, font="rbm.ttf"), Constraints(available_height=5)).drawn


@pytest.mark.parametrize("new_measurer", [True, False])
def test_replaced_font_file_is_measured_and_drawn_again(tmp_path, cache, replace_font, new_measurer):
    directories = [str(tmp_path)]
    measurer = TextMeasurer(directories, cache=cache)
    element = label(LONG, 24, font="custom")
    FontManager(directories).get_font("custom", 24)  # the renderer drew with it before
    assert measurer.fit(element, 200).metrics == measurer.fit(label(LONG, 24, font="ppb.ttf"), 200).metrics

    replace_font("rbm.ttf")
    if new_measurer:
        measurer = TextMeasurer(directories, cache=cache)
    fit = measurer.fit(element, 200)
    assert fit.metrics == measurer.fit(label(LONG, 24, font="rbm.ttf"), 200).metrics
    font = FontManager(directories).get_font("custom", 24)
    assert font.getname() == FontManager().get_font("rbm.ttf", 24).getname()


def test_removed_font_file_falls_back_like_the_renderer(tmp_path, cache):
    shutil.copyfile(ASSETS / "rbm.ttf", tmp_path / "ppb.ttf")
    measurer = TextMeasurer([str(tmp_path)], cache=cache)
    before = measurer.fit(label(LONG)).metrics
    (tmp_path / "ppb.ttf").unlink()
    assert measurer.fit(label(LONG)).metrics != before
    assert measurer.fit(label(LONG)).metrics == TextMeasurer(cache=cache).fit(label(LONG)).metrics


def test_font_replaced_while_it_loads_is_measured_as_it_is_drawn(tmp_path, cache, replace_font, monkeypatch):
    """The old font finishes loading after another thread already drew with its replacement."""
    directories = [str(tmp_path)]
    truetype = ImageFont.truetype

    def replaced_meanwhile(path, size):
        old = truetype(path, size)
        monkeypatch.setattr(ImageFont, "truetype", truetype)
        replace_font("rbm.ttf")
        FontManager(directories).get_font("custom", size)
        return old

    monkeypatch.setattr(ImageFont, "truetype", replaced_meanwhile)
    element = label(LONG, 23, font="custom")
    TextMeasurer(directories, cache=cache).fit(element)
    fit = TextMeasurer(directories, cache=cache).fit(element)
    drawn_font = FontManager(directories).get_font("custom", 23)
    assert fit.metrics == measure_text(LONG, drawn_font, exact_layout=True)
    assert fit.metrics == measure_text(LONG, FontManager().get_font("rbm", 23), exact_layout=True)


def test_font_replaced_by_a_broken_file_falls_back_like_the_renderer(tmp_path, cache):
    shutil.copyfile(ASSETS / "rbm.ttf", tmp_path / "ppb.ttf")
    measurer = TextMeasurer([str(tmp_path)], cache=cache)
    before = measurer.fit(label(LONG)).metrics
    (tmp_path / "ppb.ttf").write_bytes(b"broken")
    assert measurer.fit(label(LONG)).metrics != before
    assert measurer.fit(label(LONG)).metrics == TextMeasurer(cache=cache).fit(label(LONG)).metrics


def test_font_without_a_usable_file_raises_value_error(tmp_path, measurer, cache, replace_font):
    custom = TextMeasurer([str(tmp_path)], cache=cache)
    element = label("Hi", font="custom")
    custom.fit(element)
    (tmp_path / "custom.ttf").write_bytes(b"broken")
    with pytest.raises(ValueError, match="custom"):
        custom.fit(element)


@pytest.mark.parametrize("size", [65_535, 1e6, 1e12])
def test_size_the_font_library_refuses_raises_value_error(measurer, size):
    measurer.fit(label("Hi"))
    with pytest.raises(ValueError, match="font"):
        measurer.fit(label("Hi", size))
    with pytest.raises(ValueError, match="font"):
        only([label("Hi", size, exact_layout=True)])


def test_measurer_is_safe_to_share_between_threads():
    measurer = TextMeasurer(cache=TextCache(20_000))
    values = [f"{i} {LONG[: 10 + i]}" for i in range(40)]
    expected = [TextMeasurer(cache=TextCache()).fit(label(v, 40), 100, 80, min_size=8) for v in values]
    results = {}

    def work(thread):
        results[thread] = [measurer.fit(label(v, 40), 100, 80, min_size=8) for v in values]

    threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert list(results.values()) == [expected] * 4


# -- containers ---------------------------------------------------------------


def only(children, width=400, height=300):
    (element,) = layout([{"type": "column", "children": children}], width, height)
    return element


def test_container_measures_and_emits_with_exact_layout():
    element = only([label("One\nTwo three four five six seven", "md", exact_layout=True, id="a", clamp=2)], width=100)
    assert "id" not in element and "clamp" not in element
    assert (element["size"], element["max_width"], element["max_lines"], element["anchor"]) == (15, 100, 2, "la")
    metrics = drawn(element)
    assert metrics.lines[0] == "One"
    assert len(metrics.lines) == 2


def test_container_height_is_the_drawn_height():
    report = layout_report(
        [
            {
                "type": "column",
                "children": [
                    label("[red]One[/red] two three four", exact_layout=True, parse_colors=True, stroke_width=2),
                    {"type": "multiline", "value": "a|b", "delimiter": "|", "offset_y": 33, "exact_layout": True},
                    {"type": "rectangle", "h": 1, "id": "below"},
                ],
            }
        ],
        120,
        300,
    )
    wrapped, multiline, _ = report.elements
    assert len(drawn(wrapped).lines) > 1
    assert multiline["y"] == drawn(wrapped).height
    below = report.boxes["below"].y - multiline["y"]
    assert below == 33 + TextMeasurer().fit(label("a", multiline["size"])).metrics.height


@pytest.mark.parametrize(("align", "drawn_align"), [("middle", "center"), ("end", "right"), (None, "left")])
def test_container_alignment(align, drawn_align):
    element = only([label("Hi\nthere", exact_layout=True, align=align)])
    free = 400 - drawn(element).width
    assert element["align"] == drawn_align
    assert element["x"] == {"center": free // 2, "right": free, "left": 0}[drawn_align]


def test_container_max_width_accepts_lengths():
    assert only([label(LONG, exact_layout=True, max_width="25%")])["max_width"] == 100
