"""Regression tests for bugs found in materials discovery, build and export.

Each test is marked xfail(strict=True) until its bug is fixed.
"""

import datetime
import os
import pathlib
import time
from zoneinfo import ZoneInfo

import pytest

from automata.materials import (
    Collection,
    ExportedArtifact,
    Publication,
    PublicationSchema,
    UnbuiltArtifact,
    Universe,
    build,
    deserialize,
    discover,
    export,
    serialize,
)
from automata.materials.exceptions import BuildError


def _write(root: pathlib.Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.mark.xfail(
    strict=True,
    reason="bug: the previous publication's resolved values are interpolated again",
)
def test_raw_value_in_previous_publication_is_not_interpolated_again(tmp_path):
    # given an ordered collection whose first publication keeps ${OUT} literal
    _write(
        tmp_path,
        "labs/collection.yaml",
        "publication_schema:\n  required_artifacts: [lab.pdf]\n  is_ordered: true\n",
    )
    _write(
        tmp_path,
        "labs/01/publication.yaml",
        'artifacts:\n  lab.pdf:\n    recipe: !raw "OUT=lab.pdf; make ${OUT}"\n',
    )
    _write(
        tmp_path,
        "labs/02/publication.yaml",
        "artifacts:\n  lab.pdf:\n    recipe: make lab.pdf\n",
    )

    # when
    universe = discover(tmp_path)

    # then
    publications = universe.collections["labs"].publications
    assert publications["01"].artifacts["lab.pdf"].recipe == "OUT=lab.pdf; make ${OUT}"
    assert publications["02"].artifacts["lab.pdf"].recipe == "make lab.pdf"


@pytest.mark.xfail(
    strict=True,
    reason="bug: export follows an absolute artifact key outside the output directory",
)
def test_export_does_not_touch_files_outside_outdir(tmp_path):
    # given a default-collection publication whose artifact key is absolute
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "precious.txt").write_text("keep me")
    course = tmp_path / "course"
    _write(course, "notes/publication.yaml", f"artifacts:\n  {victim}: {{}}\n")
    _write(course, "notes/notes.txt", "x")
    universe = discover(course)
    built = build(universe, jobs=1)

    # when
    try:
        export(built, outdir=course / "_build")
    except Exception:
        pass

    # then nothing outside the output directory was changed
    assert (victim / "precious.txt").read_text() == "keep me"


@pytest.mark.xfail(
    strict=True, reason="bug: exporting onto an artifact's own source deletes it"
)
def test_export_onto_source_keeps_the_source(tmp_path):
    # given a hand-made artifact, with no recipe
    _write(
        tmp_path,
        "hw/collection.yaml",
        "publication_schema:\n  required_artifacts: [hw.pdf]\n",
    )
    _write(tmp_path, "hw/01/publication.yaml", "artifacts:\n  hw.pdf: {}\n")
    source = tmp_path / "hw" / "01" / "hw.pdf"
    source.write_text("hand-written homework")
    built = build(discover(tmp_path), jobs=1)

    # when the output directory is the project itself
    try:
        export(built, outdir=tmp_path)
    except Exception:
        pass

    # then
    assert source.read_text() == "hand-written homework"


@pytest.mark.xfail(
    strict=True,
    reason="bug: exporting a built artifact with the default prefix replaces outdir",
)
def test_export_of_an_artifact_with_default_prefix_keeps_outdir(tmp_path):
    # given
    workdir = tmp_path / "work"
    workdir.mkdir()
    (workdir / "hw.pdf").write_text("x")
    built = build(UnbuiltArtifact(workdir=workdir, path="hw.pdf"), jobs=1)
    outdir = tmp_path / "out"
    outdir.mkdir()
    (outdir / "index.html").write_text("site")

    # when
    try:
        export(built, outdir)
    except ValueError:
        pass

    # then
    assert (outdir / "index.html").read_text() == "site"


def _roundtrip(metadata):
    publication = Publication(
        metadata=metadata, artifacts={"hw.pdf": ExportedArtifact("x/hw.pdf")}
    )
    universe = Universe(
        {"c": Collection(PublicationSchema(required_artifacts=[]), {"p": publication})}
    )
    return deserialize(serialize(universe)).collections["c"].publications["p"].metadata


@pytest.mark.xfail(
    strict=True,
    reason="bug: materials.json round trip leaves dates in lists as strings",
)
def test_serialize_round_trip_keeps_dates_in_a_list():
    metadata = {"dates": [datetime.date(2026, 1, 5), datetime.date(2026, 1, 7)]}
    assert _roundtrip(metadata) == metadata


@pytest.mark.xfail(
    strict=True,
    reason="bug: materials.json round trip turns date-like strings into dates",
)
def test_serialize_round_trip_keeps_a_date_like_string():
    metadata = {"room": "2026-01-05"}
    assert _roundtrip(metadata) == metadata


@pytest.mark.xfail(
    strict=True,
    reason="bug: one nesting error drops every collection when collecting errors",
)
def test_nesting_error_leaves_other_collections_discovered(tmp_path):
    # given a healthy collection and one with a publication inside a publication
    _write(
        tmp_path,
        "homeworks/collection.yaml",
        "publication_schema:\n  required_artifacts: [hw.pdf]\n",
    )
    _write(
        tmp_path,
        "homeworks/01/publication.yaml",
        "artifacts:\n  hw.pdf: {recipe: touch hw.pdf}\n",
    )
    _write(
        tmp_path,
        "lectures/collection.yaml",
        "publication_schema:\n"
        "  required_artifacts: []\n"
        "  allow_unspecified_artifacts: true\n",
    )
    _write(tmp_path, "lectures/01/publication.yaml", "artifacts: {}\n")
    _write(tmp_path, "lectures/01/extra/publication.yaml", "artifacts: {}\n")

    # when
    errors: list = []
    universe = discover(tmp_path, errors=errors)

    # then
    assert len(errors) == 1
    assert "homeworks" in universe.collections


@pytest.mark.xfail(
    strict=True, reason="bug: discovery walks a symlink to an ancestor again and again"
)
def test_symlink_to_an_ancestor_is_not_walked_again(tmp_path):
    # given
    _write(tmp_path, "notes/publication.yaml", "artifacts: {}\n")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "up").symlink_to("..")

    # when
    universe = discover(tmp_path)

    # then
    assert list(universe.collections["default"].publications) == ["notes"]


@pytest.mark.xfail(
    strict=True,
    reason="bug: an unreadable directory crashes discovery with a raw PermissionError",
)
@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any directory")
def test_unreadable_directory_is_a_discovery_error(tmp_path):
    from automata.materials.exceptions import DiscoveryError

    # given
    _write(tmp_path, "notes/publication.yaml", "artifacts: {}\n")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0)

    # when / then
    try:
        with pytest.raises(DiscoveryError):
            discover(tmp_path)
    finally:
        locked.chmod(0o755)


@pytest.mark.xfail(
    strict=True, reason="bug: capturing recipe output waits for background children"
)
def test_recipe_leaving_a_background_child_does_not_block_the_build(tmp_path):
    # given a recipe that finishes at once, leaving a child holding stdout
    artifact = UnbuiltArtifact(
        workdir=tmp_path, path="out.txt", recipe="touch out.txt; sleep 3 &"
    )

    # when
    start = time.monotonic()
    build(artifact, jobs=1)
    elapsed = time.monotonic() - start

    # then
    assert elapsed < 2


@pytest.mark.xfail(
    strict=True,
    reason="bug: release times are compared as naive local times (DST fold)",
)
def test_release_in_the_repeated_hour_is_not_built_early(tmp_path):
    from automata.util.resolution import times_in

    # given: DST ends in Los Angeles on 2026-11-01, 01:00-02:00 happens twice
    (tmp_path / "sol.pdf").write_text("x")
    utc = datetime.timezone.utc
    release = datetime.datetime(2026, 11, 1, 9, 15, tzinfo=utc)  # 01:15 PST
    now = datetime.datetime(2026, 11, 1, 8, 30, tzinfo=utc)  # 01:30 PDT, earlier
    artifact = UnbuiltArtifact(workdir=tmp_path, path="sol.pdf", release_time=release)

    # when
    with times_in(ZoneInfo("America/Los_Angeles")):
        result = build(artifact, current_time=now, jobs=1)

    # then the release is 45 minutes away, so the artifact is not built
    assert result is None


@pytest.mark.xfail(strict=True, reason="bug: BuildError doubles braces in the path")
def test_build_error_shows_braces_in_the_path_once(tmp_path):
    artifact = UnbuiltArtifact(workdir=tmp_path, path="notes{v2}.pdf", recipe="exit 3")
    with pytest.raises(BuildError) as error:
        build(artifact, jobs=1)
    assert "notes{v2}.pdf" in str(error.value)


@pytest.mark.xfail(
    strict=True, reason="bug: find_parent_collection never checks the last directory"
)
def test_find_parent_collection_with_a_relative_path(tmp_path, monkeypatch):
    from automata.materials._discover import find_parent_collection

    # given
    (tmp_path / "collection.yaml").write_text("publication_schema: {}\n")
    (tmp_path / "hw01").mkdir()
    monkeypatch.chdir(tmp_path)

    # when / then
    assert find_parent_collection(pathlib.Path("hw01")) is not None
