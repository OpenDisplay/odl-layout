"""Maturin's build backend, except that it never downloads Rust.

pip and uv use this to build odl-layout from source, for example on a platform without a wheel.
Without Rust, Maturin itself would download a complete toolchain and compile, which takes very long
on a small machine. This stops at once instead and says what is missing.
"""

from __future__ import annotations

import shutil
import sys
from typing import Any

import maturin
from maturin import (  # noqa: F401  (hooks used as they are)
    build_editable,
    build_sdist,
    build_wheel,
    prepare_metadata_for_build_editable,
    prepare_metadata_for_build_wheel,
)


def _require_rust() -> None:
    if not shutil.which("cargo"):
        sys.exit(
            "odl-layout has to be built from source here, probably because it has no prebuilt wheel for this "
            "platform or Python version. That needs Rust, and cargo is not on PATH. "
            "See https://github.com/OpenDisplay/odl-layout#from-source"
        )


# Build tools call these hooks first, before the ones that build something.
def get_requires_for_build_wheel(config_settings: dict[str, Any] | None = None) -> list[str]:
    _require_rust()
    return maturin.get_requires_for_build_wheel(config_settings)


def get_requires_for_build_editable(config_settings: dict[str, Any] | None = None) -> list[str]:
    _require_rust()
    return maturin.get_requires_for_build_editable(config_settings)


def get_requires_for_build_sdist(config_settings: dict[str, Any] | None = None) -> list[str]:
    _require_rust()
    return maturin.get_requires_for_build_sdist(config_settings)
