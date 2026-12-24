"""The record that ties published files to the candidate somebody tested and approved."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REVISION = "a" * 40
SDIST = "odl_demo-1.2.3.tar.gz"
WHEELS = [
    f"odl_demo-1.2.3-cp311-abi3-{platform}.whl"
    for platform in (
        "macosx_11_0_arm64",
        "manylinux2014_aarch64.manylinux_2_17_aarch64",
        "manylinux2014_x86_64.manylinux_2_17_x86_64",
        "musllinux_1_2_aarch64",
        "musllinux_1_2_x86_64",
        "win_amd64",
    )
]


def _load():
    spec = importlib.util.spec_from_file_location("release_candidate", ROOT / "scripts" / "release_candidate.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release_candidate = _load()


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project directory with one built, not yet recorded, candidate."""
    monkeypatch.chdir(tmp_path)
    Path("pyproject.toml").write_text('[project]\nname = "odl-demo"\nversion = "1.2.3"\n')
    dist = Path("candidate/dist")
    dist.mkdir(parents=True)
    for name in [SDIST, *WHEELS]:
        (dist / name).write_bytes(name.encode())
    return tmp_path


def _record(revision=REVISION, run_id="42"):
    release_candidate.main(["record", "candidate", "--revision", revision, "--run-id", run_id])


def _hashes():
    return "\n".join(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}" for name in [SDIST, *WHEELS])


def _verify(**changes):
    options = {"revision": REVISION, "run-id": "42", "version": "1.2.3", "hashes": _hashes()} | changes
    arguments = [part for name, value in options.items() for part in (f"--{name}", value)]
    release_candidate.main(["verify", "candidate", *arguments])


def _edit_record(**changes):
    path = Path("candidate/record.json")
    path.write_text(json.dumps(json.loads(path.read_text()) | changes))


def test_record_describes_every_file(project, capsys):
    _record()

    assert json.loads(Path("candidate/record.json").read_text()) == {
        "project": "odl-demo",
        "version": "1.2.3",
        "revision": REVISION,
        "run_id": 42,
        "files": {name: hashlib.sha256(name.encode()).hexdigest() for name in [SDIST, *WHEELS]},
    }
    assert sorted(capsys.readouterr().out.splitlines()) == sorted(_hashes().splitlines())


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda dist: (dist / SDIST).unlink(), "source distribution"),
        *[
            (lambda dist, name=name: (dist / name).unlink(), message)
            for name, message in zip(
                WHEELS,
                [
                    "macOS on Apple Silicon, found 0",
                    "Linux aarch64 with glibc, found 0",
                    "Linux x86_64 with glibc, found 0",
                    "Linux aarch64 with musl, found 0",
                    "Linux x86_64 with musl, found 0",
                    "Windows x64, found 0",
                ],
                strict=True,
            )
        ],
        (lambda dist: (dist / "odl_demo-1.2.3-cp312-abi3-win_amd64.whl").touch(), "Windows x64, found 2"),
        (lambda dist: (dist / "odl_demo-1.2.3-py3-none-any.whl").touch(), "py3-none-any"),
        (lambda dist: (dist / "notes.txt").touch(), "notes.txt"),
        (lambda dist: (dist / "odl_demo-1.2.2-py3-none-any.whl").touch(), "odl_demo-1.2.2"),
        (lambda dist: (dist / "nested").mkdir(), "nested"),
    ],
)
def test_record_refuses_an_incomplete_or_mixed_build(project, change, message):
    change(Path("candidate/dist"))

    with pytest.raises(SystemExit, match=message):
        _record()

    assert not Path("candidate/record.json").exists()


@pytest.mark.parametrize("separator", ["\n", " "])
def test_verify_accepts_the_approved_files(project, separator):
    _record()
    _verify(hashes=_hashes().replace("\n", separator))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"revision": "b" * 40}, "revision"),
        ({"run-id": "43"}, "run_id"),
        ({"version": "1.2.4"}, "version"),
        ({"hashes": _hashes().replace(SDIST, "other.tar.gz")}, "approved hashes"),
        ({"hashes": _hashes().splitlines()[0]}, "abi3"),
        ({"hashes": _hashes() + "\n" + _hashes()}, "twice"),
        ({"hashes": _hashes().replace("\n", "")}, "hashes"),
        ({"hashes": "0" * 64 + "  " + _hashes().split(maxsplit=1)[1]}, SDIST),
    ],
)
def test_verify_refuses_what_was_not_approved(project, changes, message):
    _record()

    with pytest.raises(SystemExit, match=message):
        _verify(**changes)


@pytest.mark.parametrize("name", ["revision", "run-id", "version", "hashes"])
def test_verify_refuses_an_empty_input(project, name):
    _record()

    with pytest.raises(SystemExit) as error:
        _verify(**{name: ""})

    assert error.value.code


@pytest.mark.parametrize("value", ["main", "A" * 40, "a" * 39, "--upload-pack=x", "a" * 40 + "\n"])
def test_verify_accepts_only_a_full_commit_id(project, value):
    _record()

    with pytest.raises(SystemExit) as error:
        _verify(revision=value)

    assert error.value.code


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda dist: (dist / SDIST).write_text("changed"), SDIST),
        (lambda dist: (dist / WHEELS[0]).unlink(), WHEELS[0]),
        (lambda dist: (dist / "extra-1.whl").touch(), "extra-1.whl"),
        (lambda dist: (dist.parent / "record.json").unlink(), "record.json"),
        (lambda dist: (dist.parent / "record.json").write_text("{"), "record.json"),
        (lambda dist: (dist.parent / "record.json").write_text("[]"), "record.json"),
        (lambda dist: _edit_record(project="other"), "project"),
        (lambda dist: _edit_record(files={}), "not in the record"),
    ],
)
def test_verify_refuses_a_changed_candidate(project, change, message):
    _record()
    change(Path("candidate/dist"))

    with pytest.raises(SystemExit, match=message):
        _verify()


def test_verify_refuses_a_missing_download(project):
    _record()
    Path("candidate").rename("elsewhere")

    with pytest.raises(SystemExit, match="record.json"):
        _verify()


def test_verify_refuses_changed_files_even_when_the_record_was_changed_with_them(project):
    _record()
    (Path("candidate/dist") / SDIST).write_text("changed")
    _record()

    with pytest.raises(SystemExit, match=SDIST):
        _verify()


RUN = {
    "path": ".github/workflows/candidate.yml",
    "event": "workflow_dispatch",
    "conclusion": "success",
    "head_sha": REVISION,
}


def _check_run(monkeypatch, text):
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    release_candidate.main(["check-run", "--revision", REVISION])


def test_check_run_accepts_a_candidate_of_the_revision(monkeypatch):
    _check_run(monkeypatch, json.dumps(RUN))


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("path", ".github/workflows/test.yml"),
        ("event", "pull_request"),
        ("conclusion", "failure"),
        ("conclusion", None),
        ("head_sha", "b" * 40),
    ],
)
def test_check_run_refuses_any_other_run(monkeypatch, name, value):
    with pytest.raises(SystemExit, match=name):
        _check_run(monkeypatch, json.dumps(RUN | {name: value}))


def test_check_run_refuses_a_missing_run(monkeypatch):
    with pytest.raises(SystemExit, match="run"):
        _check_run(monkeypatch, "")


def _git(*arguments):
    command = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *arguments]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def release(project):
    """A clone whose origin has a release branch, not yet merged into main."""
    _git("init", "-q", "-b", "main", "origin")
    _git("-C", "origin", "commit", "-q", "--allow-empty", "-m", "start")
    _git("-C", "origin", "checkout", "-q", "-b", "release")
    Path("origin/version").write_text("1.2.3")
    _git("-C", "origin", "add", "version")
    _git("-C", "origin", "commit", "-q", "-m", "release")
    revision = _git("-C", "origin", "rev-parse", "HEAD")
    _git("-C", "origin", "checkout", "-q", "main")
    _git("init", "-q")
    _git("remote", "add", "origin", "./origin")
    return revision


def _check_tag(revision):
    release_candidate.main(["check-tag", "--revision", revision, "--version", "1.2.3"])


@pytest.mark.parametrize("merge", [("--squash",), ("--no-ff", "--no-commit")])
def test_check_tag_accepts_the_same_tree_after_a_merge(release, merge):
    _git("-C", "origin", "merge", "-q", *merge, "release")
    _git("-C", "origin", "commit", "-q", "-m", "merged")
    _git("-C", "origin", "tag", "odl-demo-v1.2.3")
    assert _git("-C", "origin", "rev-parse", "main") != release

    _check_tag(release)


def test_check_tag_refuses_a_tag_with_other_changes(release):
    Path("origin/other").touch()
    _git("-C", "origin", "add", "other")
    _git("-C", "origin", "commit", "-q", "-m", "other")
    _git("-C", "origin", "merge", "-q", "release", "-m", "merged")
    _git("-C", "origin", "tag", "odl-demo-v1.2.3")

    with pytest.raises(SystemExit, match="differs"):
        _check_tag(release)


def test_check_tag_refuses_a_release_that_is_not_tagged(release):
    with pytest.raises(SystemExit, match="odl-demo-v1.2.3"):
        _check_tag(release)


def test_check_tag_refuses_an_unknown_revision(release):
    _git("-C", "origin", "tag", "odl-demo-v1.2.3")

    with pytest.raises(SystemExit, match="b" * 40):
        _check_tag("b" * 40)


@pytest.fixture
def pushes(project):
    """Three pushes to main, checked out at the second one, as in a run that had to wait."""
    _git("init", "-q", "-b", "main")
    commits = []
    for message in ("earlier", "current", "later"):
        _git("commit", "-q", "--allow-empty", "-m", message)
        commits.append(_git("rev-parse", "HEAD"))
    _git("reset", "-q", "--hard", "HEAD~1")
    return dict(zip(("earlier", "current", "later"), commits, strict=True), unknown="b" * 40)


def _check_pending(monkeypatch, pushes, *merged):
    lines = [
        json.dumps({"number": 8, "title": "release odl-demo 1.2.3", "merge_commit_sha": pushes[name]}) + "\n"
        for name in merged
    ]
    monkeypatch.setattr("sys.stdin", io.StringIO("".join(lines)))
    release_candidate.main(["check-pending", "--revision", pushes["current"]])


@pytest.mark.parametrize("merged", [(), ("current",), ("later",), ("unknown",), ("current", "later")])
def test_check_pending_accepts_release_prs_of_this_or_a_later_push(monkeypatch, pushes, merged):
    _check_pending(monkeypatch, pushes, *merged)


@pytest.mark.parametrize("merged", [("earlier",), ("later", "earlier")])
def test_check_pending_refuses_one_merged_earlier(monkeypatch, pushes, merged):
    with pytest.raises(SystemExit, match=f"#8 .*release odl-demo 1.2.3.* was merged as {pushes['earlier']}"):
        _check_pending(monkeypatch, pushes, *merged)
