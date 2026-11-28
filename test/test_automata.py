"""Tests for the Automata public API."""

import contextlib
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from textwrap import dedent, indent

import pytest

from automata import Automata
from automata.exceptions import Error
from automata.materials import Universe, serialize
from automata.publish import BUILTIN_STRATEGIES, PublishResult, Strategy


@pytest.fixture
def project_dir(tmp_path):
    """Create a minimal automata project."""
    project = tmp_path / "project"
    project.mkdir()

    # automata.yaml
    (project / "automata.yaml").write_text(
        dedent("""\
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            website:
              theme:
                use: "default"
                config:
                  short_title: "Test"
                  long_title: "Test Course"
                  rebuild_tailwind: false
              content_directory: "content"
              build_directory: "_build"
        """)
    )

    # Content
    content = project / "content"
    content.mkdir()
    (content / "index.md").write_text("# Home")

    # A simple collection with one publication
    hw = project / "homeworks"
    hw.mkdir()
    (hw / "collection.yaml").write_text(
        dedent("""\
            publication_schema:
                required_artifacts:
                    - homework.pdf
        """)
    )

    pub = hw / "hw01"
    pub.mkdir()
    (pub / "publication.yaml").write_text(
        dedent("""\
            metadata:
                name: Homework 1

            artifacts:
                homework.pdf:
                    recipe: touch homework.pdf
        """)
    )

    return project


# Automata() ===========================================================================


def test_init_reads_config(project_dir):
    a = Automata(project_dir)
    assert a.config.website.build_directory == "_build"


def test_init_stores_path(project_dir):
    a = Automata(project_dir)
    assert a.path == project_dir


def test_init_initializes_hooks(project_dir):
    a = Automata(project_dir)
    assert a.hooks is not None


def test_the_source_map_of_automata_yaml_is_private(project_dir):
    # it is internal: errors found after automata.yaml is read use it
    project = Automata(project_dir)

    assert not hasattr(project, "source_map")
    assert project._source_map.file is not None


# publish strategies ===================================================================


def test_the_strategies_are_the_builtin_ones_without_extensions(project_dir):
    assert Automata(project_dir).strategies == BUILTIN_STRATEGIES


# preparing to publish while building ==================================================


def _record_preparing_publishes(project):
    """Register a 'recording' strategy that prepares before the build (as git
    fetches its branch); return its log. Each preparation is a context manager
    whose exit is logged as "close"."""
    log = []
    build_directory = project.path / "_build"

    @contextlib.contextmanager
    def prepare(config, project_dir, *, dry_run=False):
        log.append(("prepare", config["label"], dry_run, build_directory.exists()))
        try:
            yield f"prepared {config['label']}"
        finally:
            log.append(("close", config["label"]))

    def recording(build_dir, config, project_dir, *, dry_run=False, prepared=None):
        log.append(("publish", config["label"], dry_run, prepared))
        return []

    project.strategies["recording"] = Strategy(recording, prepare)

    @project.hooks.on_publish_pre.register()
    def pre(args):
        log.append(("pre", args.strategy))

    @project.hooks.on_publish_post.register()
    def post(args):
        log.append(("post", args.strategy))

    return log


def test_publish_prepares_every_target_before_building(project_dir):
    # given
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    log = _record_preparing_publishes(project)

    # when
    project.publish()

    # then: both are prepared before the build (which makes _build), each is
    # published with its preparation between the publish hooks, and each
    # preparation is closed at the end
    assert log == [
        ("prepare", "one", False, False),
        ("prepare", "two", False, False),
        ("pre", "recording"),
        ("publish", "one", False, "prepared one"),
        ("post", "recording"),
        ("pre", "recording"),
        ("publish", "two", False, "prepared two"),
        ("post", "recording"),
        ("close", "two"),
        ("close", "one"),
    ]


def test_a_dry_run_prepares_for_a_dry_run(project_dir):
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    log = _record_preparing_publishes(project)

    project.publish("second", dry_run=True)

    assert log == [
        ("prepare", "two", True, False),
        ("publish", "two", True, "prepared two"),
        ("close", "two"),
    ]


def test_a_failed_build_closes_the_preparations_and_reports_the_build_error(
    project_dir,
):
    # given: a build that fails
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    log = _record_preparing_publishes(project)

    @project.hooks.on_render_pre.register()
    def fail(args):
        raise Error("the build broke")

    # when
    with pytest.raises(Error) as excinfo:
        project.publish()

    # then: nothing is published, and every preparation is closed
    assert str(excinfo.value) == "the build broke"
    assert log == [
        ("prepare", "one", False, False),
        ("prepare", "two", False, False),
        ("close", "two"),
        ("close", "one"),
    ]


def test_a_failed_preparation_closes_the_ones_before_it(project_dir):
    # given: the second target's preparation fails (e.g. its config is wrong)
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    log = _record_preparing_publishes(project)
    recording = project.strategies["recording"]
    prepare = recording.prepare
    assert prepare is not None

    def failing_for_two(config, project_dir, *, dry_run=False):
        if config["label"] == "two":
            raise Error("two is misconfigured")
        return prepare(config, project_dir, dry_run=dry_run)

    project.strategies["recording"] = Strategy(recording.publish, failing_for_two)

    # when
    with pytest.raises(Error) as excinfo:
        project.publish()

    # then: before building, naming the target
    assert str(excinfo.value) == 'Publish target "second": two is misconfigured'
    assert log == [("prepare", "one", False, False), ("close", "one")]
    assert not (project_dir / "_build").exists()


# discover() ===========================================================================


def test_discover_returns_universe(project_dir):
    a = Automata(project_dir)
    universe = a.discover()
    assert isinstance(universe, Universe)
    assert "homeworks" in universe.collections


# build_materials() ====================================================================


def test_build_materials_returns_built_universe(project_dir):
    a = Automata(project_dir)
    discovered = a.discover()
    built = a.build_materials(discovered, ignore_release_time=True, ignore_ready=True)
    assert isinstance(built, Universe)
    assert "homeworks" in built.collections


def _recording_run(project_dir):
    """A fake recipe runner, recording the keyword arguments of each call."""
    calls = []

    def run(cmd, **kwargs):
        calls.append(kwargs)
        (project_dir / "homeworks" / "hw01" / "homework.pdf").touch()
        return subprocess.CompletedProcess(cmd, 0, b"")

    return run, calls


@pytest.mark.parametrize("jobs, live", [(1, True), (2, False)])
def test_build_materials_runs_as_many_recipes_at_once_as_build_jobs(
    project_dir, jobs, live
):
    # given: (with verbose, a recipe's output goes straight to the terminal
    # only when one runs at a time)
    a = Automata(project_dir)
    a.config.build.jobs = jobs
    run, calls = _recording_run(project_dir)

    # when
    a.build_materials(a.discover(), verbose=True, run=run)

    # then
    assert ("stdout" not in calls[0]) == live


def test_build_materials_jobs_overrides_build_jobs(project_dir):
    a = Automata(project_dir)
    a.config.build.jobs = 4
    run, calls = _recording_run(project_dir)

    a.build_materials(a.discover(), verbose=True, run=run, jobs=1)

    assert "stdout" not in calls[0]


# export_materials() ===================================================================


def test_export_writes_materials_json(project_dir):
    a = Automata(project_dir)
    discovered = a.discover()
    built = a.build_materials(discovered, ignore_release_time=True, ignore_ready=True)
    a.export_materials(built)

    materials_json = project_dir / "_build" / "materials" / "materials.json"
    assert materials_json.exists()
    data = json.loads(materials_json.read_text())
    assert "homeworks" in data["collections"]


def test_export_writes_to_another_directory(project_dir, tmp_path):
    a = Automata(project_dir)
    built = a.build_materials(a.discover(), ignore_release_time=True, ignore_ready=True)

    a.export_materials(built, to=tmp_path / "out")

    assert (tmp_path / "out" / "materials.json").exists()
    assert not (project_dir / "_build" / "materials").exists()


def test_archive_zips_the_materials_and_returns_its_path(project_dir, tmp_path):
    import zipfile

    path = Automata(project_dir).archive(tmp_path / "out.zip", all_artifacts=True)

    assert path == tmp_path / "out.zip"
    with zipfile.ZipFile(path) as archive:
        assert "out/materials.json" in archive.namelist()


def test_archive_to_a_path_without_zip_writes_a_directory(project_dir, tmp_path):
    out = tmp_path / "preview" / "materials"

    path = Automata(project_dir).archive(out, all_artifacts=True)

    # laid out as export_materials writes it, with no folder around it
    assert path == out
    exported = tmp_path / "exported"
    a = Automata(project_dir)
    a.export_materials(
        a.build_materials(a.discover(), ignore_release_time=True, ignore_ready=True),
        to=exported,
    )
    files = sorted(p.relative_to(out) for p in out.rglob("*") if p.is_file())
    assert files == sorted(
        p.relative_to(exported) for p in exported.rglob("*") if p.is_file()
    )
    assert Path("materials.json") in files
    assert (out / "materials.json").read_text() == (
        exported / "materials.json"
    ).read_text()


def test_archiving_to_a_directory_again_replaces_its_contents(project_dir, tmp_path):
    # given: an earlier archive, with a file a later one doesn't have
    out = tmp_path / "materials"
    Automata(project_dir).archive(out, all_artifacts=True)
    (out / "withdrawn").mkdir()
    (out / "withdrawn" / "old.pdf").write_text("old")

    # when
    Automata(project_dir).archive(out, all_artifacts=True)

    # then
    assert not (out / "withdrawn").exists()
    assert (out / "materials.json").exists()


def test_archiving_to_an_empty_directory_is_fine(project_dir, tmp_path):
    out = tmp_path / "materials"
    out.mkdir()

    Automata(project_dir).archive(out, all_artifacts=True)

    assert (out / "materials.json").exists()


def test_archiving_to_a_directory_automata_did_not_write_is_an_error(
    project_dir, tmp_path
):
    # given: a directory with files, but no materials.json
    out = tmp_path / "notes"
    out.mkdir()
    (out / "todo.txt").write_text("keep me")

    # when
    with pytest.raises(Error) as excinfo:
        Automata(project_dir).archive(out, all_artifacts=True)

    # then: nothing is touched
    assert str(excinfo.value) == (
        f'Refusing to archive to "{out}": it isn\'t empty, and has no '
        "materials.json, so it wasn't written by automata archive (or "
        "export-materials). Archive to an empty or new directory, or to a .zip."
    )
    assert [p.name for p in out.iterdir()] == ["todo.txt"]


def test_archiving_to_the_project_directory_is_an_error(project_dir):
    (project_dir / "materials.json").write_text("{}")

    with pytest.raises(Error) as excinfo:
        Automata(project_dir).archive(project_dir, all_artifacts=True)

    assert "is or contains the project directory" in str(excinfo.value)
    assert (project_dir / "automata.yaml").exists()


def test_archiving_to_a_file_that_is_not_a_zip_is_an_error(project_dir, tmp_path):
    out = tmp_path / "materials.tar"
    out.write_text("x")

    with pytest.raises(Error) as excinfo:
        Automata(project_dir).archive(out, all_artifacts=True)

    assert "is a file" in str(excinfo.value)
    assert out.read_text() == "x"


@pytest.mark.parametrize(
    "target",
    ["dir.zip", "a-file/out.zip", "a-file/out"],
    ids=["zip-is-a-directory", "zip-under-a-file", "directory-under-a-file"],
)
def test_archive_refuses_an_unwritable_path_before_building(
    project_dir, tmp_path, target
):
    # given: a recipe that records that it ran, and paths that can't be
    # archived to
    (project_dir / "homeworks" / "hw01" / "publication.yaml").write_text(
        "artifacts:\n  homework.pdf:\n"
        "    recipe: touch ../../recipe-ran; touch homework.pdf\n"
    )
    (tmp_path / "dir.zip").mkdir()
    (tmp_path / "a-file").write_text("x")

    # when / then: an Error, before anything is built
    with pytest.raises(Error) as excinfo:
        Automata(project_dir).archive(tmp_path / target, all_artifacts=True)
    assert f'Refusing to archive to "{tmp_path / target}"' in str(excinfo.value)
    assert not (project_dir / "recipe-ran").exists()


def test_a_zip_suffix_is_recognized_in_any_case(project_dir, tmp_path):
    import zipfile

    path = Automata(project_dir).archive(tmp_path / "OUT.ZIP", all_artifacts=True)

    assert zipfile.is_zipfile(path)


def test_export_returns_exported_universe(project_dir):
    a = Automata(project_dir)
    discovered = a.discover()
    built = a.build_materials(discovered, ignore_release_time=True, ignore_ready=True)
    exported = a.export_materials(built)
    assert isinstance(exported, Universe)


# load_exported_materials() ============================================================


def test_load_exported_materials_returns_what_export_wrote(project_dir):
    # given
    a = Automata(project_dir)
    built = a.build_materials(a.discover(), ignore_release_time=True, ignore_ready=True)
    exported = a.export_materials(built)

    # when
    loaded = Automata(project_dir).load_exported_materials()

    # then
    assert loaded == exported


def test_load_exported_materials_can_feed_render_website(project_dir):
    # given
    a = Automata(project_dir)
    built = a.build_materials(a.discover(), ignore_release_time=True, ignore_ready=True)
    a.export_materials(built)

    # when
    a.render_website(a.load_exported_materials())

    # then
    assert (project_dir / "_build" / "index.html").exists()


def test_load_exported_materials_raises_if_nothing_was_exported(project_dir):
    with pytest.raises(Error) as excinfo:
        Automata(project_dir).load_exported_materials()

    message = str(excinfo.value)
    assert "materials.json" in message
    assert "export" in message


def test_load_exported_materials_raises_if_file_is_not_a_universe(project_dir):
    # given: a materials.json holding a single publication, not a universe
    a = Automata(project_dir)
    publication = a.discover().collections["homeworks"].publications["hw01"]
    materials_json = project_dir / "_build" / "materials" / "materials.json"
    materials_json.parent.mkdir(parents=True)
    materials_json.write_text(serialize(publication))

    # when / then
    with pytest.raises(Error) as excinfo:
        a.load_exported_materials()

    assert "materials.json" in str(excinfo.value)


# render_website() =====================================================================


def test_render_website_generates_html(project_dir):
    a = Automata(project_dir)
    discovered = a.discover()
    built = a.build_materials(discovered, ignore_release_time=True, ignore_ready=True)
    exported = a.export_materials(built)
    a.render_website(exported)

    index = project_dir / "_build" / "index.html"
    assert index.exists()
    assert "Home" in index.read_text()


def test_render_website_uses_the_materials_it_is_given(project_dir):
    # given: exported materials, changed in Python before generating
    (project_dir / "content" / "index.md").write_text(
        "{% for name in materials.collections %}[${ name }]{% endfor %}"
    )
    a = Automata(project_dir)
    built = a.build_materials(a.discover(), ignore_release_time=True, ignore_ready=True)
    exported = a.export_materials(built)
    del exported.collections["homeworks"]

    # when
    a.render_website(exported)

    # then
    index = (project_dir / "_build" / "index.html").read_text()
    assert "[homeworks]" not in index


# build() ==============================================================================


def test_build_runs_full_pipeline(project_dir):
    a = Automata(project_dir)
    a.build()

    index = project_dir / "_build" / "index.html"
    assert index.exists()
    assert "Home" in index.read_text()

    materials_json = project_dir / "_build" / "materials" / "materials.json"
    assert materials_json.exists()


def test_a_content_file_at_an_exported_artifacts_path_is_an_error(project_dir):
    # given a content file that would become the exported homework.pdf
    copy = project_dir / "content" / "materials" / "homeworks" / "hw01"
    copy.mkdir(parents=True)
    (copy / "homework.pdf").write_text("an old copy")

    # when / then
    with pytest.raises(Error) as excinfo:
        Automata(project_dir).build()
    message = str(excinfo.value)
    assert 'the exported artifact "homework.pdf" of homeworks/hw01' in message
    assert str(copy / "homework.pdf") in message


def test_a_content_file_at_the_exported_materials_json_is_an_error(project_dir):
    copy = project_dir / "content" / "materials"
    copy.mkdir()
    (copy / "materials.json").write_text("{}")

    with pytest.raises(Error, match="the exported materials.json"):
        Automata(project_dir).build()


def test_hidden_content_files_are_published_only_if_included(project_dir):
    content = project_dir / "content"
    (content / ".htaccess").write_text("Options -Indexes")
    (content / ".DS_Store").write_bytes(b"\0")
    config = project_dir / "automata.yaml"
    config.write_text(
        config.read_text().replace(
            '  build_directory: "_build"\n',
            '  build_directory: "_build"\n  include_hidden: [.htaccess]\n',
        )
    )

    Automata(project_dir).build()

    build = project_dir / "_build"
    assert (build / ".htaccess").read_text() == "Options -Indexes"
    assert not (build / ".DS_Store").exists()


# cleaning the build directory =========================================================


def _write_release_project(
    project, build_directory="_build", content_directory="content", extra=""
):
    """Write a project with one homework released on 2025-01-10."""
    project.mkdir(exist_ok=True)
    (project / "automata.yaml").write_text(
        dedent(f"""\
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            website:
              theme:
                use: "default"
                config:
                  short_title: "Test"
                  long_title: "Test Course"
                  rebuild_tailwind: false
              content_directory: "{content_directory}"
              build_directory: "{build_directory}"
            {extra}
        """)
    )
    (project / "homeworks" / "hw01").mkdir(parents=True, exist_ok=True)
    (project / "homeworks" / "collection.yaml").write_text(
        "publication_schema:\n  required_artifacts: [homework.pdf]\n"
    )
    (project / "homeworks" / "hw01" / "publication.yaml").write_text(
        "artifacts:\n  homework.pdf:\n    release_time: 2025-01-10 12:00:00\n"
    )
    (project / "homeworks" / "hw01" / "homework.pdf").write_text("hw1")
    content = project / content_directory
    content.mkdir(parents=True, exist_ok=True)
    (content / "index.md").write_text("# Home")
    return project


_BEFORE_RELEASE = datetime(2025, 1, 1)
_AFTER_RELEASE = datetime(2025, 2, 1)


def _released_files(build_dir):
    return [p for p in build_dir.rglob("homework.pdf")]


def test_build_removes_artifact_that_is_no_longer_released(tmp_path):
    # given: the homework was released and built
    project = _write_release_project(tmp_path / "project")
    Automata(project).build(current_time=_AFTER_RELEASE)
    assert _released_files(project / "_build")

    # when: the release is effectively withdrawn and the site is rebuilt
    Automata(project).build(current_time=_BEFORE_RELEASE)

    # then
    assert _released_files(project / "_build") == []


def test_build_removes_page_that_was_deleted(tmp_path):
    # given
    project = _write_release_project(tmp_path / "project")
    (project / "content" / "syllabus.md").write_text("# Syllabus")
    Automata(project).build(current_time=_AFTER_RELEASE)
    assert (project / "_build" / "syllabus.html").exists()

    # when
    (project / "content" / "syllabus.md").unlink()
    Automata(project).build(current_time=_AFTER_RELEASE)

    # then
    assert not (project / "_build" / "syllabus.html").exists()


def test_build_keeps_top_level_dot_entries_in_build_directory(tmp_path):
    # given
    project = _write_release_project(tmp_path / "project")
    build = project / "_build"
    (build / ".git").mkdir(parents=True)
    (build / ".git" / "HEAD").write_text("ref: refs/heads/gh-pages")
    (build / ".nojekyll").write_text("")
    (build / "stale.html").write_text("stale")

    # when
    Automata(project).build(current_time=_AFTER_RELEASE)

    # then
    assert (build / ".git" / "HEAD").read_text() == "ref: refs/heads/gh-pages"
    assert (build / ".nojekyll").exists()
    assert not (build / "stale.html").exists()


def test_build_does_not_clean_when_disabled(tmp_path):
    # given
    project = _write_release_project(
        tmp_path / "project", extra="  clean_build_directory: false"
    )
    (project / "_build").mkdir()
    (project / "_build" / "stale.html").write_text("stale")

    # when
    Automata(project).build(current_time=_AFTER_RELEASE)

    # then
    assert (project / "_build" / "stale.html").exists()


def test_clean_build_directory_defaults_to_true(project_dir):
    assert Automata(project_dir).config.website.clean_build_directory is True


def test_clean_build_directory_does_nothing_if_build_directory_missing(project_dir):
    Automata(project_dir).clean()

    assert not (project_dir / "_build").exists()


@pytest.mark.parametrize(
    "build_directory, content_directory",
    [
        (".", "content"),  # the project root
        ("..", "content"),  # contains the project root
        ("content", "content"),  # the content directory
        ("website", "website/content"),  # contains the content directory
        ("content/_build", "content"),  # inside the content directory
    ],
)
def test_clean_build_directory_refuses_unsafe_build_directory(
    tmp_path, build_directory, content_directory
):
    # given
    project = _write_release_project(
        tmp_path / "project",
        build_directory=build_directory,
        content_directory=content_directory,
    )
    (project / build_directory).mkdir(parents=True, exist_ok=True)
    sentinel = project / build_directory / "keep-me.txt"
    sentinel.write_text("important")

    # when / then
    with pytest.raises(Error) as excinfo:
        Automata(project).clean()

    assert "build_directory" in str(excinfo.value)
    assert sentinel.exists()


def test_clean_build_directory_refuses_directory_with_automata_yaml(tmp_path):
    # given: the build directory is another automata project
    other = _write_release_project(tmp_path / "other")
    project = _write_release_project(tmp_path / "project", build_directory=str(other))

    # when / then
    with pytest.raises(Error):
        Automata(project).clean()

    assert (other / "automata.yaml").exists()


def test_clean_build_directory_refuses_a_directory_holding_materials(tmp_path):
    # given: the build directory is a collection (here, nested one level)
    project = _write_release_project(tmp_path / "project", build_directory="course")
    collection = project / "course" / "hw"
    (collection / "hw01").mkdir(parents=True)
    (collection / "collection.yaml").write_text("publication_schema: {}")
    (collection / "hw01" / "publication.yaml").write_text("artifacts: {}")

    # when / then
    with pytest.raises(Error) as excinfo:
        Automata(project).clean()

    assert "contains course materials" in str(excinfo.value)
    assert (collection / "hw01" / "publication.yaml").exists()


def test_clean_build_directory_cleans_materials_copied_by_export(tmp_path):
    # given: an exported artifact (a directory) that holds a collection.yaml and
    # a publication.yaml, beside the materials.json that export writes
    project = _write_release_project(tmp_path / "project")
    exported = project / "_build" / "materials"
    artifact = exported / "hw" / "hw01" / "starter"
    artifact.mkdir(parents=True)
    (artifact / "collection.yaml").write_text("publication_schema: {}")
    (artifact / "publication.yaml").write_text("artifacts: {}")
    (exported / "materials.json").write_text("{}")

    # when
    Automata(project).clean()

    # then
    assert not exported.exists()


def test_clean_build_directory_refuses_materials_where_export_writes_them(tmp_path):
    # given: course materials at the path export writes to, but no
    # materials.json, so export didn't write them
    project = _write_release_project(tmp_path / "project")
    publication = project / "_build" / "materials" / "hw01"
    publication.mkdir(parents=True)
    (publication / "publication.yaml").write_text("artifacts: {}")

    # when / then
    with pytest.raises(Error) as excinfo:
        Automata(project).clean()

    assert "contains course materials" in str(excinfo.value)
    assert (publication / "publication.yaml").exists()


@pytest.mark.parametrize("build_directory", ["extensions/site", "extensions"])
def test_clean_build_directory_refuses_an_extension_directory(
    tmp_path, build_directory
):
    # given: the build directory is (or contains) a directory extension
    project = _write_release_project(
        tmp_path / "project",
        build_directory=build_directory,
        extra="extensions: [extensions/site]",
    )
    extension = project / "extensions" / "site"
    (extension / "templates").mkdir(parents=True)
    (extension / "templates" / "partial.html").write_text("keep me")

    # when / then
    with pytest.raises(Error) as excinfo:
        Automata(project).clean()

    assert "extension" in str(excinfo.value)
    assert (extension / "templates" / "partial.html").exists()


def test_clean_build_directory_refuses_a_directory_outside_the_project(tmp_path):
    # given
    project = _write_release_project(tmp_path / "project", build_directory="../sibling")
    sibling = tmp_path / "sibling"
    sibling.mkdir()
    (sibling / "notes.txt").write_text("not ours")

    # when / then
    with pytest.raises(Error) as excinfo:
        Automata(project).clean()

    assert "outside the project" in str(excinfo.value)
    assert (sibling / "notes.txt").exists()


# script hooks =========================================================================


def test_build_runs_script_hooks_from_project_root(project_dir, tmp_path):
    # given: an extension whose script hook writes a page using a path relative
    # to the project root, and a process running somewhere else
    ext_dir = project_dir / "extensions" / "pages"
    (ext_dir / "hooks").mkdir(parents=True)
    (ext_dir / "hooks" / "on_render_pre").write_text(
        "cat > /dev/null && echo '# Generated' > content/generated.md"
    )
    config = project_dir / "automata.yaml"
    config.write_text("extensions:\n  - extensions/pages\n" + config.read_text())
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    # when
    with contextlib.chdir(elsewhere):
        Automata(project_dir).build()

    # then
    assert "Generated" in (project_dir / "_build" / "generated.html").read_text()


def test_a_script_hook_of_a_project_opened_by_a_relative_path_gets_absolute_paths(
    project_dir,
):
    # given a directory extension whose on_render_post hook writes its
    # AUTOMATA_EXTENSION_DIR, whether that exists from where it runs, and the
    # build_directory it is given
    hooks = project_dir / "ext" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "on_render_post").write_text(
        'printf "%s\\n" "$AUTOMATA_EXTENSION_DIR" > hook.txt; '
        'if [ -d "$AUTOMATA_EXTENSION_DIR" ]; then echo exists; else echo missing; '
        "fi >> hook.txt; "
        "cat >> hook.txt"
    )
    config = project_dir / "automata.yaml"
    config.write_text("extensions:\n  - ./ext\n" + config.read_text())
    # (relative to the current directory, so as not to change it)
    relative = Path(os.path.relpath(project_dir))

    # when
    project = Automata(relative)
    project.build()

    # then
    assert project.path.is_absolute()
    extension_dir, exists, payload = (project_dir / "hook.txt").read_text().splitlines()
    assert Path(extension_dir).is_absolute()
    assert exists == "exists"
    build_directory = Path(json.loads(payload)["build_directory"])
    assert build_directory.is_absolute()
    assert build_directory.resolve() == (project_dir / "_build").resolve()


# website.elements =====================================================================


def _configure_elements(project, elements: str, top: str = "") -> Path:
    """Add website.elements (*elements*, indented by 4) to the project's
    automata.yaml, starting on line 17 (if *top* is empty); return its path."""
    config = project / "automata.yaml"
    config.write_text(
        top + config.read_text() + "  elements:\n" + indent(dedent(elements), "    ")
    )
    return config


def _add_element_extension(project, element_class: str) -> str:
    """A directory extension providing the element "clock", of *element_class*
    (Python source); returns the line listing it, for automata.yaml."""
    directory = project / "extensions" / "clock"
    directory.mkdir(parents=True)
    (directory / "extension.py").write_text(
        dedent(element_class)
        + dedent("""\

            def make_extension(config):
                return Extension(name="clock", elements={"clock": Clock})
        """)
    )
    return "extensions: [extensions/clock]\n"


def test_init_fails_for_an_invalid_element_config_no_page_uses(project_dir):
    config = _configure_elements(project_dir, "button:\n  label: Go\n")

    with pytest.raises(Error) as excinfo:
        Automata(project_dir)

    assert str(excinfo.value) == (
        f"{config}:17: website.elements.button.url: "
        'Dictionary is missing required key "url".'
    )


def test_init_fails_for_an_unknown_element(project_dir):
    config = _configure_elements(project_dir, "buton:\n  label: Go\n")

    with pytest.raises(Error) as excinfo:
        Automata(project_dir)

    assert str(excinfo.value).startswith(
        f"{config}:17: website.elements configures unknown element(s): buton. "
        "Available elements: "
    )


def test_element_configs_read_times_in_the_course_time_zone(project_dir):
    top = _add_element_extension(
        project_dir,
        """\
        from automata.extensions import Extension
        from automata.website import Element

        class Clock(Element):
            template = "clock.html"
            schema = {
                "type": "dict",
                "required_keys": {"when": {"type": "datetime"}},
            }
        """,
    )
    config = _configure_elements(
        project_dir, 'clock:\n  when: "2025-01-10T17:00:00+00:00"\n', top=top
    )
    config.write_text(config.read_text().replace("America/Los_Angeles", "Asia/Tokyo"))

    a = Automata(project_dir)

    # 17:00 UTC is 02:00 the next day in Tokyo
    assert a.config.website.elements["clock"]["when"] == datetime(2025, 1, 11, 2, 0)


def test_an_element_without_a_schema_is_an_error(project_dir):
    top = _add_element_extension(
        project_dir,
        """\
        from automata.extensions import Extension
        from automata.website import Element

        class Clock(Element):
            def render(self, config):
                return "tick"
        """,
    )
    (project_dir / "automata.yaml").write_text(
        top + (project_dir / "automata.yaml").read_text()
    )

    with pytest.raises(Error) as excinfo:
        Automata(project_dir)

    message = str(excinfo.value)
    assert '"clock"' in message
    assert "Clock" in message
    assert '{"type": "any"}' in message


def test_a_configured_element_config_is_not_resolved_again_at_render(project_dir):
    _configure_elements(
        project_dir, 'button:\n  label: !raw "${ nobody }"\n  url: go.html\n'
    )
    (project_dir / "content" / "index.md").write_text("${ elements.button() }")

    Automata(project_dir).build()

    html = (project_dir / "_build" / "index.html").read_text()
    assert "${ nobody }" in html


def test_a_config_passed_in_a_page_is_resolved_at_the_call(project_dir):
    (project_dir / "content" / "index.md").write_text(
        '${ elements.button({"label": "Sum ${ 2 + 3 }", "url": "go.html"}) }'
    )

    Automata(project_dir).build()

    html = (project_dir / "_build" / "index.html").read_text()
    assert "Sum 5" in html


def test_a_template_error_in_a_configured_element_is_reported_once(project_dir):
    config = _configure_elements(
        project_dir,
        """\
        listing:
          collection: homeworks
          columns:
            - heading: Name
              cell_content: !template "${ publication.metadata.nme }"
        """,
    )
    (project_dir / "content" / "index.md").write_text("${ elements.listing() }")

    with pytest.raises(Error) as excinfo:
        Automata(project_dir).build()

    message = str(excinfo.value)
    assert f"{config}:21: website.elements.listing.columns.0.cell_content: " in message
    assert message.count("website.elements") == 1


# finding the project ==================================================================


def test_init_raises_helpful_error_without_automata_yaml(tmp_path):
    with pytest.raises(Error) as excinfo:
        Automata(tmp_path)

    message = str(excinfo.value)
    assert "automata.yaml" in message
    assert str(tmp_path) in message


def test_init_does_not_search_parent_directories(project_dir):
    with contextlib.chdir(project_dir / "content"), pytest.raises(Error):
        Automata()


# publish() ============================================================================


def _add_publish_targets(project_dir, targets: str):
    config = project_dir / "automata.yaml"
    config.write_text(config.read_text() + "publish:\n" + indent(dedent(targets), "  "))


def _record_publishes(project):
    """Add a 'recording' strategy (which can't do a dry run) to the project's
    strategies; return its log."""
    log = []

    def recording(build_dir, config, project_dir):
        log.append(("publish", build_dir, config, project_dir))

    project.strategies["recording"] = Strategy(recording, dry_run=False)

    @project.hooks.on_publish_pre.register()
    def pre(args):
        log.append(("pre", args.strategy))

    @project.hooks.on_publish_post.register()
    def post(args):
        log.append(("post", args.strategy))

    return log


_TWO_TARGETS = """\
      first:
        strategy: recording
        config: {label: one}
      second:
        strategy: recording
        config: {label: two}
"""


def test_publish_builds_then_publishes_the_named_target(project_dir):
    # given
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    log = _record_publishes(project)

    # when
    published = project.publish("second")

    # then: the strategy reported no changes (it returned None)
    assert published == {
        "second": PublishResult(
            target="second", strategy="recording", dry_run=False, changes=None
        )
    }
    assert (project_dir / "_build" / "index.html").exists()
    assert log == [
        ("pre", "recording"),
        ("publish", project_dir / "_build", {"label": "two"}, project_dir),
        ("post", "recording"),
    ]


def test_publish_without_a_target_publishes_every_target(project_dir):
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    log = _record_publishes(project)

    published = project.publish()

    assert sorted(published) == ["first", "second"]
    assert all(not result.dry_run for result in published.values())
    labels = [entry[2]["label"] for entry in log if entry[0] == "publish"]
    assert sorted(labels) == ["one", "two"]


def test_publish_without_a_target_publishes_in_configured_order(project_dir):
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    _record_publishes(project)

    assert list(project.publish()) == ["first", "second"]


def test_publish_reports_each_target_as_it_is_published(project_dir):
    # given: two targets, the second of which fails
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    log = []

    def recording(build_dir, config, project_dir):
        log.append(("publish", config["label"]))
        if config["label"] == "two":
            raise Error("rejected")

    project.strategies["recording"] = Strategy(recording, dry_run=False)

    # when
    with pytest.raises(Error) as excinfo:
        project.publish(
            on_published=lambda result: log.append(("published", result.target))
        )

    # then: the first was reported before the second was published to, and
    # the error names the second
    assert log == [("publish", "one"), ("published", "first"), ("publish", "two")]
    assert str(excinfo.value) == 'Publish target "second": rejected'


def test_publish_unknown_target_is_an_error(project_dir):
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    _record_publishes(project)

    with pytest.raises(Error) as excinfo:
        project.publish("third")

    message = str(excinfo.value)
    assert "third" in message
    assert "first" in message and "second" in message


def test_publish_unknown_strategy_is_an_error(project_dir):
    _add_publish_targets(project_dir, "      site:\n        strategy: carrier-pigeon\n")
    project = Automata(project_dir)

    with pytest.raises(Error) as excinfo:
        project.publish()

    message = str(excinfo.value)
    assert "carrier-pigeon" in message
    assert "gh-pages" in message  # lists what is available


def test_publish_without_publish_targets_is_an_error(project_dir):
    with pytest.raises(Error) as excinfo:
        Automata(project_dir).publish()

    assert "publish" in str(excinfo.value)


def test_publish_checks_the_target_before_building(project_dir):
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    _record_publishes(project)

    with pytest.raises(Error):
        project.publish("third")

    assert not (project_dir / "_build").exists()


def test_publish_checks_rsync_options_before_building(project_dir):
    # given an rsync target with a misspelled option
    _add_publish_targets(
        project_dir,
        """
        server:
          strategy: rsync
          config: {host: example.com, remote_path: /var/www, dleete: true}
        """,
    )

    # when / then: it is refused before anything is built
    with pytest.raises(Error, match='no option "dleete"'):
        Automata(project_dir).publish()
    assert not (project_dir / "_build").exists()


# publish(dry_run=True) ================================================================


def test_a_dry_run_builds_and_reports_each_targets_changes(project_dir):
    from automata.publish import Change

    # given: a strategy that can do dry runs
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    log = _record_publishes(project)
    calls = []

    def previewing(build_dir, config, project_dir, *, dry_run=False):
        calls.append((config["label"], dry_run))
        return [Change("added", f"{config['label']}.html")]

    project.strategies["recording"] = Strategy(previewing)

    # when
    results = project.publish(dry_run=True)

    # then: nothing is published, and the publish hooks aren't fired
    assert results == {
        "first": PublishResult(
            target="first",
            strategy="recording",
            dry_run=True,
            changes=[Change("added", "one.html")],
        ),
        "second": PublishResult(
            target="second",
            strategy="recording",
            dry_run=True,
            changes=[Change("added", "two.html")],
        ),
    }
    assert calls == [("one", True), ("two", True)]
    assert (project_dir / "_build" / "index.html").exists()
    assert log == []


def test_a_dry_run_of_a_named_target(project_dir):
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)

    project.strategies["recording"] = Strategy(lambda b, c, p, *, dry_run=False: [])

    assert project.publish("second", dry_run=True)["second"].changes == []


def test_a_dry_run_with_a_strategy_that_cannot_do_one_is_an_error(project_dir):
    # given: the recording strategy takes no dry_run
    _add_publish_targets(project_dir, _TWO_TARGETS)
    project = Automata(project_dir)
    _record_publishes(project)

    # when
    with pytest.raises(Error) as excinfo:
        project.publish(dry_run=True)

    # then: before building anything
    assert str(excinfo.value) == (
        'Publish target "first" can\'t do a dry run: its strategy, "recording", '
        "doesn't support one."
    )
    assert not (project_dir / "_build").exists()


# discover() ===========================================================================


def test_discover_resolves_a_publication_in_an_ordered_collection(project_dir):
    # given: an ordered collection where hw02's due date depends on hw01's
    lectures = project_dir / "lectures"
    (lectures / "01").mkdir(parents=True)
    (lectures / "02").mkdir()
    (lectures / "collection.yaml").write_text(
        dedent("""\
            publication_schema:
                required_artifacts: []
                metadata_schema:
                    required_keys:
                        date: {type: date}
                is_ordered: true
        """)
    )
    (lectures / "01" / "publication.yaml").write_text(
        "metadata:\n  date: 2026-01-05\nartifacts: {}\n"
    )
    (lectures / "02" / "publication.yaml").write_text(
        "metadata:\n  date: 7 days after ${ previous.metadata.date }\nartifacts: {}\n"
    )

    # when
    universe = Automata(project_dir).discover()
    publication = universe.collections["lectures"].publications["02"]

    # then
    import datetime

    assert publication.metadata["date"] == datetime.date(2026, 1, 12)


def test_discover_finds_a_publication_outside_any_collection(project_dir):
    notes = project_dir / "notes"
    notes.mkdir()
    (notes / "publication.yaml").write_text(
        "metadata:\n  title: Notes\nartifacts:\n  notes.pdf:\n    missing_ok: true\n"
    )

    universe = Automata(project_dir).discover()
    publication = universe.collections["default"].publications["notes"]

    assert publication.metadata == {"title": "Notes"}
    assert "notes.pdf" in publication.artifacts


# malformed configuration ==============================================================


@pytest.mark.parametrize(
    "targets, expected",
    [
        ("      site:\n        config: {}\n", 'publish.site must have a "strategy"'),
        ("      site: gh-pages\n", "publish.site must be a mapping"),
        (
            "      site:\n        strategy: recording\n        confg: {}\n",
            'publish.site has unknown key "confg"',
        ),
        (
            "      site:\n        strategy: recording\n        config: [1]\n",
            "publish.site.config must be a mapping",
        ),
    ],
)
def test_malformed_publish_targets_are_reported_before_building(
    project_dir, targets, expected
):
    _add_publish_targets(project_dir, targets)
    project = Automata(project_dir)
    _record_publishes(project)

    with pytest.raises(Error) as excinfo:
        project.publish()

    assert expected in str(excinfo.value)
    assert not (project_dir / "_build").exists()


def test_a_missing_content_directory_is_reported(project_dir):
    import shutil

    shutil.rmtree(project_dir / "content")

    with pytest.raises(Error) as excinfo:
        Automata(project_dir).build()

    message = str(excinfo.value)
    assert "content_directory" in message
    assert str(project_dir / "content") in message


# discovery ============================================================================


def _ignoring(tmp_path, patterns):
    """A project that ignores *patterns*, with publications in directories
    that match them, and in one that doesn't (notes/final)."""
    project = _write_release_project(tmp_path / "project")
    config = project / "automata.yaml"
    listed = "".join(f"  - {pattern!r}\n" for pattern in patterns)
    config.write_text(config.read_text() + f"ignore:\n{listed}")
    for directory in ["_previous/labs", "past-2024", "notes/drafts", "notes/final"]:
        (project / directory).mkdir(parents=True)
        (project / directory / "publication.yaml").write_text("artifacts: {}")
    # an old collection whose configuration no longer resolves
    (project / "_previous" / "labs" / "collection.yaml").write_text(
        "publication_schema: ${ vars.gone }\n"
    )
    return project


def test_discover_skips_the_directories_listed_under_ignore(tmp_path):
    project = _ignoring(tmp_path, ["_previous", "past-*", "notes/drafts"])

    universe = Automata(project).discover()

    assert set(universe.collections["default"].publications) == {"notes/final"}


def test_check_skips_the_directories_listed_under_ignore(tmp_path):
    project = _ignoring(tmp_path, ["_previous", "past-*", "notes/drafts"])

    assert Automata(project).check() == []


@pytest.mark.parametrize("filename", ["publication.yaml", "collection.yaml"])
def test_materials_in_the_content_directory_are_an_error(tmp_path, filename):
    # given: a materials file inside the content directory, whose copy in the
    # build would otherwise be published, and stop the next build's cleaning
    project = _write_release_project(tmp_path / "project")
    (project / "content" / "demos").mkdir(parents=True)
    (project / "content" / "demos" / filename).write_text("artifacts: {}\n")

    # when / then: discovery refuses it, naming the file
    with pytest.raises(Error) as error:
        Automata(project).discover()
    message = str(error.value)
    assert str(project / "content" / "demos" / filename) in message
    assert "content directory" in message


def test_check_reports_materials_in_the_content_directory(tmp_path):
    # given: a publication.yaml inside the content directory
    project = _write_release_project(tmp_path / "project")
    (project / "content" / "demos").mkdir(parents=True)
    (project / "content" / "demos" / "publication.yaml").write_text("artifacts: {}\n")

    # when
    problems = Automata(project).check(current_time=datetime(2025, 1, 15))

    # then: it is one problem, and the other materials are still checked
    assert len(problems) == 1
    assert "content directory" in str(problems[0])


def test_discover_skips_the_build_directory_and_hidden_directories(tmp_path):
    # given: publication.yaml files in a stale build and in a hidden directory
    project = _write_release_project(tmp_path / "project")
    for directory in ["_build/materials/old", ".drafts/hw99", ".venv/lib/pkg"]:
        (project / directory).mkdir(parents=True)
        (project / directory / "publication.yaml").write_text("artifacts: {}")

    # when
    universe = Automata(project).discover()

    # then
    assert universe.collections["default"].publications == {}
