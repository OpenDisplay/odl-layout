"""The third-party notices describe what the pinned Rust version puts into a wheel."""

import importlib.util
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
COMMIT = "a" * 40
NOTICES = f"text\nRust standard library 1.2.3 (commit {COMMIT})\ntext\n"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_notices = _load("check_installed_wheel").check_notices
generate_notices = _load("generate_notices")


def test_notices_list_the_standard_library_of_the_pinned_toolchain():
    pinned = tomllib.loads((ROOT / "rust-toolchain.toml").read_text(encoding="utf-8"))["toolchain"]["channel"]
    notices = (ROOT / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")

    assert f"\nRust standard library {pinned} (commit " in notices
    # In every wheel for Linux and macOS, but missing from the COPYRIGHT-library.html of Rust 1.100.
    for crate in ("addr2line", "adler2", "gimli", "hashbrown", "memchr", "miniz_oxide", "object", "rustc-demangle"):
        assert any(
            line.startswith(f"{crate} ") and line.endswith("part of the Rust standard library")
            for line in notices.splitlines()
        ), crate


@pytest.mark.parametrize("separator", [b"/", b"\\"])
def test_a_wheel_with_the_listed_toolchain_passes(separator):
    native = b"\0/rustc/" + COMMIT.encode() + separator + b"library\0"

    check_notices(NOTICES, native, ["libgcc_s-0bf60adc.so.1"])


@pytest.mark.parametrize(
    ("notices", "native", "libraries", "message"),
    [
        (NOTICES, b"/rustc/" + b"b" * 40, [], "b" * 40),
        (NOTICES, b"/rustc/" + COMMIT.encode() + b" /rustc/" + b"b" * 40, [], "b" * 40),
        (NOTICES, b"no paths", [], COMMIT),
        ("", b"/rustc/" + COMMIT.encode(), [], "lists None"),
        (NOTICES, b"/rustc/" + COMMIT.encode(), ["libssl-1.so"], "libssl"),
    ],
)
def test_a_wheel_that_differs_from_its_notices_fails(notices, native, libraries, message):
    with pytest.raises(SystemExit, match=message):
        check_notices(notices, native, libraries)


def test_local_source_code_is_not_a_third_party_crate():
    tree = "std v0.0.0 (/rust/library/std)|MIT\nlibc v0.2.1|MIT/Apache-2.0\n\nlibc v0.2.1|MIT/Apache-2.0"

    assert generate_notices.parse_tree(tree) == {("libc", "0.2.1", "MIT OR Apache-2.0")}
