# ODL layout guide

Start here to draw a screen from YAML. The first example makes a kitchen display and saves it as a PNG.
If you’re building an editor or drawing your own widgets, go straight to [geometry](geometry.md).
Expand the options below each example to check the syntax and defaults.

## Table of contents

**1. Draw a screen**

- [Draw your first screen](#draw-your-first-screen)
  - [Describe the screen](#describe-the-screen)
  - [Save the image](#save-the-image)
  - [Inspect a layout](#inspect-a-layout)
- [Choose a container](#choose-a-container)
  - [Put a badge above a list](#put-a-badge-above-a-list)
  - [Position and scale containers](#position-and-scale-containers)
- [Exact text and colors](#exact-text-and-colors)
  - [Wrap a warning and align an update](#wrap-a-warning-and-align-an-update)

**2. [Calculate positions and sizes](geometry.md)**

- [Automatic geometry](geometry.md#automatic-geometry)
  - [Lay out a toolbar](geometry.md#lay-out-a-toolbar)
  - [Calculate the rectangles](geometry.md#calculate-the-rectangles)
- [Sizing and spacing](geometry.md#sizing-and-spacing)
  - [Dimensions](geometry.md#dimensions)
  - [Aspect ratio](geometry.md#aspect-ratio)
  - [Gaps and padding](geometry.md#gaps-and-padding)
- [Flexbox](geometry.md#flexbox)
  - [Wrapping rows](geometry.md#wrapping-rows)
  - [Growth, shrinking and alignment](geometry.md#growth-shrinking-and-alignment)
- [Grid](geometry.md#grid)
  - [Equal columns and automatic rows](geometry.md#equal-columns-and-automatic-rows)
  - [Fractional tracks and spans](geometry.md#fractional-tracks-and-spans)
- [Masonry](geometry.md#masonry)
- [Nested dashboard](geometry.md#nested-dashboard)
- [Moving from containers to boxes](geometry.md#moving-from-containers-to-boxes)
- [Measuring custom content](geometry.md#measuring-custom-content)

**3. [Text fitting, diagnostics and reference](layout-reference.md)**

- [Measuring and fitting text](layout-reference.md#measuring-and-fitting-text)
- [Diagnosing overflow](layout-reference.md#diagnosing-overflow)
- [Schema and validation](layout-reference.md#schema-and-validation)
- [Box property reference](layout-reference.md#box-property-reference)
- [Limits and troubleshooting](layout-reference.md#limits-and-troubleshooting)

**4. [Compare ODL with CSS](css-comparison.md)**

- [Property names and defaults](css-comparison.md#property-names-and-defaults)
- [Seven measured differences](css-comparison.md#seven-measured-differences)
- [Other sizing differences](css-comparison.md#other-sizing-differences)

**5. [Layout issues](layout-issues.md)**

- [Reproduce an issue](layout-issues.md#reproduce-an-issue)
- [Bugs and acceptance criteria](layout-issues.md#bugs)
- [Open investigations](layout-issues.md#investigations)
- [Regression and compatibility checks](layout-issues.md#regression-and-compatibility-checks)

**Design note · [CSS recommendations](css-recommendations.md)**

- [Implementation priorities](css-recommendations.md#implementation-priorities)
- [Behavior to preserve](css-recommendations.md#behavior-to-preserve)
- [Syntax and editor labels](css-recommendations.md#syntax-and-editor-labels)

## Draw your first screen

A **payload** is a list of ODL elements and containers. A container arranges its children.
`layout()` converts this list into positioned elements for the renderer. `layout_report()` also tells you where each item landed. Both expect a list.
The single `box` object used in [geometry](geometry.md) belongs to a separate API.

With Python 3.11 or later, install the layout package (which includes `odl-renderer` as a dependency) and a YAML parser with `python -m pip install odl-layout pyyaml`.

**Text defaults to black on a white canvas.** Leave `color` and the renderer’s `background` unset to use these defaults.
A container without a `background` lets the canvas or the layer underneath show through.
The separate `stroke_fill` option controls the outline around letters. It defaults to white, but no outline
appears unless `stroke_width` is greater than zero.

### Describe the screen

Save this list as `screen.yaml`. The column fills the canvas. Its first child puts a room name and a reading side by side.
The spacer pushes the temperature to the right edge. The grid gives the forecast two cells and the battery one.

```yaml
- type: column
  id: screen
  padding: md
  gap: sm
  children:
    - type: row
      align: center
      children:
        - {type: text, id: room, value: Kitchen, size: lg}
        - {type: spacer, grow: 1}
        - {type: text, id: reading, value: "21°C", size: xl}
    - type: grid
      cols: 3
      gap: 8
      h: 60
      children:
        - {type: text, id: forecast, value: Light rain, span: 2}
        - {type: text, id: battery, value: "85%"}
    - type: progress_bar
      progress: 85
      h: 12
      fill: red
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| Any node `type`, `id`, `visible` | Element or container name, optional unique string ID, `true` or `false`. | Type required, visible by default |
| Any node `w`, `h` | Pixels, spacing token, percentage such as `"50%"`, or `auto`. | Omitted root sizes fill the remaining canvas. Explicit `auto` follows content. Child sizes depend on content and alignment. |
| Root `x`, `y`, `right`, `bottom` | Pixels, spacing tokens or percentages of the canvas. Right and bottom insets apply when size is omitted. | `0` |
| Container `padding` | One pixel or token size, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| Container `background`, `border`, `border_width`, `radius` | Fill and outline colors, outline width in pixels, corner size. | No fill or border, width `1`, radius `0` |
| Size tokens | `xs`, `sm`, `md`, `lg`, `xl`, `xxl` for font size, padding, gaps and radius. Numeric values are pixels. | Display dependent |
| Linear container `type`, `children`, `gap` | `row` or `column`, a list of nodes, space between them in pixels or a size token. | Empty list, gap `0` |
| Row or column `justify` | `start`, `center`, `end`, `space-between` | `start` |
| Row or column `align`, child `align_self` | `start` (also `left` or `top`), `center` (also `middle`), `end` (also `right` or `bottom`), `stretch` | Row `center`, column `stretch`, child inherits |
| Child `grow` | Nonnegative weight. Use `type: spacer` for empty space. | `0`, except spacers and fixed grids default to `1` |
| Grid `children`, `cols`, `rows`, `gap` | List of nodes, positive column count, optional positive row count, pixels or token. | `[]`, `1`, automatic rows, `0` |
| Grid child `span`, `row_span` | Positive integers. Row spans need a fixed grid. | `1` each |
| Progress bar `progress`, `direction` | Percentage from 0 to 100 and `right`, `left`, `up` or `down`. | Progress required, direction `right` |
| Bar `background`, `fill`, `outline`, `width` | ODL colors and outline thickness in pixels. Use `w` for the frame width. | `white`, `red`, `black`, `1` |
| Bar `pattern`, `background_pattern` (renderers with pattern support) | Fill and background patterns. Use `hatch`, `dots`, `grid`, `tone`, `solid` or `none`, or an object like `{type: dots, spacing: 4}`. | No pattern |
| Pattern object | `type` as above, `color`, positive pixel `spacing` and `width`, `angle` in degrees, `level` from 0 to 100. | No pattern, `black`, `4`, `1`, `45`, `50` |
| Bar `show_percentage`, `font_name` | `true` or `false` and a font filename. | `false`, `ppb.ttf` |
| Text element `type`, `value`, `font` | `text` or `multiline`, a string to show, font filename or path. | Type and value required, font `ppb.ttf` |
| Text element `align`, `color` | `left`, `center`, `right` and an ODL color. Exact `text` also accepts `middle` and `end`. The container anchors `multiline` on the left. | `left`, `black` |
| Text element `stroke_width`, `stroke_fill` | Nonnegative pixels and a stroke color. | `0`, `white` |
| Text element `parse_colors` | `true` or `false` to interpret color tags. | `false` |
| Text `max_width`, `max_lines`, `truncate` | Width in pixels, spacing tokens or percent of canvas width. Positive line count in exact mode. Use `true` or `false` for one-line shortening. | No explicit limits, `false` |
| Text `spacing` | Pixels between lines. Keep successive baselines in order. | `5` |
| Multiline `delimiter`, `offset_y` | Nonempty separator string and nonnegative vertical step in pixels. Use a positive step to separate lines. | Exact mode strips newlines before splitting, so omitting the separator gives one line. Step `0`. Supply both fields for the default renderer path. |
| Text element `size`, `exact_layout`, text-only `clamp` | Pixels, percentage of canvas height or token for size. Exact mode takes `true` or `false`. If supplied, `clamp` overrides `max_lines`. Use a positive integer to limit lines. | `md`, `false`, no clamp |

</details>

The battery label and progress bar both show 85%. In a live display, use the same reading for both.

### Save the image

Save this script as `draw.py` beside `screen.yaml`, then run `python draw.py`.

```python
import asyncio
from pathlib import Path

import yaml
from odl_layout import layout
from odl_renderer import generate_image

payload = yaml.safe_load(Path("screen.yaml").read_text(encoding="utf-8"))
elements = layout(payload, 400, 300)
image = asyncio.run(generate_image(width=400, height=300, elements=elements))
image.save("screen.png")
```

<details>
<summary>Python arguments and return values</summary>

| Call | Arguments and result |
|---|---|
| `layout(payload, width, height, font_dirs=None, *, diagonal_in=None)` | A list of elements, positive canvas dimensions in pixels, optional list of font directories and optional screen diagonal in inches. Returns positioned elements. |
| `layout_report(payload, width, height, font_dirs=None, *, diagonal_in=None)` | Same arguments. Returns `elements`, `boxes`, `overflows`, `frame_overflows` and `dropped`. |
| `await generate_image(width, height, elements, background="white", accent_color="red", session=None, data_provider=None, font_dirs=None)` | Pixel dimensions and positioned elements. Optional background and accent colors, HTTP session, data provider and font directories. Returns an image you can save. |
| Additional renderer arguments where supported | `allow_source=None` accepts a source-checking callback. `icon_sets=None` accepts a mapping of names to icon sets. Neither is required for these examples. |

</details>

Open `screen.png`. The 400 × 300 image should have this arrangement.

```text
Kitchen                         21°C
Light rain                   85%
████████████████████████████░░░░░
```

### Inspect a layout

To see the temperature’s position and size, run this script beside `screen.yaml`.
It returns the same elements as `layout()` along with the measurements.

```python
from pathlib import Path

import yaml
from odl_layout import layout_report

payload = yaml.safe_load(Path("screen.yaml").read_text(encoding="utf-8"))
report = layout_report(payload, 400, 300)
print(report.boxes["reading"])
```

<details>
<summary>Python arguments and return values</summary>

`layout_report(payload, width, height, font_dirs=None, *, diagonal_in=None)` takes a list of nodes
and positive canvas dimensions in pixels. Optionally pass a list of font directories and a positive
screen diagonal in inches. The result includes `elements`, `boxes`, `overflows`, `frame_overflows` and `dropped`.
Each box has `x`, `y`, `w` and `h` in pixels.

</details>

See [diagnosing overflow](layout-reference.md#diagnosing-overflow) if text or other content runs out of room.

IDs are optional here. Give nodes unique, non-empty string IDs to find them in `report.boxes`.
The renderer receives the positioned elements without the layout IDs.

## Choose a container

| Container | How to use it |
|---|---|
| `row`, `column` | Supply `children`, `gap`, `justify` and `align`. Rows default to centered cross-axis alignment, columns to stretching. |
| `spacer` | Reserve space with `w` or `h`, or take free space with `grow`. Draws nothing. |
| `grid` | Set `cols` for equal columns. Add `rows` for a fixed grid. Use `span` for columns and `row_span` in fixed grids. A fixed grid can drop items that find no room. |
| `stack` | Layer `children` in drawing order. Use `align` and `valign`, or place a child with `position: absolute` and local `x`, `y`. |
| `list` | Flow `items` down columns. Use `cols` for a fixed count or `max_cols` to choose a count. Enable `overflow_counter` for hidden items. |

### Put a badge above a list

Replace the contents of `screen.yaml` and run `python draw.py` again. This second payload layers a badge over a list. The list reserves space at the top for the badge.

```yaml
- type: stack
  background: white
  border: black
  border_width: 1
  radius: sm
  children:
    - type: list
      padding: [36, 8, 8, 8]
      max_cols: 2
      gap: sm
      overflow_counter: true
      overflow_text: "+{n} more"
      overflow_size: sm
      items:
        - {type: text, value: Coffee}
        - {type: text, value: Milk}
        - {type: text, value: Bread}
    - type: text
      position: absolute
      x: 8
      y: 4
      value: Shopping
      size: md
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| Any node `type`, `id`, `visible` | Element or container name, optional unique string ID, `true` or `false`. | Type required, visible by default |
| Any node `w`, `h` | Pixels, spacing token, percentage such as `"50%"`, or `auto`. | Omitted root sizes fill the remaining canvas. Explicit `auto` follows content. Child sizes depend on content and alignment. |
| Root `x`, `y`, `right`, `bottom` | Pixels, spacing tokens or percentages of the canvas. Right and bottom insets apply when size is omitted. | `0` |
| Container `padding` | One pixel or token size, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| Container `background`, `border`, `border_width`, `radius` | Fill and outline colors, outline width in pixels, corner size. | No fill or border, width `1`, radius `0` |
| Size tokens | `xs`, `sm`, `md`, `lg`, `xl`, `xxl` for font size, padding, gaps and radius. Numeric values are pixels. | Display dependent |
| Stack `children`, `align`, `valign` | List in drawing order. Both axes allow `start` (also `left` or `top`), `center` (also `middle`), `end` (also `right` or `bottom`), `stretch`. | `[]`, `stretch` on both axes |
| Child `align_self`, `valign_self` | Same four alignment choices. | Inherit from stack |
| Child `position`, `x`, `y` | Omit position for automatic placement or use `absolute` with pixels, spacing tokens or percentages of the inner stack. | Automatic, offsets `0` |
| List `items`, `gap` | List of nodes and spacing in pixels or a size token. | `[]`, `0` |
| List `cols`, `max_cols` | Positive integer. Fixed `cols` overrides `max_cols`. | Automatic up to `1` |
| `overflow_counter`, `overflow_text` | `true` or `false` and a string with `{n}` for the hidden count. | `false`, `"+{n} more"` |
| `overflow_size`, `overflow_color` | Pixels or token and an ODL color. | `sm`, `black` |
| Text element `type`, `value`, `font` | `text` or `multiline`, a string to show, font filename or path. | Type and value required, font `ppb.ttf` |
| Text element `align`, `color` | `left`, `center`, `right` and an ODL color. Exact `text` also accepts `middle` and `end`. The container anchors `multiline` on the left. | `left`, `black` |
| Text element `stroke_width`, `stroke_fill` | Nonnegative pixels and a stroke color. | `0`, `white` |
| Text element `parse_colors` | `true` or `false` to interpret color tags. | `false` |
| Text `max_width`, `max_lines`, `truncate` | Width in pixels, spacing tokens or percent of canvas width. Positive line count in exact mode. Use `true` or `false` for one-line shortening. | No explicit limits, `false` |
| Text `spacing` | Pixels between lines. Keep successive baselines in order. | `5` |
| Multiline `delimiter`, `offset_y` | Nonempty separator string and nonnegative vertical step in pixels. Use a positive step to separate lines. | Exact mode strips newlines before splitting, so omitting the separator gives one line. Step `0`. Supply both fields for the default renderer path. |
| Text element `size`, `exact_layout`, text-only `clamp` | Pixels, percentage of canvas height or token for size. Exact mode takes `true` or `false`. If supplied, `clamp` overrides `max_lines`. Use a positive integer to limit lines. | `md`, `false`, no clamp |

</details>

### Position and scale containers

Top-level containers can use `x`, `y`, `w`, `h`, `right` and `bottom` to occupy part of the canvas.
You can mix them with hand-positioned ODL elements. Use `w` and `h` for frame size because some ODL elements
use `width` for stroke thickness. Give shapes without a natural size dimensions or room to grow.

Inside a payload, text defaults to `md` and scales with the display. Standalone `TextMeasurer` calls default to 20 px.
Tokens `xs`, `sm`, `md`, `lg`, `xl` and `xxl` scale text and icon sizes, padding, gaps and corner radii.
Pass `diagonal_in=2.9` to either payload API for a 2.9-inch display to enforce a 7-point minimum on text and icon
tokens. A point is 1/72 of an inch, so this keeps labels readable on dense displays. Numeric pixel sizes stay fixed. See [token sizes](../README.md#size-tokens) and the
[full dashboard payload](examples/dashboard.yaml).

## Exact text and colors

Use this optional feature when you need colored text to wrap or a stroke to fit inside a label.
Set `exact_layout: true` on individual `text` or `multiline` children to measure with the renderer's exact layout
rules. The renderer must expose `exact_layout` on `measure_text()`. Check the installed package before using
this option or `TextMeasurer`.

```python
from inspect import signature
from odl_renderer import measure_text

print("exact_layout" in signature(measure_text).parameters)
```

<details>
<summary>Python arguments and return values</summary>

`signature(measure_text).parameters` lists parameter names. The check takes no layout settings. A `True` result means the renderer exposes the `exact_layout` option.

</details>

If the check prints `False`, exact measurement raises `LayoutError`. You can still draw the first two examples.

### Wrap a warning and align an update

If the check prints `True`, replace `screen.yaml` with this example and run `python draw.py` again.
The update is shortened to 200 px and then aligned with the right edge of the 280 px column.

```yaml
- type: column
  w: 280
  gap: 8
  children:
    - type: text
      id: warning
      value: |-
        [red]Warning[/red]
        Kitchen temperature is above the target
      size: 22
      parse_colors: true
      align: center
      stroke_width: 1
      stroke_fill: black
      spacing: 4
      clamp: 3
      exact_layout: true
    - type: text
      id: update
      value: "Updated at 09:30 by the kitchen sensor"
      size: 18
      max_width: 200
      truncate: true
      align: right
      exact_layout: true
    - type: multiline
      id: details
      value: "Indoor 21°C|Outdoor 12°C"
      delimiter: "|"
      offset_y: 24
      size: 18
      exact_layout: true
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| Any node `type`, `id`, `visible` | Element or container name, optional unique string ID, `true` or `false`. | Type required, visible by default |
| Any node `w`, `h` | Pixels, spacing token, percentage such as `"50%"`, or `auto`. | Omitted root sizes fill the remaining canvas. Explicit `auto` follows content. Child sizes depend on content and alignment. |
| Root `x`, `y`, `right`, `bottom` | Pixels, spacing tokens or percentages of the canvas. Right and bottom insets apply when size is omitted. | `0` |
| Container `padding` | One pixel or token size, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| Container `background`, `border`, `border_width`, `radius` | Fill and outline colors, outline width in pixels, corner size. | No fill or border, width `1`, radius `0` |
| Size tokens | `xs`, `sm`, `md`, `lg`, `xl`, `xxl` for font size, padding, gaps and radius. Numeric values are pixels. | Display dependent |
| Linear container `type`, `children`, `gap` | `row` or `column`, a list of nodes, space between them in pixels or a size token. | Empty list, gap `0` |
| Row or column `justify` | `start`, `center`, `end`, `space-between` | `start` |
| Row or column `align`, child `align_self` | `start` (also `left` or `top`), `center` (also `middle`), `end` (also `right` or `bottom`), `stretch` | Row `center`, column `stretch`, child inherits |
| Child `grow` | Nonnegative weight. Use `type: spacer` for empty space. | `0`, except spacers and fixed grids default to `1` |
| Text element `type`, `value`, `font` | `text` or `multiline`, a string to show, font filename or path. | Type and value required, font `ppb.ttf` |
| Text element `align`, `color` | `left`, `center`, `right` and an ODL color. Exact `text` also accepts `middle` and `end`. The container anchors `multiline` on the left. | `left`, `black` |
| Text element `stroke_width`, `stroke_fill` | Nonnegative pixels and a stroke color. | `0`, `white` |
| Text element `parse_colors` | `true` or `false` to interpret color tags. | `false` |
| Text `max_width`, `max_lines`, `truncate` | Width in pixels, spacing tokens or percent of canvas width. Positive line count in exact mode. Use `true` or `false` for one-line shortening. | No explicit limits, `false` |
| Text `spacing` | Pixels between lines. Keep successive baselines in order. | `5` |
| Multiline `delimiter`, `offset_y` | Nonempty separator string and nonnegative vertical step in pixels. Use a positive step to separate lines. | Exact mode strips newlines before splitting, so omitting the separator gives one line. Step `0`. Supply both fields for the default renderer path. |
| Text element `size`, `exact_layout`, text-only `clamp` | Pixels, percentage of canvas height or token for size. Exact mode takes `true` or `false`. If supplied, `clamp` overrides `max_lines`. Use a positive integer to limit lines. | `md`, `false`, no clamp |

</details>

- **Line breaks and wrapping.** Exact `text` keeps explicit newlines and wraps colored markup to the available width.
  `spacing` adjusts line spacing. Stroke width contributes to the measured bounds.
- **Line limits.** Use `max_lines: 2` or `clamp: 2` on a `text` child. When both are present, `clamp` wins.
  An empty, invalid or nonpositive line count means unlimited lines. Use `truncate: true` for one shortened line.
- **Colors and alignment.** With `parse_colors: true`, use tags such as `[red]Hot[/red]`. Centered and right-aligned
  colored text follows the same positioning as plain text, including on the default path. Colored text needs
  exact layout to wrap. Text `align` positions lines inside the frame. Container alignment positions the frame.
- **Multiline.** Use an explicit delimiter to separate lines and `offset_y` for their vertical step.
  `multiline` never wraps and ignores `max_width`, `max_lines` and `truncate`.

Continue to [Calculate positions and sizes](geometry.md)
