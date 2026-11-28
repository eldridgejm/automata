"""Regression tests for bugs found in materials discovery, build and export.

Each test is marked xfail(strict=True) until its bug is fixed.
"""

import datetime
import pathlib
import time
from zoneinfo import ZoneInfo

import pytest

from automata.materials import (
    UnbuiltArtifact,
    build,
)
from automata.materials.exceptions import BuildError


def _write(root: pathlib.Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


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
