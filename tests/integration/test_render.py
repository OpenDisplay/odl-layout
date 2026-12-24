"""End-to-end: layout() output rendered by odl_renderer.generate_image()."""

import pytest
from odl_renderer import generate_image
from PIL import Image, ImageChops

from odl_layout import TextMeasurer, layout

from ..conftest import needs_exact_layout

SIZES = [(400, 300), (800, 480), (1972, 1404), (1200, 1600)]


def dashboard():
    events = [{"type": "text", "value": f"Event {i}: something happens", "size": "sm"} for i in range(40)]
    return [
        {"type": "rectangle", "x_start": 0, "y_start": 0, "x_end": "100%", "y_end": "10%", "fill": "black"},
        {
            "type": "column",
            "y": "10%",
            "padding": "md",
            "gap": "md",
            "children": [
                {
                    "type": "row",
                    "gap": "md",
                    "children": [
                        {"type": "icon", "value": "weather-rainy", "size": "xxl"},
                        {"type": "text", "value": "21.5°", "size": "xxl", "grow": 1},
                        {"type": "progress_bar", "progress": 60, "w": "30%", "h": "md", "fill": "red"},
                    ],
                },
                {"type": "line", "width": 2},
                {
                    "type": "grid",
                    "cols": 2,
                    "gap": "md",
                    "children": [
                        {"type": "text", "value": "Humidity 45%", "size": "md"},
                        {"type": "text", "value": "Wind 12 km/h", "size": "md"},
                    ],
                },
                {"type": "list", "grow": 1, "max_cols": 3, "gap": "xs", "overflow_counter": True, "items": events},
            ],
        },
    ]


def _ink_box(img):
    return ImageChops.difference(img.convert("RGB"), Image.new("RGB", img.size, "white")).getbbox()


@pytest.mark.parametrize(("width", "height"), SIZES)
async def test_dashboard_renders_at_typical_sizes(width, height):
    elements = layout(dashboard(), width, height)
    img = await generate_image(width=width, height=height, elements=elements, background="white")
    assert img.size == (width, height)
    assert _ink_box(img) is not None
    texts = [e for e in elements if e["type"] == "text"]
    # The list never spills past the canvas and accounts for every event: shown + "+N more" == 40
    assert all(e["y"] < height for e in texts)
    shown = sum(str(e["value"]).startswith("Event") for e in texts)
    counters = [int(str(e["value"]).split()[0][1:]) for e in texts if str(e["value"]).endswith("more")]
    assert shown + sum(counters) == 40


async def test_rendered_text_stays_in_its_box():
    """A text leaf measured by layout must not ink past the next sibling's top edge."""
    payload = [
        {
            "type": "column",
            "children": [
                {"type": "text", "value": "Typography gjpq", "size": 40},
                {"type": "rectangle", "h": 1, "fill": "white"},
            ],
        }
    ]
    text, marker = layout(payload, 400, 200)
    img = await generate_image(width=400, height=200, elements=[text], background="white")
    assert _ink_box(img)[3] <= marker["y_start"]


FITTED = [
    {"value": "One\nTwo three four five six", "stroke_width": 1},
    {"value": "Ångström\n23:59", "spacing": 0},
    {"value": "a very long label that is cut", "max_lines": 2},
    {"value": "[red]Bring the[/red] bins out tonight", "parse_colors": True},
]


@needs_exact_layout
@pytest.mark.parametrize("settings", FITTED)
@pytest.mark.parametrize("anchor", ["la", "lt", "mt", "rt", "lm", "mm", "rm", "lb", "mb", "rb"])
async def test_fitted_text_is_drawn_as_measured(settings, anchor):
    fit = TextMeasurer().fit({"type": "text", "size": 60, "color": "red", **settings}, 130, 90, min_size=10)
    assert fit.fits
    width, height = fit.metrics.width, fit.metrics.height

    async def draw(element):
        return await generate_image(width=300, height=300, elements=[element], background="white")

    img = await draw({**fit.element, "x": 150, "y": 150, "anchor": anchor})
    left = 150 - {"l": 0, "m": width // 2, "r": width}[anchor[0]]
    top = 150 - {"a": 0, "t": 0, "m": height // 2, "b": height}[anchor[1]]
    # The measured lines alone, drawn at the measured place, give the same picture.
    lines = {key: fit.element[key] for key in ("type", "size", "color", "spacing", "stroke_width", "exact_layout")}
    if not settings.get("parse_colors"):
        reference = await draw({**lines, "value": fit.metrics.text, "x": left, "y": top, "anchor": "la"})
        assert ImageChops.difference(img.convert("RGB"), reference.convert("RGB")).getbbox() is None
    ink = _ink_box(img)
    assert left - 1 <= ink[0] and ink[2] <= left + width
    assert top - 2 <= ink[1] and ink[3] <= top + height


@needs_exact_layout
async def test_exact_text_in_containers_is_drawn_inside_its_box():
    child = {"type": "text", "value": "One\nTwo three gjpq four", "size": 24, "exact_layout": True, "align": "right"}
    payload = [{"type": "column", "padding": 10, "w": 120, "children": [child, {"type": "rectangle", "h": 1}]}]
    text, below = layout(payload, 400, 300)
    img = await generate_image(width=400, height=300, elements=[text], background="white")
    left, top, right, bottom = _ink_box(img)
    assert left >= 10 and top >= 10
    assert right in (109, 110)  # right-aligned in the content box
    assert bottom <= below["y_start"]


@needs_exact_layout
@pytest.mark.parametrize("delimiter", ["|", None, "", 1])
async def test_multiline_is_drawn_with_the_lines_that_were_measured(delimiter):
    element = {"type": "multiline", "value": "a b c|d1e", "delimiter": delimiter, "offset_y": 30, "size": 20}
    fit = TextMeasurer().fit(element)
    img = await generate_image(
        width=200, height=200, elements=[{**fit.element, "x": 0, "y": 0, "anchor": "la"}], background="white"
    )
    _, _, right, bottom = _ink_box(img)
    assert fit.metrics.width - 3 <= right <= fit.metrics.width
    assert 30 * (len(fit.metrics.lines) - 1) < bottom <= fit.metrics.height
