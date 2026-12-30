"""Start a release when main has a note for a version that has no tag yet."""

import os
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

NOTES = "docs/releases"


def run(*args):
    return subprocess.run(
        args, capture_output=True, text=True, check=True, timeout=120
    ).stdout.strip()


def gh(*args):
    return run("gh", *args)


def tagged_commit(tag):
    """The commit of a tag on GitHub, or None. A network error is not None."""
    ref = f"refs/tags/{tag}"
    lines = run("git", "ls-remote", "origin", ref, f"{ref}^{{}}").splitlines()
    # An annotated tag has a second line, ^{}, with the commit itself.
    return lines[-1].split()[0] if lines else None


def on_pypi(version):
    try:
        url = f"https://pypi.org/pypi/tonable/{version}/json"
        with urllib.request.urlopen(url, timeout=20):
            return True
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        return False


def new_notes():
    """Version notes added by this push; none for a manual run."""
    before = os.environ.get("BEFORE_SHA", "")
    if not before.strip("0"):
        return []
    diff = ("git", "diff", "--name-only", "--no-renames", "--diff-filter=A")
    paths = run(*diff, before, os.environ["GITHUB_SHA"], "--", NOTES).splitlines()
    return [Path(path).stem for path in paths if Path(path).name.startswith("v")]


def plan():
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    tag = f"v{version}"
    added = new_notes()
    if any(note != tag for note in added):
        raise SystemExit(f"Expected only a note for {tag}; received {added}.")
    note = Path(NOTES, f"{tag}.md")
    exists = tagged_commit(tag) is not None
    if exists and added:
        raise SystemExit(f"{tag} already exists. Release a new version.")
    if note.exists() and not exists:
        if not note.read_text().strip():
            raise SystemExit(f"{note} is empty.")
        if on_pypi(version):
            raise SystemExit(f"{version} is already on PyPI. Release a new version.")
        print(f"Releasing {tag}.")
    else:
        print("Nothing to release.")
        tag = ""
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write(f"tag={tag}\n")


def tag():
    name = os.environ["RELEASE_TAG"]
    repo = os.environ["GITHUB_REPOSITORY"]
    commit = os.environ["GITHUB_SHA"]
    current = tagged_commit(name)
    if current not in (None, commit):
        raise SystemExit(f"{name} is on another commit, {current}. It stays there.")
    if current is None:
        sha = gh(
            "api",
            f"repos/{repo}/git/tags",
            "-f",
            f"tag={name}",
            "-f",
            f"message=Tonable {name.removeprefix('v')}",
            "-f",
            f"object={commit}",
            "-f",
            "type=commit",
            "--jq",
            ".sha",
        )
        # GitHub refuses to create a ref that exists, so this never moves a tag.
        ref = f"ref=refs/tags/{name}"
        gh("api", f"repos/{repo}/git/refs", "-f", ref, "-f", f"sha={sha}")
    # A tag made with GITHUB_TOKEN starts no workflow, so start Release explicitly.
    gh("workflow", "run", "release.yml", "--repo", repo, "--ref", name)
    print(f"Started Release for {name} on {commit}.")


if __name__ == "__main__":
    {"plan": plan, "tag": tag}[sys.argv[1]]()
