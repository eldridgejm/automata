"""Tests for Automata.serve(): rebuilding on changes, and the live-reloading
server."""

import datetime
import errno
import http.client
import json
import os
import socket
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from automata import Automata
from automata._serve import LiveReload, Rebuilder, make_server, snapshot
from automata.exceptions import Error

_CONFIG = """\
course:
  name: DSC 40B
  title: Theoretical Foundations of Data Science II
  term: Winter 2025
  first_week_start: 2025-01-06
  timezone: America/Los_Angeles
website:
  theme:
    use: default
    config: {rebuild_tailwind: false}
  content_directory: content
  build_directory: _build
  base_path: BASE
"""

NOW = datetime.datetime(2025, 1, 8, 12)


def _project(tmp_path: Path, base_path: str = '"/"') -> Path:
    project = tmp_path / "project"
    (project / "content").mkdir(parents=True)
    (project / "automata.yaml").write_text(_CONFIG.replace("BASE", base_path))
    (project / "content" / "index.md").write_text("# Home\n")
    return project


class _Loads:
    """Loads the project, counting how often (each load is a full build)."""

    def __init__(self, path: Path):
        self.path, self.count = path, 0

    def __call__(self) -> Automata:
        self.count += 1
        return Automata(self.path)


def _rebuilder(project: Path, load=None) -> tuple[Rebuilder, LiveReload, list[str]]:
    live, messages = LiveReload(), []
    rebuilder = Rebuilder(
        load or _Loads(project),
        root=project,
        content_dir=project / "content",
        build_dir=project / "_build",
        live=live,
        current_time=NOW,
        echo=messages.append,
    )
    return rebuilder, live, messages


def _index(project: Path) -> str:
    return (project / "_build" / "index.html").read_text()


# watching for changes =================================================================


def test_a_snapshot_skips_the_build_directory_and_hidden_files(tmp_path):
    project = _project(tmp_path)
    (project / "_build").mkdir()
    (project / "_build" / "index.html").write_text("x")
    (project / ".git").mkdir()
    (project / ".git" / "HEAD").write_text("x")

    files = snapshot(project, exclude=[project / "_build"])

    assert set(files) == {project / "automata.yaml", project / "content" / "index.md"}


def test_a_snapshot_skips_ignored_directories(tmp_path):
    project = _project(tmp_path)
    (project / "_previous").mkdir()
    (project / "_previous" / "old.md").write_text("x")
    (project / "past-2024").mkdir()
    (project / "past-2024" / "old.md").write_text("x")

    files = snapshot(project, exclude=[], ignore=["_previous", "past-*"])

    assert set(files) == {project / "automata.yaml", project / "content" / "index.md"}


def test_a_snapshot_skips_a_symlink_loop(tmp_path):
    # given: a project with a symlink that points to itself
    (tmp_path / "notes.md").write_text("x")
    os.symlink("loop", tmp_path / "loop")

    # when
    files = snapshot(tmp_path, exclude=[])

    # then: it is skipped, rather than stopping the watcher
    assert set(files) == {tmp_path / "notes.md"}


@pytest.mark.parametrize("directory", ["venv", "node_modules", "lib/__pycache__"])
def test_a_snapshot_always_skips_tools_directories(tmp_path, directory):
    project = _project(tmp_path)
    (project / directory).mkdir(parents=True)
    (project / directory / "module.py").write_text("x")

    files = snapshot(project, exclude=[])

    assert set(files) == {project / "automata.yaml", project / "content" / "index.md"}


# rebuilding ===========================================================================


def test_every_full_build_uses_the_jobs_given(tmp_path):
    # given: a project whose build.jobs is 4, and loads that record each
    # project's build.jobs when it builds
    project = _project(tmp_path)
    (project / "automata.yaml").write_text(
        (project / "automata.yaml").read_text() + "build:\n  jobs: 4\n"
    )
    seen = []

    def load() -> Automata:
        loaded = Automata(project)
        loaded.hooks.on_render_pre.register()(
            lambda args: seen.append(loaded.config.build.jobs)
        )
        return loaded

    rebuilder = Rebuilder(
        load,
        root=project,
        content_dir=project / "content",
        build_dir=project / "_build",
        live=LiveReload(),
        current_time=NOW,
        echo=lambda message: None,
        jobs=1,
    )

    # when: it builds, and then (the configuration having changed) again
    rebuilder.build()
    rebuilder.build(full=True)

    # then
    assert seen == [1, 1]


def test_the_first_build_builds_the_site(tmp_path):
    project = _project(tmp_path)
    rebuilder, live, _ = _rebuilder(project)

    rebuilder.build()

    assert "Home" in _index(project)
    assert live.state() == (1, None)


def test_nothing_is_rebuilt_without_changes(tmp_path):
    project = _project(tmp_path)
    rebuilder, live, _ = _rebuilder(project)
    rebuilder.build()

    assert not rebuilder.poll()
    assert live.state() == (1, None)


def test_a_changed_page_only_rerenders_the_website(tmp_path):
    project = _project(tmp_path)
    loads = _Loads(project)
    rebuilder, live, _ = _rebuilder(project, loads)
    rebuilder.build()

    (project / "content" / "index.md").write_text("# Changed\n")
    (project / "content" / "new.md").write_text("# New\n")

    assert rebuilder.poll()
    assert "Changed" in _index(project)
    assert (project / "_build" / "new.html").exists()
    assert loads.count == 1
    assert live.state() == (2, None)


@pytest.mark.parametrize(
    "change",
    [
        lambda p: (p / "automata.yaml").write_text(
            (p / "automata.yaml").read_text() + "vars: {x: 1}\n"
        ),
        lambda p: (p / "content" / "index.md").unlink(),
        lambda p: (p / "notes.txt").write_text("outside the content directory"),
    ],
    ids=["configuration", "deleted page", "other file"],
)
def test_other_changes_reload_the_project_and_build_it_all(tmp_path, change):
    project = _project(tmp_path)
    loads = _Loads(project)
    rebuilder, live, _ = _rebuilder(project, loads)
    rebuilder.build()

    change(project)

    assert rebuilder.poll()
    assert loads.count == 2
    assert live.state()[0] == 2


def test_files_written_by_the_build_itself_are_not_changes(tmp_path):
    # recipes write their outputs into the materials' directories
    project = _project(tmp_path)

    class WritesAFile(_Loads):
        def __call__(self):
            automata = super().__call__()
            build = automata.build

            def build_and_write(**kwargs):
                build(**kwargs)
                (project / "homework.pdf").write_text("built by a recipe")

            automata.build = build_and_write
            return automata

    rebuilder, _, _ = _rebuilder(project, WritesAFile(project))
    rebuilder.build()

    assert not rebuilder.poll()


def test_a_page_saved_during_a_build_is_rebuilt(tmp_path):
    # given: a project, and a load whose build is interrupted by the user
    # saving the home page (once, after the page has been rendered)
    project = _project(tmp_path)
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

    rebuilder, _, _ = _rebuilder(project, load)
    rebuilder.build()

    # when: the watcher next polls
    rebuilt = rebuilder.poll()

    # then: the saved page is rebuilt
    assert rebuilt
    assert "Version two" in _index(project)


def _with_recipe(project: Path, directory: Path, recipe: str) -> Path:
    """Add a publication in *directory* (under *project*) whose notes.txt is
    built by *recipe*."""
    directory.mkdir(parents=True)
    (directory / "publication.yaml").write_text(
        f"artifacts:\n  notes.txt:\n    recipe: {recipe}\n"
    )
    return directory


def test_what_recipes_write_beside_their_outputs_is_not_a_change(tmp_path):
    # given: a recipe that rewrites a log (as LaTeX does) on every run, built
    # once already
    project = _project(tmp_path)
    _with_recipe(
        project, project / "notes", "date +%s%N > build.log; echo hi > notes.txt"
    )
    rebuilder, _, _ = _rebuilder(project)
    rebuilder.build()

    # when: it is built again
    rebuilder.build()

    # then: the log it rewrote isn't taken for a change
    assert not rebuilder.poll()


def test_a_publication_added_to_the_content_directory_is_reported(tmp_path):
    # given: a built project
    project = _project(tmp_path)
    rebuilder, _, messages = _rebuilder(project)
    rebuilder.build()

    # when: a publication.yaml appears in the content directory
    (project / "content" / "demos").mkdir()
    (project / "content" / "demos" / "publication.yaml").write_text("artifacts: {}\n")
    rebuilder.poll()

    # then: it isn't taken for a page; the full build reports the error
    assert any("content directory" in m for m in messages if m.startswith("Error"))


def test_a_changed_ignore_applies_to_the_next_poll(tmp_path):
    # given: a built project, whose ignore then gains a directory
    project = _project(tmp_path)
    (project / "scratch").mkdir()
    rebuilder, _, _ = _rebuilder(project)
    rebuilder.build()
    config = project / "automata.yaml"
    config.write_text(config.read_text() + "ignore: [scratch]\n")
    assert rebuilder.poll()

    # when: a file in that directory changes
    (project / "scratch" / "notes.txt").write_text("x")

    # then: it is not watched
    assert not rebuilder.poll()


def test_a_failed_build_is_reported_and_cleared_by_the_next(tmp_path):
    project = _project(tmp_path)
    rebuilder, live, messages = _rebuilder(project)
    rebuilder.build()
    config = project / "automata.yaml"
    good = config.read_text()

    config.write_text(good.replace("  term: Winter 2025\n", ""))
    rebuilder.poll()

    version, error = live.state()
    assert version == 2
    assert 'missing required key "term"' in error
    assert any('missing required key "term"' in m for m in messages)
    assert "Home" in _index(project)  # the last good build is still there

    config.write_text(good)
    rebuilder.poll()

    assert live.state() == (3, None)


# serving ==============================================================================


@pytest.fixture
def serve(tmp_path):
    """Serve a built project; returns a function that GETs a path from it."""
    servers = []

    def start(base_path='"/"'):
        project = _project(tmp_path, base_path)
        rebuilder, live, _ = _rebuilder(project)
        rebuilder.build()
        (project / "_build" / "style.css").write_text("body {}")
        server = make_server(project / "_build", base_path.strip('"'), live, port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        port = server.server_address[1]

        def get(path):
            return urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5)

        return get, live

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_served_pages_reload_themselves(serve):
    get, _ = serve()

    html = get("/index.html").read().decode()

    assert "Home" in html
    assert "/__automata__/events" in html


def test_other_files_are_served_as_they_are(serve):
    get, _ = serve()

    assert get("/style.css").read() == b"body {}"


def test_directories_serve_their_index(serve):
    get, _ = serve()

    assert "/__automata__/events" in get("/").read().decode()


def test_nothing_is_cached(serve):
    get, _ = serve()

    assert get("/style.css").headers["Cache-Control"] == "no-store"


def test_the_site_is_served_under_its_base_path(serve):
    get, _ = serve('"/course/"')

    response = get("/")

    assert response.url.endswith("/course/")
    assert "Home" in response.read().decode()
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        get("/elsewhere/index.html")
    assert excinfo.value.code == 404


def test_the_events_say_the_builds_version_and_error(serve):
    get, live = serve()
    events = get("/__automata__/events")

    first = _next_event(events)
    live.failed("It broke.")
    second = _next_event(events)

    assert first == {"version": 1, "error": None}
    assert second == {"version": 2, "error": "It broke."}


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


def test_serve_answers_head_under_the_base_path(tmp_path):
    # given: a built page, served under /course/
    (tmp_path / "index.html").write_text("<body>hi</body>")

    # when / then: HEAD finds what GET finds
    assert _request(tmp_path, "/course/", "GET", "/course/index.html")[0] == 200
    assert _request(tmp_path, "/course/", "HEAD", "/course/index.html")[0] == 200
    assert _request(tmp_path, "/course/", "HEAD", "/course/")[0] == 200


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


def test_serve_serves_files_with_encoded_names(tmp_path):
    (tmp_path / "my notes.txt").write_text("hi")

    assert _request(tmp_path, "/course/", "GET", "/course/my%20notes.txt")[0] == 200


def test_serve_redirects_the_base_path_without_its_slash(tmp_path):
    # given: a built site, served under /course/
    (tmp_path / "index.html").write_text("<body>hi</body>")

    # when / then: /course redirects to /course/, as / does
    assert _request(tmp_path, "/course/", "GET", "/course") == (302, "/course/")
    assert _request(tmp_path, "/my course/", "GET", "/") == (302, "/my%20course/")


def _next_event(response):
    lines = []
    while (line := response.readline().decode()) != "\n":
        lines.append(line)
    data = next(line for line in lines if line.startswith("data: "))
    return json.loads(data.removeprefix("data: "))


def test_serve_reports_a_port_in_use(tmp_path):
    project = _project(tmp_path)
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]

        with pytest.raises(Error) as excinfo:
            Automata(project).serve(port=port)

    assert f"Port {port} is in use" in str(excinfo.value)


def test_make_server_reports_any_failure_to_bind(tmp_path):
    from automata._serve import LiveReload, make_server

    # given a server that can't bind its port, as in a sandbox
    def forbidden(address, handler):
        raise PermissionError(errno.EPERM, "Operation not permitted")

    # when / then: it is an Error naming the port, not a raw OSError
    with pytest.raises(
        Error, match="Can't serve on port 8000: Operation not permitted"
    ):
        make_server(tmp_path, "/", LiveReload(), 8000, server_class=forbidden)


def _serve_once(project, **kwargs):
    """Run serve() until its first wait for changes."""
    from automata._serve import serve

    def stop(seconds):
        raise KeyboardInterrupt

    serve(
        project,
        port=0,
        current_time=NOW,
        verbose=False,
        echo=lambda m: None,
        sleep=stop,
        **kwargs,
    )


def test_serve_opens_the_site_in_a_browser(tmp_path):
    project = _project(tmp_path, '"/course/"')
    opened = []

    _serve_once(project, open_url=opened.append)

    assert len(opened) == 1
    assert opened[0].startswith("http://127.0.0.1:")
    assert opened[0].endswith("/course/")


def test_serve_can_leave_the_browser_alone(tmp_path):
    project = _project(tmp_path)

    _serve_once(project, open_url=None)  # (nothing to open it with)
