# Layout issues

This page tracks two bugs, one documented limitation and three investigations in `resolve_layout()`.
Start with the [extra line below a long word](#long-words-leave-an-extra-line). The two high-priority
wrapping investigations can proceed independently.

- A **bug** has an incorrect result, a proposed correction and a measurable target.
- A **documented limitation** follows the current schema. Changing it requires a compatibility decision.
- An **investigation** has a reproducible difference from Chrome. The cause and whether ODL should change remain open.

**High** priority means a common trigger, substantial displacement or few practical workarounds.
**Medium** means the problem is less frequent or has a practical workaround. **Low** is reserved
for uncommon cases with little visual impact. Checkboxes describe future work.

## Table of contents

1. [Reproduce an issue](#reproduce-an-issue)
2. [Bugs](#bugs)
   - [High · Long words leave an extra line](#long-words-leave-an-extra-line)
   - [High · Fractional growth ignores a neighboring minimum](#fractional-growth-ignores-a-neighboring-minimum)
3. [Documented limitation](#documented-limitation)
   - [Medium · Percentage minima allow a box smaller than its padding](#percentage-minima-allow-a-box-smaller-than-its-padding)
4. [Investigations](#investigations)
   - [High · Wrapping column reserves extra width](#wrapping-column-reserves-extra-width)
   - [High · Wrapping row reserves the declared child width](#wrapping-row-reserves-the-declared-child-width)
   - [Medium · Wrapping row reserves the width of nested content](#wrapping-row-reserves-the-width-of-nested-content)
5. [Regression and compatibility checks](#regression-and-compatibility-checks)
   - [Capture the dashboard baseline](#capture-the-dashboard-baseline)
   - [Compare results](#compare-results)
   - [Clean up](#clean-up)

## Reproduce an issue

Case numbers follow the [seven measured differences](css-comparison.md#seven-measured-differences),
which include the corresponding HTML, CSS and unrounded measurements. Two differences are
[intentional](css-recommendations.md#behavior-to-preserve) and have no open issue here.
In [Case 4](css-comparison.md#case-4), an unresolved percentage height acts like `auto` and can
stretch. In [Case 6](css-comparison.md#case-6), a spanning item distributes extra height equally
across automatic grid rows.

Measurements use checkout `d2bfeaa`, `odl-layout 0.1.2`, `odl-taffy 0.1.0` and Chrome
148.0.7778.167. The real label in Case 5 also requires a renderer with `exact_layout`.

Save one complete YAML example as `case.yaml` in the repository root. Except for the real label,
the examples use the test suite’s `words` measurement callback to avoid differences between fonts.
A `leaf` with `words: [60, 20]`
holds two unbreakable blocks, 60 and 20 px wide and 20 px tall. An empty list means no content.
These fields are specific to the callback.

Save this script as `inspect_layout.py` in the same directory. Run it with the two canvas dimensions
listed under each issue. For example, the first case uses a 200 × 128 px canvas.

```python
from pathlib import Path
from unittest.mock import patch
import sys

import yaml
from odl_layout import Constraints, TextMeasurer, geometry_engine, resolve_layout
from tests.unit.test_geometry_references import words

width, height = map(int, sys.argv[1:])
tree = yaml.safe_load(Path("case.yaml").read_text(encoding="utf-8"))
label = next((n for n in tree["children"][0].get("children", []) if n["type"] == "text"), None)
measure_leaf = TextMeasurer().measure if label else words
passes = []
compute = geometry_engine.GeometryEngine.compute

def measure(leaf, constraints):
    size = measure_leaf(leaf, constraints)
    print("Pass", len(passes) + 1, leaf["id"], constraints, "->", size)
    return size

def capture(self, width, height):
    frames = compute(self, width, height)
    passes.append(list(frames))
    return frames

with patch.object(geometry_engine.GeometryEngine, "compute", capture):
    result = resolve_layout(tree, width, height, measure=measure)

print("Layout passes", len(passes))
for node_id, raw in zip(result.boxes, passes[-1], strict=True):
    print(node_id, result.boxes[node_id], raw.edges)
if label:
    final_width = result.boxes[label["id"]].w
    for w in sorted({135, 136, 137, final_width}):
        print("Direct measurement at", w, measure_leaf(label, Constraints(available_width=w)))
for issue in result.overflows:
    print(issue.node_id, issue.code, issue.axis, issue.excess)
```

```bash
uv sync --locked --extra test --inexact
uv run --no-sync python inspect_layout.py 200 128
```

Each callback logs the pass number, leaf ID, constraints and measured size. For the synthetic
words, read `width` when known and `available_width` otherwise. A content-size keyword requests
the longest word (`MIN_CONTENT`) or all words on one line (`MAX_CONTENT`).

The script then prints each rounded frame alongside its last unrounded edges in left, top, right,
bottom order, then any overflow in pixels. Subtract top from bottom for height or left from
right for width. The temporary patch follows the [reference tests](https://github.com/davelee98/odl-layout/blob/d2bfeaa8376d75a1d198ff1e0298c3171f1b1b60/tests/unit/test_geometry_references.py#L37)
and uses an internal method only for inspection. Compare raw edges within 0.05 px and rounded
frames exactly unless a check specifies otherwise.

## Bugs

### Long words leave an extra line

**High priority · 200 × 128 px · [Case 5](css-comparison.md#case-5)**

A sensor name wider than its column can push the next reading down by a full line.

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

**Current.** The 40 px column cannot contain the first 60 px word. The text frame expands to
60 px wide but stays 60 px tall. The next item, `below`, starts at y = 60.

**Expected.** The first word takes one line. The three 20 px words fit together on a second line
at the final width. The text should be 40 px tall and `below` should start at y = 40.
The 20 px horizontal overflow is real and should remain visible in the report.

**Real label control.** Save this complete example as `case.yaml`. It uses the renderer’s
bundled `ppb.ttf` font at 20 px on a 200 × 220 px canvas.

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
      - {type: text, id: text, value: "Temperature a b c", size: 20}
```

The locked renderer 0.5.13 lacks `exact_layout`. After the [initial setup](#reproduce-an-issue),
run these commands from the repository root in a POSIX shell. They install the verified renderer
revision in a temporary directory. Only the inspection command uses it, leaving the project
environment and lockfile unchanged.

```bash
renderer_dir=$(mktemp -d)
uv pip install --target "$renderer_dir" --no-deps \
  "odl-renderer @ git+https://github.com/OpenDisplay/odl-renderer.git@0711a2de5b47ab16aa17eb2e60549da232077957"
PYTHONPATH="$renderer_dir" uv run --no-sync python inspect_layout.py 200 220
```

ODL allocates 136 × 80 px. Measuring the same label directly at the final width of 136 px
requires only 54 px of height.

**Proposed correction.** When the final width changes the line count, remeasure at that width
and update the column height before placing the next item.

**Why three passes?** Both examples currently take one full layout pass. The three-pass
fallback below requires the measurement revision `d2bfeaa`. The `studio_v2` base at
`619cd17` lacks the internal fields `_pixel_width` and `_wrap_width`. On that base, skip
the fallback test and treat its acceptance criterion as a proposed behavior.

At `d2bfeaa`, the
[rounding correction](https://github.com/davelee98/odl-layout/blob/d2bfeaa8376d75a1d198ff1e0298c3171f1b1b60/src/odl_layout/geometry.py#L275-L294) allows up to three. It computes
the initial frames, retries with corrected wrapping widths if rounding changes a limit, then
clears the width hints if the revised frame still disagrees with the wrapping limit. The third
pass repeats the original calculation without hints. With a deterministic callback, this
restores the original frames, so an unstable label can keep its extra line. Reuse that bound
for the proposed correction. Individual callback invocations do not count as full passes.

**Fallback test.** Copy `inspect_layout.py` to `inspect_fallback.py`. Replace the lines from
`width, height = ...` up to, but excluding, `def capture` with the following code. This test
supplies its own tree and uses two internal fields to force a disagreement. The result depends only on the width hint, so repeated measurements
with the same constraints always agree.

```python
from odl_layout import MeasuredSize

width, height = 100, 100
tree = {
    "type": "box", "id": "root", "display": "flex", "align": "start",
    "children": [{"type": "leaf", "id": "a", "w": 40}],
}
label = None
passes = []
compute = geometry_engine.GeometryEngine.compute

def measure(leaf, constraints):
    if constraints._pixel_width == 40:
        return MeasuredSize(40, 20, _wrap_width=41)
    return MeasuredSize(40, 40, _wrap_width=39)
```

To inspect all three heights, append `print([frames[-1].edges.bottom for frames in passes])`.
Run `uv run --no-sync python inspect_fallback.py`. The leaf starts at y = 0, so each bottom
edge equals its height.

**Where to look.** The height is consistent with wrapping at the initial 40 px width. Trace the
width passed to the [measurement callback](../src/odl_layout/geometry_engine.py) and the final
frame in [geometry resolution](../src/odl_layout/geometry.py). Check whether the engine reuses
the first height after widening the frame.

**Acceptance criteria**

- [ ] `text` measures 60 × 40 px, `column` measures 40 × 40 px and `below.y` is 40.
- [ ] `column` still reports 20 px of horizontal child overflow. No vertical overflow is introduced.
- [ ] With the specified renderer and font, `text.w = 136` and both `text.h` and `column.h` equal
      the direct measurement of 54 px. At available widths 135, 136 and 137 px, direct measurement
      still returns 54 px of height.
- [ ] In the fallback test, verify exactly three passes with leaf heights of 40, 20 and 40 px.
      The final frame of `a` must be `(0, 0, 40, 40)`. The third pass must use the unhinted
      measurement with a 39 px wrapping limit.

### Fractional growth ignores a neighboring minimum

**High priority · 200 × 128 px · [Case 2](css-comparison.md#case-2)**

A growing item can receive more space than its weight warrants when another item has a minimum height.
The extra 9 px in this example comes from counting space already used by the neighbor.
Changing the weight to compensate would only work at one canvas size.

```yaml
type: box
id: root
display: flex
direction: column
children:
  - {type: leaf, id: a, h: 40, min_h: 70, words: []}
  - {type: leaf, id: b, grow: 0.3, words: [20]}
```

**Current.** Item `a` occupies 70 px. Item `b` starts at y = 70 with a natural height of 20 px.
Its calculated height is 40.4 px, which the public API rounds to 40 px.

**Expected.** Only 38 px remain after reserving 70 px for `a` and 20 px for `b`.
The 0.3 growth weight should give `b` another 11.4 px, for about 31.4 px total.
Chrome 148 records 31.391 px. The public frame should be 31 px tall.

**Proposed correction.** Reserve the minimum of the fixed neighbor before calculating how much
free space a fractional grow weight can claim.

**Two growing items.** Replace the root’s `children` with this list on the same canvas.

```yaml
children:
  - {type: leaf, id: a, h: 40, min_h: 70, words: []}
  - {type: leaf, id: b, grow: 0.25, words: [20]}
  - {type: leaf, id: c, grow: 0.25, words: [20]}
```

There are 18 free pixels. Chrome gives each item 4.5 extra pixels and leaves 9 unused.
ODL gives each 9 extra pixels. The table includes controls for both examples.

| Variation | Current ODL | Chrome target before rounding |
|---|---:|---:|
| Two items growing at 0.25 each | 29 px each | 24.5 px each |
| Two items growing at 0.5 each | 29 px each | 29 px each |
| Two items growing at 1 each | 29 px each | 29 px each |
| Original example with `min_h: 30` | 40.4 px for `b` | 40.391 px |
| Original example with `direction: row`, replacing `h` and `min_h` by `w: 40` and `min_w: 70` | 62 px wide for `b` | 53 px wide |

**Where to look.** The current result matches `20 + 0.3 × (128 − 40 − 20)`. Check whether the
[style adapter](../src/odl_layout/geometry_engine.py) or the native flex calculation uses the
requested 40 px before applying the 70 px minimum.

**Acceptance criteria**

- [ ] `a.h` remains 70 and `b.y` remains 70. The bottom edge of `b` rounds to y = 101.
- [ ] Before rounding, the bottom edge matches the Chrome reference of 101.391 px within 0.05 px.
- [ ] Match every target in the table within 0.05 px. At 0.25 each, the bottom edges of `b`
      and `c` are 94.5 and 119 px. Rounding the shared edge to 95 gives `b = (0, 70, 200, 25)`
      and `c = (0, 95, 200, 24)` in `(x, y, w, h)` order. At 0.5 or 1 each, the bottom edges
      are 99 and 128 px and both rounded heights are 29 px.
- [ ] In the horizontal control, `b` runs from x = 70 to x = 123 with no overflow.

## Documented limitation

### Percentage minima allow a box smaller than its padding

**Medium priority · 100 × 50 px · [Padding comparison](css-comparison.md#percentage-minimum-and-padding)**

A zero percentage minimum can make even an empty child appear to overflow. The
[schema for width and height](https://github.com/davelee98/odl-layout/blob/d2bfeaa8376d75a1d198ff1e0298c3171f1b1b60/src/odl_layout/schema/layout.yml#L169-L181) explicitly allows
this exception. It has medium priority because a pixel minimum avoids it when the insets are known.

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

**Current.** The width of `inner` is 0 px. Its child begins at x = 1 and the report lists 1 px of
horizontal child overflow on `inner`. The [padding test](../tests/unit/test_geometry.py) records
this behavior separately from the Chromium fixtures.

**Chrome comparison.** Chrome reserves a 2 px border box. With 1 px of padding on each side,
the box needs at least 2 px of width. The empty child should fit at x = 1 even though `max_w` is zero.

**Where to look.** Check how `_floored_by_padding()` and `_at_least()` in the
[style adapter](../src/odl_layout/geometry_engine.py) handle percentage minima before the parent’s
dimensions are known.

**Verified controls.** Change only the indicated fields in the example above. For the vertical
control, set the root’s `direction` to `column` and replace both width constraints with
`min_h: "0%"` and `max_h: 0`.

| Variation | Current ODL | Current ODL overflow | Chrome |
|---|---:|---|---:|
| Original example | 0 px wide | 1 px horizontal on `inner` | 2 px wide |
| `min_w: "1%"` on the 100 px canvas | 1 px wide | None | 2 px wide |
| `padding: [0, 3, 0, 1]` | 0 px wide | 1 px horizontal on `inner` | 4 px wide |
| Canvas width of 1 px | 0 px wide | 1 px horizontal on `inner` | 2 px wide |
| Vertical control | 2 px tall | None | 2 px tall |

**Acceptance criteria**

- [ ] Record whether to retain the exception or change it. If retained, keep the documented
      0 px width and 1 px overflow test and add coverage for the current values above.
- [ ] If changed, update the schema and migration guidance. For both 0% and 1%, require
      `inner.w = 2`, `content.x = 1` and no overflow on the 100 px canvas.
- [ ] Under the revised rule, asymmetric padding gives `inner.w = 4` and `content.x = 1`.
      On the 1 px canvas with uniform padding, only `root` reports 1 px of horizontal overflow.
- [ ] In either decision, preserve `inner.h = 2`, `content.y = 1` and no overflow in the vertical control.

## Investigations

For each investigation, first record which input triggers the difference and where it arises.
A browser measurement is a comparison target. Closing an investigation requires a decision to
fix the discrepancy or document why ODL should keep it.

### Wrapping column reserves extra width

**High priority · 200 × 128 px · [Case 3](css-comparison.md#case-3)**

A column with enough height for both children can still consume space needed by a neighboring card.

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

**Current.** Both children fit in one 40 px tall column. ODL gives it 111 px of width.
Changing just the last word of `b` changes the size of the discrepancy.

| Words in `b` | Current ODL width | Chrome 148 target | Extra width |
|---|---:|---:|---:|
| `[7, 45]` | 107 px | 107 px | 0 px |
| `[7, 52]` | 111 px | 107 px | 4 px |
| `[7, 65]` | 124 px | 107 px | 17 px |
| `[7, 90]` | 149 px | 107 px | 42 px |

**Expected if aligned with Chrome.** All four inputs should produce a 107 × 40 px column at
y = 44. The widest unwrapped child is always `a`, whose widths add up to 107 px.

**Sibling example.** Set `b` to `words: [7, 90]` and append this item to the root’s
`children` after `column`. ODL places it at x = 149 and Chrome at x = 107. That 42 px shift
makes this a high priority.

```yaml
- {type: leaf, id: right, words: [30]}
```

**Wrap threshold.** Return to the original example with `[7, 52]` and no sibling. Set
`max_h` and `gap` on `column`. Both engines put the items side by side when the height
falls short by 1 px, but they disagree on the height of the resulting box.

| `max_h` | `gap` | Arrangement | Current ODL size | Chrome size |
|---:|---:|---|---:|---:|
| 39 | 0 | Side by side | 166 × 39 | 166 × 20 |
| 40 | 0 | Stacked | 111 × 40 | 107 × 40 |
| 41 | 0 | Stacked | 111 × 40 | 107 × 40 |
| 40 | 1 | Side by side | 167 × 40 | 167 × 20 |
| 41 | 1 | Stacked | 112 × 41 | 107 × 41 |

**Where to look.** For stacked items in these examples, the ODL width matches the larger
of 107 px and the sum of each child’s widest word plus the gap. With a 1 px gap and
`[7, 52]`, that sum is `59 + 52 + 1 = 112` px. For side-by-side items, the width is
the sum of both full lines plus the gap, or `107 + 59 + 1 = 167` px with that same gap.

Trace the [measurement constraints](../src/odl_layout/measure.py) and the
native flex line calculation to determine whether the engine reserves room for two columns.
The observed pattern alone does not establish the cause.

**Acceptance criteria**

- [ ] Record the width passed to each measurement and the final frame for all four inputs.
- [ ] Repeat the five threshold cases with `wrap: false`. Record child positions and identify
      where the extra width and the height of the wrapped box are determined.
- [ ] Decide separately whether to change width and height. Document any retained differences.
- [ ] If aligning widths, match both tables and place `right` at x = 107. In side-by-side
      cases, `b.x` must be 107 with no gap and 108 with a 1 px gap.
- [ ] If aligning heights, match the Chrome heights in the threshold table, including 20 px
      for both side-by-side cases.

### Wrapping row reserves the declared child width

**High priority · 297 × 128 px · [Case 1](css-comparison.md#case-1)**

A maximum width constrains a child but can leave empty space between the child and its neighbor.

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

**Current.** Item `a` is 30 px wide, but `row` reserves 100 px. The sibling `right` starts at
x = 100, leaving 70 px unused. This large displacement gives the issue high priority.

**Expected if aligned with Chrome.** The row should be 30 px wide and `right` should start at
x = 30. The natural content width of `a` is 22 px. Its constrained width is 30 px.
The sibling stays 50 px wide.

| Change to the example | Current `row.w` and `right.x` | Chrome |
|---|---:|---:|
| None | 100 px | 30 px |
| Set `wrap: false` | 30 px | 30 px |
| Keep wrapping and remove `max_w` | 100 px | 100 px |

**Where to look.** Check whether the wrapping row’s minimum width uses the child’s declared
width before applying `max_w`. Compare the [translated style](../src/odl_layout/geometry_engine.py)
with a standalone [odl-taffy](https://github.com/OpenDisplay/odl-taffy) tree using the same
canvas and styles. Return fixed 22 × 20 and 50 × 20 px sizes for the two leaves to isolate
the native calculation. Compare with the [nested case](#wrapping-row-reserves-the-width-of-nested-content).

**Acceptance criteria**

- [ ] Compare wrapping on and off, then remove `max_w` to isolate the effect of the width cap.
- [ ] Record whether the excess first appears in the adapter, the measurement callback or native
      minimum-size calculation. Link a minimal reproduction to the responsible component.
- [ ] Record the decision to fix the discrepancy or document why ODL should keep it.
- [ ] If corrected, verify `row.w = 30`, `right.x = 30` and no new overflow. Confirm that an
      unconstrained child with `w: 100` still receives 100 px when there is room.

### Wrapping row reserves the width of nested content

**Medium priority · 200 × 128 px · [Case 7](css-comparison.md#case-7)**

Unlike the previous case, the child is a box with an automatic width. Its content is wider than
the box’s maximum. The 1 px cap deliberately exaggerates the effect. This is medium priority
because the example uses an extreme constraint and the author can also cap the outer row.
The fixture’s node named `box` is called `inner` here for clarity.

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
        id: inner
        display: flex
        max_w: 1
        children:
          - {type: leaf, id: a, words: [20]}
```

**Current.** The nested `inner` is 1 px wide and its content `a` is 20 px wide. The outer `row`
reserves 20 px. The report correctly identifies 19 px of horizontal child overflow on `inner`.

**Expected if aligned with Chrome.** The outer row should reserve 1 px. Content should remain
20 px wide and the nested box should still report its 19 px overflow.

**Wider caps.** With `max_w: 10`, ODL reserves twice the width of the inner box. Once
the cap reaches the 20 px content width, the two engines agree.

| `inner.max_w` | Current `row.w` | Chrome `row.w` | `inner.w` in both | ODL overflow on `inner` |
|---:|---:|---:|---:|---:|
| 1 | 20 | 1 | 1 | 19 px |
| 10 | 20 | 10 | 10 | 10 px |
| 20 | 20 | 20 | 20 | None |
| 30 | 20 | 20 | 20 | None |

**Controls.** With `wrap: false` and automatic inner width, ODL gives the row widths of
1, 10, 20 and 20 px for the four caps above. Setting `w` on `inner` equal to its cap gives
both boxes widths of 1, 10, 20 and 30 px with wrapping either on or off. In all three
controls, the overflow amounts match the table.

**Where to look.** Trace automatic width propagation from the nested box through the native
wrapping row. Compare the size requested by the [adapter](../src/odl_layout/geometry_engine.py)
with the size after applying `max_w`. Check whether the same path explains
[the declared-width case](#wrapping-row-reserves-the-declared-child-width).

**Acceptance criteria**

- [ ] For each `inner.max_w` of 1, 10, 20 and 30 px, first omit `w`, then set `inner.w` to
      that same cap. Repeat with `row.wrap` enabled and disabled. Record row width, inner
      width and overflow for all 16 combinations.
- [ ] Identify whether the two wrapping-row cases share a cause. Record the component responsible
      for each and the decision on whether to change its behavior.
- [ ] If corrected, match all four Chrome row widths when wrapping is enabled and the inner
      width is automatic. Preserve the listed inner widths and overflow amounts.
      Keep `a.w = 20` throughout, with no overflow reported on `row`.

## Regression and compatibility checks

- [ ] Before shipping a change that moves existing widgets, follow the
      [behavior selection proposal](css-recommendations.md#selecting-layout-behavior). The current
      API does not support selecting a behavior version.
- [ ] Add a focused regression for the triggering input and a control where the constraint does
      not apply. Check whole-pixel output and unrounded edges separately.
- [ ] Render [dashboard.yaml](examples/dashboard.yaml) at [400 × 300](screenshots/dashboard_400x300.png),
      [800 × 480](screenshots/dashboard_800x480.png) and [1200 × 1600](screenshots/dashboard_1200x1600.png).
      Compare with the [fresh pre-change baseline](#capture-the-dashboard-baseline). Require no new clipping, no
      unexplained frame changes and no lost diagnostics for genuine overflow. Record each
      intended change following the [preview and migration checks](css-recommendations.md#regression-checks).
- [ ] The [reference suite](../tests/unit/test_geometry_references.py) asserts the current
      differences. A fix will initially fail that check. When all edges match Chrome within
      0.05 px, move the case to the matching set by removing `difference` and `ours` in the
      [fixture](../tests/fixtures/chromium.json). For a partial fix, update the remaining
      difference and measured edges. Preserve separate expectations for any supported legacy behavior.

### Capture the dashboard baseline

**Use fresh pre-change PNGs and JSON reports as the pass/fail baseline.** The linked screenshots
are visual references only. They already differ from fresh renders at `d2bfeaa`.

Run the block below from the repository root after the [initial setup](#reproduce-an-issue).
Use the locked `odl-renderer 0.5.13` with its bundled `ppb.ttf` for text and
`materialdesignicons-webfont.ttf` for icons. Keep the same environment, fonts and dashboard
payload for both runs.

The [screenshot generator](../scripts/generate_screenshots.py) adds a 1 px black border on
each side. A 400 × 300 canvas produces a 402 × 302 PNG. The JSON coordinates refer to the
original canvas. The dashboard uses the container API, so the script calls
[`layout_report()`](../src/odl_layout/__init__.py) to capture diagnostics. It assigns IDs by
position in the payload, including list items, so each placed node has a frame. These IDs
exist only in memory. The YAML file stays unchanged.

```bash
capture_dashboard() {
    uv run --no-sync python - "$1" <<'PYTHON'
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path

import yaml
from odl_layout import layout_report
from scripts.generate_screenshots import DASHBOARD_PATH, render

def identify(nodes, ids, path="root"):
    for index, node in enumerate(nodes):
        node["id"] = f"{path}.{index}"
        ids.append(node["id"])
        for key in ("children", "items"):
            identify(node.get(key, []), ids, f"{node['id']}.{key}")

output = Path(sys.argv[1])
output.mkdir()
for width, height in [(400, 300), (800, 480), (1200, 1600)]:
    name = f"dashboard_{width}x{height}"
    payload = yaml.safe_load(DASHBOARD_PATH.read_text(encoding="utf-8"))
    image = asyncio.run(render(payload, (width, height)))
    image.save(output / f"{name}.png")

    ids = []
    identify(payload, ids)
    report = layout_report(payload, width, height)
    data = asdict(report)
    del data["elements"]
    data["without_frame"] = [key for key in ids if key not in report.boxes]
    (output / f"{name}.json").write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
PYTHON
}

dashboard_dir=$(mktemp -d) && capture_dashboard "$dashboard_dir/before"
printf 'Dashboard results: %s\n' "$dashboard_dir"
```

### Compare results

After the change, run these commands in the same shell. Each directory should contain
three PNGs and three JSON files. The diff prints only changed reports. Exit status 1
means the reports differ and need review.

```bash
capture_dashboard "$dashboard_dir/after" &&
    diff -ru -x '*.png' "$dashboard_dir/before" "$dashboard_dir/after"
```

For each size, review the corresponding images side by side and check the JSON differences.

| Evidence | What to check |
|---|---|
| PNGs | Look for new clipping, overlap or missing content. |
| `boxes` | Review changed `x`, `y`, `w` and `h` values, plus added or removed IDs. For example, `root.0.children.1` is the second child of the first top-level node. |
| `overflows` | Compare `needed` with `available` for each container. |
| `frame_overflows` | Match by node ID, code and axis. Confirm that a removed warning corresponds to content that now fits. Check `required` against `available`. |
| `dropped` | Account for changes to the IDs the engine explicitly reports as dropped. |
| `without_frame` | Compare IDs absent from `boxes`. At 400 × 300, the list hides items that do not appear in `dropped`. Check the visible items and overflow counter against the baseline. |

Investigate every unexplained difference. A clean dashboard comparison covers the container
API. Also run the affected `resolve_layout()` examples and compare their raw edges and
overflow reports against the issue-specific acceptance criteria.

```bash
uv run --no-sync pytest -q tests/unit/test_geometry.py tests/unit/test_geometry_references.py
```

The locked renderer skips tests that require exact text measurement. To include them, run
the same command with the [temporary renderer](#long-words-leave-an-extra-line) still installed.

```bash
PYTHONPATH="$renderer_dir" uv run --no-sync pytest -q tests/unit/test_geometry.py tests/unit/test_geometry_references.py
```

Aspect ratio priority and pixel rounding are also intentional design choices. Keep them
separate from the open issues above.

### Clean up

After saving any evidence you need, remove the `case.yaml`, `inspect_layout.py` and `inspect_fallback.py`
files you created for this check. Keep any files that predated the check. Review the
paths printed by `printf '%s\n' "$renderer_dir" "$dashboard_dir"` and delete only the temporary
directories created in this session. The renderer installation requires no project uninstall.

[Return to the table of contents](#table-of-contents) · [Layout guide](layout-guide.md)
