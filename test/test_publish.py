"""Tests for the publish system."""

import contextlib
import subprocess
import time
from pathlib import Path

import pytest

from automata import Automata
from automata.exceptions import Error
from automata.publish import BUILTIN_STRATEGIES, Change, PublishResult, Strategy
from automata.publish._gh_pages import prepare as gh_pages_prepare
from automata.publish._gh_pages import publish as gh_pages_publish
from automata.publish._gh_pages import repository_url
from automata.publish._git import Checkout
from automata.publish._git import prepare as git_prepare
from automata.publish._git import publish as git_publish
from automata.publish._rsync import publish as rsync_publish

# strategies ==========================================================================


def test_the_builtin_strategies():
    assert BUILTIN_STRATEGIES == {
        "gh-pages": Strategy(gh_pages_publish, gh_pages_prepare),
        "git": Strategy(git_publish, git_prepare),
        "rsync": Strategy(rsync_publish),
    }


def test_a_strategy_can_do_a_dry_run_and_has_nothing_to_prepare_by_default():
    def publish(build_dir, config, project_dir, *, dry_run=False):
        return []

    strategy = Strategy(publish)

    assert strategy.prepare is None
    assert strategy.dry_run


def test_a_strategy_is_immutable():
    strategy = Strategy(rsync_publish)

    with pytest.raises(AttributeError):
        strategy.dry_run = False  # type: ignore[misc]


# gh-pages strategy ====================================================================
#
# These run real git against a local bare repository standing in for GitHub.


def _git(*args, cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout


@pytest.fixture
def git_project(tmp_path):
    """A git project whose `origin` is a local bare repository.

    The project's own git config holds the committer identity. Returns
    (project, build_dir, remote). The build directory holds a small site.
    """
    remote = tmp_path / "remote.git"
    _git("init", "--bare", "--quiet", str(remote), cwd=tmp_path)
    # like GitHub, serve partial fetches (e.g. without file contents)
    _git("config", "uploadpack.allowFilter", "true", cwd=remote)

    project = tmp_path / "project"
    project.mkdir()
    _git("init", "--quiet", cwd=project)
    _git("remote", "add", "origin", str(remote), cwd=project)
    _git("config", "user.name", "Project Author", cwd=project)
    _git("config", "user.email", "author@example.com", cwd=project)

    build_dir = project / "_build"
    build_dir.mkdir()
    (build_dir / "index.html").write_text("<h1>Home</h1>")
    (build_dir / "materials").mkdir()
    (build_dir / "materials" / "hw01.pdf").write_text("hw01")

    return project, build_dir, remote


def _branch_files(remote: Path, branch: str) -> list[str]:
    return _git("ls-tree", "-r", "--name-only", branch, cwd=remote).split()


def _branch_commits(remote: Path, branch: str) -> int:
    return int(_git("rev-list", "--count", branch, cwd=remote))


@pytest.mark.integration
def test_gh_pages_pushes_the_build_directory_to_a_new_branch(git_project):
    project, build_dir, remote = git_project

    gh_pages_publish(build_dir, {}, project)

    assert _branch_files(remote, "gh-pages") == ["index.html", "materials/hw01.pdf"]
    assert _git("show", "gh-pages:index.html", cwd=remote) == "<h1>Home</h1>"


@pytest.mark.integration
def test_gh_pages_replaces_previous_contents(git_project):
    # given: a first publish
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)

    # when: a file is removed from the site and another changed
    (build_dir / "materials" / "hw01.pdf").unlink()
    (build_dir / "index.html").write_text("<h1>Updated</h1>")
    gh_pages_publish(build_dir, {}, project)

    # then
    assert _branch_files(remote, "gh-pages") == ["index.html"]
    assert _git("show", "gh-pages:index.html", cwd=remote) == "<h1>Updated</h1>"
    assert _branch_commits(remote, "gh-pages") == 2


@pytest.mark.integration
def test_gh_pages_makes_no_commit_when_nothing_changed(git_project):
    project, build_dir, remote = git_project

    gh_pages_publish(build_dir, {}, project)
    gh_pages_publish(build_dir, {}, project)

    assert _branch_commits(remote, "gh-pages") == 1


@pytest.mark.integration
def test_gh_pages_honors_branch_and_message(git_project):
    project, build_dir, remote = git_project

    gh_pages_publish(
        build_dir, {"branch": "site", "message": "Publish week 3"}, project
    )

    assert _branch_files(remote, "site") == ["index.html", "materials/hw01.pdf"]
    assert _git("log", "-1", "--format=%s", "site", cwd=remote).strip() == (
        "Publish week 3"
    )


@pytest.mark.integration
def test_gh_pages_pushes_to_a_github_repository_by_name(git_project, tmp_path):
    # given: a stand-in for GitHub, holding org/site.git
    project, build_dir, remote = git_project
    github = tmp_path / "github"
    (github / "org").mkdir(parents=True)
    _git("init", "--bare", "--quiet", str(github / "org" / "site.git"), cwd=tmp_path)

    # when
    gh_pages_publish(
        build_dir, {"repository": "org/site"}, project, github=f"{github}/"
    )

    # then: the site goes there, not to origin
    assert _branch_files(github / "org" / "site.git", "gh-pages") == [
        "index.html",
        "materials/hw01.pdf",
    ]
    assert _git("branch", "--list", cwd=remote) == ""


def test_a_github_repository_is_pushed_to_over_ssh():
    assert repository_url("dsc-courses/dsc40b-2026-fa") == (
        "git@github.com:dsc-courses/dsc40b-2026-fa.git"
    )


@pytest.mark.parametrize("repository", ["site", "org/site/extra", "/site", "org/"])
def test_a_github_repository_must_be_org_slash_name(tmp_path, repository):
    with pytest.raises(Error) as excinfo:
        gh_pages_publish(tmp_path, {"repository": repository}, tmp_path)

    assert str(excinfo.value) == (
        f'The gh-pages publish strategy\'s "repository" is a GitHub repository, '
        f'written like "org/name", not "{repository}". To publish to another '
        f'repository, use the "git" strategy, with its "url".'
    )


@pytest.mark.integration
def test_gh_pages_resolves_the_remote_in_the_project_not_the_cwd(git_project, tmp_path):
    # given: the process runs outside the project's repository
    project, build_dir, remote = git_project
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    # when
    with contextlib.chdir(elsewhere):
        gh_pages_publish(build_dir, {}, project)

    # then
    assert _branch_files(remote, "gh-pages") == ["index.html", "materials/hw01.pdf"]


@pytest.mark.integration
def test_gh_pages_ignores_a_git_repository_in_the_build_directory(
    git_project, tmp_path
):
    # given: the build directory is itself a git checkout with another remote
    project, build_dir, remote = git_project
    other = tmp_path / "other.git"
    _git("init", "--bare", "--quiet", str(other), cwd=tmp_path)
    _git("init", "--quiet", cwd=build_dir)
    _git("remote", "add", "origin", str(other), cwd=build_dir)

    # when
    gh_pages_publish(build_dir, {}, project)

    # then: the site goes to the project's remote, without the build's .git
    assert _branch_files(remote, "gh-pages") == ["index.html", "materials/hw01.pdf"]
    assert _git("branch", "--list", cwd=other) == ""


@pytest.mark.integration
def test_gh_pages_accepts_a_remote_url_relative_to_the_project(git_project):
    project, build_dir, remote = git_project
    _git("remote", "set-url", "origin", "../remote.git", cwd=project)

    gh_pages_publish(build_dir, {}, project)

    assert _branch_files(remote, "gh-pages") == ["index.html", "materials/hw01.pdf"]


@pytest.mark.integration
def test_gh_pages_does_not_force_push_when_the_remote_cannot_be_read(git_project):
    # if the remote can't be read, publishing must not assume the branch is new
    # (which would force-push an orphan branch over its history)
    project, build_dir, remote = git_project
    _git("remote", "set-url", "origin", str(remote.parent / "missing.git"), cwd=project)

    with pytest.raises(Error) as excinfo:
        gh_pages_publish(build_dir, {}, project)

    message = str(excinfo.value)
    assert 'could not read branch "gh-pages"' in message
    assert "push" not in message


# git strategy =========================================================================


@pytest.mark.integration
def test_git_honors_branch_remote_and_message(git_project):
    project, build_dir, remote = git_project
    _git("remote", "add", "deploy", str(remote), cwd=project)

    git_publish(
        build_dir,
        {"branch": "site", "remote": "deploy", "message": "Publish week 3"},
        project,
    )

    assert _branch_files(remote, "site") == ["index.html", "materials/hw01.pdf"]
    assert _git("log", "-1", "--format=%s", "site", cwd=remote).strip() == (
        "Publish week 3"
    )


@pytest.mark.integration
def test_git_pushes_to_a_url_that_is_not_a_remote_of_the_project(git_project, tmp_path):
    # given: a repository that isn't one of the project's remotes
    project, build_dir, remote = git_project
    other = tmp_path / "other.git"
    _git("init", "--bare", "--quiet", str(other), cwd=tmp_path)

    # when
    git_publish(build_dir, {"branch": "gh-pages", "url": str(other)}, project)

    # then: the site goes there, not to origin
    assert _branch_files(other, "gh-pages") == ["index.html", "materials/hw01.pdf"]
    assert _git("branch", "--list", cwd=remote) == ""


@pytest.mark.integration
def test_git_url_can_be_relative_to_the_project(git_project, tmp_path):
    project, build_dir, remote = git_project
    other = tmp_path / "other.git"
    _git("init", "--bare", "--quiet", str(other), cwd=tmp_path)

    git_publish(build_dir, {"branch": "gh-pages", "url": "../other.git"}, project)

    assert _branch_files(other, "gh-pages") == ["index.html", "materials/hw01.pdf"]


@pytest.mark.integration
def test_git_url_works_outside_a_git_repository(tmp_path):
    # e.g. publishing from an export of the project, not a clone
    other = tmp_path / "other.git"
    _git("init", "--bare", "--quiet", str(other), cwd=tmp_path)
    build_dir = tmp_path / "_build"
    build_dir.mkdir()
    (build_dir / "index.html").write_text("<h1>Home</h1>")

    git_publish(
        build_dir,
        {
            "branch": "gh-pages",
            "url": str(other),
            "user_name": "a",
            "user_email": "a@example.com",
        },
        tmp_path,
    )

    assert _branch_files(other, "gh-pages") == ["index.html"]


@pytest.mark.integration
def test_git_says_which_url_cannot_be_read(git_project, tmp_path):
    project, build_dir, remote = git_project
    missing = tmp_path / "missing.git"

    with pytest.raises(Error) as excinfo:
        git_publish(build_dir, {"branch": "gh-pages", "url": str(missing)}, project)

    message = str(excinfo.value)
    assert f'could not read branch "gh-pages" from {missing}:' in message
    assert "remote" not in message.split(":")[0]


def test_git_url_and_remote_together_is_an_error(tmp_path):
    with pytest.raises(Error) as excinfo:
        git_publish(
            tmp_path,
            {"branch": "site", "url": "git@github.com:a/b.git", "remote": "origin"},
            tmp_path,
        )

    assert str(excinfo.value) == (
        'The git publish strategy takes "remote" (a remote of the project\'s git '
        'repository) or "url" (any repository), not both.'
    )


def test_git_requires_a_branch(tmp_path):
    with pytest.raises(Error) as excinfo:
        git_publish(tmp_path, {"url": "git@github.com:a/b.git"}, tmp_path)

    assert str(excinfo.value) == (
        'The git publish strategy needs a "branch" to publish to (whose contents '
        "it replaces)."
    )


@pytest.mark.integration
def test_git_with_an_unknown_remote_is_a_clear_error(git_project):
    project, build_dir, remote = git_project

    with pytest.raises(Error) as excinfo:
        git_publish(build_dir, {"branch": "site", "remote": "upstream"}, project)

    assert 'git remote "upstream"' in str(excinfo.value)


# the commit's identity (the same for gh-pages and git) ================================


def _commit_author(remote: Path, branch: str) -> str:
    return _git("log", "-1", "--format=%an <%ae>", branch, cwd=remote).strip()


@pytest.mark.integration
def test_gh_pages_commits_with_the_projects_git_identity(git_project):
    project, build_dir, remote = git_project

    gh_pages_publish(build_dir, {}, project)

    assert _commit_author(remote, "gh-pages") == "Project Author <author@example.com>"


@pytest.mark.integration
def test_gh_pages_identity_can_be_set_in_the_strategy_config(git_project):
    project, build_dir, remote = git_project

    gh_pages_publish(
        build_dir,
        {"user_name": "github-actions[bot]", "user_email": "bot@example.com"},
        project,
    )

    assert _commit_author(remote, "gh-pages") == "github-actions[bot] <bot@example.com>"


@pytest.mark.integration
def test_gh_pages_without_any_identity_is_a_clear_error(
    git_project, tmp_path, monkeypatch
):
    # given: no identity in the project, and none from this machine's git
    # config or environment
    project, build_dir, remote = git_project
    _git("config", "--unset", "user.name", cwd=project)
    _git("config", "--unset", "user.email", cwd=project)
    empty = tmp_path / "empty-gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in ["NAME", "EMAIL"]:
        monkeypatch.delenv(f"GIT_AUTHOR_{var}", raising=False)
        monkeypatch.delenv(f"GIT_COMMITTER_{var}", raising=False)

    # when / then
    with pytest.raises(Error) as excinfo:
        gh_pages_publish(build_dir, {}, project)

    message = str(excinfo.value)
    assert "user_name" in message
    assert "user_email" in message


@pytest.mark.integration
def test_gh_pages_outside_a_git_repository_is_a_clear_error(tmp_path):
    build_dir = tmp_path / "_build"
    build_dir.mkdir()

    with pytest.raises(Error) as excinfo:
        gh_pages_publish(
            build_dir, {"user_name": "a", "user_email": "a@example.com"}, tmp_path
        )

    message = str(excinfo.value)
    assert 'git remote "origin"' in message
    assert str(tmp_path) in message


# dry runs of gh-pages and git ========================================================


@pytest.mark.integration
def test_a_dry_run_to_a_new_branch_adds_everything_and_pushes_nothing(git_project):
    project, build_dir, remote = git_project

    changes = gh_pages_publish(build_dir, {}, project, dry_run=True)

    assert changes == [
        Change("added", "index.html"),
        Change("added", "materials/hw01.pdf"),
    ]
    assert _git("branch", "--list", cwd=remote) == ""


@pytest.mark.integration
def test_a_dry_run_reports_what_would_be_added_changed_and_deleted(git_project):
    # given: a first publish, then a changed site
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)
    (build_dir / "materials" / "hw01.pdf").unlink()
    (build_dir / "index.html").write_text("<h1>Updated</h1>")
    (build_dir / "CNAME").write_text("dsc40b.com")

    # when
    changes = gh_pages_publish(build_dir, {}, project, dry_run=True)

    # then: the changes, in order of path, and the branch is as it was
    assert changes == [
        Change("added", "CNAME"),
        Change("modified", "index.html"),
        Change("deleted", "materials/hw01.pdf"),
    ]
    assert _branch_commits(remote, "gh-pages") == 1
    assert _git("show", "gh-pages:index.html", cwd=remote) == "<h1>Home</h1>"


@pytest.mark.integration
def test_a_dry_run_with_nothing_to_change_reports_no_changes(git_project):
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)

    assert gh_pages_publish(build_dir, {}, project, dry_run=True) == []


@pytest.mark.integration
def test_a_dry_run_reports_paths_with_spaces_and_unicode_as_they_are(git_project):
    project, build_dir, remote = git_project
    (build_dir / "notes on café.html").write_text("x")

    changes = gh_pages_publish(build_dir, {}, project, dry_run=True)

    assert Change("added", "notes on café.html") in changes


@pytest.mark.integration
def test_a_git_dry_run_reports_changes_too(git_project, tmp_path):
    project, build_dir, remote = git_project

    changes = git_publish(build_dir, {"branch": "site"}, project, dry_run=True)

    assert [c.path for c in changes] == ["index.html", "materials/hw01.pdf"]
    assert _git("branch", "--list", cwd=remote) == ""


@pytest.mark.integration
def test_a_dry_run_needs_no_git_identity(git_project, tmp_path, monkeypatch):
    # e.g. on CI, checking a pull request: nothing is committed
    project, build_dir, remote = git_project
    _git("config", "--unset", "user.name", cwd=project)
    _git("config", "--unset", "user.email", cwd=project)
    empty = tmp_path / "empty-gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in ["NAME", "EMAIL"]:
        monkeypatch.delenv(f"GIT_AUTHOR_{var}", raising=False)
        monkeypatch.delenv(f"GIT_COMMITTER_{var}", raising=False)

    changes = gh_pages_publish(build_dir, {}, project, dry_run=True)

    assert len(changes) == 2


@pytest.mark.integration
def test_a_publish_reports_what_it_changed(git_project):
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)
    (build_dir / "index.html").write_text("<h1>Updated</h1>")

    changes = gh_pages_publish(build_dir, {}, project)

    assert changes == [Change("modified", "index.html")]
    assert _branch_commits(remote, "gh-pages") == 2


@pytest.mark.integration
def test_a_publish_that_changes_nothing_reports_no_changes(git_project):
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)

    assert gh_pages_publish(build_dir, {}, project) == []
    assert _branch_commits(remote, "gh-pages") == 1


def _delete_file_contents(repository: Path) -> None:
    """Delete every blob (file content) from *repository*'s object store,
    leaving its commits and trees."""
    objects = _git(
        "cat-file", "--batch-all-objects", "--batch-check", cwd=repository
    ).splitlines()
    blobs = [line.split()[0] for line in objects if line.split()[1] == "blob"]
    assert blobs
    for blob in blobs:
        (repository / "objects" / blob[:2] / blob[2:]).unlink()


@pytest.mark.integration
def test_a_dry_run_downloads_no_file_contents_or_history(git_project):
    # Downloading the published site (its files, and their history) is slow,
    # and comparing it needs only the paths and hashes in its latest tree.

    # given: a published site, whose remote no longer has its file contents
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)
    (build_dir / "index.html").write_text("<h1>Updated</h1>")
    gh_pages_publish(build_dir, {}, project)
    _delete_file_contents(remote)

    # when: the site changes
    (build_dir / "materials" / "hw01.pdf").unlink()
    (build_dir / "CNAME").write_text("dsc40b.com")
    changes = gh_pages_publish(build_dir, {}, project, dry_run=True)

    # then: the changes are still found
    assert changes == [
        Change("added", "CNAME"),
        Change("deleted", "materials/hw01.pdf"),
    ]


@pytest.mark.integration
def test_a_publish_keeps_the_remote_whole(git_project):
    # the remote's history and files survive publishing from a partial fetch
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)
    (build_dir / "materials" / "hw01.pdf").unlink()
    (build_dir / "index.html").write_text("<h1>Updated</h1>")

    gh_pages_publish(build_dir, {}, project)

    assert _branch_commits(remote, "gh-pages") == 2
    assert _branch_files(remote, "gh-pages") == ["index.html"]
    assert _git("show", "gh-pages~1:materials/hw01.pdf", cwd=remote) == "hw01"
    _git("fsck", "--strict", cwd=remote)


@pytest.mark.integration
def test_a_publish_works_with_a_remote_that_serves_only_whole_fetches(git_project):
    project, build_dir, remote = git_project
    _git("config", "uploadpack.allowFilter", "false", cwd=remote)
    gh_pages_publish(build_dir, {}, project)
    (build_dir / "index.html").write_text("<h1>Updated</h1>")

    assert gh_pages_publish(build_dir, {}, project, dry_run=True) == [
        Change("modified", "index.html")
    ]
    gh_pages_publish(build_dir, {}, project)
    assert _git("show", "gh-pages:index.html", cwd=remote) == "<h1>Updated</h1>"


# preparing: fetching the branch while the site builds ================================


@pytest.mark.integration
def test_a_prepared_publish_pushes_the_site_built_after_the_fetch(git_project):
    # given: the branch is fetched before the site is (re)built
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)
    with gh_pages_prepare({}, project) as prepared:
        (build_dir / "index.html").write_text("<h1>Rebuilt</h1>")
        (build_dir / "materials" / "hw01.pdf").unlink()

        # when
        changes = gh_pages_publish(build_dir, {}, project, prepared=prepared)

    # then
    assert changes == [
        Change("modified", "index.html"),
        Change("deleted", "materials/hw01.pdf"),
    ]
    assert _branch_files(remote, "gh-pages") == ["index.html"]
    assert _branch_commits(remote, "gh-pages") == 2


@pytest.mark.integration
def test_a_prepared_dry_run_reports_changes_and_pushes_nothing(git_project, tmp_path):
    project, build_dir, remote = git_project
    config = {"url": str(remote), "branch": "site"}

    with git_prepare(config, project, dry_run=True) as prepared:
        changes = git_publish(
            build_dir, config, project, dry_run=True, prepared=prepared
        )

    assert changes == [
        Change("added", "index.html"),
        Change("added", "materials/hw01.pdf"),
    ]
    assert _git("branch", "--list", cwd=remote) == ""


@pytest.mark.integration
def test_closing_a_preparation_removes_its_repository(git_project):
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)

    with gh_pages_prepare({}, project, dry_run=True) as prepared:
        directory = prepared.directory
        prepared.wait()
        assert (directory / ".git").is_dir()

    assert not directory.exists()


class _SlowLsRemote:
    """Runs commands with subprocess.Popen, but runs `git ls-remote` as a
    `sleep` that would take a minute (a fetch stuck on the network)."""

    def __init__(self):
        self.processes = []

    def __call__(self, args, **kwargs):
        if "ls-remote" in args:
            args = ["sleep", "60"]
        process = subprocess.Popen(args, **kwargs)
        self.processes.append(process)
        return process


@pytest.mark.integration
def test_closing_a_preparation_stops_its_fetch_at_once(git_project):
    # given: a fetch in progress
    project, build_dir, remote = git_project
    popen = _SlowLsRemote()
    checkout = Checkout(str(remote), "the remote", "gh-pages", "gh-pages", popen=popen)
    while len(popen.processes) < 3:  # git init, git remote add, the sleep
        time.sleep(0.01)

    # when
    started = time.monotonic()
    checkout.close()

    # then: the fetch is stopped (not waited for), and nothing is left behind
    assert time.monotonic() - started < 10
    assert all(process.poll() is not None for process in popen.processes)
    assert not checkout.directory.exists()


@pytest.mark.integration
def test_a_prepared_publish_says_when_the_remote_cannot_be_read(git_project):
    # given: preparing doesn't fail at once when the remote can't be read
    project, build_dir, remote = git_project
    _git("remote", "set-url", "origin", str(remote.parent / "missing.git"), cwd=project)

    with gh_pages_prepare({}, project) as prepared:
        # when / then: publishing fails as it would unprepared, without pushing
        with pytest.raises(Error) as excinfo:
            gh_pages_publish(build_dir, {}, project, prepared=prepared)

    message = str(excinfo.value)
    assert 'could not read branch "gh-pages"' in message
    assert "push" not in message


def test_preparing_checks_the_config_at_once(tmp_path):
    with pytest.raises(Error) as excinfo:
        git_prepare({}, tmp_path)

    assert 'needs a "branch"' in str(excinfo.value)


@pytest.mark.integration
def test_preparing_checks_the_git_identity_at_once(git_project, tmp_path, monkeypatch):
    project, build_dir, remote = git_project
    _git("config", "--unset", "user.name", cwd=project)
    empty = tmp_path / "empty-gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_COMMITTER_NAME", raising=False)

    with pytest.raises(Error) as excinfo:
        gh_pages_prepare({}, project)

    assert "user_name" in str(excinfo.value)


@pytest.mark.integration
def test_a_publish_does_not_replace_commits_pushed_since_its_fetch(git_project):
    # given: the branch moves after it was fetched
    project, build_dir, remote = git_project
    gh_pages_publish(build_dir, {}, project)
    with gh_pages_prepare({}, project) as prepared:
        prepared.wait()
        (build_dir / "index.html").write_text("<h1>Someone else's</h1>")
        gh_pages_publish(build_dir, {}, project)
        (build_dir / "index.html").write_text("<h1>Ours</h1>")

        # when / then
        with pytest.raises(Error):
            gh_pages_publish(build_dir, {}, project, prepared=prepared)

    # then: their commit is still there
    assert _branch_commits(remote, "gh-pages") == 2
    assert _git("show", "gh-pages:index.html", cwd=remote) == (
        "<h1>Someone else's</h1>"
    )


@pytest.mark.integration
def test_a_publish_does_not_replace_a_branch_made_since_it_found_none(git_project):
    # given: the branch is made after preparing found that it didn't exist
    project, build_dir, remote = git_project
    with gh_pages_prepare({}, project) as prepared:
        prepared.wait()
        gh_pages_publish(build_dir, {}, project)
        (build_dir / "index.html").write_text("<h1>Ours</h1>")

        # when / then: an orphan would replace its history
        with pytest.raises(Error):
            gh_pages_publish(build_dir, {}, project, prepared=prepared)

    assert _branch_commits(remote, "gh-pages") == 1
    assert _git("show", "gh-pages:index.html", cwd=remote) == "<h1>Home</h1>"


def test_a_publish_result_as_a_dict():
    result = PublishResult(
        target="github",
        strategy="gh-pages",
        dry_run=True,
        changes=[Change("added", "CNAME")],
    )

    assert result.to_dict() == {
        "strategy": "gh-pages",
        "dry_run": True,
        "changes": [{"status": "added", "path": "CNAME"}],
    }
    assert PublishResult("s", "rsync", False, None).to_dict()["changes"] is None


def test_a_change_as_a_dict():
    assert Change("deleted", "old.html").to_dict() == {
        "status": "deleted",
        "path": "old.html",
    }


# rsync strategy =======================================================================


class _Recorder:
    """A fake command runner that records the commands it is given."""

    def __init__(self):
        self.commands = []

    def __call__(self, cmd, **kwargs):
        self.commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)


def _not_installed(cmd, **kwargs):
    """A fake command runner for a machine without the program."""
    raise FileNotFoundError(2, "No such file or directory", cmd[0])


def test_rsync_mirrors_the_build_directory_deleting_stale_files(tmp_path):
    run = _Recorder()

    rsync_publish(
        tmp_path / "build",
        {"host": "example.com", "remote_path": "/var/www/course", "user": "deploy"},
        tmp_path,
        run=run,
    )

    assert run.commands == [
        [
            "rsync",
            "-az",
            "--progress",
            "--delete",
            f"{tmp_path / 'build'}/",
            "deploy@example.com:/var/www/course",
        ]
    ]


def test_rsync_with_delete_false_keeps_stale_files(tmp_path):
    run = _Recorder()

    rsync_publish(
        tmp_path / "build",
        {"host": "example.com", "remote_path": "/srv", "delete": False},
        tmp_path,
        run=run,
    )

    assert "--delete" not in run.commands[0]


def test_rsync_without_user_uses_host_only(tmp_path):
    run = _Recorder()

    rsync_publish(
        tmp_path / "build",
        {"host": "example.com", "remote_path": "/srv"},
        tmp_path,
        run=run,
    )

    assert run.commands[0][-1] == "example.com:/srv"


def test_rsync_not_installed_is_a_clear_error(tmp_path):
    with pytest.raises(Error) as excinfo:
        rsync_publish(
            tmp_path / "build",
            {"host": "example.com", "remote_path": "/srv"},
            tmp_path,
            run=_not_installed,
        )

    assert "rsync" in str(excinfo.value)


@pytest.mark.parametrize("missing", ["host", "remote_path"])
def test_rsync_requires_host_and_remote_path(tmp_path, missing):
    config = {"host": "example.com", "remote_path": "/srv"}
    del config[missing]

    with pytest.raises(Error, match=missing):
        rsync_publish(tmp_path / "build", config, tmp_path, run=_Recorder())


def test_rsync_uses_options_that_macos_rsync_accepts(tmp_path):
    # macOS's rsync (openrsync) rejects --info=progress2
    run = _Recorder()

    rsync_publish(
        tmp_path, {"host": "example.com", "remote_path": "/var/www"}, tmp_path, run=run
    )

    (cmd,) = run.commands
    assert "--progress" in cmd
    assert not any(arg.startswith("--info") for arg in cmd)


class _Itemizer:
    """A fake command runner for an rsync dry run, which prints *output*."""

    def __init__(self, output):
        self.output = output
        self.commands = []
        self.kwargs = []

    def __call__(self, cmd, **kwargs):
        self.commands.append(cmd)
        self.kwargs.append(kwargs)
        return subprocess.CompletedProcess(cmd, 0, stdout=self.output, stderr="")


# as printed by rsync 3 (11 flags) and macOS's openrsync (9 flags)
_ITEMIZED = """\
*deleting   old.html
*deleting   retired/
<f+++++++++ materials/hw02.pdf
<f.st...... index.html
.f..t...... unchanged.html
cd+++++++++ materials/
<f+++++++ notes on café.html
>f.s..... styles.css
"""


def test_an_rsync_dry_run_reports_its_itemized_changes(tmp_path):
    run = _Itemizer(_ITEMIZED)

    changes = rsync_publish(
        tmp_path,
        {"host": "example.com", "remote_path": "/var/www"},
        tmp_path,
        run=run,
        dry_run=True,
    )

    # (directories, and files whose contents don't change, are left out)
    assert changes == [
        Change("modified", "index.html"),
        Change("added", "materials/hw02.pdf"),
        Change("added", "notes on café.html"),
        Change("deleted", "old.html"),
        Change("modified", "styles.css"),
    ]
    (cmd,) = run.commands
    assert cmd[:4] == ["rsync", "-az", "--dry-run", "--itemize-changes"]
    assert "--delete" in cmd
    assert "--progress" not in cmd
    assert run.kwargs[0]["capture_output"] is True


def test_an_rsync_publish_does_not_report_its_changes(tmp_path):
    result = rsync_publish(
        tmp_path,
        {"host": "example.com", "remote_path": "/var/www"},
        tmp_path,
        run=_Recorder(),
    )

    assert result is None


def test_an_rsync_dry_run_with_nothing_to_change_reports_no_changes(tmp_path):
    changes = rsync_publish(
        tmp_path,
        {"host": "example.com", "remote_path": "/var/www"},
        tmp_path,
        run=_Itemizer(""),
        dry_run=True,
    )

    assert changes == []


def test_a_failing_rsync_is_a_clear_error(tmp_path):
    def failing(cmd, **kwargs):
        raise subprocess.CalledProcessError(12, cmd)

    with pytest.raises(Error) as excinfo:
        rsync_publish(
            tmp_path,
            {"host": "example.com", "remote_path": "/var/www"},
            tmp_path,
            run=failing,
        )

    assert str(excinfo.value) == (
        "rsync to example.com:/var/www failed with exit status 12 (its output is "
        "above)."
    )


# unknown options ======================================================================


def test_gh_pages_rejects_an_unknown_option(tmp_path):
    with pytest.raises(Error) as excinfo:
        gh_pages_publish(tmp_path, {"brach": "site"}, tmp_path)

    assert str(excinfo.value) == (
        'The gh-pages publish strategy has no option "brach". Its options are '
        "branch, message, repository, user_email, user_name."
    )


def test_git_rejects_an_unknown_option(tmp_path):
    with pytest.raises(Error) as excinfo:
        git_publish(tmp_path, {"branch": "site", "remot": "origin"}, tmp_path)

    assert str(excinfo.value) == (
        'The git publish strategy has no option "remot". Its options are '
        "branch, message, remote, url, user_email, user_name."
    )


def test_rsync_rejects_an_unknown_option(tmp_path):
    run = _Recorder()

    with pytest.raises(Error) as excinfo:
        rsync_publish(
            tmp_path,
            {"host": "example.com", "remote_path": "/srv", "dleete": False},
            tmp_path,
            run=run,
        )

    assert str(excinfo.value) == (
        'The rsync publish strategy has no option "dleete". Its options are '
        "delete, host, remote_path, user."
    )
    assert run.commands == []


# option types =========================================================================

_PROJECT_CONFIG = """\
course:
  name: DSC 40B
  title: Test Course
  term: Winter 2025
  first_week_start: 2025-01-06
  timezone: America/Los_Angeles
website:
  theme:
    use: default
    config: {rebuild_tailwind: false}
  content_directory: content
  build_directory: _build
"""


@pytest.mark.parametrize(
    "written",
    ["no", "off", '"false"', '"${ vars.keep_old }"'],
    ids=["yaml11-no", "yaml11-off", "quoted-false", "from-vars"],
)
def test_rsync_delete_written_as_false_does_not_delete(tmp_path, written):
    # given: a project whose rsync target says not to delete, in a way that
    # reaches the strategy as a string
    (tmp_path / "content").mkdir()
    (tmp_path / "automata.yaml").write_text(
        _PROJECT_CONFIG + "vars:\n  keep_old: false\n"
        "publish:\n  server:\n    strategy: rsync\n"
        f"    config: {{host: h, remote_path: /srv, delete: {written}}}\n",
    )
    config = Automata(tmp_path).config.publish["server"]["config"]
    run = _Recorder()

    # when / then: it is refused, and rsync isn't run
    with pytest.raises(Error, match='"delete" must be true or false'):
        rsync_publish(tmp_path / "_build", config, tmp_path, run=run)
    assert run.commands == []


@pytest.mark.parametrize(
    "publish, config",
    [
        (rsync_publish, {"host": "h", "remote_path": 2026}),
        (rsync_publish, {"host": "h", "remote_path": "/srv", "user": 7}),
        (git_publish, {"branch": 2026}),
        (git_publish, {"branch": "site", "message": 2026}),
        (git_publish, {"branch": "site", "url": ["x"]}),
        (git_publish, {"branch": "site", "user_name": 1.5}),
        (gh_pages_publish, {"branch": 2026}),
        (gh_pages_publish, {"message": True}),
    ],
)
def test_an_option_of_the_wrong_type_is_a_clear_error(tmp_path, publish, config):
    # (before anything is run)
    run = _Recorder()
    options = {"run": run} if publish is rsync_publish else {}

    with pytest.raises(Error, match=r'publish strategy\'s "\w+" must be a string'):
        publish(tmp_path, config, tmp_path, **options)
    assert run.commands == []


def test_a_number_where_a_string_belongs_says_to_quote_it(tmp_path):
    with pytest.raises(Error) as excinfo:
        git_publish(tmp_path, {"branch": 2026}, tmp_path)

    assert str(excinfo.value) == (
        'The git publish strategy\'s "branch" must be a string, not 2026 (quote it '
        'in automata.yaml: "2026").'
    )


# rsync against a real rsync ===========================================================

# stands in for ssh, running the command it is given in a shell, as sshd does
# (skipping its options and the host)
_FAKE_SSH = """\
#!/bin/sh
while [ "${1#-}" != "$1" ]; do
  case "$1" in -l|-p|-e|-i|-o) shift ;; esac
  shift
done
shift
exec sh -c "$*"
"""


@pytest.mark.integration
@pytest.mark.parametrize(
    "name", ["My Course", "$(touch PWNED)", "it's; touch PWNED", "*"]
)
def test_rsync_publishes_to_a_remote_path_with_spaces_or_shell_syntax(tmp_path, name):
    # given: a built site, a "remote" directory whose name the remote shell
    # would split or run, and a fake ssh that runs commands as sshd does
    build = tmp_path / "build"
    build.mkdir()
    (build / "index.html").write_text("hi")
    server = tmp_path / "server"
    server.mkdir()
    ssh = tmp_path / "ssh"
    ssh.write_text(_FAKE_SSH)
    ssh.chmod(0o755)

    def run(cmd, **kwargs):
        env = {**kwargs.pop("env"), "RSYNC_RSH": str(ssh)}
        return subprocess.run(cmd, cwd=server, env=env, **kwargs)

    # when
    rsync_publish(
        build,
        {"host": "example.edu", "remote_path": f"{server / name}"},
        tmp_path,
        run=run,
    )

    # then: the site is in that directory, and nothing ran
    assert (server / name / "index.html").read_text() == "hi"
    assert not (server / "PWNED").exists()
    assert not (tmp_path / "PWNED").exists()


@pytest.mark.parametrize(
    "remote_path, quoted",
    [
        ("/srv/www", "/srv/www"),
        ("/srv/My Course", "'/srv/My Course'"),
        ("~/public_html", "~/public_html"),
        ("~deploy/my site", "~deploy'/my site'"),
        ("~", "~"),
    ],
)
def test_rsync_quotes_the_remote_path_but_not_its_home(tmp_path, remote_path, quoted):
    run = _Recorder()

    rsync_publish(
        tmp_path, {"host": "h", "remote_path": remote_path}, tmp_path, run=run
    )

    assert run.commands[0][-1] == f"h:{quoted}"


def test_a_failing_rsync_dry_run_says_why(tmp_path):
    # given: rsync fails, as it does when ssh rejects the key; in a dry run
    # its output is captured
    def run(cmd, **kwargs):
        raise subprocess.CalledProcessError(
            255,
            cmd,
            output="",
            stderr="deploy@example.edu: Permission denied (publickey).\n",
        )

    # when
    with pytest.raises(Error) as excinfo:
        rsync_publish(
            tmp_path / "build",
            {"host": "example.edu", "user": "deploy", "remote_path": "/srv/www"},
            tmp_path,
            run=run,
            dry_run=True,
        )

    # then: the error carries the reason, since nothing printed it
    assert str(excinfo.value) == (
        "rsync to deploy@example.edu:/srv/www failed with exit status 255: "
        "deploy@example.edu: Permission denied (publickey)."
    )


def test_an_rsync_dry_run_keeps_leading_spaces_in_names(tmp_path):
    # given: rsync's itemized output (as macOS's openrsync prints it) for a
    # new file named " lead.txt", and a deleted one named "  old.txt"
    run = _Itemizer("*deleting   old.txt\n<f+++++++  lead.txt\n<f+++++++ index.html\n")

    # when
    changes = rsync_publish(
        tmp_path / "build",
        {"host": "h", "remote_path": "/srv"},
        tmp_path,
        run=run,
        dry_run=True,
    )

    # then
    assert changes == [
        Change("deleted", "  old.txt"),
        Change("added", " lead.txt"),
        Change("added", "index.html"),
    ]
