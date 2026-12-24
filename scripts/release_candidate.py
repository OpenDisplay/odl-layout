"""Record what a release candidate contains, and refuse to publish anything else.

A candidate is a directory with the built files in dist/ and a record.json that describes them.
Run from the root of a checkout: the project's name comes from its pyproject.toml.

Copied from odl-renderer, because both libraries release by themselves and share no package for tools.
Only WHEEL_PLATFORMS and check-pending are specific to this one. Take over fixes in both.

python3 scripts/release_candidate.py record DIR --revision SHA --run-id ID
python3 scripts/release_candidate.py verify DIR --revision SHA --run-id ID --version V --hashes "$(sha256sum *)"
python3 scripts/release_candidate.py check-run --revision SHA < run.json
python3 scripts/release_candidate.py check-tag --revision SHA --version V
python3 scripts/release_candidate.py check-pending --revision SHA < pulls.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

RECORD_FILE = "record.json"
# A release has exactly one wheel for each. LAYOUT.md, "Packaging", lists the platforms.
WHEEL_PLATFORMS = {
    "Linux x86_64 with glibc": r"manylinux.*_x86_64",
    "Linux aarch64 with glibc": r"manylinux.*_aarch64",
    "Linux x86_64 with musl": r"musllinux.*_x86_64",
    "Linux aarch64 with musl": r"musllinux.*_aarch64",
    "Windows x64": r"win_amd64",
    "macOS on Apple Silicon": r"macosx.*_arm64",
}


def _project() -> dict:
    return tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]


def _hash_files(dist: Path) -> dict[str, str]:
    hashes = {}
    for path in sorted(dist.iterdir()):
        if not path.is_file():
            sys.exit(f"{path.name} is not a file")
        hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def _check_names(names: set[str], project: str, version: str) -> None:
    prefix = f"{re.sub(r'[-_.]+', '_', project).lower()}-{version}"
    sdist = f"{prefix}.tar.gz"
    if sdist not in names:
        sys.exit(f"The source distribution {sdist} is missing")
    wheels = names - {sdist}
    for name in sorted(wheels):
        if not (name.startswith(f"{prefix}-") and name.endswith(".whl")):
            sys.exit(f"{name} is not a wheel of {project} {version}")
    for platform, pattern in WHEEL_PLATFORMS.items():
        matching = {name for name in wheels if re.fullmatch(rf".*-{pattern}\.whl", name)}
        if len(matching) != 1:
            sys.exit(f"Expected one wheel for {platform}, found {len(matching)}")
        wheels -= matching
    if wheels:
        sys.exit(f"No release platform matches {min(wheels)}")


def _compare_files(files: dict[str, str], expected: dict[str, str], source: str) -> None:
    for name in sorted(files.keys() | expected.keys()):
        if name not in files:
            sys.exit(f"{name} is in the {source} but not in the candidate")
        if name not in expected:
            sys.exit(f"{name} is in the candidate but not in the {source}")
        if files[name] != expected[name]:
            sys.exit(f"{name} has another SHA-256 hash than in the {source}")


def _parse_hashes(text: str) -> dict[str, str]:
    """Read the output of sha256sum. Lines may be joined by spaces, as a web form does."""
    words = text.split()
    hashes = dict(zip(words[1::2], words[::2], strict=False))
    if not words or len(words) % 2 or not all(re.fullmatch("[0-9a-f]{64}", word) for word in words[::2]):
        sys.exit("The approved hashes must be pairs of a SHA-256 hash and a filename")
    if len(hashes) != len(words) // 2:
        sys.exit("The approved hashes name a file twice")
    return hashes


def record(options: argparse.Namespace) -> None:
    project = _project()
    files = _hash_files(options.candidate / "dist")
    _check_names(set(files), project["name"], project["version"])
    content = {
        "project": project["name"],
        "version": project["version"],
        "revision": options.revision,
        "run_id": options.run_id,
        "files": files,
    }
    (options.candidate / RECORD_FILE).write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    for name, sha256 in files.items():
        print(f"{sha256}  {name}")


def verify(options: argparse.Namespace) -> None:
    approved = _parse_hashes(options.hashes)
    try:
        content = json.loads((options.candidate / RECORD_FILE).read_text(encoding="utf-8"))
        recorded_files = dict(content["files"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"Cannot read {RECORD_FILE}: {error!r}")
    expected = {
        "project": _project()["name"],
        "version": options.version,
        "revision": options.revision,
        "run_id": options.run_id,
    }
    for field, value in expected.items():
        if content.get(field) != value:
            sys.exit(f"The candidate has {field} {content.get(field)!r}, expected {value!r}")
    files = _hash_files(options.candidate / "dist")
    _compare_files(files, recorded_files, "record")
    _compare_files(files, approved, "approved hashes")
    _check_names(set(files), expected["project"], options.version)
    print(f"Verified {len(files)} files of {expected['project']} {options.version}")


def check_run(options: argparse.Namespace) -> None:
    """Check GitHub's own description of the run, which the candidate cannot influence."""
    try:
        run = json.load(sys.stdin)
    except ValueError:
        sys.exit("Cannot read the description of the workflow run")
    expected = {
        "path": ".github/workflows/candidate.yml",
        "event": "workflow_dispatch",
        "conclusion": "success",
        "head_sha": options.revision,
    }
    for field, value in expected.items():
        if run.get(field) != value:
            sys.exit(f"The workflow run has {field} {run.get(field)!r}, expected {value!r}")


def _fetch_tree(ref: str) -> str:
    fetch = subprocess.run(["git", "fetch", "--quiet", "--no-tags", "origin", ref])
    if fetch.returncode:
        sys.exit(f"Cannot fetch {ref}")
    command = ["git", "rev-parse", "--verify", "FETCH_HEAD^{tree}"]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def check_tag(options: argparse.Namespace) -> None:
    """Compare trees, not commits: merging the release pull request makes a new commit."""
    tag = f"{_project()['name']}-v{options.version}"
    if _fetch_tree(f"refs/tags/{tag}") != _fetch_tree(options.revision):
        sys.exit(f"The source of {tag} differs from the candidate's revision {options.revision}")
    print(f"{tag} has the same source as {options.revision}")


def _is_ancestor(commit: str, revision: str) -> bool:
    result = subprocess.run(["git", "merge-base", "--is-ancestor", commit, revision], capture_output=True, text=True)
    if result.returncode == 1:
        return False
    if result.returncode and "Not a valid commit name" in result.stderr:
        return False  # Merged after this checkout, so not in it.
    result.check_returncode()
    return True


def check_pending(options: argparse.Namespace) -> None:
    """Stop before release-please tags a release PR that was merged some time ago.

    It tags every merged release PR that still has the label, at the next push. That is right for
    the push that merged it, which is the revision given here, and a surprise for a later one. A run
    that had to wait can also see a release PR that was merged after its revision. That is no surprise.
    """
    for pull_request in map(json.loads, sys.stdin):
        merge = pull_request["merge_commit_sha"]
        if merge != options.revision and _is_ancestor(merge, options.revision):
            sys.exit(
                f"Release PR #{pull_request['number']} ({pull_request['title']}) was merged as {merge} but has no tag. "
                "See 'A merged release PR has no tag' in the README."
            )


def _matching(pattern: str, description: str):
    def parse(value: str) -> str:
        if not re.fullmatch(pattern, value):
            raise argparse.ArgumentTypeError(f"{value!r} is not {description}")
        return value

    return parse


def main(arguments: list[str] | None = None) -> None:
    candidate = argparse.ArgumentParser(add_help=False)
    candidate.add_argument("candidate", type=Path)
    candidate.add_argument("--run-id", type=int, required=True)
    revision = argparse.ArgumentParser(add_help=False)
    revision.add_argument("--revision", type=_matching("[0-9a-f]{40}", "a full commit id"), required=True)
    version = argparse.ArgumentParser(add_help=False)
    version.add_argument("--version", type=_matching("[0-9][0-9a-z.]*", "a version"), required=True)

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)
    commands.add_parser("record", parents=[candidate, revision]).set_defaults(run=record)
    verify_parser = commands.add_parser("verify", parents=[candidate, revision, version])
    verify_parser.add_argument("--hashes", required=True)
    verify_parser.set_defaults(run=verify)
    commands.add_parser("check-run", parents=[revision]).set_defaults(run=check_run)
    commands.add_parser("check-tag", parents=[revision, version]).set_defaults(run=check_tag)
    commands.add_parser("check-pending", parents=[revision]).set_defaults(run=check_pending)
    options = parser.parse_args(arguments)
    options.run(options)


if __name__ == "__main__":
    main()
