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
import zipfile
from importlib import metadata
from pathlib import Path

import odl_layout
from odl_layout import _native

# First bytes of libraries and programs: ELF, Mach-O (one or several architectures), Windows.
BINARY_FORMATS = (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"MZ")


def read_native_module(wheel: Path) -> bytes:
    """The compiled module in the wheel. Stop if there is any other binary, wherever it is."""
    with zipfile.ZipFile(wheel) as archive:
        binaries = {
            name: data for name in archive.namelist() if (data := archive.read(name)).startswith(BINARY_FORMATS)
        }
    modules = [name for name in binaries if re.fullmatch(r"odl_layout/_native\.(abi3\.so|pyd)", name)]
    if len(binaries) != 1 or len(modules) != 1:
        sys.exit(f"The wheel must contain _native as its only binary, but it contains {sorted(binaries)}")
    return binaries[modules[0]]


def check_notices(notices: str, native: bytes) -> None:
    """Stop if the wheel contains another standard library than its notices say.

    Paths in panic messages of the standard library carry the commit of the Rust release.
    """
    listed = re.search(r"^Rust standard library \S+ \(commit ([0-9a-f]{40})\)$", notices, re.MULTILINE)
    compiled = {commit.decode() for commit in re.findall(rb"/rustc/([0-9a-f]{40})", native)}
    if not listed or compiled != {listed[1]}:
        sys.exit(
            f"The wheel was compiled with Rust commit {sorted(compiled)}, but THIRD_PARTY_NOTICES.txt lists "
            f"{listed and listed[1]}. Build it with the version in rust-toolchain.toml"
        )


def check_panics() -> None:
    """Stop if a panic is not an exception. Without a working unwinder it ends this process instead."""
    for _ in range(50):
        try:
            _native.cause_panic()
        except BaseException as error:  # PyO3's PanicException is not an Exception on purpose.
            if type(error).__name__ != "PanicException":
                raise
        else:
            sys.exit("A panic did not raise an exception")


def main() -> None:
    wheel, record = Path(sys.argv[1]), Path(sys.argv[2])

    for tool in ("cargo", "rustc"):
        if shutil.which(tool):
            sys.exit(f"{tool} is on PATH, so this environment does not prove the wheel works without Rust")

    distribution = metadata.distribution("odl-layout")
    origin = distribution.read_text("direct_url.json") or "{}"
    if not json.loads(origin).get("url", "").endswith(wheel.name):
        sys.exit(f"odl-layout was not installed from {wheel.name}")

    notices = distribution.read_text("licenses/THIRD_PARTY_NOTICES.txt") or ""
    check_notices(notices, read_native_module(wheel))
    check_panics()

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
