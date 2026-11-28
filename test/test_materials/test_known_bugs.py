"""Regression tests for bugs found in materials discovery, build and export.

Each test is marked xfail(strict=True) until its bug is fixed.
"""

import datetime
import pathlib
from zoneinfo import ZoneInfo

import pytest

from automata.materials import (
    UnbuiltArtifact,
    build,
)


def _write(root: pathlib.Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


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
