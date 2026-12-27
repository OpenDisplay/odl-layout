"""Lay out the reference cases in Chrome and store the frames, for the tests of ``resolve_layout()``.

``python scripts/generate_references.py [cases.json]`` adds ``frames`` to every case in the file, which is
``tests/fixtures/chromium.json`` by default. Only developers need Chrome. The tests just read the numbers.

Chrome needs a flag for masonry, which CSS calls grid lanes. Cases with an ``aspect_ratio`` cannot be compared,
because in CSS it does not take precedence over filling.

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
_DISPLAYS = {"flex": "flex", "grid": "grid", "masonry": "grid-lanes"}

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
        f"{_element(case['tree'])}</div>"
        for case in cases
    )
    page = (
        f"<!DOCTYPE html><meta charset=utf-8><style>*{{box-sizing:border-box;font-size:0;line-height:0}}</style>{areas}"
    )
    with tempfile.TemporaryDirectory() as directory:
        document = Path(directory, "cases.html")
        document.write_text(f"{page}<script>{_SCRIPT}</script>", encoding="utf-8")
        command = [chrome, "--headless", "--disable-gpu", "--enable-blink-features=CSSGridLanesLayout"]
        command += [f"--user-data-dir={directory}/profile", "--dump-dom"]
        output = subprocess.run([*command, document.as_uri()], capture_output=True, text=True, check=True).stdout
    body = re.search(r"<body>(.*)</body>", output, re.DOTALL)
    if body is None:
        sys.exit("Chrome returned no result")
    frames: list[dict[str, list[float]]] = json.loads(html.unescape(body[1]))
    return frames


def _element(node: dict[str, Any], parent: dict[str, Any] | None = None) -> str:
    styles = [f"{_NAMES[name]}:{_value(name, value)}" for name, value in node.items() if name in _NAMES]
    if parent is None:
        styles = ["width:100%", "height:100%", *styles]
    elif parent["display"] == "grid":
        columns = parent["columns"]
        span = min(node.get("span", 1), len(columns) if isinstance(columns, list) else columns)
        styles += [f"grid-column:span {span}", f"grid-row:span {node.get('row_span', 1)}"]
    if node["type"] == "box":
        styles += [f"display:{_DISPLAYS[node['display']]}", f"flex-wrap:{'wrap' if node.get('wrap') else 'nowrap'}"]
        styles += [f"grid-template-{name}:{_tracks(node[name])}" for name in ("columns", "rows") if name in node]
        styles.append("flow-tolerance:0")
        content = "".join(_element(child, node) for child in node["children"])
    else:
        content = "".join(
            f'<i style="display:inline-block;vertical-align:top;width:{width}px;height:20px"></i>'
            for width in node.get("words", [])
        )
    return f'<div id="{node["id"]}" style="{";".join(styles)}">{content}</div>'


def _tracks(tracks: int | list[str]) -> str:
    shares = tracks if isinstance(tracks, list) else ["1fr"] * tracks
    return " ".join(f"minmax(0,{share})" for share in shares)


def _value(name: str, value: Any) -> str:
    if isinstance(value, list):
        return " ".join(f"{side}px" for side in value)
    return f"{value}px" if isinstance(value, (int, float)) and name not in ("grow", "shrink") else str(value)


if __name__ == "__main__":
    main()
