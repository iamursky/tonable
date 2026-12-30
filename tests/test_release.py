"""Release guards fail before publication and never overwrite changed assets."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest


def load_script(name):
    path = Path(__file__).parents[1] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load_script("check_release")
publisher = load_script("github_release")
starter = load_script("release_from_note")


@pytest.mark.parametrize(
    ("ref_type", "tag"), [("branch", "main"), ("tag", "v0.5.1"), ("tag", "v0.5.20")]
)
def test_invalid_release_ref_fails_before_git(tmp_path, monkeypatch, ref_type, tag):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.5.2"\n')
    monkeypatch.setenv("RELEASE_REF_TYPE", ref_type)
    monkeypatch.setenv("RELEASE_TAG", tag)
    monkeypatch.setattr(
        guard.subprocess, "run", lambda *a, **k: pytest.fail("git called")
    )
    with pytest.raises(SystemExit):
        guard.main()


def test_tag_outside_main_is_rejected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.5.2"\n')
    monkeypatch.setenv("RELEASE_REF_TYPE", "tag")
    monkeypatch.setenv("RELEASE_TAG", "v0.5.2")

    def fail_ancestry(command, **kwargs):
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(guard.subprocess, "run", fail_ancestry)
    with pytest.raises(subprocess.CalledProcessError):
        guard.main()


@pytest.fixture
def release_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RELEASE_TAG", "v0.5.2")
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/tonable")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "tonable-0.5.2-py3-none-any.whl").write_bytes(b"synthetic wheel")
    (dist / "tonable-0.5.2.tar.gz").write_bytes(b"synthetic source")
    return dist


def test_release_api_failure_never_creates_release(release_files, monkeypatch):
    calls = []

    def fail_api(*args):
        calls.append(args)
        raise subprocess.CalledProcessError(1, ["gh", *args])

    monkeypatch.setattr(publisher, "gh", fail_api)
    with pytest.raises(subprocess.CalledProcessError):
        publisher.main()
    assert len(calls) == 1
    assert calls[0][0] == "api"


def test_new_release_is_draft_until_assets_are_attached(release_files, monkeypatch):
    calls = []

    def capture(*args):
        calls.append(args)
        return "[[]]" if args[0] == "api" else ""

    monkeypatch.setattr(publisher, "gh", capture)
    publisher.main()
    create, publish = calls[1:]
    assert create[:2] == ("release", "create")
    assert "--draft" in create
    assert "docs/releases/v0.5.2.md" in create
    assert any(arg.endswith(".whl") for arg in create)
    assert any(arg.endswith(".tar.gz") for arg in create)
    assert "SHA256SUMS.txt" in create
    assert publish[:2] == ("release", "edit")
    assert "--draft=false" in publish


def test_changed_public_asset_is_never_replaced(release_files, monkeypatch):
    wheel = next(release_files.glob("*.whl"))
    calls = []

    def existing_release(*args):
        calls.append(args)
        if args[0] == "api":
            return json.dumps(
                [[{"tag_name": "v0.5.2", "assets": [{"name": wheel.name}]}]]
            )
        assert args[:2] == ("release", "download")
        destination = Path(args[args.index("--dir") + 1])
        (destination / wheel.name).write_bytes(b"different public bytes")
        return ""

    monkeypatch.setattr(publisher, "gh", existing_release)
    with pytest.raises(SystemExit, match="Refusing to replace"):
        publisher.main()
    assert not any(
        call[:2] in (("release", "edit"), ("release", "upload")) for call in calls
    )


NOTE = "docs/releases/v0.5.2.md"


@pytest.fixture
def release_repo(tmp_path, monkeypatch):
    """A clone of a repository with version 0.5.2 and no note yet."""

    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=work, capture_output=True, text=True, check=True
        ).stdout.strip()

    def commit(path, text):
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        (work / path).write_text(text)
        before = git("rev-parse", "HEAD") if path != "pyproject.toml" else ""
        git("add", ".")
        git("commit", "-m", path)
        git("push", "origin", "HEAD:main")
        monkeypatch.setenv("BEFORE_SHA", before)
        monkeypatch.setenv("GITHUB_SHA", git("rev-parse", "HEAD"))

    work = tmp_path / "work"
    work.mkdir()
    for name in ("GIT_AUTHOR", "GIT_COMMITTER"):
        monkeypatch.setenv(f"{name}_NAME", "Test")
        monkeypatch.setenv(f"{name}_EMAIL", "test@example.com")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/tonable")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    subprocess.run(["git", "init", "--bare", tmp_path / "origin"], check=True)
    git("init")
    git("remote", "add", "origin", str(tmp_path / "origin"))
    monkeypatch.chdir(work)
    monkeypatch.setattr(starter, "on_pypi", lambda version: False)
    commit("pyproject.toml", '[project]\nversion = "0.5.2"\n')
    commit.git = git
    return commit


def planned():
    starter.plan()
    return Path(starter.os.environ["GITHUB_OUTPUT"]).read_text().splitlines()[-1]


def test_draft_note_starts_nothing(release_repo):
    release_repo("docs/releases/next.md", "Draft")
    assert planned() == "tag="


def test_new_note_starts_its_version(release_repo):
    release_repo(NOTE, "Notes")
    assert planned() == "tag=v0.5.2"


def test_fix_after_a_failed_release_starts_it_again(release_repo):
    release_repo(NOTE, "Notes")
    release_repo("fix.py", "pass")
    assert planned() == "tag=v0.5.2"


def test_note_of_another_version_is_rejected(release_repo):
    release_repo("docs/releases/v0.6.0.md", "Notes")
    with pytest.raises(SystemExit, match="v0.5.2"):
        starter.plan()


def test_empty_note_is_rejected(release_repo):
    release_repo(NOTE, "\n")
    with pytest.raises(SystemExit, match="empty"):
        starter.plan()


def test_new_note_for_a_published_version_is_rejected(release_repo):
    release_repo.git("push", "origin", "HEAD:refs/tags/v0.5.2")
    release_repo(NOTE, "Notes")
    with pytest.raises(SystemExit, match="already exists"):
        starter.plan()


def test_later_commits_do_not_repeat_a_release(release_repo):
    release_repo(NOTE, "Notes")
    release_repo.git("push", "origin", "HEAD:refs/tags/v0.5.2")
    release_repo("later.py", "pass")
    assert planned() == "tag="


def test_version_already_on_pypi_is_rejected(release_repo, monkeypatch):
    monkeypatch.setattr(starter, "on_pypi", lambda version: True)
    release_repo(NOTE, "Notes")
    with pytest.raises(SystemExit, match="PyPI"):
        starter.plan()


@pytest.fixture
def gh_calls(release_repo, monkeypatch):
    calls = []

    def capture(*args):
        calls.append(args)
        return "tag-object"

    monkeypatch.setattr(starter, "gh", capture)
    monkeypatch.setenv("RELEASE_TAG", "v0.5.2")
    release_repo(NOTE, "Notes")
    return calls


DISPATCH = ("workflow", "run", "release.yml")


def test_tag_is_created_before_the_release_is_started(gh_calls):
    starter.tag()
    created, ref, dispatch = gh_calls
    assert f"object={starter.os.environ['GITHUB_SHA']}" in created
    assert "ref=refs/tags/v0.5.2" in ref and "sha=tag-object" in ref
    assert dispatch[:3] == DISPATCH
    assert dispatch[dispatch.index("--ref") + 1] == "v0.5.2"


def test_rerun_keeps_the_tag_of_the_same_commit(gh_calls, release_repo):
    release_repo.git("tag", "-a", "v0.5.2", "-m", "Tonable 0.5.2")
    release_repo.git("push", "origin", "v0.5.2")
    starter.tag()
    assert [call[:3] for call in gh_calls] == [DISPATCH]


def test_tag_of_another_commit_is_never_moved(gh_calls, release_repo):
    release_repo.git("push", "origin", "HEAD:refs/tags/v0.5.2")
    release_repo("later.py", "pass")
    with pytest.raises(SystemExit, match="another commit"):
        starter.tag()
    assert gh_calls == []
