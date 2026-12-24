"""``layout()`` and ``layout_report()`` return what 0.1.2 returned for payloads without ``exact_layout``.

``python -m tests.unit.test_legacy_output`` writes the fixture. Do that only for an intended change.
"""

import dataclasses
import json
from pathlib import Path

import pytest
import yaml

from odl_layout import layout, layout_report, text

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPECTED = FIXTURES / "legacy_output.json"
DASHBOARD = Path(__file__).parents[2] / "docs" / "examples" / "dashboard.yaml"
SIZES = [(296, 128), (400, 300), (800, 480), (1200, 1600)]


def payloads():
    cases = yaml.safe_load((FIXTURES / "legacy_payloads.yaml").read_text(encoding="utf-8"))
    return {**cases, "dashboard": yaml.safe_load(DASHBOARD.read_text(encoding="utf-8"))}


def output(payload, width, height):
    report = layout_report(payload, width, height)
    # Through JSON, so that tuples compare equal to the stored lists.
    return json.loads(json.dumps(dataclasses.asdict(report)))


@pytest.mark.parametrize("name", sorted(payloads()))
@pytest.mark.parametrize(("width", "height"), SIZES)
def test_output_is_unchanged(name, width, height, monkeypatch):
    monkeypatch.setattr(text.TextMeasurer, "fit", lambda *args, **kwargs: pytest.fail("used exact_layout"))
    payload = payloads()[name]
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))[f"{name} {width}x{height}"]
    assert output(payload, width, height) == expected
    assert json.loads(json.dumps(layout(payload, width, height))) == expected["elements"]


if __name__ == "__main__":
    results = {f"{name} {w}x{h}": output(payload, w, h) for name, payload in payloads().items() for w, h in SIZES}
    EXPECTED.write_text(json.dumps(results, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
