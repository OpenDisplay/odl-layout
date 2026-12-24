[![PyPI version](https://img.shields.io/pypi/v/odl-layout.svg)](https://pypi.org/project/odl-layout/)
[![Python versions](https://img.shields.io/pypi/pyversions/odl-layout.svg)](https://pypi.org/project/odl-layout/)
[![Lint](https://github.com/OpenDisplay/odl-layout/actions/workflows/lint.yml/badge.svg)](https://github.com/OpenDisplay/odl-layout/actions/workflows/lint.yml)
[![Tests](https://github.com/OpenDisplay/odl-layout/actions/workflows/test.yml/badge.svg)](https://github.com/OpenDisplay/odl-layout/actions/workflows/test.yml)

# odl-layout

Responsive layouts for the [OpenDisplay Language (ODL)](https://opendisplay.org/protocol/open-display-language.html).

**odl-layout** lets you describe a screen with rows, columns, grids and lists instead of pixel coordinates. It
measures your content, works out where everything goes, and hands plain ODL elements to
[odl-renderer](https://github.com/OpenDisplay/odl-renderer). The same payload fits a 4" tag and a 13" panel.

<table>
  <tr>
    <td><img src="https://raw.githubusercontent.com/OpenDisplay/odl-layout/main/docs/screenshots/dashboard_800x480.png" alt="Dashboard at 800x480"></td>
    <td><img src="https://raw.githubusercontent.com/OpenDisplay/odl-layout/main/docs/screenshots/dashboard_400x300.png" alt="Dashboard at 400x300"></td>
  </tr>
  <tr>
    <td align="center">800 × 480</td>
    <td align="center">400 × 300</td>
  </tr>
</table>

One [payload](docs/examples/dashboard.yaml), two displays. Nothing in it is positioned by hand. On the small screen
the text shrinks, the calendar wraps into narrower columns and reports what didn't fit. It also renders at
[1972 × 1404](docs/screenshots/dashboard_1972x1404.png) and [1200 × 1600](docs/screenshots/dashboard_1200x1600.png).

The [Lean Taffy specification](LAYOUT.md) and [engine backlog](LAYOUT_BACKLOG.md)
describe proposed additions. The examples below use the existing engine.

## Features

- **Containers**: `row`, `column`, `stack`, `grid` and `list`, with gaps, padding, alignment and `grow`
- **Content-aware**: text is measured with the renderer's own fonts, wrapped and clamped to fit its box
- **Resolution-independent**: size tokens (`sm`, `md`, `lg`, …) scale with the display
- **Lists that fit**: `list` picks the best column count and shows "+N more" for what doesn't fit
- **Plain ODL out**: the output is an ordinary element list you can print, diff and hand-edit
- **Mix freely**: containers and hand-placed elements can share one payload

## Installation

```bash
uv add odl-layout
# or
pip install odl-layout
```

### From source

Platforms without a prebuilt wheel, and development installs, need [Rust](https://rustup.rs) 1.85 or newer. The
layout engine includes a small native module, built from [`rust/`](rust). In a checkout, `uv sync --all-extras`
builds it. Run that again after changing the Rust code to rebuild it. Without Rust, the installation stops at once and says
so. If you use rustup, it downloads the version pinned in `rust-toolchain.toml` by itself, but only in a checkout.

## Quickstart

```python
import asyncio
from odl_layout import layout
from odl_renderer import generate_image

payload = [
    {
        "type": "column",
        "padding": "md",
        "gap": "sm",
        "children": [
            {"type": "text", "value": "21.5°", "size": "xxl"},
            {"type": "text", "value": "Light rain from 16:00"},
            {"type": "progress_bar", "progress": 72, "h": "md", "fill": "red"},
        ],
    }
]


async def main():
    elements = layout(payload, 800, 480)  # plain ODL, positioned for 800x480
    image = await generate_image(width=800, height=480, elements=elements)
    image.save("output.png")


asyncio.run(main())
```

`layout()` is synchronous but reads font files. In async code, run it in an executor.

## Containers

| Container          | Use it for                                                    |
|--------------------|---------------------------------------------------------------|
| [`column`](#column) | Stacking things top to bottom                                 |
| [`row`](#row)       | Putting things side by side                                   |
| [`stack`](#stack)   | Layering things on top of each other, or free placement in a box |
| [`grid`](#grid)     | Equal tiles in a fixed number of columns                      |
| [`list`](#list)     | Many similar items that may not all fit                       |
| [`spacer`](#spacer) | Pushing neighbours apart                                      |

Anything that isn't a container is a regular [ODL element](https://github.com/OpenDisplay/odl-renderer#element-types),
placed by its parent. Leave out its position fields; layout fills them in.

---

## Reference

### Sizing

Every node, container or element, accepts:

| Field        | Default   | Notes                                                                     |
|--------------|-----------|---------------------------------------------------------------------------|
| `w`, `h`     | content   | Pixels, `"50%"` of the parent's inner box, or `auto`                      |
| `grow`       | `0`       | Takes a share of the leftover space; `grow: 2` gets twice as much as `grow: 1` |
| `align_self` | parent's  | Overrides the parent's `align` for this node                              |

Sizes are `w` / `h` rather than `width` / `height` because many ODL elements already use `width` for line thickness.

### Size tokens

`size` (text and icons), `gap`, `padding` and `radius` accept tokens that scale with the display's short side:

| Token | Text small / medium / large | Spacing small / medium / large |
|-------|-----------------------------|--------------------------------|
| `xs`  | 9 / 12 / 24                 | 2 / 2 / 4                      |
| `sm`  | 12 / 16 / 32                | 3 / 4 / 8                      |
| `md`  | 15 / 20 / 40                | 6 / 8 / 16                     |
| `lg`  | 21 / 28 / 56                | 9 / 12 / 24                    |
| `xl`  | 30 / 40 / 80                | 12 / 16 / 32                   |
| `xxl` | 48 / 64 / 128               | 18 / 24 / 48                   |

**small**: short side ≤ 300 px (e.g. 400 × 300) · **medium**: ≤ 600 px (e.g. 800 × 480) · **large**: bigger
(e.g. 1972 × 1404, 1200 × 1600). Plain numbers are always pixels. Text without a `size` uses `md`.

Pixel counts say nothing about how large text is on the wall: 12 px is fine on a 7.5" panel and hard to read on a
dense 2.9" tag. Pass the display's diagonal to keep tokens readable:

```python
elements = layout(payload, 296, 128, diagonal_in=2.9)
```

With `diagonal_in` (inches), text and icon size tokens never resolve below 7 points on that display. On the tag above
that is 11 px, so `xs` becomes 11 instead of 9. Sizes given as plain numbers stay exactly that many pixels, and
spacing tokens are not affected. `layout_report()` takes the same argument.

### Placing a container

A container at the top level of the payload fills the whole canvas. To give it a region instead:

| Field             | Notes                                                       |
|-------------------|-------------------------------------------------------------|
| `x`, `y`          | Top-left corner, pixels or `"%"` of the canvas              |
| `w`, `h`          | Size; `auto` shrinks to the content                         |
| `right`, `bottom` | Distance from the canvas edge, instead of `w` / `h`         |

Containers nested inside other containers are placed by their parent.

### Container styling

| Field          | Notes                                              |
|----------------|----------------------------------------------------|
| `padding`      | One value, `[vertical, horizontal]` or `[top, right, bottom, left]` |
| `background`   | Fill color behind the container                    |
| `border`       | Outline color                                      |
| `border_width` | Outline thickness (default `1`)                    |
| `radius`       | Corner radius                                      |

### Layout report

`layout_report()` takes the same arguments as `layout()` and also tells you what the engine worked out. Give a node an
`id` to find out where it ended up:

```python
from odl_layout import layout_report

report = layout_report(
    [{"type": "column", "children": [{"type": "text", "value": "21.5°", "size": "xxl", "id": "temperature"}]}],
    800,
    480,
)
report.elements  # the same list layout() returns
report.boxes["temperature"]  # Box(x=0, y=0, w=800, h=...)
```

| Field       | Notes                                                                                      |
|-------------|--------------------------------------------------------------------------------------------|
| `elements`  | The positioned ODL elements, identical to the result of `layout()`                         |
| `boxes`     | Outer box (`x`, `y`, `w`, `h`) of every placed node with an `id`                          |
| `overflows` | One entry per row, column or grid too small for its children along the direction it places them in: `node_id`, `container`, `axis`, `needed` and `available` pixels |
| `dropped`   | `id` of every node left out of a [fixed grid](#fixed-grids) because it found no room       |
| `frame_overflows` | Every frame that is too small, on both axes and including text. See [below](#what-does-not-fit) |

An `id` works on containers and on elements inside them, and is not passed on to the renderer. Hidden nodes are not
reported. An `id` must be a non-empty string, and using the same one twice raises `LayoutError`.

Overflowing content is still drawn; the report lets a caller react, for example by leaving something out and laying out
again.

### What does not fit

`frame_overflows` has one entry per frame and axis, a container before its children:

```python
for overflow in report.frame_overflows:
    print(overflow.node_id, overflow.code, overflow.axis, overflow.excess)  # e.g. temperature content width 40
```

| Field                             | Notes                                                                       |
|-----------------------------------|-----------------------------------------------------------------------------|
| `node_id`, `node_type`            | The container or leaf whose frame is too small. The id is `None` without one |
| `code`                            | `"children"`: a container is too small for its children, gaps included. `"content"`: a leaf is larger than its frame |
| `axis`                            | `"width"` or `"height"`                                                     |
| `available`, `required`, `excess` | Pixels. The space of a container is what its padding leaves                 |

- Only what is drawn counts, so `required` ends where the ink of the last letters, the last icon or the last
  background ends. Room that the font keeps below its letters, spacers, and padding or empty containers without a
  background may hang out. `overflows` counts their full frames, and it leaves out the gaps of a row or column. So one
  of the two can have an entry that the other has not.
- A container limits most children to its own size. Then the child has the entry, because its frame is too small.
- Text counts as it is drawn. `clamp` and `truncate` shorten it. `max_lines` does so only with
  [`exact_layout`](#measuring-and-fitting-text); without it, all lines are drawn.
- Entries are exact, so an excess of 1 px is possible. Ignore small ones if that suits your use.
- `icon`, `qrcode` and `line` are drawn around the middle of their frame. They have an entry when they are larger than
  it. `polygon` counts from the corner of its frame to its furthest point on the right and below. The other shapes
  are drawn to fit their frame.

When the library cannot know what is drawn, it gives no entry:

- Elements that the renderer refuses.
- Icons from a set that you pass to the renderer, unless their frame starts at or beyond the edge of the container.
  Then they are lost for sure, but not how much of them, so `required` ends at the first pixel of that frame. It is
  the least that is needed.
- Without FriBidi, the renderer can draw text that it wrapped or shortened some pixels too wide. That gives no entry
  either, because more room would not help.
- Ink that leaves its frame at the left or top does not count. Some letters do so by 1 to 2 px, and a stroke without
  `exact_layout` by its width. Text with `parse_colors` and `align` but without `exact_layout` can do so by far more,
  because the renderer aligns it once again.
- Also left out: nodes that were dropped or hidden, children of a `stack` with `position: absolute`, whose place was
  chosen, and top-level containers larger than the canvas.

---

## Layout

### `column`

Stacks children from top to bottom. Children are as wide as the column unless `align` says otherwise.

| Field      | Default     | Notes                                                        |
|------------|-------------|--------------------------------------------------------------|
| `children` | —           | Nodes to stack                                               |
| `gap`      | `0`         | Space between children                                       |
| `justify`  | `"start"`   | Vertical: `"start"`, `"center"`, `"end"`, `"space-between"`  |
| `align`    | `"stretch"` | Horizontal: `"start"`, `"center"`, `"end"`, `"stretch"`      |

```yaml
- type: column
  x: 16
  y: 16
  w: 70%
  h: auto
  padding: md
  gap: sm
  border: black
  radius: sm
  children:
    - type: text
      value: Living room
      size: lg
    - type: text
      value: 21.5° · 48% humidity
    - type: progress_bar
      progress: 64
      h: md
      fill: red
```

![column example](https://raw.githubusercontent.com/OpenDisplay/odl-layout/main/docs/screenshots/column.png)

---

### `row`

Places children side by side. Use `grow` to let a child take the remaining width.

| Field      | Default    | Notes                                                        |
|------------|------------|--------------------------------------------------------------|
| `children` | —          | Nodes to place                                               |
| `gap`      | `0`        | Space between children                                       |
| `justify`  | `"start"`  | Horizontal: `"start"`, `"center"`, `"end"`, `"space-between"` |
| `align`    | `"center"` | Vertical: `"start"`, `"center"`, `"end"`, `"stretch"`        |

```yaml
- type: column
  padding: md
  gap: md
  children:
    - type: row
      gap: md
      children:
        - type: icon
          value: thermometer
          size: xl
        - type: text
          value: Outside
          grow: 1
        - type: text
          value: 12.4°
          size: xl
    - type: row
      gap: md
      children:
        - type: icon
          value: water-percent
          size: xl
        - type: text
          value: Humidity
          grow: 1
        - type: text
          value: 81%
          size: xl
```

![row example](https://raw.githubusercontent.com/OpenDisplay/odl-layout/main/docs/screenshots/row.png)

---

### `stack`

Layers children on top of each other in the same box. By default each child fills the box. A child with
`position: absolute` is placed at its own `x` / `y` inside the box, which is handy for badges and corner labels.

| Field      | Default     | Notes                                                                 |
|------------|-------------|-----------------------------------------------------------------------|
| `children` | —           | Nodes to layer, first one at the bottom                              |
| `align`    | `"stretch"` | Horizontal: `"start"`, `"center"`, `"end"`, `"stretch"`               |
| `valign`   | `"stretch"` | Vertical: `"start"`, `"center"`, `"end"`, `"stretch"`                 |

Children can override the stack with `align_self` / `valign_self`. Absolute children take `x`, `y` (pixels or `"%"`
of the stack), and optionally `w` and `h`.

```yaml
- type: stack
  x: 10%
  y: 10%
  w: 80%
  h: 80%
  align: center
  valign: center
  border: black
  radius: md
  children:
    - type: text
      value: Front door is open
      size: lg
    - type: text
      value: 3 min
      size: sm
      color: red
      position: absolute
      x: 8
      y: 6
```

![stack example](https://raw.githubusercontent.com/OpenDisplay/odl-layout/main/docs/screenshots/stack.png)

---

### `grid`

Splits the width into equal columns and fills them row by row. Rows stretch to fill the grid's height, so tiles
line up.

| Field      | Default | Notes                                        |
|------------|---------|----------------------------------------------|
| `children` | —       | Nodes to place in the cells                  |
| `cols`     | `1`     | Number of columns                            |
| `gap`      | `0`     | Space between cells, both directions         |
| `rows`     | —       | Number of rows; makes the grid [fixed](#fixed-grids) |

A child with `span: 2` takes two cells in its row.

```yaml
- type: grid
  cols: 3
  gap: sm
  padding: sm
  children:
    - type: column
      padding: sm
      border: black
      children:
        - {type: text, value: Solar, size: xs}
        - {type: text, value: 14.2 kWh, size: lg}
    - type: column
      padding: sm
      border: black
      children:
        - {type: text, value: Grid, size: xs}
        - {type: text, value: 3.1 kWh, size: lg}
    - type: column
      padding: sm
      border: black
      children:
        - {type: text, value: Battery, size: xs}
        - {type: text, value: 86%, size: lg}
    - type: column
      span: 2
      padding: sm
      background: black
      children:
        - {type: text, value: Consumption, size: xs, color: white}
        - {type: text, value: 9.8 kWh, size: lg, color: white}
    - type: column
      padding: sm
      border: black
      children:
        - {type: text, value: Car, size: xs}
        - {type: text, value: 42%, size: lg}
```

![grid example](https://raw.githubusercontent.com/OpenDisplay/odl-layout/main/docs/screenshots/grid.png)

#### Fixed grids

With `rows`, the grid is divided into `cols` × `rows` equal cells that fill its box, whatever the content. A child
covers a block of cells: `span` columns wide and `row_span` rows tall, including the gaps in between.

```yaml
- type: grid
  cols: 4
  rows: 2
  gap: sm
  children:
    - {type: column, id: weather, span: 2, row_span: 2, children: [...]}
    - {type: column, id: temperature, children: [...]}
    - {type: column, id: humidity, children: [...]}
    - {type: column, id: calendar, span: 2, children: [...]}
```

Children are placed in the order given. Each takes the first free block at or after the cell where the one before it
was placed, so nothing moves backwards. A child that finds no free block is left out, and a later, smaller one may
still fit. Children that were left out are listed by `id` in the `dropped` field of the
[layout report](#layout-report). A `span` or `row_span` larger than the grid is cut to the grid's size.

`row_span` is only valid in a grid with `rows`.

A fixed grid has no content size of its own. Next to other children in a row or column it takes the space that is left,
as if it had `grow: 1`; give it `w`, `h` or your own `grow` to change that. If it ends up with no room for its cells,
all its children are left out and reported as dropped.

---

### `list`

Flows items top to bottom, then into the next column. Items that don't fit are left out; with `overflow_counter`
the list says how many.

| Field              | Default        | Notes                                                             |
|--------------------|----------------|-------------------------------------------------------------------|
| `items`            | —              | Nodes to list                                                     |
| `max_cols`         | `1`            | Uses up to this many columns, whichever shows the most items      |
| `cols`             | —              | Always use exactly this many columns (instead of `max_cols`)      |
| `gap`              | `0`            | Space between items and columns                                   |
| `overflow_counter` | `false`        | Add a line for the hidden items                                   |
| `overflow_text`    | `"+{n} more"`  | Counter text; `{n}` is the number hidden                          |
| `overflow_size`    | `"sm"`         | Counter text size                                                 |

```yaml
- type: list
  padding: md
  max_cols: 2
  gap: xs
  overflow_counter: true
  items:
    - {type: text, value: "09:00  Standup"}
    - {type: text, value: "10:30  Dentist"}
    - {type: text, value: "12:00  Lunch with Sam"}
    - {type: text, value: "13:00  Review PR"}
    - {type: text, value: "14:30  Groceries"}
    - {type: text, value: "15:00  Call plumber"}
    - {type: text, value: "16:00  Pick up parcel"}
    - {type: text, value: "17:30  Gym"}
    - {type: text, value: "18:00  Water plants"}
    - {type: text, value: "19:00  Dinner"}
    - {type: text, value: "20:00  Book club"}
    - {type: text, value: "21:00  Take out bins"}
    - {type: text, value: "22:00  Backup NAS"}
    - {type: text, value: "23:00  Lights off"}
    - {type: text, value: "23:30  Lock doors"}
    - {type: text, value: "07:00  Alarm"}
    - {type: text, value: "07:30  Feed cat"}
    - {type: text, value: "08:00  Bus"}
```

![list example](https://raw.githubusercontent.com/OpenDisplay/odl-layout/main/docs/screenshots/list.png)

---

### `spacer`

An empty node with `grow: 1`. In a row or column it pushes its neighbours apart.

```yaml
- type: column
  padding: md
  children:
    - type: text
      value: Next bin collection
      size: lg
    - type: spacer
    - type: row
      children:
        - type: text
          value: Paper
          size: xl
        - type: spacer
        - type: text
          value: Tomorrow
          size: xl
          color: red
```

![spacer example](https://raw.githubusercontent.com/OpenDisplay/odl-layout/main/docs/screenshots/spacer.png)

---

## Elements inside containers

These ODL elements can be placed by a container: `text`, `multiline`, `icon`, `icon_sequence`, `qrcode`, `dlimg`,
`rectangle`, `ellipse`, `progress_bar`, `plot`, `line`, `circle`, `arc` and `polygon`. Their position fields are
filled in from the box they get. Shapes like `rectangle` and `progress_bar` have no natural size, so give them
`w` / `h` or `grow`.

A few element fields behave differently inside a container:

| Element   | Field       | Notes                                                              |
|-----------|-------------|--------------------------------------------------------------------|
| `text`    | `clamp`     | Maximum number of lines; the last one ends in `...`                |
| `text`    | `truncate`  | Keep to one line, ending in `...`                                  |
| `text`    | `align`     | `"center"` or `"right"` aligns the text within its box             |
| `line`    | `vertical`  | `true` draws a vertical divider, e.g. between items in a row       |
| `polygon` | `points`    | Relative to the box; `"%"` values refer to the box size            |

Text with `parse_colors` is measured but not wrapped, unless it has `exact_layout`. `diagram`, `debug_grid` and
`rectangle_pattern` only work at the top level of the payload.

### Exact text

Set `exact_layout: true` on a `text` or `multiline` child to measure it exactly as the renderer draws it. Line breaks
in `value` are kept, color markup wraps like other text, and the box includes the stroke. The emitted element carries
`exact_layout`, so the renderer lays out the same lines. A `text` also carries its `max_width` and its `max_lines`
(from `clamp`, or from `max_lines` without a `clamp`), which do not apply to `multiline`. An empty, invalid, zero or
negative number of lines means no limit.

This needs an odl-renderer whose `measure_text()` has the `exact_layout` option, which 0.5.19 does not have yet. With an
older one, `layout()` raises a `LayoutError` that says so. Text without the option is laid out as before.

## Measuring and fitting text

`TextMeasurer` measures single `text` and `multiline` elements, always with `exact_layout`. `fit()` searches
for the largest font size that fits a space:

```python
from odl_layout import TextMeasurer

element = {"type": "text", "value": "Living room", "x": 10, "y": 10, "size": 40, "font": "ppb.ttf"}
fit = TextMeasurer(font_dirs).fit(element, width=120, height=50, min_size=14)

fit.element  # draw this: a copy with the chosen size, max_width and exact_layout
for overflow in fit.overflows:
    print(overflow.axis, overflow.available, overflow.required, overflow.excess)  # e.g. height 50 62 12
```

| `TextFit`   | Notes                                                                                          |
|-------------|------------------------------------------------------------------------------------------------|
| `element`   | Copy of the element that draws exactly what was measured; position and anchor are kept         |
| `size`      | Chosen font size                                                                               |
| `metrics`   | The renderer's `TextMetrics`: `width`, `height`, `lines`, `ascent`, `descent` and `baseline`   |
| `fits`      | Whether the drawn text stays inside the space                                                  |
| `overflows` | One entry per axis (`"width"`, `"height"`) on which it does not, in pixels                     |
| `shortened` | Whether `max_lines` or `truncate` had to cut the text                                          |

- The search assumes that text takes no less room at a larger size. That held for every font tried, but
  nothing guarantees it. With another font the result can be smaller than possible.
- Text is made smaller first, down to `min_size`, and only then cut by `max_lines` or `truncate`.
- Leave out `min_size` to measure at the element's own `size`. A `size` below `min_size` is kept.
- Leave out `width` or `height` for no limit on that axis. The own `max_width` of a `text` also applies.
- `max_width`, `max_lines` and `truncate` only apply to `text`. The renderer ignores them on `multiline`, which never
  wraps.
- `size`, `max_width` and the limits are pixels. Size tokens and percentages only work in containers.
- Text widths, and so layouts, can differ between systems: Pillow shapes text with Raqm where FriBidi is installed, and
  with its simpler basic engine elsewhere.
- Errors in the element raise `LayoutError`. A font that cannot be loaded, or not at that size, raises
  `ValueError`.

`measure(leaf, constraints)` returns a `MeasuredSize` without changing the font size. `Constraints` holds the known
`width` and `height`, if any, and the available space per axis: pixels, `ContentSize.MIN_CONTENT` (for text, the
longest word) or `ContentSize.MAX_CONTENT` (no wrapping, the default).

Measurements are kept in a cache of 8 MiB that all measurers and `layout()` share. Pass
`cache=TextCache(max_bytes)` for a separate one. A measurer is cheap and can be used from several threads. Create one
per render, so that it notices fonts added to a directory. A replaced font file is noticed by itself.

## Automatic geometry

`resolve_layout()` computes where the parts of a [`box`](LAYOUT.md) go, without drawing them. It is separate from
`layout()`, which does not accept `box` yet. A `box` arranges its children in one of three modes:

| `display` | Arrangement                                                                                     |
|-----------|-------------------------------------------------------------------------------------------------|
| `flex`    | In a row or a column, optionally wrapping, with `grow`, `shrink`, `justify` and `align`         |
| `grid`    | Into the next free cells of `columns` and `rows`, from left to right, over `span` and `row_span` |
| `masonry` | Each into the shortest of its `columns`, below what is there                                    |

```python
from odl_layout import MeasuredSize, resolve_layout

tree = {
    "type": "box",
    "id": "card",
    "display": "flex",
    "direction": "column",
    "padding": 8,
    "gap": 4,
    "children": [
        {"type": "text", "id": "title", "value": "Living room"},
        {"type": "plot", "id": "history", "grow": 1},
    ],
}


def measure(leaf, constraints):
    return MeasuredSize(90, 20) if leaf["type"] == "text" else MeasuredSize(0, 0)


result = resolve_layout(tree, 200, 120, measure=measure)
result.boxes["title"]  # Box(x=8, y=8, w=184, h=20)
result.boxes["history"]  # Box(x=8, y=32, w=184, h=80)
```

- Every node needs a `type` and a unique `id`. A `box` has only `visible`, `children` and the properties of the
  [layout schema](#layout-schema). Any other type is a leaf. It takes the schema's child properties, such as `w` or
  `grow`, and `resolve_layout()` ignores its other fields.
- Columns and rows keep their share whatever they hold, so a wide child overflows its column.
- In `masonry`, the next child goes into the next of several equally short columns, starting again at the left.
- `aspect_ratio` takes precedence over filling the available space, also after `grow` and `shrink`. A limit on one side
  then also limits the other: a ratio of 2 with `w: 100` and `max_h: 20` gives 40 × 20 px. Outside flex, a limit in
  percent may limit only its own side.
- Sizes are pixels or percentages. Size tokens such as `md` belong to `layout()`.
- The tree is never changed, and templates in it are not evaluated.
- An invalid tree raises `LayoutError`, naming the node and field.

| `LayoutGeometry` | Notes                                                                                             |
|------------------|---------------------------------------------------------------------------------------------------|
| `boxes`          | `Box` of every placed node by `id`, in whole pixels from the top left corner of the request       |
| `overflows`      | Frames that are too small: `node_id`, `code`, `axis`, `available`, `required` and `excess` pixels |
| `unplaced`       | Nodes without a box: `node_id` and `reason`, for now always `"hidden"` because of `visible: false` |

| `code`       | `node_id`         | Meaning                                                          |
|--------------|-------------------|------------------------------------------------------------------|
| `"children"` | A box             | Its children need more than the space inside its padding         |
| `"content"`  | A leaf            | What it draws in its final frame is larger than the frame        |
|              | A child of a grid | It is larger than its cell, or than its column in `masonry`      |
| `"root"`     | The top-level box | It is larger than the `width` and `height` passed                |

A child that leaves both its cell and the grid gives an entry for each. Overflow never moves, cuts or drops a node. Positions can be negative, because centered children that do not fit hang
out on both sides. Nodes that share an edge share its pixel, so equal children can differ by one pixel.

`measure(leaf, constraints)` returns the size of a leaf. `constraints` holds the known `width` and `height`, or `None`,
and the space per axis: pixels or a `ContentSize`. It is called several times per leaf, finally with the size of the
frame as the available space. Return what the content needs there, and a larger size is reported as overflow. If less
of it is visible, add `drawn=(width, height)`: how far the drawn pixels reach from the top left corner of the content.
Then only those count as overflow. `drawn` never moves anything. [`TextMeasurer.measure`](#measuring-and-fitting-text)
does all this for text, whose letters often end well above the bottom of their line. Exceptions in the callback reach
the caller unchanged.

`resolve_layout()` is synchronous, releases the GIL while it computes and can run in several threads, or inside its own
callback. A layout has at most 5000 nodes and 32 levels, including those of the layouts whose callback it runs in.
The `row_span` of all children of a grid can add up to at most 9999. Sizes go up to 10 000 px. A layout that extends
beyond 1 000 000 px raises `LayoutError`.

The work of a layout is limited too, because boxes inside boxes that wrap can be laid out thousands of times. The limit
counts the children that boxes lay out, the tracks of grids and masonry, and the calls of `measure`, not the time, so
the same tree gives the same answer on every computer. On a PC the engine reaches it in about a second and raises
`LayoutError`. An ordinary layout of 5000 nodes needs less than a fifth of it. The time spent inside `measure` is not
limited: measuring a text of 300 words can take 10 ms, and a leaf is measured several times. `TextMeasurer` remembers
its results, so mainly the first time at each width counts. Keep long texts few, or limit them in your callback.

## Mixing with plain ODL

Containers and hand-placed elements can share one payload:

- **Order is paint order.** Each container is replaced, in place, by the elements it lays out.
- **Top-level elements are left alone.** They keep their own coordinates and layout doesn't avoid them.
- **Inside a container, layout decides positions.** Any `x` / `y` set on a child is replaced (with a warning).
  To place something freely inside a region, use a [`stack`](#stack) with an absolute child.
- **Auto-stacking continues below a container.** A `text`, `multiline` or `line` without `y` that follows a
  container starts below it. Give the container `h: auto` so it doesn't take the whole canvas.
- **Hidden children take no space.** `visible: false` removes the child and its gap.

## Home Assistant

Template values are filled in before layout runs, so text is measured with the real sensor values. Call
`layout()` with the canvas size after rotation, right before rendering:

```python
elements = await hass.async_add_executor_job(layout, payload, width, height, font_dirs)
image = await generate_image(width=width, height=height, elements=elements, font_dirs=font_dirs)
```

## Layout schema

The properties of the [`box` container](LAYOUT.md) are defined in
[`layout.yml`](src/odl_layout/schema/layout.yml). A JSON Schema (draft 2020-12) is generated from it. Both files ship
in the package, so tools can read them offline. `resolve_layout()` accepts all of them, `layout()` does not accept `box`
yet.

```python
from odl_layout.schema import definitions_yaml, json_schema, schema_version, validate_child, validate_container

schema_version()  # "1.0", independent of the package version
json_schema()  # the JSON Schema as a dict
definitions_yaml()  # the text of layout.yml

validate_container({"display": "grid", "columns": ["1fr", "1fr", "1fr"], "gap": 8})
validate_child({"span": 2}, parent="grid")
validate_container({"display": "flex", "grow": 1}, parent="flex")  # a box inside a box
validate_child({"w": "50% - 8"}, parent="flex")  # raises LayoutError, naming the field
```

The validators take only layout properties, without fields such as `type`, `id` or `children`, and do not evaluate
templates. The JSON Schema is read once, when `odl_layout.schema` is imported, so validating does no file access. Import
the module outside an event loop. `definitions_yaml()` reads its file on each call.

In the JSON Schema, `x-version` holds the version and `x-kind` tells the entries of `$defs` apart:

| `x-kind`   | Entry                          | Annotations                                                            |
|------------|--------------------------------|------------------------------------------------------------------------|
| `value`    | A kind of value, e.g. `pixels` | `x-unit`: `px`, `%` or `fr`                                            |
| `property` | A property, e.g. `row_gap`     | `x-roles`: `container`, `child`; `x-modes`: `display` of the box, or of the parent for a child; `x-fallback`: property that applies when this one is left out, for a child the parent's |
| `node`     | All properties of one node     | `x-display`: its own mode; `x-parent`: mode of the box it is in        |

Use the node `<mode>_container` for a top-level box, `<mode>_child` for an element in a box and
`<mode>_container_in_<mode>` for a nested box, where a mode is `flex`, `grid` or `masonry`. Nodes have
`additionalProperties: false`. To add fields of your own, copy a node's `properties` and `required` into your schema,
because combining it through `allOf` rejects them. Strict validators may need the `x-` annotations declared.

## Development

```bash
uv sync --all-extras
uv run pytest
uv run prek run --all-files                 # ruff, ruff-format, mypy
uv run python scripts/generate_screenshots.py
uv run python scripts/generate_schema.py    # after editing src/odl_layout/schema/layout.yml
uv run python scripts/generate_notices.py   # after changing Cargo.lock or rust-toolchain.toml
```

[`rust-toolchain.toml`](rust-toolchain.toml) pins the Rust version of a checkout and of the released wheels, because
`THIRD_PARTY_NOTICES.txt` lists the parts of its standard library. [rustup](https://rustup.rs) installs that version by
itself.

Screenshots are rendered from the YAML examples in this README and from
[`docs/examples/dashboard.yaml`](docs/examples/dashboard.yaml).

## Releasing

For maintainers. Merging the release PR creates the tag and the GitHub release, but nothing reaches PyPI until somebody
publishes the files of a tested candidate. Build and approve the candidate **before** merging the release PR, so a
candidate that fails its tests never becomes a tag. The tag and the GitHub release therefore appear shortly before the
files are on PyPI.

### One-time setup

Both halves are needed before the first release. With only one of them, anyone with write access can publish from a
branch by editing the workflow there.

- **GitHub:** create the environment `pypi` with required reviewers, limit its deployments to the branch `main`, and
  preferably do not let administrators bypass the rules.
- **PyPI:** add a trusted publisher for this repository with the workflow `release.yml` and the environment `pypi`. This
  can be done at any time. Remove the existing publisher without an environment only once `candidate.yml` and the new
  `release.yml` are on `main`, because the old `release.yml` there publishes without an environment. Remove it before
  the first release with the new workflows.

### Each release

1. **Build.** Once the release PR has its `chore: sync uv.lock` commit, build the candidate from its branch:

   ```bash
   gh workflow run candidate.yml --ref release-please--branches--main--components--odl-layout
   ```

   The run stops if the branch lacks commits of `main`, because the merged source would then differ from the candidate.
   release-please does not update its PR for commits outside the changelog, such as `chore:`. Update the branch and run
   it again:

   ```bash
   gh api -X PUT repos/OpenDisplay/odl-layout/pulls/<PR number>/update-branch
   ```

   The run builds and tests the six wheels and the source distribution with the same jobs as a pull request. If one of
   them fails, there is no candidate. Otherwise it stores the artifact `candidate`. It holds `dist/` and `record.json`,
   which lists the version, revision, run id, filenames and SHA-256 hashes.

2. **Check.** Download the candidate and save the hashes of the files you are about to test:

   ```bash
   gh run download <run id> --name candidate --dir candidate
   (cd candidate/dist && sha256sum *) > approved.txt
   ```

   Compare `record.json` with the run, the release PR and `approved.txt`, then install and test the files.

3. **Merge.** Check right before merging that `main` has not moved. This must print `0`:

   ```bash
   gh api repos/OpenDisplay/odl-layout/compare/main...<revision> --jq .behind_by
   ```

   Otherwise update the branch and start again at step 1. The merge below is refused if the PR's latest commit is not
   the candidate's revision:

   ```bash
   gh pr merge <PR number> --merge --match-head-commit <revision>
   ```

4. **Publish** the approved files once the tag exists:

   ```bash
   gh workflow run release.yml --ref main -f run_id=<run id> -f revision=<revision> -f version=<version> \
     -f hashes="$(cat approved.txt)"
   ```

   It uploads exactly those files. It stops before uploading if a file, hash, version, run or revision differs, if the
   artifact has expired, or if the tag's source tree differs from the candidate's.

### When something went wrong

- **The tag differs from the candidate, or the artifact has expired:** build a new candidate with
  `--ref odl-layout-v<version>`, then check and publish that one. Never move the tag.
- **The release PR was merged before its `uv.lock` commit:** that version cannot be published, because its candidate
  always fails the `uv.lock` check. Release the next patch version instead.
- **A merged release PR has no tag:** release-please would tag it at the next push to `main`, however old it is, so the
  Release Please run stops instead and names the PR and its merge commit. Wait for the run of that merge, or start it
  again if it failed or was cancelled. Then look whether the tag exists. If it does not, create the tag and the release
  yourself and mark the PR as done:

  ```bash
  gh release create odl-layout-v<version> --target <merge commit> --notes "See CHANGELOG.md"
  gh pr edit <PR number> --remove-label "autorelease: pending" --add-label "autorelease: tagged"
  ```

  Then start the stopped run again. None of this publishes anything. release-please needs the tag to find the changes since that
  version, also when you never publish it.
