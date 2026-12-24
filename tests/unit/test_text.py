"""Measuring and fitting text with the renderer's ``exact_layout``."""

import os
import shutil
import threading
from pathlib import Path

import odl_renderer
import pytest
from odl_renderer import FontManager, measure_text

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
    assert measurer.measure(label("Hi"), Constraints(width=80, height=7.5)) == MeasuredSize(80, 7.5)
    known_height = measurer.measure(label("Hi"), Constraints(height=0))
    assert known_height == MeasuredSize(unknown_width(measurer, "Hi"), 0)


def unknown_width(measurer, value):
    return measurer.measure(label(value), Constraints()).width


def test_negative_space_is_zero_and_infinite_space_is_refused(measurer):
    empty = measurer.measure(label("a b"), Constraints(available_width=0))
    assert measurer.measure(label("a b"), Constraints(available_width=-4)) == empty
    for value in (float("nan"), float("inf")):
        with pytest.raises(LayoutError, match="available_width"):
            Constraints(available_width=value)


def test_multiline_is_measured_as_it_is_drawn(measurer):
    element = {"type": "multiline", "value": "a|b\nb|ccc", "delimiter": "|", "offset_y": 40, "size": 20}
    size = measurer.measure(element, Constraints(available_width=1))
    one_line = measurer.measure(label("ccc"), Constraints())
    assert size == MeasuredSize(one_line.width, one_line.height + 2 * 40)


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


def test_fitting_leaves_no_fonts_behind_in_the_renderer(measurer):
    from odl_renderer import fonts

    before = set(fonts._truetype_cache)
    measurer.fit(label(LONG, 211), 200, 100, min_size=9)
    assert {size for _, size in set(fonts._truetype_cache) - before} <= {20}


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
