"""Maturin's build backend, except that it never downloads Rust.

pip and uv use this to build odl-layout from source, for example on a platform without a wheel.
Without Rust, Maturin itself would download a complete toolchain and compile, which takes very long
on a small machine. This stops at once instead and says what is missing.
"""

import shutil
import sys

from maturin import (  # noqa: F401  (the hooks that build tools call)
    build_editable,
    build_sdist,
    build_wheel,
    get_requires_for_build_editable,
    get_requires_for_build_sdist,
    get_requires_for_build_wheel,
    prepare_metadata_for_build_editable,
    prepare_metadata_for_build_wheel,
)

# Build tools import this module before they call any hook. They do not call every hook: without
# build isolation, pip skips the ones that ask for requirements.
if not shutil.which("cargo"):
    sys.exit(
        "odl-layout has to be built from source here, probably because it has no prebuilt wheel for this "
        "platform or Python version. That needs Rust, and cargo is not on PATH. "
        "See https://github.com/OpenDisplay/odl-layout#from-source"
    )
