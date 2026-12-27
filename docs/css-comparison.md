# ODL layout and CSS

If you know CSS, start with the same layout choices in ODL. Use Flexbox for a row or column, Grid to line
up cells, and Masonry to pack cards of different heights. Check the defaults before copying a design.
For example, a 200 px ODL box with 20 px padding has 160 px of room inside. A CSS box with the same
declared width and padding normally has 200 px inside.

The biggest practical differences show up when the engine has to infer a size. A long word can push
the next label down a line, and a card spanning two rows can change its neighbor’s height by 37.5 px.
The [worked cases](#seven-measured-differences) show exactly when that happens.
See [Layout issues](layout-issues.md) for the bugs and investigations that follow from these measurements.

## Table of contents

1. [Choose the right ODL API](#choose-the-right-odl-api)
2. [Property names and defaults](#property-names-and-defaults)
   - [Flexbox](#flexbox)
   - [Grid](#grid)
   - [Masonry](#masonry)
   - [Sizes and spacing](#sizes-and-spacing)
   - [Text and color](#text-and-color)
3. [Seven measured differences](#seven-measured-differences)
   - [How to read and run the examples](#how-to-read-and-run-the-examples)
   - [1. A wrapping row reserves a child’s original width](#case-1)
   - [2. Fractional growth beside a minimum height](#case-2)
   - [3. A wrapping column chooses a different width](#case-3)
   - [4. A percentage height stretches](#case-4)
   - [5. A long word leaves an extra line](#case-5)
   - [6. A spanning grid item changes the neighboring row](#case-6)
   - [7. A nested box widens a wrapping row](#case-7)
4. [Other sizing differences](#other-sizing-differences)
   - [Percentage minimum and padding](#percentage-minimum-and-padding)
   - [Aspect ratio and stretch](#aspect-ratio-and-stretch)
   - [Rounding](#rounding)
5. [Sources and verification](#sources-and-verification)

## Choose the right ODL API

A CSS rule applies to elements in an HTML tree. ODL puts the properties on each node in YAML or JSON.
The choice of Python function determines which properties work.

| Goal | Input | Result |
|---|---|---|
| Draw a screen | `layout()` takes a list of ODL elements and containers. | Positioned elements for `odl-renderer`. |
| Inspect that screen | `layout_report()` takes the same list. | Elements, frames, overflow details and dropped IDs. |
| Calculate positions and sizes | `resolve_layout()` takes one `box` tree, canvas dimensions and a measurement callback. | Rectangles by ID, overflow details and unplaced nodes. The caller draws the result. |

Here is the same horizontal header in three forms. The [screen guide](layout-guide.md)
shows how to draw the first version. The [geometry guide](geometry.md) explains how to measure the second.

**ODL screen payload**

```yaml
- type: row
  gap: 8
  children:
    - {type: text, value: Kitchen}
    - {type: text, value: "21°C"}
```

**ODL box tree**

```yaml
type: box
id: header
display: flex
direction: row
align: center
gap: 8
children:
  - {type: text, id: room, value: Kitchen}
  - {type: text, id: reading, value: "21°C"}
```

**CSS for a header with two child elements**

```css
#header {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 8px;
}
```

A payload row centers its children vertically by default. A flex box normally stretches them, so specify
`align: center` to keep the same appearance. Do not pass a `box` tree to `layout()` or `layout_report()`.

| Feature | Screen payload | Box tree |
|---|---|---|
| Row or column | `type: row` or `type: column` | `type: box`, `display: flex`, `direction: row` or `column` |
| Grid | `type: grid`, `cols: 3` | `type: box`, `display: grid`, `columns: 3` |
| Grid with explicit rows | Can drop items that find no free cells | Reports overflow and retains placed nodes |
| Child growth | Spacers and fixed grids default to `grow: 1` in a row or column | Flex children default to `grow: 0` |
| Hidden nodes | Excluded from the report | Listed under `unplaced` with reason `hidden` |
| IDs | Optional, unique when supplied | Required, unique nonempty strings |
| Layering and lists | `stack`, absolute stack children, `list` and optional overflow counter | No corresponding box modes |

## Property names and defaults

The tables cover the [box schema](../src/odl_layout/schema/layout.yml). CSS entries show how to reproduce
the intended behavior, including explicit declarations when browser defaults differ. Each example below
uses numeric pixel lengths in ODL and `px` lengths in CSS.

**Visibility** is a structural field on boxes and leaves, separate from the schema’s layout properties.

| ODL | CSS equivalent | Effect |
|---|---|---|
| `visible: true` (default) | Keep the element’s normal `display` value | The node participates in layout unless an ancestor is hidden. |
| `visible: false` | `display: none` | The node and its descendants take no space. ODL lists them in `unplaced` with reason `hidden`. |

CSS `visibility: hidden` keeps the space occupied, so it gives a different result.

### Flexbox

In a row, the main axis runs horizontally and the cross axis vertically. In a column they switch.
A child’s placement options depend on the parent’s mode, even when the child is itself a grid or masonry box.

| ODL field | Valid values and default | CSS equivalent |
|---|---|---|
| `display` | Required on boxes. Choose `flex`, `grid` or `masonry`. | `display: flex` here. A plain HTML `div` normally uses block layout. |
| `direction` | `row` (default), `column` | `flex-direction: row` or `flex-direction: column`. CSS `direction` controls writing direction. |
| `wrap` | `false` (default), `true` | `flex-wrap: nowrap` or `wrap` |
| `justify` | `start` (default), `center`, `end`, `space-between` | `justify-content` distributes remaining space along the main axis. |
| `align` | `stretch` (default), `start`, `center`, `end` | `align-items` positions items on the cross axis. CSS `normal` usually stretches flex items. |
| `align_self` | Same four choices. When omitted, uses the parent’s `align`. | `align-self: auto` uses the parent’s alignment. |
| `grow` | Number from 0 to 1000, default `0` | `flex-grow: 0` |
| `shrink` | Number from 0 to 1000, default `1` | `flex-shrink: 1` |

**Keep a sidebar fixed and give the rest of the width to the content.**

```yaml
type: box
id: dashboard
display: flex
gap: 12
children:
  - {type: tile, id: sidebar, w: 100, shrink: 0}
  - {type: tile, id: content, grow: 1, min_w: 0}
```

```css
#dashboard { display: flex; gap: 12px; }
#sidebar { width: 100px; flex-shrink: 0; }
#content { flex-grow: 1; min-width: 0; }
```

At 400 px wide, a 100 px sidebar and a 12 px gap leave 288 px for the content. Here and below,
`tile` is a placeholder measured at zero natural size. `min_w: 0` also lets real content shrink below
its natural minimum. It does not shorten the text. Use [text fitting](layout-reference.md#measuring-and-fitting-text)
when a label must stay inside its frame.

Use `grow: 1` for CSS `flex-grow: 1`. CSS `flex: 1` also changes the starting size used to distribute space.
ODL has no separate `flex-basis` property. Equal growth weights alone do not guarantee equal final widths.

### Grid

| ODL field | Valid values and default | CSS equivalent |
|---|---|---|
| `columns` | Required. Integer 1–100 or a list of 1–100 fractional tracks. | `grid-template-columns` |
| `rows` | Same values. If omitted, rows follow content and split extra height equally. | `grid-template-rows` for explicit rows. Otherwise use automatic rows. |
| `span` | 1–100 columns, default `1`, capped at the column count | `grid-column: span 2` for `span: 2` |
| `row_span` | 1–100 rows, default `1` | `grid-row: span 2` for `row_span: 2` |

**What if a span is too large?** In a two-column ODL grid, `span: 3` occupies both columns.
CSS can create an implicit third column for `grid-column: span 3`. To match ODL, cap the CSS span
at the declared column count. The reference generator applies that cap before comparing the engines.

**Give a chart half the width and let the header span all three columns.**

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

```css
#dashboard {
  display: grid;
  grid-template-columns: minmax(0, 2fr) repeat(2, minmax(0, 1fr));
  grid-template-rows: minmax(0, 1fr) repeat(2, minmax(0, 2fr));
  gap: 8px;
}
#header { grid-column: span 3; }
#chart { grid-row: span 2; }
#summary { grid-column: span 2; }
```

At 416 × 216 px the two gaps on each axis leave 400 × 200 px for tracks. The columns are 200, 100
and 100 px wide. The chart is 168 px tall because it spans two 80 px rows and the gap between them.

**Why use `minmax(0, 1fr)`?** A bare CSS `1fr` track can have a content-based minimum. ODL keeps the
allocated share even when a label is too wide. The zero minimum gives the closest match. For three equal
columns, translate `columns: 3` to `repeat(3, minmax(0, 1fr))`. Each ODL share is at least `0.01fr`
and below `1000fr`. Shares totaling less than `1fr` can leave space unused.

### Masonry

Use Masonry when the next card should go below the shortest column. With two columns and card heights
of 100, 40 and 80 px, the third card starts below the second at y = 48 px, including the 8 px gap.

```yaml
type: box
id: cards
display: masonry
columns: 2
gap: 8
children:
  - {type: tile, id: weather, h: 100}
  - {type: tile, id: clock, h: 40}
  - {type: tile, id: calendar, h: 80}
```

```css
#cards {
  display: grid-lanes;
  fit-tolerance: 0;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
#weather { height: 100px; }
#clock { height: 40px; }
#calendar { height: 80px; }
```

ODL requires an integer `columns` from 1 to 100 and uses equal widths. It has no explicit rows or spans.

**Why set the tolerance to zero?** ODL treats only exactly equal heights as tied. In the
[CSS Grid Level 3 draft](https://drafts.csswg.org/css-grid-3/#fit-tolerance), the default
`fit-tolerance: normal` allows a difference of `1em` in grid lanes. At a 16 px font size, columns
100 and 108 px tall can count as tied. Use `fit-tolerance: 0` to select the 100 px column in that case.
The [reference generator](../scripts/generate_references.py) enables experimental grid lanes in
Chrome 148 and uses the property's earlier name, `flow-tolerance: 0`.

**How ties work.** Start with the leftmost column. After placing a card, look for the next shortest
column starting just after the one used, wrapping to the left if needed. In two columns with no gap,
cards of heights 10, 20 and 10 go left, right, left. Both columns now stand at 20 px. The fourth card
goes on the right, even though the left column is equally short.

### Sizes and spacing

| ODL field | Valid values and default | CSS equivalent |
|---|---|---|
| `w`, `h` | Pixels, percentage or `auto` (default) | `width`, `height` |
| `min_w`, `min_h` | Same, default `auto` | `min-width`, `min-height`. A flex item can have a content-based minimum. |
| `max_w`, `max_h` | Same, default `auto` means no limit | `max-width`, `max-height` with `none` for no limit |
| `aspect_ratio` | Width divided by height, 0.01–100, unset by default | `aspect-ratio: 16 / 9` corresponds to `aspect_ratio: 1.777778`. |
| `gap` | Pixels, default `0` | `gap: 8px` |
| `row_gap`, `column_gap` | Pixels, each falls back to `gap` | `row-gap`, `column-gap`. CSS also accepts `gap: 12px 8px`. |
| `padding` | One number or a list of two or four pixel values, default `0` | `padding` in top, right, bottom, left order. CSS also accepts three values. |

**Limit a flexible card to 400 px.**

```yaml
type: box
id: card
display: flex
w: "50%"
min_w: 120
max_w: 400
padding: [8, 16]
row_gap: 12
column_gap: 8
```

```css
#card {
  display: flex;
  box-sizing: border-box;
  width: 50%;
  min-width: 120px;
  max-width: 400px;
  padding: 8px 16px;
  gap: 12px 8px;
}
```

- **Box model.** ODL sizes include padding. Set `box-sizing: border-box` on every CSS element in a preview.
  With `padding: [8, 16]`, the vertical inset is 8 px and the horizontal inset is 16 px on each side.
- **Units.** ODL accepts numeric pixels from 0 to 10,000, including decimals. Percentages are strings
  such as `"33.3%"` below 1000% and cannot be negative. The box schema has no `em`, `rem`, viewport
  units, arithmetic expressions or size tokens. Payload tokens such as `md` belong to the screen API.
- **Percentage basis.** The root uses the requested canvas. Flex children use the inner parent dimensions.
  Grid children use their occupied cells. Masonry children use column width and inner parent height.
  Percentage heights in flex and masonry act like `auto` if the parent height depends on its content.
- **Automatic size.** The root fills the request. A nested box can follow its content or stretch.
  CSS `height: auto` on a root div does not by itself fill a fixed-height preview.

### Text and color

ODL renders black text on a white canvas by default. An unfilled container shows what lies underneath.
`stroke_fill` defaults to white and `stroke_width` to zero. Set the canvas colors explicitly in a browser
preview because browser defaults can depend on the user’s environment.

```yaml
- type: column
  align: stretch
  children:
    - {type: text, value: Kitchen, align: right, size: 24}
```

```css
.screen { display: flex; flex-direction: column; align-items: stretch; color: black; background: white; }
.screen .label { text-align: right; font-size: 24px; }
```

Container `align` positions the frame. Text `align` positions the lines inside it. Matching font sizes
alone does not guarantee equal wrapping. Fonts, shaping, line spacing and measurement affect the result.
The cases below avoid this variability by giving each word a known width.

## Seven measured differences

These are the seven cases marked `difference` in the [Chromium fixtures](../tests/fixtures/chromium.json),
in file order. Cases 1 and 7 exercise two ways a wrapping row can ignore a width limit. The
[specification](../LAYOUT.md#known-differences-from-css) groups those together and describes some
additional behaviors separately.

| Case | Measurement | Chrome 148 | ODL | ODL minus Chrome |
|---|---|---:|---:|---:|
| [1](#case-1) | Wrapping row width | 30 | 100 | +70 |
| [2](#case-2) | Height of the growing child | 31.391 | 40.4 | +9.009 |
| [3](#case-3) | Wrapping column width | 107 | 111 | +4 |
| [4](#case-4) | Height of the percentage child | 20 | 40 | +20 |
| [5](#case-5) | Text frame height | 40 | 60 | +20 |
| [6](#case-6) | Height of the top right cell | 11 | 48.5 | +37.5 |
| [7](#case-7) | Wrapping row width around a nested box | 1 | 20 | +19 |

All values are pixels before ODL rounds shared edges. The public API returns integer frames. For example,
the height of item `b` in case 6 becomes 49 px. These comparisons are against one browser version and
specific inputs. They do not measure overall CSS compatibility.

### How to read and run the examples

Each of the seven YAML examples is a complete tree. Save one as `case.yaml` in the repository root.
The `leaf` type and `words` field are
test data. Each number represents one unbreakable block of that width and 20 px height. An empty list
means the leaf has no content. Real applications supply their own [measurement callback](geometry.md#measuring-custom-content).

Save the following script as `compare_case.py` in the repository root so Python can import the test
suite’s `words` callback. Case 1 uses the fixture’s 297 px canvas so you can
compare its output directly with the recorded frames. Change the width to 200 for cases 2–7.
All seven are 128 px high.

```python
from pathlib import Path

import yaml
from odl_layout import resolve_layout
from tests.unit.test_geometry_references import words

tree = yaml.safe_load(Path("case.yaml").read_text(encoding="utf-8"))
result = resolve_layout(tree, 297, 128, measure=words)
for name, box in result.boxes.items():
    print(name, box.x, box.y, box.w, box.h)
```

From the same directory, install the test dependencies and run the script. The `--inexact` flag
keeps other development tools already installed in the project environment.

```bash
uv sync --extra test --inexact
uv run --extra test python compare_case.py
```

Each output line gives the node ID followed by x, y, width and height in whole pixels.
The tables show the measurements before rounding.

For the browser comparison, put the shared rules below in a `<style>` element, then append **one** case’s
CSS after them. Order matters because case 1 overrides the shared width of 200 px. Copy the HTML from
the expandable section for that case into the page body. Use a separate page per case because the IDs repeat.
Use a standards-mode document starting with `<!doctype html>`. The examples use a zero font size so
whitespace between inline blocks adds no width.

```css
* { box-sizing: border-box; font-size: 0; line-height: 0; }
body { margin: 0; }
#root { height: 128px; width: 200px; }
i { display: inline-block; vertical-align: top; height: 20px; background: #86c9be; }
div { outline: 1px solid #24645b; outline-offset: -1px; }
```

Inspect the rectangles in developer tools with `document.querySelector("#root").getBoundingClientRect()`.
Replace `#root` with the item ID you want to measure. Coordinates in the tables are relative to the root.

<a id="case-1"></a>

### 1. A wrapping row reserves a child’s original width

**297 × 128 px.** The child requests 100 px and is capped at 30 px. Both engines honor the cap. Watch where the sibling called `right` starts.

```yaml
type: box
id: root
display: flex
children:
  - type: box
    id: row
    display: flex
    wrap: true
    children:
      - {type: leaf, id: a, w: 100, max_w: 30, words: [22]}
  - {type: leaf, id: right, words: [50]}
```

```css
#root { width: 297px; }
#root, #row { display: flex; }
#row { flex-wrap: wrap; }
#a { width: 100px; max-width: 30px; }
```

<details>
<summary>HTML for case 1</summary>

```html
<div id="root">
  <div id="row">
    <div id="a"><i style="width:22px"></i></div>
  </div>
  <div id="right"><i style="width:50px"></i></div>
</div>
```

</details>

| Item | Chrome · x, y · width × height | ODL · x, y · width × height |
|---|---|---|
| `row` | 0, 0 · 30 × 128 | 0, 0 · 100 × 128 |
| `a` | 0, 0 · 30 × 128 | 0, 0 · 30 × 128 |
| `right` | 30, 0 · 50 × 128 | 100, 0 · 50 × 128 |

Item `a` is 30 px wide in both renderings. Chrome gives the row 30 px. ODL uses the original 100 px when calculating the row’s minimum, leaving **70 px of empty space** before `right`. If the parent must be 30 px wide, set its width explicitly.

<a id="case-2"></a>

### 2. Fractional growth beside a minimum height

**200 × 128 px.** The first item asks for 40 px but cannot shrink below 70 px. The second starts with one 20 px line. Its growth weight is less than one.

```yaml
type: box
id: root
display: flex
direction: column
children:
  - {type: leaf, id: a, h: 40, min_h: 70, words: []}
  - {type: leaf, id: b, grow: 0.3, words: [20]}
```

```css
#root { display: flex; flex-direction: column; }
#a { height: 40px; min-height: 70px; }
#b { flex-grow: 0.3; }
```

<details>
<summary>HTML for case 2</summary>

```html
<div id="root">
  <div id="a"></div>
  <div id="b"><i style="width:20px"></i></div>
</div>
```

</details>

| Item | Chrome · x, y · width × height | ODL · x, y · width × height |
|---|---|---|
| `a` | 0, 0 · 200 × 70 | 0, 0 · 200 × 70 |
| `b` | 0, 70 · 200 × 31.391 | 0, 70 · 200 × 40.4 |

Both engines place `b` at y = 70. They disagree about how much height it can take.

- Chrome uses the first child’s 70 px minimum. The calculation gives `20 + 0.3 × (128 − 70 − 20) = 31.4` px.
  Chrome represents this as 31.390625 px (2009/64 px), which the fixture records to three decimals as 31.391 px.
- ODL uses the requested 40 px height when calculating the growth share. That gives
  `20 + 0.3 × (128 − 40 − 20) = 40.4` px.

To consume all remaining space with this single growing child, use `grow: 1`.

<a id="case-3"></a>

### 3. A wrapping column chooses a different width

**200 × 128 px.** The centered column can wrap and has a maximum height of 76 px. Its two children need only 40 px of height in total.

```yaml
type: box
id: root
display: flex
align: center
children:
  - type: box
    id: column
    display: flex
    wrap: true
    max_h: 76
    direction: column
    children:
      - {type: leaf, id: a, words: [59, 35, 13]}
      - {type: leaf, id: b, words: [7, 52]}
```

```css
#root { display: flex; align-items: center; }
#column { display: flex; flex-direction: column; flex-wrap: wrap; max-height: 76px; }
```

<details>
<summary>HTML for case 3</summary>

```html
<div id="root">
  <div id="column">
    <div id="a"><i style="width:59px"></i><i style="width:35px"></i><i style="width:13px"></i></div>
    <div id="b"><i style="width:7px"></i><i style="width:52px"></i></div>
  </div>
</div>
```

</details>

| Item | Chrome · x, y · width × height | ODL · x, y · width × height |
|---|---|---|
| `column` | 0, 44 · 107 × 40 | 0, 44 · 111 × 40 |
| `a` | 0, 44 · 107 × 20 | 0, 44 · 111 × 20 |
| `b` | 0, 64 · 107 × 20 | 0, 64 · 111 × 20 |

The widest unwrapped item measures `59 + 35 + 13 = 107` px. Both columns begin at y = 44 and are
40 px tall. Chrome chooses a width of 107 px. ODL chooses 111 px, the sum of the widest words in
the two children (`59 + 52`).

**The difference grows with the content.** Change only the last word of `b` in the YAML and the width of
its last inline block in the HTML. These additional measurements use the same 200 × 128 canvas.

| Words in `b` | Chrome 148 width | ODL width | Extra width in ODL |
|---|---:|---:|---:|
| `[7, 45]` | 107 px | 107 px | 0 px |
| `[7, 52]` (original) | 107 px | 111 px | 4 px |
| `[7, 65]` | 107 px | 124 px | 17 px |
| `[7, 90]` | 107 px | 149 px | 42 px |

For these inputs ODL chooses the larger of 107 px and the sum of the two widest words, one per child.
This pattern describes the measurements. Other heights and wrapping arrangements can give different
results. Set a width explicitly when the next widget needs to start at a fixed position.

<a id="case-4"></a>

### 4. A percentage height stretches

**200 × 128 px.** The nested row gets its height from its contents. Item `a` wraps onto two lines. Item `b` asks for half the height of a row whose height is still being determined.

```yaml
type: box
id: root
display: flex
align: center
children:
  - type: box
    id: row
    display: flex
    children:
      - {type: leaf, id: a, w: 70, words: [60, 60]}
      - {type: leaf, id: b, h: "50%", words: [20]}
```

```css
#root { display: flex; align-items: center; }
#row { display: flex; }
#a { width: 70px; }
#b { height: 50%; }
```

<details>
<summary>HTML for case 4</summary>

```html
<div id="root">
  <div id="row">
    <div id="a"><i style="width:60px"></i><i style="width:60px"></i></div>
    <div id="b"><i style="width:20px"></i></div>
  </div>
</div>
```

</details>

| Item | Chrome · x, y · width × height | ODL · x, y · width × height |
|---|---|---|
| `row` | 0, 44 · 90 × 40 | 0, 44 · 90 × 40 |
| `a` | 0, 44 · 70 × 40 | 0, 44 · 70 × 40 |
| `b` | 70, 44 · 20 × 20 | 70, 44 · 20 × 40 |

The row ends up 40 px tall in both engines. Chrome leaves `b` at its natural 20 px height. ODL treats the unresolved percentage as `auto`, then stretches `b` to 40 px. For a true half-height item, give the row a definite height. To keep the item at its natural height in this example, use `align_self: start`.

<a id="case-5"></a>

### 5. A long word leaves an extra line

**200 × 128 px.** A 60 px word cannot fit inside a 40 px column. Three smaller words follow it. Look at the position of `below`.

```yaml
type: box
id: root
display: flex
direction: column
children:
  - type: box
    id: column
    display: flex
    w: 40
    align: start
    direction: column
    children:
      - {type: leaf, id: text, words: [60, 20, 20, 20]}
  - {type: leaf, id: below, words: [50]}
```

```css
#root, #column { display: flex; flex-direction: column; }
#column { align-items: start; width: 40px; }
```

<details>
<summary>HTML for case 5</summary>

```html
<div id="root">
  <div id="column">
    <div id="text"><i style="width:60px"></i><i style="width:20px"></i><i style="width:20px"></i><i style="width:20px"></i></div>
  </div>
  <div id="below"><i style="width:50px"></i></div>
</div>
```

</details>

| Item | Chrome · x, y · width × height | ODL · x, y · width × height |
|---|---|---|
| `column` | 0, 0 · 40 × 40 | 0, 0 · 40 × 60 |
| `text` | 0, 0 · 60 × 40 | 0, 0 · 60 × 60 |
| `below` | 0, 40 · 200 × 20 | 0, 60 · 200 × 20 |

The parent stays 40 px wide. Both engines give the text a 60 px frame. At the initial 40 px width the blocks wrap as `[60] [20 + 20] [20]`. At 60 px they fit as `[60] [20 + 20 + 20]`. ODL retains the three-line height, pushing `below` **20 px farther down**. Allocate at least 60 px to the column when that word must remain intact.

<a id="case-6"></a>

### 6. A spanning grid item changes the neighboring row

**200 × 128 px.** The 75 px item `a` spans two rows. Empty item `b` occupies the top right cell. Item `c` needs both columns and starts in the third row.

```yaml
type: box
id: root
display: grid
columns: 2
children:
  - {type: leaf, id: a, h: 75, row_span: 2, words: []}
  - {type: leaf, id: b, words: []}
  - {type: leaf, id: c, span: 2, words: [15]}
```

```css
#root { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
#a { height: 75px; grid-row: span 2; }
#c { grid-column: span 2; }
```

<details>
<summary>HTML for case 6</summary>

```html
<div id="root">
  <div id="a"></div>
  <div id="b"></div>
  <div id="c"><i style="width:15px"></i></div>
</div>
```

</details>

| Item | Chrome · x, y · width × height | ODL · x, y · width × height |
|---|---|---|
| `a` | 0, 0 · 100 × 75 | 0, 0 · 100 × 75 |
| `b` | 100, 0 · 100 × 11 | 100, 0 · 100 × 48.5 |
| `c` | 0, 97 · 200 × 31 | 0, 97 · 200 × 31 |

Item `a` needs 75 px across rows 1 and 2. Item `c` needs 20 px in row 3. This leaves
`128 − 75 − 20 = 33` px to share, or **11 px per row** in both engines.

The difference comes from the initial 75 px. Chrome assigns that height to row 2, which has no
single-row item of its own. ODL divides it equally between the two rows spanned by `a`.

| Row | Chrome 148 height | ODL height |
|---|---:|---:|
| 1, containing `b` | 0 + 11 = 11 px | 37.5 + 11 = 48.5 px |
| 2 | 75 + 11 = 86 px | 37.5 + 11 = 48.5 px |
| 3, containing `c` | 20 + 11 = 31 px | 20 + 11 = 31 px |

Item `b` fills row 1, so its height differs by 37.5 px. The first two rows still total 97 px, which
puts `c` at the same y coordinate in both layouts. If the row proportions must stay fixed, set `rows`
explicitly instead of relying on automatic sizing.

<a id="case-7"></a>

### 7. A nested box widens a wrapping row

**200 × 128 px.** This time the child is a nested flex box with an automatic width and a 1 px maximum. It holds a 20 px word. The deliberately small limit makes the effect easy to see.

```yaml
type: box
id: root
display: flex
children:
  - type: box
    id: row
    display: flex
    wrap: true
    children:
      - type: box
        id: box
        display: flex
        max_w: 1
        children:
          - {type: leaf, id: a, words: [20]}
```

```css
#root, #row, #box { display: flex; }
#row { flex-wrap: wrap; }
#box { max-width: 1px; }
```

<details>
<summary>HTML for case 7</summary>

```html
<div id="root">
  <div id="row">
    <div id="box">
      <div id="a"><i style="width:20px"></i></div>
    </div>
  </div>
</div>
```

</details>

| Item | Chrome · x, y · width × height | ODL · x, y · width × height |
|---|---|---|
| `row` | 0, 0 · 1 × 128 | 0, 0 · 20 × 128 |
| `box` | 0, 0 · 1 × 128 | 0, 0 · 1 × 128 |
| `a` | 0, 0 · 20 × 128 | 0, 0 · 20 × 128 |

The box is 1 px wide and the content overflows it in both engines. Chrome gives the wrapping row 1 px while ODL reserves 20 px. In [case 1](#case-1) the child had a declared width. Here the extra **19 px** comes from the content of an automatically sized box. Constrain the outer row as well if the overflow should not reserve space.

## Other sizing differences

The following rules matter when translating a display design. They are outside the seven measured cases.

### Percentage minimum and padding

```yaml
type: box
id: root
display: flex
children:
  - type: box
    id: inner
    display: flex
    padding: 1
    min_w: "0%"
    max_w: 0
    children:
      - {type: leaf, id: content, words: []}
```

```css
#root { display: flex; width: 100px; height: 50px; }
#inner { display: flex; box-sizing: border-box; padding: 1px; min-width: 0%; max-width: 0; }
```

At 100 × 50 px ODL can give `inner` a width of zero while its child starts at x = 1. The report
records 1 px of horizontal overflow. In Chrome 148, `inner` has a 2 px border-box width even with
`max-width: 0`, leaving room for 1 px of padding on each side.
See the [geometry tests](../tests/unit/test_geometry.py) for the percentage-minimum example.

### Aspect ratio and stretch

```yaml
type: box
id: root
display: flex
align: stretch
children:
  - {type: leaf, id: image, w: 100, aspect_ratio: 2, words: []}
```

```css
#root { display: flex; width: 400px; height: 400px; align-items: stretch; }
#image { width: 100px; aspect-ratio: 2 / 1; }
```

ODL preserves a 100 × 50 rectangle in this 400 × 400 row. CSS treats the ratio as preferred and
Chrome 148 gives the div the full 400 px height with `stretch`, `normal` or no explicit alignment.
Use `align-self: start` on that div to preserve the ratio here. In ODL, setting both dimensions disables the ratio. Padding can also
prevent an exact ratio. See [CSS Sizing Level 4](https://www.w3.org/TR/css-sizing-4/).

### Rounding

Three equal columns across 100 px have a theoretical width of 33⅓ px. ODL rounds absolute edges
at 0, 33, 67 and 100, giving widths of 33, 34 and 33 px. Rounding each width independently would
lose a pixel. A preview should draw the returned rectangles, including the slightly wider middle one.

## Sources and verification

The [reference generator](../scripts/generate_references.py) translates trees into HTML and CSS. The
[reference tests](../tests/unit/test_geometry_references.py) compare the four edges of every frame before
rounding, with an absolute tolerance of 0.05 px. Of the 84 cases, 77 match Chrome. The other seven
tests check that ODL still produces the documented differences. The extra word widths in
[case 3](#case-3) are separate measurements outside that test count.

Run the existing checks without rewriting the browser fixtures.

```bash
uv run --extra test pytest -q tests/unit/test_geometry_references.py
```

The tests read stored numbers. For this comparison the seven browser results were also checked in Chrome
148.0.7778.167. Browser versions and draft features can change. For the underlying rules, see
[CSS Flexbox](https://www.w3.org/TR/css-flexbox-1/), [CSS Grid](https://www.w3.org/TR/css-grid-2/),
[CSS Box Alignment](https://www.w3.org/TR/css-align-3/) and [CSS Sizing](https://www.w3.org/TR/css-sizing-3/).

For [regression criteria](layout-issues.md#regression-and-compatibility-checks), see the issue tracker.
For proposed features and priorities, see [CSS recommendations](css-recommendations.md).

[Return to the table of contents](#table-of-contents) · [Layout guide](layout-guide.md)
