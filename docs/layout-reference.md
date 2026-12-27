# Text fitting, diagnostics and reference

Use this page to fit labels, find out why content overflows or check which properties a box accepts.

[Full guide](layout-guide.md#table-of-contents) · [Geometry examples](geometry.md)

## Table of contents

- [Measuring and fitting text](#measuring-and-fitting-text)
- [Diagnosing overflow](#diagnosing-overflow)
- [Schema and validation](#schema-and-validation)
- [Box property reference](#box-property-reference)
- [Limits and troubleshooting](#limits-and-troubleshooting)

## Measuring and fitting text

Install `odl-layout` and `pyyaml` to run the examples. Use `TextMeasurer.measure()` to keep the font size and `TextMeasurer.fit()` to search for a size that fits.
Both require [exact renderer support](layout-guide.md#exact-text-and-colors). The following YAML is a **single text element**
for these methods. Save it as `label.yaml`. Only `type` and `value` are required to measure a label. The default size is 20 px here and `md` in a screen payload.

```yaml
type: text
value: Living room temperature
font: ppb.ttf
size: 40
x: 10
y: 10
max_lines: 2
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| Text element `type`, `value`, `font` | `text` or `multiline`, a string to show, font filename or path. | Type and value required, font `ppb.ttf` |
| Text element `align`, `color` | `left`, `center`, `right` and an ODL color such as `black`. | `left`, `black` |
| Text element `stroke_width`, `stroke_fill` | Nonnegative pixels and a stroke color. | `0`, `white` |
| Text element `parse_colors` | `true` or `false` to interpret color tags. | `false` |
| Text `max_width`, `max_lines`, `truncate` | Nonnegative width in pixels, positive line count (zero or negative means unlimited), `true` or `false` for one-line shortening. | No explicit limits, `false` |
| Text `spacing` | Pixels between lines. Keep successive baselines in order. | `5` |
| Multiline `delimiter`, `offset_y` | Nonempty separator string and nonnegative vertical step in pixels. Use a positive step to separate lines. | Exact mode strips newlines before splitting, so omitting the separator gives one line. Step `0`. |
| `size` | Positive font size in pixels. The measurer always uses `exact_layout: true`. | `20` |
| `x`, `y`, `anchor` | Renderer position and text anchor, preserved by `fit()`. Use pixel coordinates and a two-letter anchor such as `la`. Pick `l`, `m` or `r` horizontally and `a`, `t`, `m`, `s`, `b` or `d` vertically. | Optional for fitting. When rendering, `text` defaults to anchor `la` in exact mode and `multiline` to `lm` |

</details>

```python
from pathlib import Path

import yaml
from odl_layout import Constraints, ContentSize, TextCache, TextMeasurer

label = yaml.safe_load(Path("label.yaml").read_text(encoding="utf-8"))
cache = TextCache(max_bytes=16 * 1024 * 1024)
measurer = TextMeasurer(cache=cache)
natural = measurer.measure(label, Constraints(available_width=ContentSize.MAX_CONTENT))
wrapped = measurer.measure(label, Constraints(available_width=160))
print(natural.width, wrapped.height, wrapped.drawn)

fit = measurer.fit(label, width=160, height=60, min_size=14)
print(fit.size, fit.fits, fit.shortened, fit.metrics.lines)
for issue in fit.overflows:
    print(issue.axis, issue.available, issue.required, issue.excess)
if fit.fits:
    elements = [fit.element]
```

<details>
<summary>Python arguments and return values</summary>

| Call | Arguments |
|---|---|
| `TextCache(max_bytes=8388608)` | Cache capacity in bytes. The default is 8 MiB. |
| `TextMeasurer(font_dirs=None, *, cache=None)` | Optional list of font directories and a cache. Omit the cache to use the shared one. |
| `Constraints(available_width=ContentSize.MAX_CONTENT, available_height=ContentSize.MAX_CONTENT, width=None, height=None)` | Available space accepts pixels, `ContentSize.MIN_CONTENT` or `ContentSize.MAX_CONTENT`. Known dimensions are pixels or `None`. |
| `measurer.measure(leaf, constraints)` | Text or multiline dictionary and its sizing constraints. Returns `MeasuredSize(width, height, drawn)`. |
| `measurer.fit(element, width=None, height=None, *, min_size=None)` | Text or multiline dictionary, optional pixel limits and optional positive minimum font size in pixels. Returns a `TextFit`. |

</details>

Pass `font_dirs=["./fonts"]` to `TextMeasurer` for custom font directories. Use numeric pixel sizes and
`max_lines` directly. The standalone API does not expand size tokens or the payload shorthand `clamp`.

- **Search behavior.** The search starts at `size` and tries to keep all text before shortening at `min_size`.
  Omit `min_size` to keep the original size. A smaller starting size stays smaller. Omit either dimension to
  leave it unconstrained. The element's own `max_width` still applies to `text`. The search assumes larger
  fonts take at least as much space, so an unusual font may fit at a larger size than the one chosen.
- **Result.** `fit.element` is a copy with the chosen size and exact settings. Position and anchor are preserved.
  `fit.fits` checks the resulting bounds. A shortened label can fit, so check `fit.shortened` separately when
  every word matters. `fit.metrics` provides `width`, `height`, `lines`, `ascent`, `descent` and `baseline`.
- **Cache.** Without a custom cache, measurers and exact payload layout share 8 MiB. Inspect a custom cache with
  `len(cache)` and `cache.size_bytes`, or empty it with `cache.clear()`. A replaced font file is detected
  automatically. Create a new measurer to pick up fonts added to a directory.

## Diagnosing overflow

Choose the report that answers your question. The APIs can disagree because they measure different things.

| Collection | What it tells you |
|---|---|
| `report.overflows` | Whether a row, column or grid needed more room along its placement axis. Fields are `node_id`, `container`, `axis`, `needed`, `available`. |
| `report.frame_overflows` | Undersized frames. Fields are `node_id`, `node_type`, `code`, `axis`, `available`, `required`, `excess`. |
| `report.dropped` | IDs omitted because a fixed payload grid had no room. |
| `result.overflows` | Which geometry nodes exceeded a frame, a grid cell, a masonry column or the request. |
| `result.unplaced` | Geometry nodes excluded by visibility, with `node_id` and `reason`. |
| `fit.overflows` | Remaining text excess after fitting. Fields are `axis`, `available`, `required`, `excess`. |

Only `report.overflows` uses `needed`. Subtract `available` to find the excess. The other overflow
collections use `required` and expose `excess` directly.

For a reproducible geometry overflow, save this as `tree.yaml` and use the zero-size callback from
[automatic geometry](geometry.md#automatic-geometry) with a 200 × 60 request.

```yaml
type: box
id: readings
display: grid
columns: 2
rows: 1
children:
  - {type: tile, id: wide, w: 120}
  - {type: tile, id: other}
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

The first cell is 100 px wide. Its 120 px child exceeds the cell by 20 px even though it stays within the grid.
Inspect `result.overflows` for this box tree by adding the loop below to `boxes.py`. For a screen payload, inspect `report.frame_overflows` instead.

```python
for issue in result.overflows:
    print(issue.node_id, issue.code, issue.axis,
          issue.available, issue.required, issue.excess)
# wide content width 100 120 20
```

<details>
<summary>Python arguments and return values</summary>

`result.overflows` takes no parameters. Each entry has `node_id`, `code` (`children`, `content` or `root`), `axis` (`width` or `height`), `available`, `required` and `excess`. All three distances are pixels.

</details>

Each entry describes one axis, `width` or `height`. The excess equals required minus available in pixels.

| Code | Meaning | Possible response |
|---|---|---|
| `children` | Children extend past the inner area of their container | Reduce gaps or padding, wrap a flex row or enlarge the container |
| `content` | A leaf's content exceeds its frame, or a geometry child exceeds its cell or column | Fit text, change the child's dimensions or allocate a larger track |
| `root` | The geometry root exceeds the requested size | Remove a fixed root dimension or revise its minimum |

Geometry overflow never clips, removes or repositions a node. A centered child can have negative coordinates.
A child can exceed both a cell and the grid, producing separate entries.

In positioned ODL, `frame_overflows` follows visible marks, including gaps between visible children.
Unused font space, empty padding and spacers need not count. The older `overflows` uses full frames and
excludes row and column gaps. Frame checks omit hidden and dropped nodes, left and top ink overhangs and
some content whose bounds cannot be determined. See [what does not fit](../README.md#what-does-not-fit)
for exceptions involving custom icons, absolute positioning and renderer behavior.

## Schema and validation

The package includes [YAML definitions](../src/odl_layout/schema/layout.yml) and a generated
[JSON Schema](../src/odl_layout/schema/layout.schema.json) using draft 2020-12. Both describe **geometry
properties**. For example, this is a valid set of properties for a grid inside a flex parent.

```yaml
display: grid
columns: ["1fr", "2fr"]
gap: 8
grow: 1
```

<details>
<summary>YAML options, syntax and defaults</summary>

| Field | Valid syntax | Default |
|---|---|---|
| `display` | `flex`, `grid` or `masonry`. Changing mode changes the available options. | Required on boxes |
| `w`, `h`, `min_w`, `max_w`, `min_h`, `max_h` | Each takes pixels (0–10000), a percentage string from `"0%"` to below `"1000%"`, or `auto`. | `auto` |
| `aspect_ratio` | Width divided by height, 0.01–100. | Unset |
| `padding` | Pixels (0–10000) as one number, `[vertical, horizontal]` or `[top, right, bottom, left]`. | `0` |
| `gap`, `row_gap`, `column_gap` | Pixels (0–10000). Row and column values override the general gap. | `0`, then `gap` for each axis |
| Grid `columns`, `rows` | Integer 1–100 or 1–100 shares such as `["1fr", "2fr"]`. Each share is at least `0.01fr` and below `1000fr`. | Columns required. Rows follow content and split extra height equally. |
| Flex child `grow`, `shrink` | Each takes a number from 0 to 1000. | `0`, `1` respectively |
| Flex child `align_self` | `start`, `center`, `end`, `stretch` | Parent’s `align` |

</details>

The validators take properties only. Exclude `type`, `id`, `children`, `visible` and application fields.
Use `resolve_layout()` to validate a complete tree and calculate its frames.

```python
from odl_layout import LayoutError
from odl_layout.schema import (
    definitions_yaml, json_schema, schema_version, validate_child, validate_container,
)

print(schema_version())  # Schema version, independent of the package version
schema = json_schema()
source = definitions_yaml()
validate_container({"display": "masonry", "columns": 2})
validate_container({"display": "grid", "columns": ["1fr", "2fr"],
                    "gap": 8, "grow": 1}, parent="flex")
validate_child({"span": 2}, parent="grid")

try:
    validate_child({"w": "50% - 8"}, parent="flex")
except LayoutError as error:
    print(error)
```

<details>
<summary>Python arguments and return values</summary>

| Call | Arguments and result |
|---|---|
| `schema_version()`, `json_schema()`, `definitions_yaml()` | No arguments. Return the version string, schema dictionary and definition text respectively. |
| `validate_container(properties, parent=None)` | Layout fields, including `display`. Omit `parent` for a root. Otherwise pass `flex`, `grid` or `masonry`. |
| `validate_child(properties, parent)` | Child layout fields and required parent mode (`flex`, `grid` or `masonry`). Both validators return `None` on success or raise `LayoutError`. |

</details>

For editor integrations, use `schema["$defs"]` to look up `flex_container`, `grid_child` or a nested definition
such as `grid_container_in_flex`. Substitute the appropriate mode names. Schema definitions reject extra fields. The geometry engine separates application data such as a leaf’s `value` before validating its layout properties. To extend a node, copy its `properties` and `required` into your own schema.

| Annotation | Meaning |
|---|---|
| `x-version` | Definition version |
| `x-kind` | Value, property or node definition |
| `x-unit` | `px`, `%` or `fr` |
| `x-roles`, `x-modes` | Where a property applies |
| `x-fallback` | Property used when this one is omitted |
| `x-display`, `x-parent` | Container mode and parent mode |

## Box property reference

Use this table to check which properties belong on a box or its children. Structural fields are described under
[automatic geometry](geometry.md#automatic-geometry). For a nested box, read the container rows for its own mode
and the child rows for its parent's mode.

| Property | Applies to | Accepted values | Default |
|---|---|---|---|
| `display` | All boxes | `flex`, `grid`, `masonry` | Required |
| `direction` | Flex | `row`, `column` | `row` |
| `wrap` | Flex | `true`, `false` | `false` |
| `justify` | Flex | `start`, `center`, `end`, `space-between` | `start` |
| `align` | Flex | `start`, `center`, `end`, `stretch` | `stretch` |
| `columns` | Grid, masonry | Count, or fraction list for grid only | Required |
| `rows` | Grid | Count or fraction list | Content height plus an equal share of spare space |
| `gap` | All boxes | Pixels | `0` |
| `row_gap`, `column_gap` | All boxes | Pixels | `gap` |
| `padding` | All boxes | Pixels or list of 2 or 4 pixel values | `0` |
| `w`, `h` | All nodes | Pixels, percentage or `auto` | `auto` |
| `min_w`, `min_h` | All nodes | Pixels, percentage or `auto` | `auto` |
| `max_w`, `max_h` | All nodes | Pixels, percentage or `auto` | `auto` |
| `aspect_ratio` | All nodes | Number from 0.01 to 100 | Unset |
| `grow` | Flex child | Number from 0 to 1000 | `0` |
| `shrink` | Flex child | Number from 0 to 1000 | `1` |
| `align_self` | Flex child | Same choices as `align` | Parent's `align` |
| `span`, `row_span` | Grid child | Count | `1` |

Pixels are numbers from 0 to 10,000, including decimals. Percentages are strings from `"0%"` to below
`"1000%"`. Counts are integers from 1 to 100. Fraction lists have 1 to 100 entries, each at least
`"0.01fr"` and below `"1000fr"`. Arithmetic expressions and size tokens are invalid geometry dimensions.

## Limits and troubleshooting

- **An unexpected field raises `LayoutError`.** Check the node ID and field in the message. Use `columns`
  on a grid box and `cols` on a payload grid. In a box tree, use `grow` only inside flex and spans only inside grid. Payload rows and columns also support `grow`.
- **A tile disappears.** Inspect `unplaced` for a hidden ancestor, or `dropped` for a full fixed payload grid.
  An automatic leaf with zero measured size may also need explicit dimensions.
- **Labels differ between machines.** Use the same font files and text shaping support. A missing or unloadable
  font can raise `ValueError`. Adjacent boxes share rounded edges, so equal tracks can differ by one pixel.
- **A large tree fails.** Geometry supports up to 5,000 nodes and 32 levels, including nested calls from
  callbacks. In each grid, the visible children’s `row_span` values must total at most 9,999. Each omitted span counts as one. Layout extent cannot exceed 1,000,000 px.
  The engine also limits calculation work. Simplify deeply nested wrapping containers if you hit this limit.
- **Layout takes too long.** Geometry runs synchronously and releases the GIL during native computation.
  Callback time is outside the engine's work limit. Cache repeated measurements and run font work off an
  async event loop. The Python package uses the separate `odl-taffy` engine. See [installation](../README.md#installation).

[Return to the full guide](layout-guide.md#table-of-contents)
