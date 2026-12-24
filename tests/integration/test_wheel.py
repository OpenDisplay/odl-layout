"""The built wheel carries the schema files and works outside the source checkout."""

import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
SCHEMA_DIR = ROOT / "src" / "odl_layout" / "schema"

READ_RESOURCES = """
import json
import odl_layout
from odl_layout.schema import definitions_yaml, json_schema, schema_version, validate_child
validate_child({"span": 2}, "grid")
print(json.dumps([odl_layout.__file__, definitions_yaml(), json_schema(), schema_version()]))
"""


def run(*command, cwd, **environment):
    result = subprocess.run(
        [str(part) for part in command], cwd=cwd, env={**os.environ, **environment}, capture_output=True, text=True
    )
    if result.returncode:
        pytest.fail(f"{command[0]} failed:\n{result.stdout}{result.stderr}", pytrace=False)
    return result.stdout


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build and install the wheel")
def test_schema_files_are_readable_from_an_installed_wheel(tmp_path):
    if "LAYOUT_DIST" in os.environ:
        dist = Path(os.environ["LAYOUT_DIST"]).resolve()
    else:
        dist = tmp_path / "dist"
        run("uv", "build", "--wheel", "--out-dir", dist, ROOT, cwd=tmp_path)
    (wheel,) = dist.glob("*.whl")
    assert wheel.name.endswith("-py3-none-any.whl")
    venv = tmp_path / "venv"
    python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    run("uv", "venv", "--python", sys.executable, venv, cwd=tmp_path)
    run("uv", "pip", "install", "--python", python, wheel, "odl-taffy @ " + binding_url(), cwd=tmp_path)

    location, definitions, schema, version = json.loads(run(python, "-I", "-c", READ_RESOURCES, cwd=tmp_path))

    assert Path(location).is_relative_to(venv)
    assert definitions == (SCHEMA_DIR / "layout.yml").read_text(encoding="utf-8")
    assert schema == json.loads((SCHEMA_DIR / "layout.schema.json").read_text(encoding="utf-8"))
    assert f'version: "{version}"' in definitions


def binding_url():
    source = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["uv"]["sources"]["odl-taffy"]
    return f"git+{source['git']}@{source['rev']}"
