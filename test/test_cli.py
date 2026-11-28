"""Tests for the command-line interface."""

import contextlib
import datetime
import re
from textwrap import dedent

import pytest
from typer.testing import CliRunner

from automata.cli import app

runner = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A minimal project with one released homework; the cwd is set to it."""
    project = tmp_path / "project"
    project.mkdir()
    (project / "automata.yaml").write_text(
        dedent("""\
            website:
              theme:
                use: "default"
                config:
                  short_title: "Test"
                  long_title: "Test Course"
                  rebuild_tailwind: false
              content_directory: "content"
              build_directory: "_build"

            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
        """)
    )
    (project / "homeworks" / "hw01").mkdir(parents=True)
    (project / "homeworks" / "collection.yaml").write_text(
        "publication_schema:\n  required_artifacts:\n    - homework.pdf\n"
    )
    (project / "homeworks" / "hw01" / "publication.yaml").write_text(
        "artifacts:\n  homework.pdf:\n    path: homework.pdf\n"
    )
    (project / "homeworks" / "hw01" / "homework.pdf").write_text("hw1")
    (project / "content").mkdir()
    (project / "content" / "index.md").write_text("# Home")

    monkeypatch.chdir(project)
    return project


def _homework(project):
    """The homework's publication.yaml."""
    return project / "homeworks" / "hw01" / "publication.yaml"


def _invoke(*args):
    result = runner.invoke(app, list(args))
    assert result.exit_code == 0, result.output
    return result


# build ================================================================================


def test_build_builds_the_site(project):
    _invoke("build")

    assert (project / "_build" / "index.html").exists()
    assert (project / "_build" / "materials" / "materials.json").exists()


def test_build_reports_its_progress(project):
    import re

    result = _invoke("build")

    assert "Discovered 1 collection, 1 publication." in result.output
    assert "Built 1 artifact." in result.output
    assert re.search(r"Built the site in _build \(\d+\.\d s\)\.", result.output)
    assert "Skipped" not in result.output


def _recipes_project(project):
    """Add a publication with a recipe, and one not released yet."""
    pub = project / "notes" / "01-intro"
    pub.mkdir(parents=True)
    (project / "notes" / "collection.yaml").write_text(
        "publication_schema:\n  required_artifacts: [notes.pdf, later.pdf]\n"
    )
    (pub / "publication.yaml").write_text(
        "metadata: {}\nartifacts:\n"
        "  notes.pdf:\n    recipe: touch notes.pdf\n"
        "  later.pdf:\n    recipe: touch later.pdf\n"
        "    release_time: 2099-01-01 00:00:00\n"
    )


def test_build_summarizes_the_artifacts(project):
    _recipes_project(project)

    result = _invoke("build")

    # (and the homework, which has no recipe)
    assert "Built 2 artifacts (1 by its recipe)." in result.output
    assert "Skipped 1 artifact: 1 not released yet." in result.output
    # each recipe is shown only as it runs, on a terminal
    assert "Running the recipe" not in result.output


def test_verbose_build_says_which_recipe_each_output_is_from(project):
    _recipes_project(project)

    result = _invoke("build", "--verbose", "--jobs", "1")

    assert "Running the recipe for notes/01-intro/notes.pdf" in result.output
    assert (
        "  in working directory: notes/01-intro\n  $ touch notes.pdf" in result.output
    )


def _chatty_project(project):
    """Add a publication whose recipe prints something."""
    pub = project / "notes" / "01-intro"
    pub.mkdir(parents=True)
    (project / "notes" / "collection.yaml").write_text(
        "publication_schema:\n  required_artifacts: [notes.pdf]\n"
    )
    (pub / "publication.yaml").write_text(
        "metadata: {}\nartifacts:\n"
        "  notes.pdf:\n    recipe: echo making notes; touch notes.pdf\n"
    )


def test_verbose_parallel_build_names_each_recipe_just_before_its_output(project):
    _chatty_project(project)

    result = _invoke("build", "--verbose", "--jobs", "2")

    assert (
        "▶ Ran the recipe for notes/01-intro/notes.pdf\n"
        "  in working directory: notes/01-intro\n"
        "  $ echo making notes; touch notes.pdf\n"
        "making notes\n"
    ) in result.output


def test_after_a_failure_build_says_it_is_waiting_for_the_recipes_running(project):
    # given: a recipe that fails while another is running
    for name, recipe in [
        ("01-slow", "sleep 0.5; touch notes.pdf"),
        ("02-bad", "exit 1"),
    ]:
        pub = project / "notes" / name
        pub.mkdir(parents=True)
        (pub / "publication.yaml").write_text(
            f"metadata: {{}}\nartifacts:\n  notes.pdf:\n    recipe: {recipe}\n"
        )
    (project / "notes" / "collection.yaml").write_text(
        "publication_schema:\n  required_artifacts: [notes.pdf]\n"
    )

    # when
    result = runner.invoke(app, ["build", "--jobs", "2"])

    # then
    assert result.exit_code == 1
    assert (
        "A recipe failed: waiting for 1 recipe still running to finish "
        "(notes/01-slow/notes.pdf)…"
    ) in result.output
    assert "Building notes/02-bad/notes.pdf failed" in result.output


def _set_build_jobs(project, jobs):
    config = project / "automata.yaml"
    config.write_text(config.read_text() + f"\nbuild:\n  jobs: {jobs}\n")


@pytest.mark.parametrize(
    "config_jobs, options, verb",
    [
        (None, [], "Ran"),
        (1, [], "Running"),
        (1, ["--jobs", "2"], "Ran"),
        (4, ["-j", "1"], "Running"),
    ],
)
def test_jobs_comes_from_build_jobs_and_the_jobs_option_overrides_it(
    project, config_jobs, options, verb
):
    # given: (with --verbose, a recipe is named as it starts only when the
    # materials are built one at a time)
    _chatty_project(project)
    if config_jobs is not None:
        _set_build_jobs(project, config_jobs)

    # when
    result = _invoke("build", "--verbose", *options)

    # then
    assert f"▶ {verb} the recipe for notes/01-intro/notes.pdf" in result.output


@pytest.mark.parametrize(
    "command",
    [
        ["build"],
        ["publish", "--dry-run"],
        ["serve"],
        ["archive"],
        ["pipeline", "build-materials"],
        ["pipeline", "export-materials"],
    ],
)
def test_the_commands_that_build_take_jobs(project, command):
    result = runner.invoke(app, [*command, "--jobs", "0"])

    assert result.exit_code == 2
    assert "--jobs" in result.output


@pytest.mark.parametrize("port", ["70000", "-1"])
def test_serve_with_an_impossible_port_is_a_usage_error(project, port):
    result = runner.invoke(app, ["serve", "--no-open", f"--port={port}"])

    assert result.exit_code == 2
    assert "--port" in result.output


def test_verbose_build_says_which_artifacts_were_skipped(project):
    _recipes_project(project)

    result = _invoke("build", "--verbose", "--current-time", "2098-12-25T00:00:00")

    assert (
        "○ Skipped notes/01-intro/later.pdf: not released yet (releases "
        "Thu 2099-01-01 00:00, in 7 days)" in result.output
    )


def test_build_lists_skipped_artifacts_only_when_verbose(project):
    _recipes_project(project)

    result = _invoke("build")

    assert "Skipped 1 artifact: 1 not released yet." in result.output
    assert "later.pdf" not in result.output


def test_build_progress_shows_the_running_recipe_as_a_status(project):
    from automata import Automata
    from automata.cli import _BuildProgress

    _recipes_project(project)
    automata = Automata(project)
    lines, statuses = [], []
    _BuildProgress(automata, echo=lines.append, status=statuses.append)

    automata.build()

    from rich.text import Text

    shown = [Text.from_markup(s).plain if s else s for s in statuses]
    assert shown[0] == "Discovering materials…"
    assert any(
        "running the recipe for notes/01-intro/notes.pdf" in s for s in shown[:-1]
    )
    assert "Rendering the website…" in shown
    assert shown[-1] is None
    assert not any("running the recipe" in line.lower() for line in lines)


def test_publish_reports_the_builds_progress(publishing_project):
    result = _invoke("publish")

    assert "Discovered" in result.output
    assert "Built the site in" in result.output


def test_build_accepts_current_time(project):
    result = _invoke("build", "--current-time", "2025-01-01T00:00:00")

    assert "2025-01-01 00:00:00" in result.output
    assert (project / "_build" / "index.html").exists()


def test_current_time_with_an_offset_is_converted_to_the_course_time_zone(
    project, machine_in_utc
):
    result = _invoke("build", "--current-time", "2025-01-01T00:00:00+00:00")

    # (the course is in Los Angeles, eight hours behind UTC in January)
    assert "Running as if it is currently 2024-12-31 16:00:00\n" in result.output
    assert (project / "_build" / "index.html").exists()


# pipeline steps =======================================================================


@pytest.mark.parametrize(
    "command", ["clean-build-directory", "build-materials", "export", "render-website"]
)
def test_the_pipeline_stages_are_only_under_pipeline(project, command):
    result = runner.invoke(app, [command])

    assert result.exit_code != 0
    assert "No such command" in result.output


def test_clean_build_directory_empties_the_build_directory(project):
    (project / "_build").mkdir()
    (project / "_build" / "stale.html").write_text("stale")

    _invoke("pipeline", "clean")

    assert not (project / "_build" / "stale.html").exists()


def test_build_materials_runs(project):
    result = _invoke("pipeline", "build-materials")

    assert "Materials built." in result.output


def test_export_writes_materials(project):
    import json

    _invoke("pipeline", "export-materials")

    materials_json = project / "_build" / "materials" / "materials.json"
    artifacts = json.loads(materials_json.read_text())["collections"]["homeworks"][
        "publications"
    ]["hw01"]["artifacts"]
    # relative to the build directory, as the website links to them
    assert artifacts["homework.pdf"]["path"] == "materials/homeworks/hw01/homework.pdf"


def test_export_materials_writes_to_another_directory(project, tmp_path):
    out = tmp_path / "materials"

    _invoke("pipeline", "export-materials", "--to", str(out))

    assert (out / "materials.json").exists()
    assert (out / "homeworks" / "hw01" / "homework.pdf").exists()
    assert not (project / "_build" / "materials").exists()


@pytest.mark.parametrize(
    "hold_back",
    [
        lambda project: _schedule_homework(project, "2099-01-01 00:00:00"),
        lambda project: _mark_homework_not_ready(project),
    ],
    ids=["not released yet", "not ready"],
)
def test_export_materials_all_includes_what_isnt_released(project, tmp_path, hold_back):
    hold_back(project)
    some, every = tmp_path / "some", tmp_path / "all"

    _invoke("pipeline", "export-materials", "--to", str(some))
    _invoke("pipeline", "export-materials", "--all", "--to", str(every))

    assert not (some / "homeworks" / "hw01" / "homework.pdf").exists()
    assert (every / "homeworks" / "hw01" / "homework.pdf").exists()


# archive ==============================================================================


def _zip_names(path):
    import zipfile

    with zipfile.ZipFile(path) as archive:
        return set(archive.namelist())


def test_archive_zips_the_materials(project, tmp_path):
    zip_path = tmp_path / "materials.zip"

    result = _invoke("archive", str(zip_path))

    names = _zip_names(zip_path)
    # everything in one folder, named after the zip
    assert "materials/materials.json" in names
    assert "materials/homeworks/hw01/homework.pdf" in names
    assert "Archived 1 artifact to" in result.output
    assert not (project / "_build").exists()


def test_archive_to_a_directory(project, tmp_path):
    out = tmp_path / "_preview" / "materials"

    result = _invoke("archive", "--all", str(out))

    assert (out / "materials.json").exists()
    assert (out / "homeworks" / "hw01" / "homework.pdf").exists()
    assert "Archived 1 artifact to" in result.output
    assert not (project / "_build").exists()


def test_archive_is_named_after_the_course_by_default(project):
    _invoke("archive")

    zip_path = project / "test-fall-2025-materials.zip"
    assert "test-fall-2025-materials/materials.json" in _zip_names(zip_path)


@pytest.mark.parametrize(
    "hold_back",
    [
        lambda project: _schedule_homework(project, "2099-01-01 00:00:00"),
        lambda project: _mark_homework_not_ready(project),
    ],
    ids=["not released yet", "not ready"],
)
def test_archive_all_includes_what_isnt_released(project, tmp_path, hold_back):
    hold_back(project)

    _invoke("archive", str(tmp_path / "some.zip"))
    _invoke("archive", "--all", str(tmp_path / "all.zip"))

    assert "some/homeworks/hw01/homework.pdf" not in _zip_names(tmp_path / "some.zip")
    assert "all/homeworks/hw01/homework.pdf" in _zip_names(tmp_path / "all.zip")


def test_render_website_renders_previously_exported_materials(project):
    _invoke("pipeline", "export-materials")

    _invoke("pipeline", "render-website")

    assert (project / "_build" / "index.html").exists()


def test_render_website_fails_helpfully_without_exported_materials(project):
    result = runner.invoke(app, ["pipeline", "render-website"])

    assert result.exit_code == 1
    assert "automata pipeline export-materials" in result.output
    assert "export()" not in result.output


# old names ============================================================================


@pytest.mark.parametrize("old_name", ["generate", "make-materials"])
def test_old_command_names_are_gone(project, old_name):
    result = runner.invoke(app, [old_name])

    assert result.exit_code != 0


# finding the project ==================================================================


def test_build_from_a_subdirectory_uses_the_enclosing_project(project):
    with contextlib.chdir(project / "content"):
        result = _invoke("build")

    assert (project / "_build" / "index.html").exists()
    assert f"Using project at {project}" in result.output


def test_build_from_the_project_root_does_not_announce_the_project(project):
    result = _invoke("build")

    assert "Using project at" not in result.output


def test_outside_any_project_prints_an_error_without_a_traceback(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    with contextlib.chdir(elsewhere):
        result = runner.invoke(app, ["build"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "automata.yaml" in result.output
    assert "Traceback" not in result.output


def test_resolve_outside_any_project_prints_one_clear_error(tmp_path):
    with contextlib.chdir(tmp_path):
        result = runner.invoke(app, ["resolve"])

    assert result.exit_code == 1
    assert "automata.yaml" in result.output
    assert "Traceback" not in result.output


# publish ==============================================================================


_RECORDER_EXTENSION = """\
import json
from pathlib import Path

from automata.exceptions import Error
from automata.extensions import Extension
from automata.publish import Change, Strategy


def _recording(build_dir, config, project_dir, *, dry_run=False):
    if "fail" in config:
        raise Error(config["fail"])
    changes = config.get("changes")
    if not dry_run:
        with open(Path(project_dir) / "published.log", "a") as log:
            log.write(json.dumps(config) + "\\n")
    if dry_run or changes is not None:
        return [Change(**change) for change in changes or []]
    return None


extension = Extension(name="recorder", publishers={"recording": Strategy(_recording)})
"""


@pytest.fixture
def publishing_project(project):
    """The project, with two publish targets using a recording strategy."""
    ext_dir = project / "extensions" / "recorder"
    ext_dir.mkdir(parents=True)
    (ext_dir / "extension.py").write_text(_RECORDER_EXTENSION)
    config = project / "automata.yaml"
    config.write_text(
        "extensions:\n  - extensions/recorder\n"
        + config.read_text()
        + dedent("""\
            publish:
              first:
                strategy: recording
                config:
                  label: one
                  changes:
                    - {status: added, path: CNAME}
                    - {status: modified, path: index.html}
                    - {status: deleted, path: materials/old.pdf}
              second:
                strategy: recording
                config: {label: two}
        """)
    )
    return project


def _published_labels(project):
    import json

    log = project / "published.log"
    lines = log.read_text().splitlines() if log.exists() else []
    return [json.loads(line)["label"] for line in lines]


def test_publish_without_a_target_publishes_every_target(publishing_project):
    result = _invoke("publish")

    assert sorted(_published_labels(publishing_project)) == ["one", "two"]
    assert "Published to first (recording): 3 files changed." in result.output
    assert "Published to second (recording)." in result.output


def test_publish_a_named_target(publishing_project):
    result = _invoke("publish", "second")

    assert _published_labels(publishing_project) == ["two"]
    assert "Published to second (recording)." in result.output


def test_publish_unknown_target_prints_an_error_without_a_traceback(
    publishing_project,
):
    result = runner.invoke(app, ["publish", "third"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "third" in result.output
    assert _published_labels(publishing_project) == []


def test_publish_dry_run_lists_what_would_change_and_publishes_nothing(
    publishing_project,
):
    result = _invoke("publish", "--dry-run")

    assert _published_labels(publishing_project) == []
    assert (
        "Publishing to first (recording) would change 3 files:\n"
        "  A CNAME\n"
        "  M index.html\n"
        "  D materials/old.pdf\n"
    ) in result.stdout
    assert "Publishing to second (recording) would change nothing.\n" in (result.stdout)


def test_publish_dry_run_as_json(publishing_project):
    import json

    result = _invoke("publish", "first", "--dry-run", "--json")

    assert json.loads(result.stdout) == {
        "targets": {
            "first": {
                "strategy": "recording",
                "dry_run": True,
                "changes": [
                    {"status": "added", "path": "CNAME"},
                    {"status": "modified", "path": "index.html"},
                    {"status": "deleted", "path": "materials/old.pdf"},
                ],
            }
        }
    }


def test_publish_says_what_each_target_changed(publishing_project):
    config = publishing_project / "automata.yaml"
    config.write_text(
        config.read_text().replace(
            "config: {label: two}", "config: {label: two, changes: []}"
        )
    )

    result = _invoke("publish")

    # (first reports three changes; second, none; a strategy returning None
    # reports nothing)
    assert "Published to first (recording): 3 files changed." in result.output
    assert "Published to second (recording): nothing changed." in result.output


def test_publish_as_json(publishing_project):
    import json

    result = _invoke("publish", "second", "--json")

    assert _published_labels(publishing_project) == ["two"]
    assert json.loads(result.stdout) == {
        "targets": {
            "second": {"strategy": "recording", "dry_run": False, "changes": None}
        }
    }


@pytest.mark.integration
def test_json_output_is_only_json_whatever_hooks_print(publishing_project):
    # given: a script hook, and a Python strategy, that print to stdout (which
    # a test runner's captured output wouldn't show, so the CLI runs for real)
    import json
    import subprocess
    import sys

    hooks = publishing_project / "extensions" / "noisy" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "on_render_pre").write_text("cat > /dev/null && echo hook noise\n")
    config = publishing_project / "automata.yaml"
    config.write_text(
        config.read_text().replace(
            "  - extensions/recorder\n",
            "  - extensions/recorder\n  - extensions/noisy\n",
        )
    )
    extension = publishing_project / "extensions" / "recorder" / "extension.py"
    extension.write_text(
        extension.read_text().replace(
            "    changes = config.get(",
            '    print("strategy noise")\n    changes = config.get(',
        )
    )

    # when
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from automata.cli import main; main()",
            "publish",
            "first",
            "--dry-run",
            "--json",
        ],
        cwd=publishing_project,
        capture_output=True,
        text=True,
    )

    # then: what they print goes to stderr
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["targets"]["first"]["dry_run"] is True
    assert "hook noise" in result.stderr
    assert "strategy noise" in result.stderr


def test_a_failed_target_does_not_hide_the_targets_published_before_it(
    publishing_project,
):
    # given: a third target, after the others, that fails
    config = publishing_project / "automata.yaml"
    config.write_text(
        config.read_text()
        + "  third:\n    strategy: recording\n    config: {fail: Rejected.}\n"
    )

    # when
    result = runner.invoke(app, ["publish"])

    # then: it fails, naming the target that failed, after saying the others
    # were published to (as they were)
    assert result.exit_code == 1
    assert _published_labels(publishing_project) == ["one", "two"]
    assert "Published to first (recording): 3 files changed." in result.output
    assert "Published to second (recording)." in result.output
    assert 'Publish target "third": Rejected.' in result.output
    assert result.output.index("second") < result.output.index("third")


def test_a_failed_dry_run_does_not_hide_the_targets_before_it(publishing_project):
    config = publishing_project / "automata.yaml"
    config.write_text(
        config.read_text().replace(
            "config: {label: two}", "config: {label: two, fail: Unreachable.}"
        )
    )

    result = runner.invoke(app, ["publish", "--dry-run"])

    assert result.exit_code == 1
    assert "Publishing to first (recording) would change 3 files:" in result.stdout
    assert 'Publish target "second": Unreachable.' in result.output


def test_a_failed_target_is_named_in_json(publishing_project):
    import json

    config = publishing_project / "automata.yaml"
    config.write_text(
        config.read_text().replace(
            "config: {label: two}", "config: {label: two, fail: Rejected.}"
        )
    )

    result = runner.invoke(app, ["publish", "--json"])

    assert result.exit_code == 1
    assert json.loads(result.stdout) == {"error": 'Publish target "second": Rejected.'}


@pytest.mark.parametrize("problem", ["no project", "bad current time", "bad yaml"])
def test_publish_json_prints_every_error_as_json(
    project, tmp_path, monkeypatch, problem
):
    # given: a directory where publishing fails before building
    import json

    config = project / "automata.yaml"
    config.write_text(
        config.read_text()
        + "publish:\n  server: {strategy: rsync, config: {host: h, remote_path: /x}}\n"
    )
    args = ["publish", "--dry-run", "--json"]
    if problem == "no project":
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        monkeypatch.chdir(elsewhere)
    if problem == "bad current time":
        args += ["--current-time", "nope"]
    if problem == "bad yaml":
        config.write_text(config.read_text() + "vars: [oops\n")

    # when
    result = runner.invoke(app, args)

    # then: the error is JSON, on stdout, with status 1
    assert result.exit_code == 1
    assert set(json.loads(result.stdout)) == {"error"}


def test_publish_without_publish_targets_prints_an_error(project):
    result = runner.invoke(app, ["publish"])

    assert result.exit_code == 1
    assert "publish" in result.output


# --current-time =======================================================================


def test_current_time_accepts_days_relative_to_now(project):
    import datetime

    result = _invoke("pipeline", "build-materials", "--current-time", "+5")

    expected = (datetime.datetime.now() + datetime.timedelta(days=5)).date()
    assert f"Running as if it is currently {expected}" in result.output


def test_relative_current_time_is_to_the_second():
    import datetime

    from automata.cli import _parse_current_time

    now = datetime.datetime(2026, 10, 31, 10, 25, 59, 327931)

    assert _parse_current_time("+5", now=now) == datetime.datetime(
        2026, 11, 5, 10, 25, 59
    )


def test_relative_current_time_is_printed_without_microseconds(project):
    result = _invoke("pipeline", "build-materials", "--current-time", "+5")

    (line,) = [line for line in result.output.splitlines() if "as if" in line]
    assert re.search(r"currently \d{4}-\d\d-\d\d \d\d:\d\d:\d\d$", line), line


def test_relative_current_time_keeps_the_clock_time_across_a_dst_change():
    import datetime

    from automata.cli import _parse_current_time

    # given 23:30 on Oct 31, 2026 in the course's time zone, a week before
    # Los Angeles falls back from PDT to PST (on Nov 1)
    now = datetime.datetime(2026, 10, 31, 23, 30)

    # when the current time is a week later
    later = _parse_current_time("+7", now=now)

    # then it is 23:30 on Nov 7, not 22:30, as a fixed UTC offset would give
    assert later == datetime.datetime(2026, 11, 7, 23, 30)


def test_invalid_current_time_prints_an_error(project):
    result = runner.invoke(app, ["build", "--current-time", "next tuesday"])

    assert result.exit_code == 1
    assert "Invalid --current-time" in result.output
    assert not (project / "_build").exists()


# errors ===============================================================================


def test_invalid_automata_yaml_prints_an_error_without_a_traceback(project):
    (project / "automata.yaml").write_text("website: 3\n")

    result = runner.invoke(app, ["build"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.output == (
        f"Error: {project / 'automata.yaml'}:1: website: Expected a dict, but got the "
        "number 3.\n"
    )


def test_clean_build_directory_refusal_prints_an_error(project):
    config = project / "automata.yaml"
    config.write_text(
        config.read_text().replace('build_directory: "_build"', 'build_directory: "."')
    )

    result = runner.invoke(app, ["pipeline", "clean"])

    assert result.exit_code == 1
    assert "Refusing to clean" in result.output
    assert (project / "automata.yaml").exists()


# resolve ==============================================================================


def _notes(project):
    """A publication outside any collection, at notes/."""
    pub = project / "notes" / "publication.yaml"
    pub.parent.mkdir()
    pub.write_text(
        "metadata:\n  title: Notes\n  due: 3 days after 2026-01-01\n"
        "artifacts:\n  notes.pdf:\n    missing_ok: true\n"
    )
    return pub


def test_resolve_prints_everything_discovered_as_json(project):
    import json

    result = _invoke("resolve")

    universe = json.loads(result.output)
    hw01 = universe["collections"]["homeworks"]["publications"]["hw01"]
    assert "homework.pdf" in hw01["artifacts"]


def test_resolve_prints_a_collection_by_its_key(project):
    import json

    result = _invoke("resolve", "homeworks")

    assert "hw01" in json.loads(result.output)["publications"]


def test_resolve_prints_a_publication_by_its_key(project):
    import json

    result = _invoke("resolve", "homeworks/hw01")

    publication = json.loads(result.output)
    assert "homework.pdf" in publication["artifacts"]
    assert "metadata" in publication


def _with_homework_metadata(project):
    """The project, with the homework's number and due date (a datetime), and
    vars."""
    config = project / "automata.yaml"
    config.write_text("vars: {course_code: DSC 40B}\n" + config.read_text())
    (project / "homeworks" / "collection.yaml").write_text(
        "publication_schema:\n"
        "  metadata_schema:\n"
        "    required_keys:\n"
        "      number: {type: integer}\n"
        "      due: {type: datetime}\n"
        "  required_artifacts:\n"
        "    - homework.pdf\n"
    )
    _homework(project).write_text(
        "metadata:\n"
        "  number: 2\n"
        "  due: 2025-10-13 23:59:00\n"
        "artifacts:\n"
        "  homework.pdf:\n"
        "    path: homework.pdf\n"
        "    release_time: 2025-10-06 09:00:00\n"
    )
    return project


# LaTeX, with braces, backslashes, {% and {#1}, which mean nothing to the template
_VARS_TEMPLATE = r"""% ${ vars.course_code }, ${ course.term } {%
\newcommand{\duedate}{${ publication.metadata.due.strftime("%A, %B %-d") }}
\newcommand{\duehour}{${ publication.metadata.due.strftime("%I:%M %p") }}
\newcommand{\pubnumber}{${ "%02d" | format(publication.metadata.number) }}
\newcommand{\released}{${ publication.artifacts["homework.pdf"].release_time.day }}
\newcommand{\twice}[1]{#1#1}
"""


def test_resolve_renders_a_publication_through_a_template(project, tmp_path):
    _with_homework_metadata(project)
    template = tmp_path / "vars.tex.template"
    template.write_text(_VARS_TEMPLATE)

    result = _invoke("resolve", "homeworks/hw01", "--template", str(template))

    # only ${ ... } is replaced; the trailing newline is kept
    assert result.stdout == (
        "% DSC 40B, Fall 2025 {%\n"
        "\\newcommand{\\duedate}{Monday, October 13}\n"
        "\\newcommand{\\duehour}{11:59 PM}\n"
        "\\newcommand{\\pubnumber}{02}\n"
        "\\newcommand{\\released}{6}\n"
        "\\newcommand{\\twice}[1]{#1#1}\n"
    )


def test_resolve_template_takes_the_publication_by_its_path(project, tmp_path):
    _with_homework_metadata(project)
    template = tmp_path / "t.txt"
    template.write_text("${ publication.metadata.number }")

    result = _invoke(
        "resolve", "homeworks/hw01/homework.pdf", "--template", str(template)
    )

    assert result.stdout == "2"


def test_resolve_template_finds_metadata_keys_named_like_methods(project, tmp_path):
    _with_homework_metadata(project)
    (project / "homeworks" / "collection.yaml").write_text(
        "publication_schema:\n  required_artifacts: [homework.pdf]\n"
    )
    _homework(project).write_text(
        "metadata:\n"
        "  items: Five problems\n"
        "  values: Honesty\n"
        "artifacts:\n"
        "  homework.pdf: {path: homework.pdf, release_time: 2025-10-06 09:00:00}\n"
    )
    template = tmp_path / "t.txt"
    template.write_text(
        "${ publication.metadata.items }; ${ publication.metadata.values }; "
        "${ vars.keys() | join(',') }"
    )

    result = _invoke("resolve", "homeworks/hw01", "--template", str(template))

    assert result.stdout == "Five problems; Honesty; course_code"


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("publication.metadata.dew", "dew"),
        ("vars.nothing", "nothing"),
        ("nonsense", "nonsense"),
    ],
)
def test_a_template_naming_something_undefined_is_an_error(
    project, tmp_path, expression, expected
):
    _with_homework_metadata(project)
    template = tmp_path / "t.tex"
    template.write_text(f"line one\n\\due{{${{ {expression} }}}}\n")

    result = runner.invoke(
        app, ["resolve", "homeworks/hw01", "--template", str(template)]
    )

    # an error, never a blank
    assert result.exit_code == 1
    assert result.stdout == ""
    assert f"{template}:2:" in result.output
    assert expected in result.output


def test_a_template_misusing_a_value_is_an_error(project, tmp_path):
    _with_homework_metadata(project)
    template = tmp_path / "t.tex"
    template.write_text('${ "%02d" | format("two") }\n')

    result = runner.invoke(
        app, ["resolve", "homeworks/hw01", "--template", str(template)]
    )

    assert result.exit_code == 1
    assert f"{template}:1:" in result.output
    assert "Traceback" not in result.output


def test_a_template_with_a_syntax_error_is_an_error(project, tmp_path):
    _with_homework_metadata(project)
    template = tmp_path / "t.tex"
    template.write_text("ok\n${ publication.metadata.number + }\n")

    result = runner.invoke(
        app, ["resolve", "homeworks/hw01", "--template", str(template)]
    )

    assert result.exit_code == 1
    assert f"{template}:2:" in result.output


@pytest.mark.parametrize("target", [["homeworks"], []])
def test_a_template_needs_one_publication(project, tmp_path, target):
    template = tmp_path / "t.txt"
    template.write_text("x")

    result = runner.invoke(app, ["resolve", *target, "--template", str(template)])

    assert result.exit_code == 1
    assert "--template renders one publication" in result.output


def test_a_missing_template_is_an_error(project, tmp_path):
    result = runner.invoke(
        app, ["resolve", "homeworks/hw01", "--template", str(tmp_path / "nope")]
    )

    assert result.exit_code != 0
    assert "nope" in result.output


@pytest.mark.parametrize("which", ["file", "directory"])
def test_resolve_prints_a_publication_by_its_path(project, which):
    import json

    pub = _notes(project)
    path = pub if which == "file" else pub.parent

    result = _invoke("resolve", str(path))

    publication = json.loads(result.output)
    assert publication["metadata"]["title"] == "Notes"
    assert "notes.pdf" in publication["artifacts"]


def test_resolve_says_when_nothing_has_the_key(project):
    result = runner.invoke(app, ["resolve", "homeworks/hw99"])

    assert result.exit_code == 1
    assert 'Error: Nothing discovered is named "homeworks/hw99".' in result.output


# tab completion =======================================================================


def test_publish_target_completion_lists_matching_targets(publishing_project):
    from automata.cli import _complete_publish_targets

    assert sorted(_complete_publish_targets("")) == ["first", "second"]
    assert _complete_publish_targets("se") == ["second"]


def test_publish_target_completion_outside_a_project_is_empty(tmp_path):
    from automata.cli import _complete_publish_targets

    with contextlib.chdir(tmp_path):
        assert _complete_publish_targets("") == []


def test_errors_during_the_build_print_without_a_traceback(project):
    # given: an artifact whose recipe fails
    homework = _homework(project)
    homework.write_text(homework.read_text() + "    recipe: exit 1\n")

    result = runner.invoke(app, ["build"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Error:" in result.output
    assert "recipe" in result.output


def test_yaml_syntax_error_in_automata_yaml_prints_without_a_traceback(project):
    (project / "automata.yaml").write_text("website:\n  theme: default\n   x: 1\n")

    result = runner.invoke(app, ["build"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Invalid YAML in" in result.output
    assert "line 3" in result.output


def test_failing_script_hook_fails_the_build(project):
    ext_dir = project / "extensions" / "generator"
    (ext_dir / "hooks").mkdir(parents=True)
    (ext_dir / "hooks" / "on_render_pre").write_text(
        "cat > /dev/null && echo 'problem generator crashed' >&2 && exit 1"
    )
    config = project / "automata.yaml"
    config.write_text("extensions:\n  - extensions/generator\n" + config.read_text())

    result = runner.invoke(app, ["build"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert 'Error: Script hook "on_render_pre" of extension "generator"' in (
        result.output
    )
    assert not (project / "_build" / "index.html").exists()


# build errors =========================================================================


def _failing_recipe_project(project):
    pub = project / "notes" / "01-intro"
    pub.mkdir(parents=True)
    (project / "notes" / "collection.yaml").write_text(
        "publication_schema:\n  required_artifacts: [notes.pdf]\n"
    )
    (pub / "publication.yaml").write_text(
        "metadata: {}\nartifacts:\n  notes.pdf:\n"
        "    recipe: \"echo '! LaTeX Error: File not found.' && exit 1\"\n"
    )


def test_failing_recipe_shows_the_artifact_and_its_output(project):
    _failing_recipe_project(project)

    result = runner.invoke(app, ["build"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Error: Building notes/01-intro/notes.pdf failed" in result.output
    assert "! LaTeX Error: File not found." in result.output


@pytest.mark.parametrize(
    "command",
    ["build", "pipeline build-materials", "pipeline export-materials"],
)
def test_verbose_flag_streams_recipe_output(project, command):
    _failing_recipe_project(project)

    result = runner.invoke(app, [*command.split(), "--verbose"])

    # the recipe's output streams to the terminal, so the error points to it
    assert "output shown above" in result.output


def test_publish_verbose_flag_streams_recipe_output(publishing_project):
    _failing_recipe_project(publishing_project)

    result = runner.invoke(app, ["publish", "--verbose"])

    assert "output shown above" in result.output


# configuration errors =================================================================


@pytest.mark.parametrize(
    "bad_vars, expected",
    [
        ("vars: [1, 2]\n", "automata.yaml:1: vars: Expected a dict, but got a list."),
        (
            'vars: {course: "${ vars. }"}\n',
            'automata.yaml:1: vars.course: Invalid template "${ vars. }"',
        ),
        (
            "vars: {course: DSC 40B, title: '${ vars.nope }'}\n",
            'automata.yaml:1: vars.title: "vars" has no key "nope".',
        ),
    ],
)
def test_configuration_errors_print_without_a_traceback(project, bad_vars, expected):
    config = project / "automata.yaml"
    config.write_text(bad_vars + config.read_text())

    result = runner.invoke(app, ["build"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert expected in result.output


# status ===============================================================================


def _schedule_homework(project, release_time):
    """Give the homework a release time."""
    homework = _homework(project)
    homework.write_text(homework.read_text() + f"    release_time: {release_time}\n")


def _mark_homework_not_ready(project):
    """Mark the homework ready: false."""
    homework = _homework(project)
    homework.write_text(homework.read_text() + "    ready: false\n")


def test_status_verbose_says_why_an_artifact_is_not_ready(project):
    _mark_homework_not_ready(project)

    result = _invoke("status", "--verbose")

    line = _line_with(result.output, "homework.pdf")
    assert "○ not ready" in line and "marked ready: false" in line


def test_status_verbose_says_a_scheduled_artifact_is_also_not_ready(project):
    _schedule_homework(project, "2025-06-01 00:00:00")
    _mark_homework_not_ready(project)

    result = _invoke("status", "--verbose", "--current-time", "2025-05-01T00:00:00")

    # (the last line with it: in all the artifacts)
    line = [line for line in result.output.splitlines() if "homework.pdf" in line][-1]
    assert "◷ scheduled" in line and "Sun 2025-06-01 00:00" in line
    assert "also marked ready: false" in line


def _leave_out_homework(project):
    """Make the homework missing_ok, and remove its file."""
    homework = _homework(project)
    homework.write_text(homework.read_text() + "    missing_ok: true\n")
    (homework.parent / "homework.pdf").unlink()


def test_status_shows_a_left_out_artifact_neutrally(project):
    _leave_out_homework(project)

    result = _invoke("status", "--verbose")

    assert "– 1 left out" in result.output
    line = [line for line in result.output.splitlines() if "homework.pdf" in line][-1]
    assert "– left out" in line and "missing_ok, and its file doesn't exist" in line
    assert "✗" not in result.output and "missing" not in result.output.replace(
        "missing_ok", ""
    )


def test_status_json_gives_a_left_out_artifacts_state(project):
    import json

    _leave_out_homework(project)

    data = json.loads(_invoke("status", "--json").stdout)

    assert data["counts"] == {"left out": 1}
    assert data["artifacts"][0]["state"] == "left out"


def test_status_summarizes_the_artifacts(project):
    result = _invoke("status")

    assert "● 1 released" in result.output
    assert "build" not in result.output.lower()


def test_status_shows_the_next_releases(project):
    _schedule_homework(project, "2025-06-01 00:00:00")

    result = _invoke("status", "--current-time", "2025-05-01T00:00:00")

    line = _line_with(result.output, "homeworks/hw01/homework.pdf")
    assert "Next releases" in result.output
    assert "◷ 1 scheduled" in result.output
    assert "Sun 2025-06-01 00:00" in line and "in 4 weeks" in line


def test_status_verbose_lists_every_artifact(project):
    result = _invoke("status", "--verbose")

    assert "All artifacts" in result.output
    assert "● released" in _line_with(result.output, "homeworks/hw01/homework.pdf")


def test_status_verbose_shows_when_scheduled_artifacts_release(project):
    _schedule_homework(project, "2025-06-01 00:00:00")

    result = _invoke("status", "--verbose", "--current-time", "2025-05-01T00:00:00")

    lines = [line for line in result.output.splitlines() if "homework.pdf" in line]
    # (in the next releases, and in all the artifacts)
    assert any(
        "◷ scheduled" in line and "Sun 2025-06-01 00:00" in line for line in lines
    )


def test_status_is_colorful_on_a_terminal(project):
    import io

    from rich.console import Console

    from automata import Automata
    from automata.cli import _print_status

    console = Console(file=io.StringIO(), force_terminal=True, width=120)

    _print_status(Automata(project).status(), verbose=True, console=console)

    output = console.file.getvalue()
    assert "\x1b[" in output
    assert "● released" in _strip_ansi(output)


def _line_with(output, text):
    """The line of *output* containing *text*."""
    return next(line for line in output.splitlines() if text in line)


def test_status_json_gives_every_artifact(project):
    import json

    result = _invoke("status", "--json")

    data = json.loads(result.stdout)
    assert [a["key"] for a in data["artifacts"]] == ["homeworks/hw01/homework.pdf"]
    assert "out_of_date" not in data


def test_status_json_with_a_current_time_is_still_json(project):
    import json

    result = _invoke("status", "--json", "--current-time", "2025-05-01T00:00:00")

    assert json.loads(result.stdout)["current_time"] == "2025-05-01T00:00:00"


def test_status_json_with_broken_config_is_json_with_the_error(project):
    import json

    (project / "automata.yaml").write_text("website: 3\n")

    result = runner.invoke(app, ["status", "--json"])

    assert result.exit_code == 1
    error = json.loads(result.stdout)["error"]
    assert error.startswith(f"{project / 'automata.yaml'}:1: website: ")


# check ================================================================================


def test_check_with_no_problems(project):
    result = _invoke("check")

    assert "No problems found." in result.output


def test_check_reports_every_problem_and_fails(project):
    (project / "content" / "a.md").write_text("{% if %}\n")
    (project / "content" / "b.md").write_text("---\nvars: [1]\n---\n")

    result = runner.invoke(app, ["check"])

    assert result.exit_code == 1
    assert str(project / "content" / "a.md") in result.output
    assert str(project / "content" / "b.md") in result.output
    assert "2 problems found." in result.output


def test_check_json_gives_the_problems(project):
    import json

    (project / "content" / "a.md").write_text("{% if %}\n")

    result = runner.invoke(app, ["check", "--json"])

    assert result.exit_code == 1
    (problem,) = json.loads(result.stdout)["problems"]
    assert problem["area"] == "pages"


def test_check_reports_broken_config_as_a_problem(project):
    import json

    (project / "automata.yaml").write_text("website: 3\n")

    result = runner.invoke(app, ["check", "--json"])

    assert result.exit_code == 1
    (problem,) = json.loads(result.stdout)["problems"]
    assert problem["area"] == "configuration"
    assert problem["message"].startswith(f"{project / 'automata.yaml'}:1: website: ")


# calendar =============================================================================


def _add_calendar(project):
    """Give the homework a due date, and show due dates on the calendar."""
    (project / "homeworks" / "collection.yaml").write_text(
        "publication_schema:\n"
        "  metadata_schema:\n"
        "    required_keys:\n"
        "      due: {type: datetime}\n"
        "  required_artifacts:\n"
        "    - homework.pdf\n"
    )
    homework = _homework(project)
    homework.write_text("metadata: {due: 2025-01-06 09:00:00}\n" + homework.read_text())
    config = project / "automata.yaml"
    config.write_text(
        "calendar:\n  collections:\n    homeworks:\n      dates:\n        due:\n"
        "  events:\n    exams:\n      dates:\n"
        "        - {label: Midterm, date: 2025-01-08}\n" + config.read_text()
    )


def test_calendar_prints_a_table(project):
    _add_calendar(project)

    # wide enough that labels don't wrap
    result = runner.invoke(app, ["calendar", "--all-weeks"], env={"COLUMNS": "200"})

    assert "hw01 due 09:00" in result.output
    assert "Midterm" in result.output


def test_calendar_filters_by_the_categories_named(project):
    _add_calendar(project)

    result = runner.invoke(
        app, ["calendar", "exams", "--all-weeks"], env={"COLUMNS": "200"}
    )

    assert "Midterm" in result.output
    assert "hw01 due" not in result.output


def test_calendar_filters_by_category_and_key(project):
    _add_calendar(project)

    result = _invoke("calendar", "homeworks", "--all-weeks", "--key", "released")

    assert "hw01 due" not in result.output
    assert "Nothing to show: there are no released dates in homeworks." in result.output


def test_calendar_says_when_there_is_nothing_from_this_week_on(project):
    _add_calendar(project)

    # Feb 1, 2025 is a Saturday; the only date is Jan 6
    result = _invoke("calendar", "--current-time", "2025-02-01T12:00:00")

    assert (
        "Nothing to show: there are no dates from this week (starting Mon Jan 27, "
        "2025) on. Use --all-weeks to include earlier weeks." in result.output
    )


def test_calendar_says_when_there_is_nothing_in_the_requested_dates(project):
    _add_calendar(project)

    result = _invoke("calendar", "--from", "2025-03-01")

    assert "Nothing to show: there are no dates on or after Sat Mar 1, 2025." in (
        result.output
    )


def test_calendar_all_is_not_an_option(project):
    # --all elsewhere means unreleased artifacts too; here it would be unclear
    _add_calendar(project)

    result = runner.invoke(app, ["calendar", "--all"])

    assert result.exit_code == 2
    assert "No such option: --all" in result.output


def test_calendar_writes_icalendar(project, tmp_path):
    _add_calendar(project)
    ics = tmp_path / "calendar.ics"

    result = _invoke("calendar", "--all-weeks", "--ics", str(ics))

    assert f"Wrote {ics} (2 events)" in result.output
    assert "SUMMARY:hw01 due" in ics.read_text()


def test_calendar_writes_html_and_pdf(project, tmp_path):
    _add_calendar(project)
    html, pdf = tmp_path / "calendar.html", tmp_path / "calendar.pdf"

    result = _invoke("calendar", "--all-weeks", "--html", str(html), "--pdf", str(pdf))

    assert "hw01 due" in html.read_text()
    assert pdf.read_bytes().startswith(b"%PDF")
    assert f"Wrote {html}" in result.output
    assert f"Wrote {pdf}" in result.output


def test_calendar_json(project):
    import json

    _add_calendar(project)

    result = _invoke("calendar", "--all-weeks", "--json")

    data = json.loads(result.stdout)
    # the course's first week starts on Monday Jan 6
    assert data["weeks"][0]["start"] == "2025-01-06"
    assert data["weeks"][0]["number"] == 1
    assert "week_start" not in data


def test_calendar_has_no_week_start_option(project):
    _add_calendar(project)

    result = runner.invoke(app, ["calendar", "--week-start", "monday"])

    assert result.exit_code == 2
    assert "No such option" in result.output


def test_calendar_without_configuration_is_an_error(project):
    result = runner.invoke(app, ["calendar"])

    assert result.exit_code == 1
    assert 'has no "calendar" section' in result.output


def test_calendar_shows_from_the_current_week_by_default(project):
    import json

    _add_calendar(project)  # due 2025-01-06

    before = _invoke("calendar", "--json", "--current-time", "2025-01-01T00:00:00")
    after = _invoke("calendar", "--json", "--current-time", "2025-02-01T00:00:00")

    assert json.loads(before.stdout)["weeks"] != []
    assert json.loads(after.stdout)["weeks"] == []


def test_calendar_can_leave_today_unhighlighted(project, tmp_path):
    _add_calendar(project)
    html = tmp_path / "calendar.html"

    _invoke(
        "calendar",
        "--current-time",
        "2025-01-06T08:00:00",
        "--no-highlight-today",
        "--html",
        str(html),
    )

    assert 'class="today"' not in html.read_text()


def test_build_progress_is_colorful_on_a_terminal(project):
    import io

    from rich.console import Console

    from automata import Automata
    from automata.cli import _BuildProgress

    _recipes_project(project)
    automata = Automata(project)
    console = Console(file=io.StringIO(), force_terminal=True, width=200)
    _BuildProgress(automata, echo=console.print, verbose=True)

    automata.build()

    output = console.file.getvalue()
    assert "\x1b[" in output  # styled
    assert "✓ Built 2 artifacts (1 by its recipe)." in _strip_ansi(output)
    assert "▶ Ran the recipe for notes/01-intro/notes.pdf" in _strip_ansi(output)


def _strip_ansi(text):
    import re

    return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text)


def test_lines_printed_while_the_spinner_shows_are_on_lines_of_their_own():
    import io

    from rich.console import Console

    from automata.cli import _TerminalStatus

    console = Console(file=io.StringIO(), force_terminal=True, width=80)
    status = _TerminalStatus(console)

    status("Building materials…")
    status.print("[green]✓[/] Built 3 artifacts.")
    status(None)

    # what's left on each line of the screen, after carriage returns
    lines = [
        line.split("\r")[-1]
        for line in _strip_ansi(console.file.getvalue()).split("\n")
    ]
    assert "✓ Built 3 artifacts." in lines
    assert not any("Building materials…" in line and "✓" in line for line in lines)


@pytest.mark.parametrize("args", [[], ["pipeline"]], ids=["automata", "pipeline"])
def test_a_command_without_a_subcommand_prints_its_help(project, args):
    from automata.cli import app_for_directory

    full, _ = app_for_directory(project)

    result = runner.invoke(full, args)

    assert "Usage:" in result.output
    assert "Commands" in result.output
    assert "Missing command" not in result.output


@pytest.mark.parametrize(
    "delta, expected",
    [
        (datetime.timedelta(seconds=30), "in less than a minute"),
        (datetime.timedelta(minutes=1), "in a minute"),
        (datetime.timedelta(minutes=45), "in 45 minutes"),
        (datetime.timedelta(hours=1, minutes=20), "in an hour"),
        (datetime.timedelta(hours=2), "in 2 hours"),
        (datetime.timedelta(days=1, hours=3), "in a day"),
        (datetime.timedelta(days=3), "in 3 days"),
        (datetime.timedelta(days=13), "in 13 days"),
        (datetime.timedelta(days=14), "in 2 weeks"),
        (datetime.timedelta(days=72), "in 10 weeks"),
        (datetime.timedelta(hours=-2), "2 hours ago"),
        (datetime.timedelta(days=-7), "7 days ago"),
    ],
)
def test_times_are_described_relative_to_now(delta, expected):
    from automata.cli import _relative

    now = datetime.datetime(2025, 1, 15, 12, 0)

    assert _relative(now + delta, now) == expected


def test_help_lists_each_command_summary_without_its_line_breaks():
    # a wide terminal, so that rich has no reason to wrap
    result = runner.invoke(app, ["--help"], env={"COLUMNS": "300"})

    assert result.exit_code == 0, result.output
    for summary in [
        "an automata.yaml and a website directory.",
        "(or write them to a directory). The website is untouched.",
        "as JSON (or, with --template, a publication through a template).",
    ]:
        assert summary in result.output
