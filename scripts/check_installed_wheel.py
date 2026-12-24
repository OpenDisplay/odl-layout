"""Check that a wheel installed from a file works without Rust, and record what was tested.

Run it with the Python of a clean environment, outside of any development install:
``python scripts/check_installed_wheel.py <wheel> <record.json>``.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

import odl_layout
from odl_layout import _native


def main() -> None:
    wheel, record = Path(sys.argv[1]), Path(sys.argv[2])

    for tool in ("cargo", "rustc"):
        if shutil.which(tool):
            sys.exit(f"{tool} is on PATH, so this environment does not prove the wheel works without Rust")

    origin = metadata.distribution("odl-layout").read_text("direct_url.json") or "{}"
    if not json.loads(origin).get("url", "").endswith(wheel.name):
        sys.exit(f"odl-layout was not installed from {wheel.name}")

    # Exercise the native module and the public API, with every dependency installed.
    rectangles = _native.place_in_columns(400, 3, 8, [50, 20, 30, 10], masonry=True)
    if rectangles[-1] != (136, 28, 128, 10):
        sys.exit(f"unexpected native geometry: {rectangles}")
    odl_layout.layout([{"type": "column", "children": [{"type": "text", "value": "Hello"}]}], 400, 300)

    result = {
        "wheel": wheel.name,
        "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "platform": sysconfig.get_platform(),
        "libc": "".join(platform.libc_ver()) or None,
    }
    record.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
