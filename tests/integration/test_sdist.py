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


@pytest.fixture
def python(tmp_path):
    subprocess.run([UV, "venv", "--seed", "--python", sys.executable, tmp_path / "venv"], check=True)
    return tmp_path / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def run_without_rust(tmp_path, *command):
    empty = tmp_path / "empty"
    empty.mkdir()
    # The time limit is generous for fetching Maturin, but far too short for downloading Rust and compiling.
    return subprocess.run(
        command, env={**os.environ, "PATH": str(empty)}, cwd=tmp_path, capture_output=True, text=True, timeout=60
    )


def test_install_without_rust_fails_at_once_and_says_why(sdist, python, tmp_path):
    result = run_without_rust(tmp_path, UV, "pip", "install", "--no-deps", "--python", python, sdist)

    assert result.returncode
    assert "cargo is not on PATH" in result.stderr


def test_build_without_isolation_fails_the_same_way(sdist, python, tmp_path):
    # pip then calls only the hooks that build something, not the ones that ask for requirements.
    subprocess.run([UV, "pip", "install", "--python", python, "maturin>=1.9.4,<2.0"], check=True)
    result = run_without_rust(tmp_path, python, "-m", "pip", "wheel", "--no-build-isolation", "--no-deps", sdist)

    assert result.returncode
    assert "cargo is not on PATH" in result.stdout + result.stderr


def test_sdist_does_not_pin_the_toolchain_of_its_users(sdist):
    with tarfile.open(sdist) as archive:
        names = {name.split("/", 1)[1] for name in archive.getnames()}

    assert "scripts/build_backend.py" in names
    assert "rust-toolchain.toml" not in names
