# Lean Taffy engine specification

This is planned work for `odl-layout`. The current Python API is in the [README](README.md).
The opt-in `box` container adds automatic geometry for fixed-size displays. Existing
`row`, `column`, `stack`, `grid` and `list` payloads keep their defaults and output.
The [engine backlog](LAYOUT_BACKLOG.md) is outside the initial release.

## Engine work

- [ ] **Packaging.** Build a small wheel and prove it loads on amd64 and aarch64.
      Verify that importing and using existing layouts works without the native module.
- [ ] **Measurement.** Use renderer metrics at the available width. Preserve explicit
      breaks, wrap plain text and report failure to fit at the readable minimum. Bound
      the text cache by bytes. Include the text, constraints, font identity, size and
      shaping settings in cache keys. Invalidate changed fonts. Test changing digits
      and long labels. Keep legacy rendering unchanged.
- [ ] **Warnings.** Expose overflowing frames and known text overflow by stable node id.
      Retain visible overhang. Report only measurable bounds, without claiming to
      detect every painted pixel.
- [ ] **Geometry.** Implement the [binding contract](#binding-contract) and layout
      properties below. Resolve nested frames before drawing. Return positions and
      sizes by stable id. Keep the style input separate from computed frames.
- [ ] **Verification.** Run compatibility, geometry, packaging and memory tests.
      Document the Python API and provide reusable examples for all three modes.

## Binding contract

`odl-layout` owns the public properties, measurement and diagnostics. It builds a fresh
tree for each render. A private `GeometryEngine` adapter calls one operation in
`odl-taffy` with a styled tree, available width and height, and a measurement callback.
The result contains each node’s position and size. Keep Taffy types and raw CSS private.
The caller provides measured leaves. The binding does no data fetching or drawing.

## Layout properties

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

For three equal columns in 400 px with two 8 px gaps, each column gets 128 px.
The following fragment describes the layout options on a `box`.

```yaml
display: grid
columns: [1fr, 1fr, 1fr]
gap: 8
```

## Packaging

Keep the Rust binding in the `odl-layout` repository and publish it as a separate Python
package named `odl-taffy`. This keeps `odl-layout` pure Python. Only `odl-taffy` adds compiled
code.

- **Platforms:** Home Assistant builds only for amd64 and aarch64, so ARMv7 is not required
  there. The build matrix of `epaper-dithering`, which already ships Rust to the same users,
  still covers it.
- **Wheels:** one stable-ABI wheel per platform, for glibc and musl Linux, macOS and Windows.
  Users never need Rust. The proof-of-concept library is 836 KB uncompressed.
- **If the wheel is missing:** `odl-taffy` is loaded only when a payload contains a `box`.
  Existing layouts keep working, and a `box` fails with a clear message. It never falls back to
  an approximation.

## Testing

- **Compatibility:** byte-identical element lists and PNGs for every existing example.
- **Reference:** a script renders equivalent HTML in Chrome and stores the box coordinates as
  JSON. Normal test runs compare numbers and need no browser. Chrome is a developer tool only
  and never draws anything a display shows.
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
`auto-fill`, `fit-content()`, wrapping, auto margins and measured text. Masonry still needs
its own reference tests.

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
