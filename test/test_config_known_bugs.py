"""Tests for bugs found in reading configuration: includes, source maps,
ignore patterns, and automata check."""

import datetime
import os
from pathlib import Path

import pytest

from automata import Automata
from automata.config import is_ignored

_COURSE = """\
course:
  name: T
  title: T
  term: F
  first_week_start: 2026-01-05
  timezone: America/Los_Angeles
"""

_WEBSITE = """\
website:
  theme: default
  content_directory: content
  build_directory: _build
"""


def _write(directory: Path, files: dict[str, str]) -> Path:
    """Write *files* (relative path: text) under *directory*; return its
    automata.yaml."""
    for name, text in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return directory / "automata.yaml"


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="bug: check doesn't give page frontmatter the course",
)
def test_check_accepts_frontmatter_that_uses_the_course(tmp_path):
    # given a page whose frontmatter uses course.name, as a build allows
    _write(
        tmp_path,
        {
            "automata.yaml": _COURSE + "website:\n"
            "  theme:\n"
            "    use: default\n"
            "    config: {rebuild_tailwind: false}\n"
            "  content_directory: content\n"
            "  build_directory: _build\n",
            "content/index.md": '---\nvars:\n  heading: "${ course.name } home"\n---\n'
            "# ${ frontmatter.vars.heading }\n",
        },
    )

    # when the project is checked
    problems = Automata(tmp_path).check(current_time=datetime.datetime(2026, 1, 15, 12))

    # then there are no problems
    assert problems == []


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="bug: an ignore path with ./ segments matches nothing",
)
@pytest.mark.parametrize(
    "pattern, directory",
    [("./_previous", "_previous"), ("notes/./drafts", "notes/drafts")],
)
def test_an_ignore_path_with_dot_segments_is_ignored(tmp_path, pattern, directory):
    # given a directory of the project
    (tmp_path / directory).mkdir(parents=True)

    # when it is checked against its path, written with a ./ segment
    ignored = is_ignored(tmp_path / directory, tmp_path, [pattern])

    # then it is ignored
    assert ignored


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="bug: ignore compares a symlinked directory's target, not its path",
)
@pytest.mark.parametrize("target", ["elsewhere", "project/real"])
def test_a_symlinked_directory_is_ignored_by_its_own_path(tmp_path, target):
    # given a project directory "shared" that is a symlink, to a directory
    # outside the project or inside it
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / target).mkdir(parents=True)
    os.symlink(tmp_path / target, project / "shared")

    # when it is checked against ignore: [shared]
    ignored = is_ignored(project / "shared", project, ["shared"])

    # then it is ignored
    assert ignored
