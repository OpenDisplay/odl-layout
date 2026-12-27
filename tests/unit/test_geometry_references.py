"""``resolve_layout()`` against the frames that Chrome computed, see ``scripts/generate_references.py``."""

import json
from pathlib import Path

import pytest

from odl_layout import ContentSize, MeasuredSize, geometry_engine, resolve_layout

CASES = json.loads(Path(__file__).parent.parent.joinpath("fixtures/chromium.json").read_text(encoding="utf-8"))
SAME = [case for case in CASES if "difference" not in case]
DIFFERENT = [case for case in CASES if "difference" in case]


def name(case):
    return case["name"]


def words(leaf, constraints):
    """The size of blocks 20 pixels high that wrap like words, in a frame as wide as CSS makes it."""
    widths = leaf["words"]
    longest = max(widths, default=0)
    width = constraints.available_width if constraints.width is None else constraints.width
    if width is ContentSize.MIN_CONTENT:
        width = longest
    elif width is ContentSize.MAX_CONTENT:
        width = sum(widths)
    lines, used = 0, None
    for word in widths:
        if used is None or used + word > width + 0.02:  # 32-bit numbers
            lines, used = lines + 1, 0
        used += word
    return MeasuredSize(min(sum(widths), max(width, longest)), 20 * lines)


@pytest.fixture
def unrounded(monkeypatch):
    """Lay out a case and return its edges before they are rounded."""
    frames = []
    compute = geometry_engine.GeometryEngine.compute

    def spy(self, width, height):
        frames.extend(compute(self, width, height))
        return frames

    monkeypatch.setattr(geometry_engine.GeometryEngine, "compute", spy)

    def lay_out(case):
        boxes = resolve_layout(case["tree"], case["width"], case["height"], measure=words).boxes
        return {node_id: list(frame.edges) for node_id, frame in zip(boxes, frames, strict=True)}

    return lay_out


@pytest.mark.parametrize("case", SAME, ids=name)
def test_frames_match_chrome(case, unrounded):
    frames = unrounded(case)
    assert frames.keys() == case["frames"].keys()
    for node_id, edges in case["frames"].items():
        assert frames[node_id] == pytest.approx(edges, abs=0.05), node_id


@pytest.mark.parametrize("case", DIFFERENT, ids=name)
def test_known_differences_from_chrome_stay_as_documented(case, unrounded):
    # LAYOUT.md lists them. If one disappears, move its case to the others.
    frames = unrounded(case)
    assert frames != {node_id: pytest.approx(edges, abs=0.05) for node_id, edges in case["frames"].items()}
    assert frames == {node_id: pytest.approx(edges, abs=0.05) for node_id, edges in case["ours"].items()}
