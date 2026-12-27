# Layout engine backlog

These options extend the [initial engine specification](LAYOUT.md). They are design
notes, not implemented features or release requirements. Examples can combine several
future capabilities. The initial specification takes precedence where they overlap.

See [CSS recommendations](docs/css-recommendations.md) for feature priorities and which existing ODL
names and behaviors to preserve. [Layout issues](docs/layout-issues.md) tracks bugs, investigations and
acceptance criteria. The alternatives below explore a wider set of options.

## The `box` container

`row`, `column`, `stack`, `grid` and `list` keep their current engine, defaults and output.
Future drawing fields remain opt-in. The new layout modes belong to `box`.

- **Flexbox** (`display: flex`) arranges children in a row or column, with optional wrapping.
  Set `direction` to `row` (default), `row-reverse`, `column` or `column-reverse`.
  Reversing a row places the first item at the opposite end. Reversing a
  column stacks from bottom to top. Neither changes the order of wrapped lines.
  In both dashboard and Inklet layouts, start with no wrapping. Normal wrapping fills each
  line in turn. Balanced wrapping distributes items more evenly across lines. Either can
  reverse the order of the lines. The minimum line count defaults to one. Balanced wrapping
  requests at least that many lines. Both modes use the count when dividing the available
  space across lines for measurement. It never caps the number of lines.
- **Grid** (`display: grid`) aligns children on shared rows and columns. Use it when cards
  need to line up or span several cells. Place visible children by row or column. Dense
  packing lets a later child fill an earlier gap if its entire span fits. This can change
  reading order. Keep document order, paint order and explicitly assigned cells unchanged.
- **Masonry** (`display: masonry`) considers cards in document order. By default,
  `masonry_direction: column` stacks cards vertically in columns. Use `row` to stack
  variable-width cards horizontally in rows. Use `normal` for Automatic, which selects
  rows when only row tracks are defined and columns otherwise.
- **Placement tolerance** (`fit_tolerance`) treats positions within the specified distance
  of the shortest as tied. Choose the first eligible lane from the placement cursor,
  wrapping around if needed. Omit the field or use `0` for exact ties. Accept nonnegative
  pixel lengths, percentages and the keyword
  `infinite` for strict cursor order. Percentages use the Grid axis content size, which is
  the width for vertical Masonry and height for horizontal Masonry. Recompute on refresh
  without placement history.

For a fixed display, put Masonry inside a Grid area with a fixed size. A longer calendar
entry can move later cards within Masonry while the surrounding Grid areas stay put.
The display never scrolls. Report each overflowing item by name before applying any
configured clipping. Keep every item in the dashboard and crop the PNG at the display edge.

For example, this Grid places a temperature reading across two columns.

```yaml
- type: box
  display: grid
  columns: [2fr, 1fr, 200]
  rows: [auto, 1fr]
  gap: 12
  padding: 16
  children:
    - type: box
      display: flex
      align_items: baseline
      column: 1 / span 2
      children:
        - {type: text, value: "21.5", size: xl}
        - {type: text, value: "°C", size: md}
    - type: box
      column: 3
      row: 1 / span 2
      border: {width: 2, color: black}
      overflow: hidden
      children: []
```

- **Defaults:** `display: flex`, `box-sizing: border-box`, `min-width: auto` as in CSS. Size
  tokens (`md`, `lg`) keep working.
- **Safe alignment** keeps the requested alignment while the content fits. On an axis
  where it overflows, supported alignments such as center and end fall back to the logical
  start. Keep alignment disables that fallback. Children inherit the container's safety
  setting on each axis unless they override it. Keep reporting overflow before clipping.
- **Child positioning.** Automatic is the default inside a `box`. Relative offsets a child
  from its allocated position and keeps its space. Absolute reserves no space and anchors
  to the parent box or a chosen Grid area. Top, right, bottom and left accept `auto`, pixels
  or percentages, including negative offsets. Opposing edges can stretch an automatically
  sized absolute child. Keep sibling paint order, overflow warnings and clipping in all modes.
- **Nesting works both ways.** An old container inside a `box` is measured as one leaf. A `box`
  inside an old container reports its size to the old engine.
- **`list` stays special.** "Show what fits, then +N more" has no CSS equivalent.
- **`order`** uses a stable sort before Taffy in standalone layouts. Keep sibling paint
  order unchanged.
- **No margin collapsing.** `display: block` is not offered, so the question doesn't arise.

## Advanced Grid placement

- Count positive row and column lines from the start of the explicit Grid and negative
  lines from its end. `column: 1 / -1` spans all explicit columns, even after resizing.
  Implicit tracks do not change the meaning of `-1`. Reject line zero.
- Use `auto_rows` and `auto_columns` to size implicit tracks. Accept one sizing rule or
  a repeating sequence such as `auto_rows: [30, 80]`. Show generated tracks and warn if
  their contents extend beyond the frame.
- Allow several names per line and repeated names across lines. Support references to
  a particular occurrence and spans to a named line, such as `column: "1 / span 2 card"`.
  Validate references and identify the affected item and axis when a name cannot resolve.
- Let explicitly placed children share cells and contribute to track sizing. Paint the
  last sibling on top. Automatic placement continues to skip occupied cells.

## Row and column spacing

New automatic containers start with `gap: 0` unless a style supplies spacing. Keep existing
layouts unchanged. Use `gap` for both axes or `row_gap` and `column_gap` independently.
An axis override takes precedence over the shared value at the same style level. Reset
removes the override. A nested container gets its own spacing from its applied styles.

Gaps separate children or wrapped lines. Padding controls space at the container edges.
In a Flexbox row, column gaps separate items and row gaps separate wrapped lines. In a
column the roles reverse. Percentages use the content width for column gaps and the
content height for row gaps. Use nonnegative lengths or percentages.

## Alignment and distribution

| Layout property | What it controls |
|---|---|
| `justify_content`, `align_content` | Distribution of space among items, lines or tracks |
| `justify_items`, `align_items` | Default alignment of children on each supported axis |
| `justify_self`, `align_self` | One child's override of the corresponding item alignment |

Support the applicable subset of `normal`, `start`, `end`, `center`, `stretch`, `flex-start`
and `flex-end` for each property. Item alignment also supports `self-start`, `self-end` and
`baseline` where available. Distribution adds `space-between`, `space-around` and
`space-evenly`. Apply safety only to positions that support it.

Map the alignment axes to the layout direction, including reversed flow. In Flexbox,
`justify_content` distributes items along the main axis and `align_content` distributes
lines across it. Use grow for main-axis expansion. Grid distributes columns and rows
and aligns children inside their areas. Check Masonry support per axis before exposing
a control. Resetting a child removes its override so later parent changes reach it.

## Content-based element sizing

For dashboards and Inklets, offer fixed lengths, percentages, `auto`, `min-content`,
`max-content`, `fit-content`, and `stretch` on supported axes. Bare
`fit-content` uses available space. A limit such as `fit-content(50%)` can use pixels
or percentages. Content can still overflow when its intrinsic minimum
exceeds that limit. Report it before clipping.

Minimum and maximum width and height accept `auto`, lengths or percentages.
Reserve `content` for Flexbox basis. Use the preferred aspect ratio to derive an automatic
dimension when the other is definite. Preserve the original sizing rules in dashboard
YAML and send resolved geometry to the renderer.

| Element | Measurement |
|---|---|
| Text and badges | Measure wrapping, line height and padding using the renderer's metrics |
| Images and icons | Use intrinsic dimensions and aspect ratio where available |
| QR codes | Keep square and warn if the available size falls below the readable minimum |
| Progress bars | Allow flexible width with constrained height |
| Charts and Inklets | Use declared minimum and preferred sizes before selecting content |
| Containers | Derive intrinsic sizes from children in flow |
| Decorative shapes | Use explicit sizes or available space |

**Fixed frames.** Use the existing width and height constraints to keep either or both
allocated dimensions fixed. An automatic axis can still respond to content. Allocate the
Inklet frame before choosing what fits. Preserve the selected overflow policy on each
axis and measure ink before clipping. A fixed size alone does not request a clip.

Keep Taffy's default containment unless a specific layout case needs internal containment.
Test its effects on baselines and overflow reporting before enabling it. Taffy 0.17.0
does not implement size containment. Add no separate containment or frame lock settings
to the public layout API.

## Geometry and rounding

- `layout_report` gains the content, padding, border and margin rectangles of every node with
  an `id`. Today's `boxes` field stays and equals the border box.
- Layout runs in fractions. Round shared edges once and derive integer widths from
  those edges so adjacent boxes meet.
- Text widths are rounded up when measured. Lines are broken once, at the final width, and
  passed on already broken. Rounding can then never add a line.

## Tree reuse

Keep fresh trees by default. Benchmark optional resource caches separately before
testing incremental tree reuse. Compare repeated static renders, single and multiple
changes, reflow, resizing and concurrent requests. Retain trees only if representative
end-to-end timings improve over fresh trees with resource caches and the same memory
budget and correctness checks pass.

For the trial, match nodes by stable id within a dashboard. Isolate preview revisions and
display requests. Never mutate a tree in concurrent renders. Invalidate changed nodes and
their ancestors when structure, sizing, styles or measured content changes. Reuse a result
only under compatible constraints, including font metrics, baselines and language.

Bound caches by bytes, evict least recently used entries and release idle trees.
Check geometry, line breaks, output and warnings against fresh runs after eviction,
invalidation, changing inputs and concurrent renders.

## Attribution

Adapted from OpenDisplay Studio planning documents under the [MIT license](licenses/Studio-MIT.txt).
