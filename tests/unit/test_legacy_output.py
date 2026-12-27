"""``layout()`` and ``layout_report()`` return what 0.1.2 returned for payloads without ``exact_layout``.

Text widths depend on the layout engine that Pillow uses: Raqm where the system has FriBidi, otherwise
its basic one. The fixture holds the output for both, and the test compares with the one in use.

``python -m tests.unit.test_legacy_output`` writes both, from the odl-layout it is run with. The stored
output comes from the released 0.1.2. Replace it only for an intended change.
"""

import dataclasses
import json
import multiprocessing
import sys
from pathlib import Path

import pytest
import yaml
from PIL import ImageFont, features

from odl_layout import layout, layout_report

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPECTED = FIXTURES / "legacy_output.json"
DASHBOARD = Path(__file__).parents[2] / "docs" / "examples" / "dashboard.yaml"
SIZES = [(296, 128), (400, 300), (800, 480), (1200, 1600)]


def pillow_layout_engine():
    return "raqm" if features.check("raqm") and features.check("fribidi") else "basic"


def payloads():
    cases = yaml.safe_load((FIXTURES / "legacy_payloads.yaml").read_text(encoding="utf-8"))
    return {**cases, "dashboard": yaml.safe_load(DASHBOARD.read_text(encoding="utf-8"))}


def output(payload, width, height):
    report = dataclasses.asdict(layout_report(payload, width, height))
    report.pop("frame_overflows", None)  # newer than 0.1.2
    # Through JSON, so that tuples compare equal to the stored lists.
    return json.loads(json.dumps(report))


@pytest.mark.parametrize("name", sorted(payloads()))
@pytest.mark.parametrize(("width", "height"), SIZES)
def test_output_is_unchanged(name, width, height, monkeypatch):
    monkeypatch.setattr("odl_layout.text.TextMeasurer.fit", lambda *args, **kwargs: pytest.fail("used exact_layout"))
    payload = payloads()[name]
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))[pillow_layout_engine()][f"{name} {width}x{height}"]
    assert output(payload, width, height) == expected
    assert json.loads(json.dumps(layout(payload, width, height))) == expected["elements"]


def record(engine):
    if engine == "basic":
        # What Pillow sets when it finds no FriBidi. New fonts then use the basic engine.
        ImageFont.core.HAVE_RAQM = False
    return {f"{name} {w}x{h}": output(payload, w, h) for name, payload in payloads().items() for w, h in SIZES}


if __name__ == "__main__":
    if pillow_layout_engine() != "raqm":
        sys.exit("Writing the output for both layout engines needs FriBidi")
    # Loaded fonts keep their engine, so each one gets a process of its own.
    with multiprocessing.get_context("spawn").Pool(maxtasksperchild=1) as pool:
        results = {engine: pool.apply(record, [engine]) for engine in ("basic", "raqm")}
    EXPECTED.write_text(json.dumps(results, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
