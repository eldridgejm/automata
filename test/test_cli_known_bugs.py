"""Tests for bugs found in automata's CLI, serve, publish and archive.

Each test asserts the correct behavior and is marked xfail(strict=True) until
its bug is fixed. Git tests run real git against local bare repositories (and
are marked integration, as in test/test_publish.py); no test touches the
network or a real remote, and servers listen on port 0 and are shut down.
"""

import datetime
import http.client
import json
import os
import subprocess
import threading
from pathlib import Path

import pytest
from typer.testing import CliRunner

from automata import Automata
from automata._serve import LiveReload, Rebuilder, make_server, snapshot
from automata.cli import app
from automata.exceptions import Error
from automata.publish import Change, _git, _rsync

runner = CliRunner()

NOW = datetime.datetime(2025, 1, 8, 12)

_CONFIG = """\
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


def _write_project(directory: Path, extra: str = "") -> Path:
    """A minimal project in *directory*: an automata.yaml (with *extra*
    appended) and a content directory with a home page."""
    (directory / "content").mkdir(parents=True, exist_ok=True)
    (directory / "automata.yaml").write_text(_CONFIG + extra)
    (directory / "content" / "index.md").write_text("# Home\n")
    return directory


def _git_cmd(*args: str, cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout


def _bare_repo(path: Path, reject_pushes: bool = False) -> Path:
    """A local bare repository at *path*, standing in for a remote; if
    *reject_pushes*, its pre-receive hook rejects every push."""
    _git_cmd("init", "--bare", "--quiet", str(path), cwd=path.parent)
    if reject_pushes:
        hook = path / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho rejected >&2\nexit 1\n")
        hook.chmod(0o755)
    return path


def _git_global_config(monkeypatch, directory: Path, extra: str = "") -> None:
    """Point git's global config at a scratch file holding a committer
    identity (and *extra*), so that the user's own config isn't used."""
    config = directory / "global-gitconfig"
    config.write_text(f"[user]\n\tname = Tester\n\temail = t@example.com\n{extra}")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")


def _branch_files(remote: Path, branch: str) -> list[str]:
    return sorted(_git_cmd("ls-tree", "-r", "--name-only", branch, cwd=remote).split())


class _Recorder:
    """A fake command runner that records the commands it is given."""

    def __init__(self, stdout: str = ""):
        self.commands: list[list[str]] = []
        self.stdout = stdout

    def __call__(self, cmd, **kwargs):
        self.commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, self.stdout, "")


def _request(build: Path, base_path: str, method: str, path: str):
    """The (status, Location) of a *method* request for *path* to a server for
    *build* under *base_path* (on a free port, shut down afterwards)."""
    server = make_server(build, base_path, LiveReload(), 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        connection = http.client.HTTPConnection(
            "127.0.0.1", server.server_address[1], timeout=5
        )
        connection.request(method, path)
        response = connection.getresponse()
        response.read()
        connection.close()
        return response.status, response.getheader("Location")
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.xfail(
    strict=True,
    reason="bug: rsync treats string 'no'/'off'/'false'/'False' delete as true",
)
@pytest.mark.parametrize(
    "written",
    ["no", "off", '"false"', '"${ vars.keep_old }"'],
    ids=["yaml11-no", "yaml11-off", "quoted-false", "from-vars"],
)
def test_rsync_delete_written_as_false_does_not_delete(tmp_path, written):
    # given: a project whose rsync target says not to delete, in a way that
    # reaches the strategy as a string
    project = _write_project(
        tmp_path,
        "vars:\n  keep_old: false\n"
        "publish:\n  server:\n    strategy: rsync\n"
        f"    config: {{host: h, remote_path: /srv, delete: {written}}}\n",
    )
    config = Automata(project).config.publish["server"]["config"]
    run = _Recorder()

    # when: it is published (or refused)
    try:
        _rsync.publish(project / "_build", config, project, run=run)
    except Error:
        return  # refusing a delete that isn't a bool is fine too

    # then: rsync isn't told to delete
    assert "--delete" not in run.commands[0]


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True,
    reason="bug: git publish skips files matched by .gitignore / global excludes",
)
def test_git_publishes_files_that_git_would_ignore(tmp_path, monkeypatch):
    # given: a global excludes file like many people have, and a build that
    # holds a .gitignore of its own
    excludes = tmp_path / "global-ignore"
    excludes.write_text("*.zip\n*.log\n")
    _git_global_config(monkeypatch, tmp_path, f"[core]\n\texcludesFile = {excludes}\n")
    remote = _bare_repo(tmp_path / "remote.git")
    build = tmp_path / "build"
    (build / "hw01").mkdir(parents=True)
    (build / "index.html").write_text("<p>home</p>")
    (build / "hw01" / "starter.zip").write_bytes(b"PK")
    (build / "hw01" / "output.log").write_text("log")
    (build / ".gitignore").write_text("*.pdf\n")
    (build / "hw01" / "hw01.pdf").write_bytes(b"%PDF")

    # when
    _git.publish(build, {"url": str(remote), "branch": "site"}, tmp_path)

    # then: the branch holds the whole build
    assert _branch_files(remote, "site") == [
        ".gitignore",
        "hw01/hw01.pdf",
        "hw01/output.log",
        "hw01/starter.zip",
        "index.html",
    ]


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True, reason="bug: a token in the git url is printed in publish errors"
)
def test_a_token_in_the_url_is_not_printed_in_errors(tmp_path, monkeypatch):
    # given: a URL with a token, to a port where nothing listens (no network)
    _git_global_config(monkeypatch, tmp_path)
    build = tmp_path / "build"
    build.mkdir()
    (build / "index.html").write_text("hi")
    url = "https://x-access-token:ghp_SECRET123@127.0.0.1:9/org/site.git"

    # when: publishing fails to read the branch
    with pytest.raises(Error) as excinfo:
        _git.publish(build, {"url": url, "branch": "gh-pages"}, tmp_path)

    # then: the error says where, but not the token
    assert "127.0.0.1" in str(excinfo.value)
    assert "ghp_SECRET123" not in str(excinfo.value)


@pytest.mark.xfail(
    strict=True, reason="bug: serve never rebuilds a file saved during a build"
)
def test_a_page_saved_during_a_build_is_rebuilt(tmp_path):
    # given: a project, and a load whose build is interrupted by the user
    # saving the home page (once, after the page has been rendered)
    project = _write_project(tmp_path / "project")
    page = project / "content" / "index.md"
    page.write_text("# Version one\n")
    saved = []

    def load() -> Automata:
        loaded = Automata(project)

        def save(args):
            if not saved:
                page.write_text("# Version two\n")
                saved.append(True)

        loaded.hooks.on_render_post.register()(save)
        return loaded

    rebuilder = Rebuilder(
        load,
        root=project,
        content_dir=project / "content",
        build_dir=project / "_build",
        live=LiveReload(),
        current_time=NOW,
        echo=lambda message: None,
    )
    rebuilder.build()

    # when: the watcher next polls
    rebuilt = rebuilder.poll()

    # then: the saved page is rebuilt
    assert rebuilt
    assert "Version two" in (project / "_build" / "index.html").read_text()


@pytest.mark.xfail(
    strict=True, reason="bug: a failing rsync dry run drops rsync's captured stderr"
)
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
        _rsync.publish(
            tmp_path / "build",
            {"host": "example.edu", "user": "deploy", "remote_path": "/srv/www"},
            tmp_path,
            run=run,
            dry_run=True,
        )

    # then: the error carries the reason, since nothing printed it
    assert "Permission denied (publickey)" in str(excinfo.value)


@pytest.mark.xfail(
    strict=True,
    reason="bug: publish --json prints project/--current-time errors as text, not JSON",
)
@pytest.mark.parametrize("problem", ["no project", "bad current time", "bad yaml"])
def test_publish_json_prints_every_error_as_json(tmp_path, monkeypatch, problem):
    # given: a directory where publishing fails before building
    target = (
        "publish:\n  server: {strategy: rsync, config: {host: h, remote_path: /x}}\n"
    )
    args = ["publish", "--dry-run", "--json"]
    if problem != "no project":
        _write_project(tmp_path, target)
    if problem == "bad current time":
        args += ["--current-time", "nope"]
    if problem == "bad yaml":
        (tmp_path / "automata.yaml").write_text(_CONFIG + "vars: [oops\n")
    monkeypatch.chdir(tmp_path)

    # when
    result = runner.invoke(app, args)

    # then: the error is JSON, on stdout, with status 1
    assert result.exit_code == 1
    assert set(json.loads(result.stdout)) == {"error"}


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True,
    reason="bug: a failed target hides earlier published ones, and is not named",
)
def test_a_failed_target_does_not_hide_the_targets_published_before_it(
    tmp_path, monkeypatch
):
    # given: two git targets, the second of which rejects every push
    _git_global_config(monkeypatch, tmp_path)
    first = _bare_repo(tmp_path / "first.git")
    second = _bare_repo(tmp_path / "second.git", reject_pushes=True)
    project = _write_project(
        tmp_path / "project",
        "publish:\n"
        f"  first: {{strategy: git, config: {{url: {first}, branch: site}}}}\n"
        f"  second: {{strategy: git, config: {{url: {second}, branch: site}}}}\n",
    )
    monkeypatch.chdir(project)

    # when
    result = runner.invoke(app, ["publish"])

    # then: it fails, naming the target that failed, after saying the first
    # was published (as it was)
    assert result.exit_code == 1
    assert _branch_files(first, "site")
    assert "Published to first" in result.output
    assert "second" in result.output


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True,
    reason="bug: a nested git repo in the build is published as an empty gitlink",
)
def test_a_git_repository_inside_the_build_is_published_as_files(tmp_path, monkeypatch):
    # given: a build with a subdirectory that is a git repository (e.g. a
    # directory artifact copied with its .git)
    _git_global_config(monkeypatch, tmp_path)
    remote = _bare_repo(tmp_path / "remote.git")
    build = tmp_path / "build"
    (build / "demo").mkdir(parents=True)
    (build / "index.html").write_text("hi")
    _git_cmd("init", "--quiet", cwd=build / "demo")
    (build / "demo" / "page.html").write_text("demo")
    _git_cmd("add", ".", cwd=build / "demo")
    _git_cmd("commit", "--quiet", "-m", "demo", cwd=build / "demo")

    # when
    changes = _git.publish(build, {"url": str(remote), "branch": "site"}, tmp_path)

    # then: its files are published, and reported, as files
    assert _branch_files(remote, "site") == ["demo/page.html", "index.html"]
    assert changes == [Change("added", "demo/page.html"), Change("added", "index.html")]


@pytest.mark.xfail(
    strict=True, reason="bug: a symlink loop in the project crashes serve's watcher"
)
def test_a_snapshot_skips_a_symlink_loop(tmp_path):
    # given: a project with a symlink that points to itself
    (tmp_path / "notes.md").write_text("x")
    os.symlink("loop", tmp_path / "loop")

    # when
    files = snapshot(tmp_path, exclude=[])

    # then: it is skipped, rather than stopping the watcher
    assert set(files) == {tmp_path / "notes.md"}


@pytest.mark.xfail(
    strict=True,
    reason="bug: serve answers HEAD 404 under a base path (only GET is mapped)",
)
def test_serve_answers_head_under_the_base_path(tmp_path):
    # given: a built page, served under /course/
    (tmp_path / "index.html").write_text("<body>hi</body>")

    # when / then: HEAD finds what GET finds
    assert _request(tmp_path, "/course/", "GET", "/course/index.html")[0] == 200
    assert _request(tmp_path, "/course/", "HEAD", "/course/index.html")[0] == 200


@pytest.mark.xfail(
    strict=True,
    reason="bug: serve compares the base path with the percent-encoded request path",
)
@pytest.mark.parametrize(
    "base_path, requested",
    [("/my course/", "/my%20course/index.html"), ("/café/", "/caf%C3%A9/index.html")],
)
def test_serve_serves_under_a_base_path_with_spaces_or_unicode(
    tmp_path, base_path, requested
):
    # given: a built page, served under a base path a browser percent-encodes
    (tmp_path / "index.html").write_text("<body>hi</body>")

    # when / then
    assert _request(tmp_path, base_path, "GET", requested)[0] == 200


@pytest.mark.xfail(
    strict=True, reason="bug: serve 404s the base path without its trailing slash"
)
def test_serve_redirects_the_base_path_without_its_slash(tmp_path):
    # given: a built site, served under /course/
    (tmp_path / "index.html").write_text("<body>hi</body>")

    # when / then: /course redirects to /course/, as / does
    assert _request(tmp_path, "/course/", "GET", "/course") == (302, "/course/")


@pytest.mark.xfail(
    strict=True,
    reason="bug: serve --port outside 0-65535 is an OverflowError traceback",
)
@pytest.mark.parametrize("port", ["70000", "-1"])
def test_serve_with_an_impossible_port_is_a_clear_error(tmp_path, monkeypatch, port):
    # given: a project
    _write_project(tmp_path)
    monkeypatch.chdir(tmp_path)

    # when
    result = runner.invoke(app, ["serve", "--no-open", f"--port={port}"])

    # then: a usage error or an automata Error, not a crash
    assert result.exit_code in (1, 2)
    assert result.exception is None or isinstance(result.exception, SystemExit)


@pytest.mark.xfail(
    strict=True,
    reason="bug: archive to an unwritable path is a raw OSError, after building",
)
@pytest.mark.parametrize(
    "target",
    ["dir.zip", "a-file/out.zip", "a-file/out"],
    ids=["zip-is-a-directory", "zip-under-a-file", "directory-under-a-file"],
)
def test_archive_refuses_an_unwritable_path_before_building(tmp_path, target):
    # given: a project with one material, whose recipe records that it ran,
    # and paths that can't be archived to
    project = _write_project(tmp_path / "project")
    (project / "hw01").mkdir()
    (project / "hw01" / "publication.yaml").write_text(
        "artifacts:\n  notes.txt:\n"
        "    recipe: touch ../recipe-ran; echo hi > notes.txt\n"
    )
    (tmp_path / "dir.zip").mkdir()
    (tmp_path / "a-file").write_text("x")

    # when / then: an Error, before anything is built
    with pytest.raises(Error):
        Automata(project).archive(tmp_path / target)
    assert not (project / "recipe-ran").exists()


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True, reason="bug: a numeric git branch or message is a raw TypeError"
)
@pytest.mark.parametrize(
    "options",
    [{"branch": 2026}, {"branch": "site", "message": 2026}],
    ids=["branch", "message"],
)
def test_git_options_that_yaml_reads_as_numbers_work(tmp_path, monkeypatch, options):
    # given: a branch or message YAML reads as a number
    _git_global_config(monkeypatch, tmp_path)
    remote = _bare_repo(tmp_path / "remote.git")
    build = tmp_path / "build"
    build.mkdir()
    (build / "index.html").write_text("hi")

    # when: it is published (or refused, with an Error)
    try:
        _git.publish(build, {"url": str(remote), **options}, tmp_path)
    except Error:
        return

    # then: the branch is published to
    assert _branch_files(remote, str(options["branch"])) == ["index.html"]


@pytest.mark.xfail(
    strict=True, reason="bug: rsync dry run strips leading spaces from file names"
)
def test_an_rsync_dry_run_keeps_leading_spaces_in_names(tmp_path):
    # given: rsync's itemized output (as macOS's openrsync prints it) for a
    # new file named " lead.txt"
    run = _Recorder(stdout="<f+++++++  lead.txt\n<f+++++++ index.html\n")

    # when
    changes = _rsync.publish(
        tmp_path / "build",
        {"host": "h", "remote_path": "/srv"},
        tmp_path,
        run=run,
        dry_run=True,
    )

    # then
    assert changes == [Change("added", " lead.txt"), Change("added", "index.html")]


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True, reason="bug: a dangling symlink in the build is a raw shutil.Error"
)
def test_a_dangling_symlink_in_the_build_is_a_clear_error(tmp_path, monkeypatch):
    # given: a build with a symlink to a file that doesn't exist
    _git_global_config(monkeypatch, tmp_path)
    remote = _bare_repo(tmp_path / "remote.git")
    build = tmp_path / "build"
    build.mkdir()
    (build / "index.html").write_text("hi")
    os.symlink("missing.pdf", build / "latest.pdf")

    # when / then: publishing either works or raises an automata Error
    try:
        _git.publish(build, {"url": str(remote), "branch": "site"}, tmp_path)
    except Error:
        return
    assert "index.html" in _branch_files(remote, "site")


@pytest.mark.xfail(
    strict=True,
    reason="bug: serve only re-renders when a material in content changes",
)
def test_a_changed_material_under_the_content_directory_is_rebuilt(tmp_path):
    # given: a project with a publication under the content directory, built
    project = _write_project(tmp_path / "project")
    demo = project / "content" / "demos"
    demo.mkdir()
    (demo / "source.txt").write_text("version one\n")
    (demo / "publication.yaml").write_text(
        "artifacts:\n  out.txt:\n    recipe: cp source.txt out.txt\n"
    )
    rebuilder = Rebuilder(
        lambda: Automata(project),
        root=project,
        content_dir=project / "content",
        build_dir=project / "_build",
        live=LiveReload(),
        current_time=NOW,
        echo=lambda message: None,
    )
    rebuilder.build()

    # when: its recipe's source changes
    (demo / "source.txt").write_text("version two\n")
    rebuilder.poll()

    # then: the recipe runs again, as `automata build` would run it
    exported = next((project / "_build").rglob("out.txt"))
    assert exported.read_text() == "version two\n"
