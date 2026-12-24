"""The installed package has every resource from the source tree.

Development installs read the source tree, so this mainly protects the wheel job in ``test.yml``,
which runs it against an installed wheel.
"""

from __future__ import annotations

from importlib import metadata, resources
from pathlib import Path

import odl_layout

SOURCE = Path(__file__).parents[2] / "src" / "odl_layout"
NOT_RESOURCES = {".py", ".pyc", ".so", ".pyd"}


def test_non_python_files_are_installed() -> None:
    expected = [path for path in SOURCE.rglob("*") if path.is_file() and path.suffix not in NOT_RESOURCES]
    assert expected, "the native type stub at least must exist"

    installed = resources.files(odl_layout)
    for path in expected:
        relative = path.relative_to(SOURCE)
        assert installed.joinpath(*relative.parts).read_bytes() == path.read_bytes(), relative


def test_versions_match() -> None:
    assert metadata.version("odl-layout") == odl_layout.__version__
