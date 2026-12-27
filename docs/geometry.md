# Calculate positions and sizes

Use `resolve_layout()` when you want the coordinates of each item. It calculates rectangles without drawing an image.
To draw ODL elements directly, follow [Draw your first screen](layout-guide.md#draw-your-first-screen).

[Full guide](layout-guide.md#table-of-contents) · [Reference](layout-reference.md)

## Table of contents

- [Automatic geometry](#automatic-geometry)
  - [Lay out a toolbar](#lay-out-a-toolbar)
  - [Calculate the rectangles](#calculate-the-rectangles)
- [Sizing and spacing](#sizing-and-spacing)
  - [Dimensions](#dimensions)
  - [Aspect ratio](#aspect-ratio)
  - [Gaps and padding](#gaps-and-padding)
- [Flexbox](#flexbox)
  - [Wrapping rows](#wrapping-rows)
  - [Growth, shrinking and alignment](#growth-shrinking-and-alignment)
- [Grid](#grid)
  - [Equal columns and automatic rows](#equal-columns-and-automatic-rows)
  - [Fractional tracks and spans](#fractional-tracks-and-spans)
- [Masonry](#masonry)
- [Nested dashboard](#nested-dashboard)
- [Moving from containers to boxes](#moving-from-containers-to-boxes)
- [Measuring custom content](#measuring-custom-content)

## Automatic geometry

A **box tree** describes a layout from the outside in. Each box arranges its children. A **leaf** is an item without children, such as a label. Its **frame** is the rectangle assigned to it. The pixels it draws can occupy less or more space than the frame.

### Lay out a toolbar

Save this single YAML object as `tree.yaml`. It describes a horizontal toolbar with a fixed icon and a flexible title.

```yaml
type: box
id: toolbar
display: flex
padding: 8
gap: 8
align: center
children:
  - {type: tile, id: icon, w: 32, h: 32, shrink: 0}
  - {type: tile, id: title, grow: 1, h: 24}
  - {type: tile, id: status, visible: false}
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Flex `direction` | `row` or `column` | `row` |
| Flex `wrap` | `true` or `false` | `false` |
| Flex `justify` | `start`, `center`, `end`, `space-between` | `start` |
| Flex `align` | `start`, `center`, `end`, `stretch` | `stretch` |
| Flex child `grow`, `shrink` | Each takes a number from 0 to 1000. | `0`, `1` respectively |
| Flex child `align_self` | `start`, `center`, `end`, `stretch` | Parent’s `align` |

</details>

### Calculate the rectangles

`tile` is a placeholder for your own content. It has no built-in drawing behavior. The example returns
`MeasuredSize(0, 0)` because the tiles need no space beyond what the layout assigns them.

Save this as `boxes.py` beside `tree.yaml` and run `python boxes.py`. For each following example, replace
`tree.yaml` and change the two numbers in `resolve_layout()` to the suggested canvas size.
For real content, [measure each leaf](#measuring-custom-content).

```python
from pathlib import Path

import yaml
from odl_layout import MeasuredSize, resolve_layout

tree = yaml.safe_load(Path("tree.yaml").read_text(encoding="utf-8"))

def measure(leaf, constraints):
    return MeasuredSize(0, 0)

result = resolve_layout(tree, 240, 64, measure=measure)
for node_id, box in result.boxes.items():
    print(node_id, box.x, box.y, box.w, box.h)
for node in result.unplaced:
    print(node.node_id, node.reason)
```

<details>
<summary>Python arguments and return values</summary>

`resolve_layout(tree, width, height, *, measure)` requires one box tree, two pixel dimensions from 0 to 10,000 and a synchronous `measure(leaf, constraints)` function passed by keyword. The result has `boxes`, `overflows` and `unplaced`. Each box has `x`, `y`, `w` and `h`.
The callback returns `MeasuredSize(width, height, drawn=None)`. Both dimensions are nonnegative pixels.
Optionally pass `drawn=(right, bottom)` for the visible extent. See [measurement constraints](#measuring-custom-content).

</details>

The inner width is 224 px. After the 32 px icon and 8 px gap, the title gets 184 px.

| ID | x | y | w | h |
|---|---:|---:|---:|---:|
| toolbar | 0 | 0 | 240 | 64 |
| icon | 8 | 16 | 32 | 32 |
| title | 48 | 20 | 184 | 24 |

Every node needs a non-empty string `type` and a unique, non-empty string `id`. Quote numeric IDs.
A box requires `display` and accepts `children`, `visible` and the properties listed in the
[reference](layout-reference.md#box-property-reference). Other element types can carry application data such as `value`.
The names `row`, `column`, `grid`, `stack` and `list` are reserved. Use `type: box` for every container in a box tree.

The script prints `status hidden` after the three rectangles. A hidden node and its descendants appear in `result.unplaced` with reason `hidden`. They take no space.
The input tree stays unchanged. Resolve templates before calling the engine.

## Sizing and spacing

This example combines percentage width, minimum and maximum dimensions, aspect ratio and asymmetric padding.

```yaml
type: box
id: card
display: flex
align: center
padding: [8, 16, 12, 16]
gap: 8
children:
  - type: tile
    id: preview
    w: "50%"
    min_w: 60
    max_w: 160
    aspect_ratio: 2
  - type: tile
    id: summary
    w: auto
    h: auto
    min_h: 24
    max_h: 80
    grow: 1
    align_self: stretch
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Flex `direction` | `row` or `column` | `row` |
| Flex `wrap` | `true` or `false` | `false` |
| Flex `justify` | `start`, `center`, `end`, `space-between` | `start` |
| Flex `align` | `start`, `center`, `end`, `stretch` | `stretch` |
| Flex child `grow`, `shrink` | Each takes a number from 0 to 1000. | `0`, `1` respectively |
| Flex child `align_self` | `start`, `center`, `end`, `stretch` | Parent’s `align` |

</details>

At 320 × 120, the inner width is 288 px. Half of that gives a 144 × 72 preview. The summary gets the
remaining 136 px after the gap. Its height stops at 80 px.

### Dimensions

Use a number for pixels, a quoted percentage such as `"33.3%"`, or `auto`. Dimensions include padding.
The root defaults to the requested canvas size. An automatic maximum imposes no limit. A minimum wins over
a conflicting maximum. In the flex direction an automatic minimum can preserve the smallest content size.
Set `min_w: 0` in a row or `min_h: 0` in a column to allow further shrinking.

| Context | Percentage width | Percentage height | Automatic size |
|---|---|---|---|
| Root | Requested width | Requested height | Fills the request |
| Flex | Parent inner width | Parent inner height | Follows content along the direction, stretches across it when aligned to stretch |
| Grid | Width of covered cells | Height of covered cells | Fills the cells |
| Masonry | Column width | Parent inner height | Fills column width, follows content height |

A percentage height in flex or masonry acts like `auto` if the parent's height follows its content.

### Aspect ratio

`aspect_ratio` is width divided by height. Use `1` for a square, `1.777778` for approximately 16:9 or
`0.5` for a portrait twice as tall as it is wide. Supply the numeric ratio directly.

| What you set | How the engine uses the ratio |
|---|---|
| Just width or height | Calculates the other side. |
| Both dimensions | Uses the two sizes and ignores the ratio. |
| Neither dimension | Starts with the side that fills its space. Width wins when both or neither fill, and in wrapping flex layouts. |
| A size limit | Can constrain both sides. With `w: 100`, `aspect_ratio: 2` and `max_h: 20`, the result is 40 × 20. |

Flex growth and shrinking can resize the item. Outside flex, a percentage limit may affect only one axis.
Padding can prevent an exact ratio.

### Gaps and padding

| YAML | Effect |
|---|---|
| `gap: 8` | 8 px between adjacent children or tracks on both axes |
| `row_gap: 12` | Override vertical spacing only |
| `column_gap: 4` | Override horizontal spacing only |
| `padding: 10` | 10 px inside all four edges |
| `padding: [8, 16]` | 8 px vertically, 16 px horizontally |
| `padding: [4, 8, 12, 16]` | Top, right, bottom, left in that order |

Gaps separate children. Padding separates children from the container edges.

## Flexbox

Use `display: flex` for a sequence of items. The main axis follows `direction`. The cross axis runs perpendicular
to it. A row runs left to right and a column runs top to bottom.

### Wrapping rows

```yaml
type: box
id: sensors
display: flex
direction: row
wrap: true
column_gap: 8
row_gap: 12
justify: start
align: center
children:
  - {type: tile, id: air, w: 96, h: 40}
  - {type: tile, id: water, w: 96, h: 40}
  - {type: tile, id: power, w: 96, h: 40}
  - {type: tile, id: light, w: 96, h: 40}
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Flex `direction` | `row` or `column` | `row` |
| Flex `wrap` | `true` or `false` | `false` |
| Flex `justify` | `start`, `center`, `end`, `space-between` | `start` |
| Flex `align` | `start`, `center`, `end`, `stretch` | `stretch` |
| Flex child `grow`, `shrink` | Each takes a number from 0 to 1000. | `0`, `1` respectively |
| Flex child `align_self` | `start`, `center`, `end`, `stretch` | Parent’s `align` |

</details>

Try 408 × 92 and 200 × 92. At 408 px wide all four tiles fit. At 200 px wide they form two rows of two.
With `direction: column`, wrapping starts another column when the available height runs out.

### Growth, shrinking and alignment

```yaml
type: box
id: panel
display: flex
direction: column
gap: 8
justify: space-between
align: stretch
children:
  - {type: tile, id: header, h: 32, w: 100, align_self: center, shrink: 0}
  - {type: tile, id: history, h: 0, min_h: 0, grow: 2}
  - {type: tile, id: forecast, h: 0, min_h: 0, grow: 1}
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Flex `direction` | `row` or `column` | `row` |
| Flex `wrap` | `true` or `false` | `false` |
| Flex `justify` | `start`, `center`, `end`, `space-between` | `start` |
| Flex `align` | `start`, `center`, `end`, `stretch` | `stretch` |
| Flex child `grow`, `shrink` | Each takes a number from 0 to 1000. | `0`, `1` respectively |
| Flex child `align_self` | `start`, `center`, `end`, `stretch` | Parent’s `align` |

</details>

At 240 × 288, the header and two gaps use 48 px. The remaining 240 px divide into 160 px for history and
80 px for forecast. Both start at zero height, so their growth weights determine their final proportions.

- `grow` shares **free space**. Equal weights can produce different final sizes when children start at different sizes.
- `shrink` controls how readily a child gives up space. A larger weight gives up more for the same starting size.
  Use `shrink: 0` to preserve the header. Minimum sizes can still cause overflow.
- `justify` distributes any space left along the main axis after sizing. Choose `start`, `center`, `end` or
  `space-between`. In this example growth consumes all remaining height, leaving no extra space to distribute.
- `align` positions children along the cross axis. Choose `start`, `center`, `end` or `stretch`.
  `align_self` overrides it for one child. Here the header is centered horizontally while the other tiles stretch because their widths are automatic.

## Grid

Use `display: grid` when items should line up across rows and columns. Children take the next free cells in
input order, moving left to right. Use `span` for columns and `row_span` for rows.

### Equal columns and automatic rows

```yaml
type: box
id: readings
display: grid
columns: 2
gap: 8
children:
  - {type: tile, id: indoor, h: 40}
  - {type: tile, id: outdoor, h: 60}
  - {type: tile, id: graph, h: 100, span: 2}
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Grid `columns`, `rows` | Integer 1–100 or 1–100 shares such as `["1fr", "2fr"]`. Each share is at least `0.01fr` and below `1000fr`. | Columns required. Rows follow content and split extra height equally. |
| Grid child `span`, `row_span` | Each takes an integer 1–100. Column span stops at the column count. | `1` each |

</details>

Try 200 × 168. Without `rows`, each row starts at the height its content needs. Here the first needs 60 px and the second
100 px. Any extra height after gaps is shared equally between rows. Use `rows: 2` for two equal rows instead.

### Fractional tracks and spans

```yaml
type: box
id: dashboard
display: grid
columns: ["2fr", "1fr", "1fr"]
rows: ["1fr", "2fr", "2fr"]
gap: 8
children:
  - {type: tile, id: header, span: 3}
  - {type: tile, id: chart, row_span: 2}
  - {type: tile, id: air}
  - {type: tile, id: water}
  - {type: tile, id: summary, span: 2}
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Grid `columns`, `rows` | Integer 1–100 or 1–100 shares such as `["1fr", "2fr"]`. Each share is at least `0.01fr` and below `1000fr`. | Columns required. Rows follow content and split extra height equally. |
| Grid child `span`, `row_span` | Each takes an integer 1–100. Column span stops at the column count. | `1` each |

</details>

```text
┌───────────────────────────────┐
│            header             │
├───────────────┬───────┬───────┤
│               │  air  │ water │
│     chart     ├───────┴───────┤
│               │    summary    │
└───────────────┴───────────────┘
```

At 416 × 216, subtract two 8 px gaps on each axis. The columns get 200, 100 and 100 px.
The rows get 40, 80 and 80 px. The chart covers two rows **and the gap** for a total height of 168 px.

- `columns: 3` is equivalent to `columns: ["1fr", "1fr", "1fr"]`. The same syntax applies to rows.
- Fractional tracks divide the inner space left after gaps. Shares totaling less than `1fr` leave room unused.
  For example, two `"0.25fr"` columns each use a quarter of the available track space.
- When the grid height follows its content, the row requiring the most height per share determines the unit height.
- A column span is capped at the column count. Oversized children can overflow their cells without widening a track.

## Masonry

Use `display: masonry` for cards of different heights. Each card goes into the shortest column.
For a tie, placement cycles through the equally short columns from left to right. With two columns and four equal cards, the order is left, right, left, right.

```yaml
type: box
id: feed
display: masonry
columns: 2
column_gap: 12
row_gap: 8
children:
  - {type: tile, id: weather, h: 100}
  - {type: tile, id: clock, h: 40}
  - {type: tile, id: calendar, h: 80}
  - {type: tile, id: battery, h: 36}
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Masonry `columns` | Integer 1–100. All columns have equal width. | Required |

</details>

At 212 × 160 both columns are 100 px wide. Weather starts at (0, 0) and clock at (112, 0).
Calendar goes below clock at (112, 48). Battery goes below weather at (0, 108).
Cards can also derive height from their measured content or aspect ratio.

Masonry needs an integer `columns`. Use grid when you need fractional widths, aligned rows or spanning cells.

## Nested dashboard

A nested box has two roles. Its own `display` determines how it arranges its children. Its parent's
`display` determines whether it can use flex weights or grid spans. Try this tree at 400 × 300.

```yaml
type: box
id: home
display: flex
direction: column
padding: 12
gap: 12
children:
  - type: box
    id: top
    display: flex
    justify: space-between
    align: center
    h: 40
    shrink: 0
    children:
      - {type: tile, id: title, w: 140, h: 32}
      - {type: tile, id: clock, w: 64, h: 24}
  - type: box
    id: body
    display: grid
    grow: 1
    columns: ["2fr", "1fr"]
    rows: 1
    gap: 8
    children:
      - {type: tile, id: chart}
      - type: box
        id: cards
        display: masonry
        columns: 2
        gap: 4
        children:
          - {type: tile, id: wind, h: 60}
          - {type: tile, id: rain, h: 90}
          - {type: tile, id: sun, aspect_ratio: 1}
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Flex `direction` | `row` or `column` | `row` |
| Flex `wrap` | `true` or `false` | `false` |
| Flex `justify` | `start`, `center`, `end`, `space-between` | `start` |
| Flex `align` | `start`, `center`, `end`, `stretch` | `stretch` |
| Flex child `grow`, `shrink` | Each takes a number from 0 to 1000. | `0`, `1` respectively |
| Flex child `align_self` | `start`, `center`, `end`, `stretch` | Parent’s `align` |
| Grid `columns`, `rows` | Integer 1–100 or 1–100 shares such as `["1fr", "2fr"]`. Each share is at least `0.01fr` and below `1000fr`. | Columns required. Rows follow content and split extra height equally. |
| Grid child `span`, `row_span` | Each takes an integer 1–100. Column span stops at the column count. | `1` each |
| Masonry `columns` | Integer 1–100. All columns have equal width. | Required |

</details>

The header keeps its height. The grid grows vertically because its parent is a flex column.
After padding and the gap, the grid has 368 px for its columns. The chart gets 245 px and the cards get 123 px. After the masonry gap, the two card columns get 60 and 59 px.

## Moving from containers to boxes

Start with a single root box, assign IDs to every node and supply a measurement callback. Keep your original
payload if you need the library to emit positioned ODL. Geometry alone does not convert or render a payload.

| Positioned ODL | Geometry equivalent or action |
|---|---|
| `type: row` | `type: box`, `display: flex`, `direction: row`, `align: center` to preserve the row default |
| `type: column` | `type: box`, `display: flex`, `direction: column` |
| `type: grid`, `cols: 3` | `type: box`, `display: grid`, `columns: 3` |
| Child `grow` inside a row or column | Keep `grow` on the flex child. Box children default to `grow: 0`, including nested grids. |
| `type: spacer` or a grid with explicit `rows` inside a row or column | Set `grow: 1` explicitly to keep the payload default. For a spacer, use a leaf with zero natural size. |
| Fixed grid dropping items | Inspect geometry overflows and decide which items to keep |
| `stack`, absolute placement, `list` counters | Keep these in the positioned ODL API or implement the behavior in the caller |
| `padding: md`, `gap: sm` | Resolve tokens to numeric pixels before building the tree |
| Container colors, borders, radius | Store drawing styles separately by ID and draw using the returned boxes |
| Text sizing and wrapping | Pass `TextMeasurer.measure` or a custom callback |

## Measuring custom content

This example uses `TextMeasurer`. [Check exact renderer support](layout-guide.md#exact-text-and-colors) first.
The earlier tile examples work without that option. Here an omitted text size means 20 px, while payload text defaults to the display-dependent `md`.

The engine passes each leaf a `Constraints` object describing the space available to it.
The required `measure(leaf, constraints)` callback tells the engine how much space a leaf needs.
It may run several times for one leaf, including a final check with the frame size as available space.
Return finite, nonnegative dimensions. Keep the callback synchronous and avoid modifying the input.

```yaml
type: box
id: meter
display: flex
gap: 6
align: center
children:
  - {type: symbol, id: thermometer, diameter: 24}
  - {type: text, id: value, value: "21°C", size: 24}
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `type`, `id` | `box` for a container, a leaf name such as `tile` for content. Use a nonempty type and a unique nonempty string ID. | Both required |
| `visible`, `children` | `true` or `false` on any node. A box takes a list of child nodes. | `true`, empty list |
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Flex `direction` | `row` or `column` | `row` |
| Flex `wrap` | `true` or `false` | `false` |
| Flex `justify` | `start`, `center`, `end`, `space-between` | `start` |
| Flex `align` | `start`, `center`, `end`, `stretch` | `stretch` |
| Flex child `grow`, `shrink` | Each takes a number from 0 to 1000. | `0`, `1` respectively |
| Flex child `align_self` | `start`, `center`, `end`, `stretch` | Parent’s `align` |
| Multiline `anchor` | First letter `l`, `m` or `r` controls line alignment. The vertical part does not affect measurement. | Left-aligned |
| Symbol `diameter` | Numeric pixels for this example’s custom `symbol` callback. | Required for symbols |
| Text element `type`, `value`, `font` | `text` or `multiline`, a string to show, font filename or path. | Type and value required, font `ppb.ttf` |
| Text element `align`, `color` | `left`, `center`, `right` and an ODL color such as `black`. | `left`, `black` |
| Text element `stroke_width`, `stroke_fill` | Nonnegative pixels and a stroke color. | `0`, `white` |
| Text element `parse_colors` | `true` or `false` to interpret color tags. | `false` |
| Text `max_width`, `max_lines`, `truncate` | Nonnegative width in pixels, positive line count (zero or negative means unlimited), `true` or `false` for one-line shortening. | No explicit limits, `false` |
| Text `spacing` | Pixels between lines. Keep successive baselines in order. | `5` |
| Multiline `delimiter`, `offset_y` | Nonempty separator string and nonnegative vertical step in pixels. Use a positive step to separate lines. | Exact mode strips newlines before splitting, so omitting the separator gives one line. Step `0`. |
| `size` | Positive font size in pixels. The measurer always uses `exact_layout: true`. | `20` |

</details>

Save the example as `tree.yaml` and run this script in the same directory.

```python
from pathlib import Path

import yaml
from odl_layout import MeasuredSize, TextMeasurer, resolve_layout

tree = yaml.safe_load(Path("tree.yaml").read_text(encoding="utf-8"))
text = TextMeasurer()

def measure(leaf, constraints):
    if leaf["type"] in ("text", "multiline"):
        return text.measure(leaf, constraints)
    if leaf["type"] == "symbol":
        side = leaf["diameter"]
        return MeasuredSize(side, side)
    raise ValueError(f"Unknown leaf type {leaf['type']}")

result = resolve_layout(tree, 200, 64, measure=measure)
print(result.boxes)
```

<details>
<summary>Python arguments and return values</summary>

| Call | Arguments |
|---|---|
| `TextMeasurer(font_dirs=None, *, cache=None)` | Optional list of font directories and optional `TextCache`. |
| `measure(leaf, constraints)` | A leaf dictionary and `Constraints` supplied by the engine. |
| `Constraints(available_width=ContentSize.MAX_CONTENT, available_height=ContentSize.MAX_CONTENT, width=None, height=None)` | Available space takes pixels, `ContentSize.MIN_CONTENT` or `ContentSize.MAX_CONTENT`. Known dimensions take pixels or `None`. |
| `MeasuredSize(width, height, drawn=None)` | Nonnegative pixels and an optional pair `(right, bottom)` of visible extents. |
| `resolve_layout(tree, width, height, *, measure)` | Box tree, dimensions from 0 to 10,000 px and a required callback. Returns `boxes`, `overflows` and `unplaced`. |

</details>

`Constraints.width` and `.height` are known dimensions or `None`. Zero is a real dimension.
`available_width` and `available_height` can each be a pixel limit or a `ContentSize` value.

| Available space | Meaning |
|---|---|
| `ContentSize.MIN_CONTENT` | Smallest natural size, such as the width of the longest word |
| `ContentSize.MAX_CONTENT` | Preferred size without wrapping, the default |
| Number | Space available on this axis in pixels |

Use `MeasuredSize(100, 40, drawn=(96, 32))` when the content needs a 100 × 40 frame but visible pixels
reach only 96 px right and 32 px down from its origin. The optional `drawn` affects overflow reporting only.
Exceptions raised by the callback reach the caller unchanged.

Continue to [Text fitting, diagnostics and reference](layout-reference.md)
