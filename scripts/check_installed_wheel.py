"""Check that a wheel installed from a file works without Rust, and record what was tested.

Run it with the Python of a clean environment, outside of any development install:
``python scripts/check_installed_wheel.py <wheel> <record.json>``.
"""

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

import odl_layout
from odl_layout import _native


def check_notices(notices: str, native: bytes, libraries: list[str]) -> None:
    """Stop if the wheel contains another standard library or other libraries than its notices say.

    Paths in panic messages of the standard library carry the commit of the Rust release.
    """
    listed = re.search(r"^Rust standard library \S+ \(commit ([0-9a-f]{40})\)$", notices, re.MULTILINE)
    compiled = {commit.decode() for commit in re.findall(rb"/rustc/([0-9a-f]{40})", native)}
    if not listed or compiled != {listed[1]}:
        sys.exit(
            f"The wheel was compiled with Rust commit {sorted(compiled)}, but THIRD_PARTY_NOTICES.txt lists "
            f"{listed and listed[1]}. Build it with the version in rust-toolchain.toml"
        )
    for library in libraries:
        if not library.startswith("libgcc_s"):
            sys.exit(f"The wheel contains {library}, which THIRD_PARTY_NOTICES.txt does not list")


def main() -> None:
    wheel, record = Path(sys.argv[1]), Path(sys.argv[2])

    for tool in ("cargo", "rustc"):
        if shutil.which(tool):
            sys.exit(f"{tool} is on PATH, so this environment does not prove the wheel works without Rust")

    distribution = metadata.distribution("odl-layout")
    origin = distribution.read_text("direct_url.json") or "{}"
    if not json.loads(origin).get("url", "").endswith(wheel.name):
        sys.exit(f"odl-layout was not installed from {wheel.name}")

    check_notices(
        distribution.read_text("licenses/THIRD_PARTY_NOTICES.txt") or "",
        Path(_native.__file__).read_bytes(),
        [file.name for file in distribution.files or [] if file.parts[0] == "odl_layout.libs"],
    )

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
