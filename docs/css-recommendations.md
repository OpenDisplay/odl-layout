# CSS recommendations for ODL layout

**Make mixed pixel and fractional grid tracks the first new feature.
Keep existing property names and the current distribution of automatic grid rows.**

This design note proposes changes to the `box` geometry API for fixed-size displays. Examples marked
**proposed** use unsupported properties or values. For syntax you can use today, see the
[CSS comparison](css-comparison.md), [layout guide](layout-guide.md) and
[box property reference](layout-reference.md#box-property-reference).

For reproducible bugs, open investigations and their acceptance criteria, see [Layout issues](layout-issues.md).

## Table of contents

1. [Implementation priorities](#implementation-priorities)
2. [New features](#new-features)
   - [Mixed grid tracks](#mixed-grid-tracks)
   - [Explicit grid placement](#explicit-grid-placement)
   - [Distribution and alignment](#distribution-and-alignment)
   - [Ratio strings](#ratio-strings)
3. [Behavior to preserve](#behavior-to-preserve)
4. [Syntax and editor labels](#syntax-and-editor-labels)
5. [Features to defer](#features-to-defer)
6. [Compatibility and verification](#compatibility-and-verification)
   - [Selecting layout behavior](#selecting-layout-behavior)
   - [Checking for field conflicts](#checking-for-field-conflicts)
   - [Regression checks](#regression-checks)

## Implementation priorities

Prioritize features that let authors keep a dashboard readable as its content or display size changes.

| Order | Feature | Benefit |
|---|---|---|
| 1 | [Mixed grid tracks](#mixed-grid-tracks) | Keep icons and status columns fixed while a chart uses the remaining width. |
| 2 | [Explicit grid placement](#explicit-grid-placement) | Keep important widgets in place when other items disappear. Check for [field conflicts](#checking-for-field-conflicts) before reserving new names. |
| 3 | [Distribution and alignment](#distribution-and-alignment) | Simplify rows of controls and groups of sensor cards. |
| Optional | [Ratio strings](#ratio-strings) | Let authors express familiar proportions such as 16:9 without calculating a decimal. |

## New features

### Mixed grid tracks

**Proposed.** Allow numeric pixel tracks alongside the existing fractional strings in `columns` and `rows`.
Keep an integer outside a list as the number of equal tracks.

```yaml
type: box
id: status
display: grid
columns: [48, "1fr", 80]
gap: 8
children:
  - {type: tile, id: icon}
  - {type: tile, id: chart}
  - {type: tile, id: reading}
```

At 400 px wide, reserve 48 px and 80 px for the fixed tracks and 16 px for the gaps. The chart gets
256 px. At 320 px wide, only the chart changes, to 176 px. Retain the zero minimum for fractional
tracks. If the fixed tracks and gaps alone exceed the available width, report the overflow.

### Explicit grid placement

**Proposed.** Add one-based `column_start` and `row_start` to grid children. Keep `span` and `row_span`
for the number of occupied cells. Omit a start to let the engine choose that axis.

```yaml
type: box
id: dashboard
display: grid
columns: 3
rows: 2
children:
  - {type: tile, id: sensor, visible: false}
  - {type: tile, id: clock, column_start: 3, row_start: 1}
  - {type: tile, id: forecast, column_start: 1, row_start: 2, span: 3}
```

Reserve explicitly placed cells before placing automatic children. The clock should stay in the top
right cell whether the sensor is visible or hidden. For the first implementation, report conflicting
or out-of-range placements by node ID and axis. Leave intentional overlaps for a later design.

**Current behavior.** `resolve_layout()` treats unknown leaf fields as application data. It ignores
`column_start` and `row_start` here, so the clock lands in the first column when the sensor is hidden.
Passing those fields directly to `validate_child()` raises `LayoutError`.
Before reserving these names, [check saved leaves for conflicts](#checking-for-field-conflicts).

### Distribution and alignment

**Proposed.** Extend `justify` with `space-around` and `space-evenly` to distribute items along each
line. Add `align_content` to distribute whole lines on the cross axis. Keep `align` for items within
each line.

In the first implementation, accept `align_content` only on `display: flex` boxes with `wrap: true`.
Reject an explicit value on a nonwrapping box, grid or masonry container. If omitted, preserve the
existing line placement, equivalent to `stretch` for wrapping flex boxes.

| Proposed `align_content` | How to use the space left after sizing the lines and reserving gaps |
|---|---|
| `start` | Pack lines against the start edge. |
| `center` | Split the remaining space equally between the two outer edges. |
| `end` | Pack lines against the end edge. |
| `stretch` (default) | Add an equal share to each line’s cross-axis size. An item with a fixed size keeps that size. |
| `space-between` | Split extra space equally between lines, with none at the edges. For one line, use `start`. |
| `space-around` | Leave half as much extra space at each edge as between lines. Center a single line. |
| `space-evenly` | Leave equal extra space at the edges and between lines. Center a single line. |

**Gaps come first.** In a row, `column_gap` separates items and `row_gap` separates lines. In a column,
the roles reverse. Each falls back to `gap`. Add distributed spacing to the reserved gaps.
For either axis, if no free space remains, the three `space-*` modes should fall back to `start`.
Keep the requested gaps, add no extra spacing and report any overflow. For `stretch`, distribute
only positive free space. Explicit `center` and `end` keep their alignment even if the lines overflow.

```yaml
type: box
id: sensors
display: flex
wrap: true
justify: space-evenly
align_content: space-around
children:
  - {type: tile, id: air, w: 80, h: 32}
  - {type: tile, id: water, w: 80, h: 32}
  - {type: tile, id: power, w: 80, h: 32}
  - {type: tile, id: light, w: 80, h: 32}
```

At 220 × 144 px, two cards fit per line. With no gaps, `space-evenly` gives each line 20 px at either
edge and 20 px between cards. Across the two lines, `space-around` gives 20 px above and below the
group and 40 px between lines. Adding `row_gap: 8` leaves 72 px to distribute vertically. The outer
spaces become 18 px each and the distance between lines becomes 44 px (8 px reserved plus 36 px extra).

### Ratio strings

**Proposed.** Accept `aspect_ratio: "16 / 9"` alongside the existing numeric `aspect_ratio: 1.777778`.
Read two numbers separated by a slash, allowing spaces around it. Reject zero, negative or nonnumeric
terms and ratios outside 0.01 to 100. Preserve the original string when Studio saves the document. This requires
no general expression evaluator and should not change how ratios interact with stretching.

## Behavior to preserve

| Rule | Why keep it |
|---|---|
| [6. Equal distribution across automatic rows](css-comparison.md#case-6) | The neighboring card gets 48.5 px in ODL and only 11 px in Chrome. Changing the default could remove 37.5 px from a useful card. Keep equal distribution. Consider a CSS-style option only if a real layout needs it. |
| [4. Unresolved percentage heights](css-comparison.md#case-4) | The schema treats the unresolved height as `auto`, so it can stretch. Changing that rule would halve the example’s height. Use a definite parent height when a precise percentage matters. |
| [Aspect ratio priority](css-comparison.md#aspect-ratio-and-stretch) | A square icon should stay square as its parent grows. For this flex example, use `align-self: start` in a browser preview. |
| [Shared pixel edges](css-comparison.md#rounding) | Rounding absolute edges once keeps neighboring widgets aligned and avoids one-pixel seams. |
| Padding inside dimensions and a root that fills the canvas | The author can size a widget against a known display boundary. |
| Fixed grid shares and shortest-column masonry | A long label should not widen neighboring tracks. Keep existing placement behavior for existing inputs. |
| Existing screen payloads | Preserve row centering, fixed-grid dropping, size tokens, black text and the white canvas. Keep changes to box geometry separate from payload rendering. |

## Syntax and editor labels

Keep one spelling per setting in saved YAML. Studio can use familiar CSS terminology without introducing
a second set of keys that validators must reconcile and editors must choose between when saving.

| Existing syntax | Suggested Studio labels | Decision |
|---|---|---|
| `display` | Layout mode | Keep `flex`, `grid` and `masonry`. |
| `direction`, `wrap` | Flex direction, Wrap | Keep `row`, `column` and boolean wrapping. If writing direction is added, give it a distinct field. |
| `justify`, `align`, `align_self` | Justify content, Align items, Align self | Keep these keys. Avoid `justify_content` and `align_items` aliases. A new `align_content` would control a different behavior. |
| `grow`, `shrink` | Flex grow, Flex shrink | Keep both names and defaults. |
| `columns`, `rows` | Grid columns, Grid rows | Extend track lists. Preserve payload `cols` in the existing API. |
| `span`, `row_span` | Column span, Row span | Keep `span` as the sole column-span key. Use separate starts for placement. |
| `w`, `h`, `min_w`, `min_h`, `max_w`, `max_h` | Width, Height and their limits | Keep short dimension names. Some ODL elements already use `width` for stroke thickness and `max_width` for text wrapping. |
| `gap`, `row_gap`, `column_gap`, `padding` | Gap, Row gap, Column gap, Padding | Keep pixel values, axis overrides and the existing side order. |
| `aspect_ratio` | Aspect ratio | Keep the key and numeric form. A ratio string could be an additional value format. |

## Features to defer

| Feature | Revisit when |
|---|---|
| Baseline alignment | Measurement callbacks can provide baselines for text and a defined fallback for icons. |
| Grid item alignment on each axis | A dashboard needs independent placement inside a cell beyond what a nested flex box can provide. |
| Flex basis | Authors need a starting size independent of width or height. Equal grid tracks already cover equal-width tiles. |
| Margins and auto margins | Gaps, padding and flexible spacers cannot express a recurring layout cleanly. |
| Intrinsic keywords and responsive tracks | Multi-resolution examples demonstrate a need for `min-content`, `max-content`, `fit-content`, `auto-fit` or `auto-fill`. Test narrow screens and oversized content first. |
| Reverse flow, ordering, dense placement and horizontal masonry | Reading order, placement order and paint order are defined for overlapping or reordered content. |
| Absolute placement in boxes | A use case needs more than a payload stack and there is a clear overflow policy. |

Named grid areas, subgrid, a CSS cascade and unrestricted arithmetic would substantially expand the
language. Leave them out of the initial work unless a specific display design justifies that cost.

## Compatibility and verification

The [schema definitions](../src/odl_layout/schema/layout.yml) have an independent version. That version
describes the available properties. A box tree currently has no field for selecting an older sizing
algorithm. Bumping the schema version alone cannot preserve the positions in a saved dashboard.

### Selecting layout behavior

**Proposed.** Add a keyword-only `behavior_version` argument to `resolve_layout()`. Store the selected
version in the application’s document metadata, outside the box tree. Use the same value for Studio
previews and final placement. The current API does not accept this argument.

| Selection | Proposed behavior |
|---|---|
| Omitted or `1` | Preserve current sizing and leaf-field interpretation. Opening or saving an existing dashboard must not opt it into new rules. |
| `2` | Opt into [revised sizing rules](layout-issues.md#bugs) and recognize the new grid placement fields. New dashboards can select this version explicitly. |
| Unknown version | Raise `LayoutError` and identify the unsupported version. Do not silently substitute a different layout. |

For an existing dashboard, compare both versions at its target resolutions before migration. Show
changed frames and new overflows in Studio. Save version 2 only when the author accepts the preview.
Keep the original document available for rollback. Publish the engine versions that support each
behavior so a renderer can detect an incompatible document before drawing it.

### Checking for field conflicts

An unfamiliar field on a leaf can already hold application data. For example, a sensor might use
`column_start: 3` to identify a spreadsheet column. Interpreting it as grid placement could move that
sensor even though its YAML did not change.

Before release, search saved documents and templates for `column_start` and `row_start` on grid children.
Repeat the check when migrating a document. Flag matches by node ID and field. Let the author confirm
placement intent or move unrelated data to an application-owned field and update its consumer.
Keep version 1 behavior until conflicts are resolved. Apply this check to future child properties too.

### Regression checks

1. **For additive features**, update the schema, generated JSON Schema, validation, examples and Studio
   controls together. Test that old documents still load and save without renamed fields. Include a
   leaf that uses a new field name as application data.
2. **Compare real displays.** Check narrow labels, long sensor names, hidden cards and spanning cells
   at 400 × 300, 800 × 480 and a portrait resolution. Compare the rendered output, node rectangles and
   overflow reports. Review any newly clipped content.
3. **Keep previews aligned.** Use the same engine version, fonts and measurement settings for preview
   and rendering. Use `resolve_layout()` rectangles for box selection and resize handles, and
   `layout_report()` for screen payloads.
4. **Keep regression coverage.** Verify fixes against the browser in version 2. Retain the original
   expected frames for version 1 and separate expectations for intentional differences in both versions.

See the [engine backlog](../LAYOUT_BACKLOG.md) for broader design ideas and the
[CSS comparison](css-comparison.md#sources-and-verification) for the reference test procedure.
