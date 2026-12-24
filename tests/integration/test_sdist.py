"""Installing from source without Rust, as on a platform that has no wheel."""

import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
UV = shutil.which("uv")

pytestmark = pytest.mark.skipif(UV is None or not shutil.which("cargo"), reason="needs uv and Rust to build the sdist")


@pytest.fixture(scope="module")
def sdist(tmp_path_factory):
    out = tmp_path_factory.mktemp("sdist")
    subprocess.run([UV, "build", "--sdist", "--out-dir", out, ROOT], check=True, capture_output=True)
    (path,) = out.glob("*.tar.gz")
    return path


def test_install_without_rust_fails_at_once_and_says_why(sdist, tmp_path):
    subprocess.run([UV, "venv", "--python", sys.executable, tmp_path / "venv"], check=True, capture_output=True)
    empty = tmp_path / "empty"
    empty.mkdir()
    result = subprocess.run(
        [UV, "pip", "install", "--no-deps", "--python", tmp_path / "venv", sdist],
        env={**os.environ, "PATH": str(empty)},
        capture_output=True,
        text=True,
        # Generous for fetching Maturin, but far too short for downloading Rust and compiling.
        timeout=60,
    )

    assert result.returncode
    assert "cargo is not on PATH" in result.stderr


def test_sdist_does_not_pin_the_toolchain_of_its_users(sdist):
    with tarfile.open(sdist) as archive:
        names = {name.split("/", 1)[1] for name in archive.getnames()}

    assert "scripts/build_backend.py" in names
    assert "rust-toolchain.toml" not in names
