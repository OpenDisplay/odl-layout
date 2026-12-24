# Lean Taffy engine specification

This is planned work for `odl-layout`. The current Python API is in the [README](README.md).
The opt-in `box` container adds automatic geometry for fixed-size displays. Existing
`row`, `column`, `stack`, `grid` and `list` payloads keep their defaults and output.
The [engine backlog](LAYOUT_BACKLOG.md) is outside the initial release.

## Engine work

- [ ] **Packaging.** Build the binding into this package and prove its wheels load on
      amd64 and aarch64. Verify that existing layouts keep their output.
- [x] **Measurement.** Use the shared `odl_renderer.measure_text()` API at the available
      width. Let the renderer handle wrapping, explicit breaks, spacing, baselines,
      line limits, truncation and existing color markup consistently with drawing.
      Opt into the new behavior for automatic layouts. Fit text using those metrics
      and report failure to fit at the readable minimum. Bound
      the text cache by bytes. Include the text, constraints, font identity, size and
      shaping settings in cache keys. Invalidate changed fonts. Test changing digits
      and long labels. Keep legacy rendering unchanged. See
      [Measuring and fitting text](README.md#measuring-and-fitting-text). It needs the
      `exact_layout` option, which no released `odl-renderer` has yet.
- [x] **Warnings.** Expose overflowing frames and known text overflow by stable node id.
      Include a diagnostic code and axis. Report available, required and excess
      pixels when measurable. Leave unknown measurements absent. Keep existing
      report types and legacy placement behavior compatible. `layout_report()` returns
      them as `frame_overflows`, see [What does not fit](README.md#what-does-not-fit).
      `resolve_layout()` uses the same codes and field names.
- [x] **Schema.** Define the [layout properties](#layout-properties) in YAML and generate
      JSON Schema. Test valid and invalid examples and check for stale generated output.
- [x] **Geometry.** Flexbox, Grid, Masonry and `aspect_ratio` are done, see
      [Automatic geometry](README.md#automatic-geometry) and the
      [known differences from CSS](#known-differences-from-css). Implement the
      [public API](#public-geometry-api), binding and layout properties below. Resolve
      nested frames before drawing. Return positions and
      sizes by stable id. Keep the style input separate from computed frames.
- [ ] **Verification.** Run compatibility, geometry, packaging and memory tests.
      Document the Python API and provide reusable examples for all three modes.

## Public geometry API

Add `resolve_layout(tree, width, height, *, measure)` to `odl-layout`. It computes geometry
without drawing or emitting ODL. Return rectangles keyed by stable node id, overflow
diagnostics, unplaced node ids and measurement warnings. Keep the input tree unchanged.

Return each placed node as an integer `Box(x, y, w, h)` in pixels from the request
root's top-left origin (0, 0). Include all ancestor offsets, padding and gaps. Right
and bottom edges are exclusive. Keep fractional coordinates through layout, then
round absolute edges once and subtract the rounded edges to get widths and heights.
Use the same rounded pixel for every shared edge. Test nested padded boxes and odd
widths for gaps, overlaps and drift.

For each unplaced id, omit the box and return a diagnostic with that id and a reason
code. Never invent a zero rectangle. Test unplaced nodes separately from overflow.

A placed child that overflows a `box` keeps its rectangle and remains visible. Report
overflow separately from unplaced ids. Never drop or clip a child solely for crossing
an automatic container boundary. Test both axes in all three modes. Report measurable
geometry. The callback can say how far the drawn pixels of a leaf reach, which then decides
its overflow.

Define a typed synchronous callback `measure(leaf, constraints) -> MeasuredSize`.
For each axis, supply the known size in pixels if determined and the available
space as a pixel limit, min-content or max-content. Distinguish zero from unknown.
Return finite, nonnegative width and height in pixels, allowing fractional values.
The last call for a leaf has its final frame as the available space. Report a larger result
as a measurement warning, an overflow with the code `content`.
Use only prepared data. Keep work bounded and exclude network, provider and Home Assistant
calls. The engine may repeat measurement under different constraints. The types are
defined in [`measure.py`](src/odl_layout/measure.py), and `TextMeasurer.measure()`
implements the callback for text.

Keep the signatures and results of `layout()` and `layout_report()` compatible. Share
geometry computation where applicable. Test that equivalent trees produce matching
frames and diagnostics and that existing payloads still produce identical ODL.

## Binding contract

`odl-layout` owns the public properties, measurement and diagnostics. It builds a fresh
tree for each render. A private `GeometryEngine` adapter calls one operation in
the private extension module with a styled tree, available width and height, and a
measurement callback. The result contains each node’s position and size. Keep Taffy types
and raw CSS private. The caller provides measured leaves. The binding does no data fetching or drawing.

## Layout properties

Keep reusable property definitions in YAML in the package, in
[`src/odl_layout/schema/layout.yml`](src/odl_layout/schema/layout.yml). Define types, allowed values,
units, ranges, defaults, required fields, applicable modes and container or child roles.
Use the same definitions for Python validation and generated JSON Schema for external
tools. Version the layout schema independently of the Python package. Declare its
version once in YAML and carry it into the generated schema. Keep dashboard and
editor policies in consumers.

Ship both the YAML definitions and generated JSON Schema as package resources in
the wheel. The [README](README.md#layout-schema) describes how consumers read them offline. In CI, regenerate
the schema and reject stale output. Install the wheel in a clean environment outside
the source checkout. Verify both resources are readable
and match the source definitions and schema version.

Test defaults, invalid combinations and unknown fields against both validation paths.

| Mode | Initial support |
|---|---|
| Flexbox | Row or column, normal wrapping, grow, shrink, alignment and distribution |
| Grid | Equal or fractional tracks, automatic placement and numeric spans |
| Masonry | Vertical equal columns, automatic placement and zero tolerance |

Use `display: flex`, `display: grid` or `display: masonry` on a `box`. Start with
a row and no wrapping in Flexbox. Keep dense packing off. Enable Taffy’s `grid_lanes`
for Masonry. Test variable-height children, equal-height ties and repeat placement
without history. On a fixed display, report items extending beyond the available area.

Support fixed, percentage and automatic sizes, minimum and maximum constraints, aspect
ratio, padding and gaps. Default gaps to zero. A row or column gap overrides the shared
gap on that axis. Reject unsupported properties and arithmetic in dimensions with a
field-specific error. Do not evaluate templates.

Size every fractional track as `minmax(0, Nfr)`, so it keeps its share whatever its content
and wide content overflows and is reported. A count is the same as that many `1fr` tracks.
Sizes include padding. Resolve percentages against the inner size of the parent in Flexbox, the
grid area in Grid, and the column width and inner height of the parent in Masonry. For a
top-level `box`, use the width and height passed to `resolve_layout()`, which an automatic
size also fills. Limit a `span` wider than the Grid to its number of columns.

An aspect ratio takes precedence over filling. When one size is set, derive the other. When both are
automatic, use the side that would fill, or the width if both or neither would. A top-level `box`
with `aspect_ratio: 2` in 400 × 400 px is therefore 400 × 200 px. In Flexbox, `grow` and `shrink` set
the size along the direction, and the other one follows unless it is set. So the same child in a row
of that size starts at 800 × 400 px and shrinks to 400 × 200 px. A box that wraps cannot stretch such
a child, because the height of the lines is not known beforehand. The width is used there. A limit on
one side also limits the other. The descriptions in `layout.yml` state each rule in full.

For three equal columns in 400 px with two 8 px gaps, each column gets 128 px.
The following fragment describes the layout options on a `box`.

```yaml
display: grid
columns: [1fr, 1fr, 1fr]
gap: 8
```

## Known differences from CSS

The adapter around Taffy 0.17.0 (`rust/tree.rs`) fits the width of boxes to the available
space, applies the limits of growing boxes after their content size, lets columns wrap at the
height they got and keeps a height that follows the content independent of the space. These differences from Chrome 148 remain. Each has a case with a `difference`
in `tests/fixtures/chromium.json`, except where noted, and a test that notices when it changes.

- **Weights below 1:** when the `grow` weights add up to less than 1, they share the space that is
  left beside the set sizes of the other children, even if a minimum makes one of those larger.
- **Limits inside a wrapping row:** its smallest width ignores the `max_w` of its children, and its
  normal automatic width can do so too, so the row can be wider than needed.
- **Wrapping columns:** their automatic width can differ by about the width of a word.
- **Words wider than a column:** a text is measured at the width of the column before its longest
  word widens it. Its frame can then be some lines higher than needed. With a word wider than the
  `max_w` of the text itself, it can also be a line too low, without a case.
- **Row spans over automatic rows:** a tall child makes all rows it covers higher by the same amount.
  Chrome can leave more of it to rows without other children.
- **Percentage heights:** one that acts as `auto` is also stretched like `auto`. CSS does not
  stretch it. Nested boxes with percentage heights whose own height follows from their content can
  differ too, without a case.
- **Percentage minimum:** a box with a percentage as `min_w` or `min_h` can get smaller than its
  padding, which is reported as overflow. `tests/unit/test_geometry.py` covers this.
- **Aspect ratio:** it takes precedence over filling, which CSS does not do. Chrome is no reference
  for it, so `tests/unit/test_geometry.py` checks the rules above.

## Packaging

Ship the Python code and the Rust binding as one package, `odl-layout`, with one version.

- Replace Hatchling with Maturin and wrap Taffy with PyO3 as a private extension module.
  Keep the existing Python source, tests and public API. Add `Cargo.toml` and `Cargo.lock`.
- Keep the Release Please setup, `test.yml` and `release.yml`. Extend the workflows to
  build and test the wheels. Publish approved, tested artifacts through PyPI trusted
  publishing without rebuilding them. A candidate needs every wheel and the source
  distribution. See [Releasing](README.md#releasing).
- Test wheel installation and import without Rust on Linux amd64 and aarch64 with
  both glibc and musl, plus Windows x64 and Apple Silicon macOS for development.
  Use the stable ABI where supported.
- **Platforms without a wheel:** publish a source distribution. Installing it needs Rust.
  There is no Python-only build and no approximate fallback. Without Rust the installation
  fails at once. It never downloads a toolchain.
- **Third-party notices:** pin the Rust version. List the parts of its standard library and
  the unwinder in the musl wheels. The wheel tests compare each wheel with the notices.
- **One binary:** a wheel contains no library besides the module. On musl the module links
  LLVM's libunwind statically instead of using GCC's library. A panic must always arrive
  as a Python exception. Never use `panic = "abort"`, which would end Home Assistant.

## Testing

- **Compatibility:** compare legacy geometry, ODL element lists, image dimensions and
  decoded pixels exactly against approved platform fixtures. Ignore PNG compression
  and metadata. Review and approve intentional changes before updating fixtures.
  Keep new automatic layouts separate from legacy cases.
- **Reference:** a script renders equivalent HTML in Chrome and stores the box coordinates as
  JSON. Normal test runs compare numbers and need no browser. Chrome is a developer tool only
  and never draws anything a display shows. This is
  [`scripts/generate_references.py`](scripts/generate_references.py), with the cases in
  `tests/fixtures/chromium.json`. It also covers Masonry, for which Chrome 148 needs a flag.
- **Properties:** record the seed and failing tree. Check shared edges in gapless tilings,
  non-overlap for automatic Grid and Masonry placement and exact repeatability.
- **Lean layouts:** test normal wrapping, Grid spans and odd widths, Masonry packing,
  constrained text, overhang and missing Inklets. Compare geometry before rounding
  with reference cases to within 0.5 px. Check rounding on shared edges.
- **Memory:** measure the increase in resident memory with the binding loaded and
  the text cache full. Keep additional layout memory below 32 MB. Exercise eviction
  and changing labels until memory plateaus.
- **Upgrades:** pin Taffy and require all reference fixtures to pass before upgrading.
  Test Masonry against independent expected coordinates, including odd widths.

## Prototype benchmarks

These historical measurements describe a prototype. They do not establish release
performance. Repeat them with the packaged build. Record hardware, versions and inputs.

| Case | PC, measured |
|---|---|
| Layout: nested grid, 14 boxes with text | 1.2 ms |
| Layout: 400 text cells, empty text cache | 37 ms |
| Layout: 400 text cells, filled text cache | 22 ms |
| Layout: 400 cells without text | 0.24 ms |

On the PC the binding added about 2 MB for 400 boxes and 3.5 MB
for 5,000, and did not grow over 5,000 repeated layouts.

Text measuring dominates layout, so the cache comes before any engine tuning. Today's engine
also slows sharply with depth, from 1.3 ms at 5 nested containers to 23 ms at 14, so the
benchmarks need a deep-nesting case.

## Why Taffy

Taffy implements Flexbox and Grid. Its optional Grid Lanes algorithm supplies Masonry.
The prototype used a custom binding because Stretchable conflicted with the tested
Home Assistant environment.

A throwaway binding over Taffy 0.17.0 matched Chrome 148 within 0.05 px on all five test
layouts. They covered nested grid and flex, row and column spans, `fr`, `minmax()`,
`auto-fill`, `fit-content()`, wrapping, auto margins and measured text. Masonry has
its own reference tests now.

| | Stretchable 1.1.8 | Taffy 0.17.0, own binding | `odl-layout` today |
|---|---|---|---|
| Installs in HA 2026.7 | No (`attrs<26` vs HA 26.1.0) | Untested, no Python dependencies | Yes |
| Taffy version | 0.7.7, pinned | 0.17.0 (16 December 2026) | None |
| Match with Chrome | 3 of 4 layouts | 5 of 5 layouts | Not CSS |
| Named grid areas and lines | No | Yes | No |
| Nested grid, 14 boxes | 18.1 ms | 1.2 ms | Not run |
| 400 text cells | 550 ms | 37 ms (22 ms with a text cache) | 86 ms |

Times are medians on one x86-64 PC and include building the tree.

Stretchable placed a footer with `grid-column: 1 / span 2` in columns 2–3 when a sidebar spanned
the rows beside it. Taffy 0.17.0 places it correctly.

The alternatives were rejected:

- **Fix Stretchable upstream.** It would need a jump from Taffy 0.7.7 to 0.17.0 and a looser
  `attrs` pin, on someone else's schedule. Much of its cost is also in its Python style
  objects: building 400 cells took 225 ms before any layout ran.
- **Write a CSS subset in Python.** Content-sized tracks under spanning items are the hard part
  and would be left out.
- **Extend today's engine.** It doesn't follow CSS rules. It stays for existing layouts.

Taffy is widely used in Rust (28 million downloads, 370 dependent packages; Servo, Bevy and Zed
among them) and hardly at all from Python, so the binding would be ours to maintain.

## Sources

- [Taffy changelog](https://github.com/DioxusLabs/taffy/blob/main/CHANGELOG.md) and
  [crate page](https://crates.io/crates/taffy)
- [Stretchable repository](https://github.com/mortencombat/stretchable) and
  [PyPI page](https://pypi.org/p/stretchable)
- Source of Home Assistant 2026.7, `odl-layout` 0.1.2, `odl-renderer` 0.5.19 and Studio 0.3.0

## Attribution

Adapted from OpenDisplay Studio planning documents under the [MIT license](licenses/Studio-MIT.txt).
