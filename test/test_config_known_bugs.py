"""Tests for bugs found in reading configuration: includes, source maps,
ignore patterns, and automata check."""

import datetime
import os
import subprocess
import sys
from pathlib import Path

import pytest

from automata import Automata, exceptions
from automata.config import is_ignored, read_config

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


def _read_config_in_subprocess(path: Path, timeout: float = 10) -> str:
    """Read the configuration at *path* in a child process: "Error: <message>"
    for an automata Error, "OK" if it reads, failing the test if the read
    doesn't finish within *timeout* seconds."""
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from automata import exceptions\n"
        "from automata.config import read_config\n"
        "try:\n"
        "    read_config(Path(sys.argv[1]))\n"
        "except exceptions.Error as e:\n"
        "    print('Error:', e)\n"
        "else:\n"
        "    print('OK')\n"
    )
    try:
        result = subprocess.run(
            [sys.executable, "-c", code, str(path)],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"reading {path} didn't finish within {timeout} s")
    return result.stdout.strip() or result.stderr.strip()


@pytest.mark.xfail(
    strict=True, reason="bug: an include cycle on the way to website.elements hangs"
)
def test_a_website_that_includes_itself_is_an_error_not_a_hang(tmp_path):
    # given a website.yaml that includes itself
    config = _write(
        tmp_path,
        {
            "automata.yaml": _COURSE + "website: !include website.yaml\n",
            "website.yaml": "!include website.yaml\n",
        },
    )

    # when the configuration is read
    output = _read_config_in_subprocess(config)

    # then it is an error
    assert output.startswith("Error:")


@pytest.mark.xfail(
    strict=True, reason="bug: an include cycle at the root of automata.yaml hangs"
)
def test_a_cycle_of_files_included_at_the_root_is_an_error_not_a_hang(tmp_path):
    # given automata.yaml including a.yaml, which includes b.yaml, which
    # includes a.yaml
    config = _write(
        tmp_path,
        {
            "automata.yaml": "!include a.yaml\n",
            "a.yaml": "!include b.yaml\n",
            "b.yaml": "!include a.yaml\n",
        },
    )

    # when the configuration is read
    output = _read_config_in_subprocess(config)

    # then it is an error
    assert output.startswith("Error:")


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
    reason="bug: a key merged from a list of anchors is located at the last one",
)
def test_a_key_merged_from_a_list_of_anchors_is_located_where_its_value_is(tmp_path):
    # given build.jobs merged from the first of two anchors (YAML takes the
    # first), whose jobs: 0 is on line 8
    config = _write(
        tmp_path,
        {
            "automata.yaml": _COURSE + "vars:\n"
            "  serial: &serial {jobs: 0}\n"
            "  parallel: &parallel {jobs: 4}\n"
            "build:\n"
            "  <<: [*serial, *parallel]\n" + _WEBSITE
        },
    )

    # when the configuration is read
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config)

    # then the error is located on line 8
    assert str(excinfo.value).startswith(f"{config}:8: build.jobs: ")


@pytest.mark.xfail(
    strict=True,
    raises=exceptions.Error,
    reason="bug: an interpolated absolute include path is prefixed with its directory",
)
def test_an_interpolated_absolute_include_in_an_included_file_is_read(tmp_path):
    # given a file outside the project, named by an absolute path in vars, and
    # included by an interpolated path in automata.yaml and in an included file
    shared = tmp_path / "elsewhere" / "shared.yaml"
    shared.parent.mkdir()
    shared.write_text("office: B240\n")
    config = _write(
        tmp_path / "project",
        {
            "automata.yaml": _COURSE + _WEBSITE + "vars:\n"
            f"  shared: {shared}\n"
            '  top: !include "${ vars.shared }"\n'
            "  nested: !include sub/nested.yaml\n",
            "sub/nested.yaml": 'inner: !include "${ vars.shared }"\n',
        },
    )

    # when the configuration is read
    vars = read_config(config).vars

    # then both includes read the shared file
    assert vars["top"] == {"office": "B240"}
    assert vars["nested"] == {"inner": {"office": "B240"}}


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


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="bug: a non-string include path is reported without its line or keypath",
)
def test_a_non_string_include_path_is_located(tmp_path):
    # given an include whose path, on line 12, is a list
    config = _write(
        tmp_path,
        {
            "automata.yaml": _COURSE
            + _WEBSITE
            + "vars:\n  schedule: !include [schedule.yaml]\n"
        },
    )

    # when the configuration is read
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config)

    # then the error gives the include's line and keypath
    assert str(excinfo.value) == (
        f"{config}:12: vars.schedule: Expected a string, but got a list."
    )


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="bug: including a directory gives an IsADirectoryError: prefix",
)
def test_including_a_directory_is_reported_without_the_exception_type(tmp_path):
    # given an include, on line 12, of a directory
    config = _write(
        tmp_path,
        {
            "automata.yaml": _COURSE + _WEBSITE + "vars:\n  a: !include sub\n",
            "sub/x.yaml": "1\n",
        },
    )

    # when the configuration is read
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config)

    # then the error is located at the include, and in automata's words
    message = str(excinfo.value)
    assert message.startswith(f"{config}:12: vars.a: ")
    assert "IsADirectoryError" not in message


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="bug: including a non-UTF-8 file gives a UnicodeDecodeError: prefix",
)
def test_including_a_file_that_is_not_utf8_is_reported_without_the_exception_type(
    tmp_path,
):
    # given an include, on line 12, of a Latin-1 file
    config = _write(
        tmp_path,
        {"automata.yaml": _COURSE + _WEBSITE + "vars:\n  a: !include latin1.yaml\n"},
    )
    (tmp_path / "latin1.yaml").write_bytes("room: caf\xe9\n".encode("latin-1"))

    # when the configuration is read
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config)

    # then the error is located at the include, names the file, and is in
    # automata's words
    message = str(excinfo.value)
    assert message.startswith(f"{config}:12: vars.a: ")
    assert "latin1.yaml" in message
    assert "UnicodeDecodeError" not in message


@pytest.mark.xfail(
    strict=True,
    raises=UnicodeDecodeError,
    reason="bug: an automata.yaml that isn't UTF-8 raises a bare UnicodeDecodeError",
)
def test_an_automata_yaml_that_is_not_utf8_is_an_automata_error(tmp_path):
    # given an automata.yaml in Latin-1
    config = tmp_path / "automata.yaml"
    config.write_bytes(
        (_COURSE + _WEBSITE + "vars:\n  room: caf\xe9\n").encode("latin-1")
    )

    # when the configuration is read
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config)

    # then the error names the file
    assert str(config) in str(excinfo.value)
