"""Lay out the reference cases in Chrome and store the frames, for the tests of ``resolve_layout()``.

``python scripts/generate_references.py [cases.json]`` adds ``frames`` to every case in the file, which is
``tests/fixtures/chromium.json`` by default. Only developers need Chrome. The tests just read the numbers.

A leaf has ``words``, the widths of inline blocks that are 20 pixels high and wrap like the words of a text.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

CASES = Path(__file__).parent.parent / "tests/fixtures/chromium.json"

_LENGTHS = {"w": "width", "h": "height", "min_w": "min-width", "min_h": "min-height"} | {
    "max_w": "max-width",
    "max_h": "max-height",
}
_NAMES = _LENGTHS | {
    "justify": "justify-content",
    "align": "align-items",
    "align_self": "align-self",
    "gap": "gap",
    "row_gap": "row-gap",
    "column_gap": "column-gap",
    "padding": "padding",
    "direction": "flex-direction",
    "grow": "flex-grow",
    "shrink": "flex-shrink",
}

_SCRIPT = """
const cases = [...document.querySelectorAll("[data-case]")].map((area) => {
  const origin = area.getBoundingClientRect();
  return Object.fromEntries([...area.querySelectorAll("[id]")].map((node) => {
    const frame = node.getBoundingClientRect();
    const edges = [frame.left - origin.left, frame.top - origin.top,
                   frame.right - origin.left, frame.bottom - origin.top];
    return [node.id, edges.map((edge) => Math.round(edge * 1000) / 1000)];
  }));
});
document.body.textContent = JSON.stringify(cases);
"""


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else CASES
    cases = json.loads(path.read_text(encoding="utf-8"))
    for case, frames in zip(cases, frames_in_chrome(cases), strict=True):
        case["frames"] = frames
    lines = ",\n".join(json.dumps(case) for case in cases)
    path.write_text(f"[\n{lines}\n]\n", encoding="utf-8")


def frames_in_chrome(cases: list[dict[str, Any]]) -> list[dict[str, list[float]]]:
    """Return the left, top, right and bottom edge of every node for each case."""
    chrome = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        sys.exit("Chrome was not found. Set CHROME to its path")
    areas = "".join(
        f'<div data-case style="position:relative;width:{case["width"]}px;height:{case["height"]}px">'
        f"{_element(case['tree'], is_root=True)}</div>"
        for case in cases
    )
    page = (
        f"<!DOCTYPE html><meta charset=utf-8><style>*{{box-sizing:border-box;font-size:0;line-height:0}}</style>{areas}"
    )
    with tempfile.TemporaryDirectory() as directory:
        document = Path(directory, "cases.html")
        document.write_text(f"{page}<script>{_SCRIPT}</script>", encoding="utf-8")
        command = [chrome, "--headless", "--disable-gpu", f"--user-data-dir={directory}/profile", "--dump-dom"]
        output = subprocess.run([*command, document.as_uri()], capture_output=True, text=True, check=True).stdout
    body = re.search(r"<body>(.*)</body>", output, re.DOTALL)
    if body is None:
        sys.exit("Chrome returned no result")
    frames: list[dict[str, list[float]]] = json.loads(html.unescape(body[1]))
    return frames


def _element(node: dict[str, Any], *, is_root: bool = False) -> str:
    styles = [f"{_NAMES[name]}:{_value(name, value)}" for name, value in node.items() if name in _NAMES]
    if is_root:
        styles = ["width:100%", "height:100%", *styles]
    if node["type"] == "box":
        styles += ["display:flex", f"flex-wrap:{'wrap' if node.get('wrap') else 'nowrap'}"]
        content = "".join(_element(child) for child in node["children"])
    else:
        content = "".join(
            f'<i style="display:inline-block;vertical-align:top;width:{width}px;height:20px"></i>'
            for width in node.get("words", [])
        )
    return f'<div id="{node["id"]}" style="{";".join(styles)}">{content}</div>'


def _value(name: str, value: Any) -> str:
    if isinstance(value, list):
        return " ".join(f"{side}px" for side in value)
    return f"{value}px" if isinstance(value, (int, float)) and name not in ("grow", "shrink") else str(value)


if __name__ == "__main__":
    main()
