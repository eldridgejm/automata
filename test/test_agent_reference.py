"""Tests of the agent reference, doc/source/agent_reference.rst.

The agent reference's examples are the files of one small course, each a code block
whose caption is the file's path. These tests write those files to a project,
check and build it, run the agent reference's console sessions in it, and check what
the agent reference says about it (and what its "Common mistakes" say would go
wrong), so that the agent reference can't drift from the code.
"""

import datetime
import os
import re
import shutil
import sys
import textwrap
from pathlib import Path

import pytest
from typer.testing import CliRunner

import automata
from automata import Automata
from automata.cli import app_for_directory
from automata.exceptions import Error

ROOT = Path(__file__).parent.parent
REFERENCE = ROOT / "doc" / "source" / "agent_reference.rst"

# the time the agent reference's course is checked and built at: in week 3, after
# homework 1's solution is released, before homework 2's due date
NOW = datetime.datetime(2026, 10, 4, 12)


# the agent reference's code blocks ====================================================


class Block:
    """A code block of the agent reference: its language, options and text."""

    def __init__(self, language: str, options: dict[str, str], text: str, line: int):
        self.language = language
        self.options = options
        self.text = text
        self.line = line


def _blocks() -> list[Block]:
    if not REFERENCE.exists():
        return []
    source = REFERENCE.read_text()
    blocks = []
    pattern = re.compile(
        r"^\.\. code-block:: *(\S+)\n((?:    :[\w-]+:.*\n)*)\n((?:    .*\n|[ \t]*\n)*)",
        re.M,
    )
    for match in pattern.finditer(source):
        options = dict(re.findall(r"^    :([\w-]+):[ \t]*(.*)$", match[2], re.M))
        text = textwrap.dedent(match[3]).strip("\n") + "\n"
        line = source.count("\n", 0, match.start()) + 1
        blocks.append(Block(match[1], options, text, line))
    return blocks


def _course_files() -> dict[str, str]:
    """The example course's files, by path: the blocks with a caption."""
    files: dict[str, str] = {}
    for block in _blocks():
        caption = block.options.get("caption")
        if caption is None:
            continue
        assert caption not in files, f"{caption} is shown twice (line {block.line})"
        files[caption] = block.text
    return files


def _named(name: str) -> Block:
    (block,) = [b for b in _blocks() if b.options.get("name") == name]
    return block


def test_the_reference_has_code_blocks():
    assert len(_blocks()) > 10


def test_every_yaml_block_is_a_file_of_the_example_course():
    # so that every YAML example is tested
    uncaptioned = [
        block.line
        for block in _blocks()
        if block.language == "yaml" and "caption" not in block.options
    ]

    assert uncaptioned == []


def test_the_list_of_the_example_courses_files_is_its_files():
    listed = _named("example-course-files").text.split()

    assert sorted(listed) == sorted(_course_files())


# the example course ===================================================================


def _write_course(directory: Path) -> Path:
    """The example course, written to *directory*, without rebuilding the
    default theme's Tailwind CSS (which installs it with npm)."""
    for path, text in _course_files().items():
        (directory / path).parent.mkdir(parents=True, exist_ok=True)
        (directory / path).write_text(text)
    config = directory / "automata.yaml"
    theme = "    use: default\n    config:\n"
    assert theme in config.read_text()
    config.write_text(
        config.read_text().replace(theme, theme + "      rebuild_tailwind: false\n")
    )
    return directory


@pytest.fixture
def course(tmp_path, monkeypatch):
    """The example course, in a directory of its own, with automata on the PATH
    (its recipes run it)."""
    bin_directory = Path(sys.executable).parent
    monkeypatch.setenv("PATH", f"{bin_directory}{os.pathsep}{os.environ['PATH']}")
    return _write_course(tmp_path / "course")


def test_the_example_course_has_no_problems(course):
    assert Automata(course).check(current_time=NOW) == []


def test_the_example_course_discovers_as_the_reference_says(course):
    universe = Automata(course).discover()
    homeworks = universe.collections["homeworks"].publications
    lectures = universe.collections["lectures"].publications

    # the second homework and lecture are dated from the first, with previous
    assert homeworks["02"].metadata == {
        "number": 2,
        "due": datetime.datetime(2026, 10, 9, 23, 59),
    }
    assert homeworks["02"].artifacts["solution.pdf"].release_time == (
        datetime.datetime(2026, 10, 10, 23, 59)
    )
    assert homeworks["02"].artifacts["solution.pdf"].ready is False
    assert lectures["02-sorting"].metadata["date"] == datetime.date(2026, 9, 24)
    assert lectures["01-intro"].artifacts["slides.pdf"].release_time == (
        datetime.datetime(2026, 9, 22, 8, 0)
    )
    # vars written as dates, or with !datetime.parse, are dates
    assert Automata(course).config.vars["final"] == datetime.datetime(
        2026, 12, 11, 8, 0
    )


@pytest.fixture
def built(course):
    Automata(course).build(current_time=NOW)
    return course / "_build"


@pytest.mark.integration
def test_the_example_course_builds_only_what_is_released(built):
    materials = built / "materials"

    assert (materials / "homeworks/01/solution.pdf").read_text() == "Solution 1\n"
    assert (materials / "homeworks/01/homework.pdf").read_text() == (
        "Homework 01, due Friday, October 2 at 11:59 PM.\n"
    )
    # ready: false
    assert not (materials / "homeworks/02/solution.pdf").exists()
    # missing_ok: true, and no file
    assert not (materials / "lectures/01-intro/notes.pdf").exists()
    assert (materials / "lectures/02-sorting/slides.pdf").read_text() == "Lecture 2\n"


@pytest.mark.integration
def test_the_example_course_site_shows_the_schedule_and_listing(built):
    schedule = (built / "index.html").read_text()
    homeworks = (built / "homeworks.html").read_text()

    assert "Lecture 1: Introduction" in schedule
    assert "Welcome to DSC 10!" in schedule
    assert "Midterm on Friday, October 23" in schedule
    assert "Homeworks in DSC 10" in homeworks
    assert "Not released yet" in homeworks
    assert 'href="./materials/homeworks/01/solution.pdf"' in homeworks
    assert "Homework 2</a>\nis due Friday, October 9." in homeworks
    # the extension's template replaces the theme's empty one
    assert '<meta name="robots" content="noindex">' in schedule


# the console sessions =================================================================


def _sessions() -> list[Block]:
    return [block for block in _blocks() if block.language == "console"]


def test_the_reference_has_console_sessions():
    assert _sessions()


@pytest.mark.parametrize("session", _sessions(), ids=lambda block: str(block.line))
def test_a_console_session_prints_what_it_shows(session, course, monkeypatch):
    monkeypatch.chdir(course)
    app, problem = app_for_directory(course)
    assert problem is None
    commands: list[tuple[str, list[str]]] = []
    for line in session.text.splitlines():
        if line.startswith("$ "):
            commands.append((line[2:], []))
        else:
            commands[-1][1].append(line)

    for command, output in commands:
        program, *args = command.split()
        assert program == "automata"
        result = CliRunner().invoke(app, args)
        assert (command, result.output.splitlines()) == (command, output)


# what the "Common mistakes" say =======================================================


def _mutated(course: Path, path: str, old: str, new: str) -> Path:
    text = (course / path).read_text()
    assert old in text
    (course / path).write_text(text.replace(old, new, 1))
    return course


def _problems(course: Path) -> str:
    """What automata check says about *course*: its problems, or the error
    loading it."""
    try:
        problems = Automata(course).check(current_time=NOW)
    except Error as error:
        return str(error)
    return "\n".join(problem.message for problem in problems)


MISTAKES = {
    "extra activities written without !template": (
        "website/schedule.yaml",
        "extra_primary_activities: !template",
        "extra_primary_activities:",
        "Add !template after the key",
    ),
    "a schedule announcement written with !template": (
        "website/schedule.yaml",
        "content: Welcome",
        "content: !template Welcome",
        "Remove !template",
    ),
    "a calendar label written without !template": (
        "automata.yaml",
        'due: !template "HW',
        'due: "HW',
        "This value is a template",
    ),
    "a release time without a time": (
        "lectures/01-intro/publication.yaml",
        "release_time: ${ this.metadata.date } at 08:00",
        "release_time: ${ this.metadata.date }",
        "Please include a time component",
    ),
    "a publication's own metadata without this": (
        "lectures/01-intro/publication.yaml",
        "release_time: ${ this.metadata.date } at 08:00",
        "release_time: ${ metadata.date } at 08:00",
        "'metadata' is undefined",
    ),
    "a template interpolated rather than used": (
        "homeworks/01/publication.yaml",
        "artifacts: !use templates.artifacts",
        "artifacts: ${ templates.artifacts }",
        "use __splice__ (or __use__ for a template)",
    ),
    "a !template inside a collection's template": (
        "homeworks/collection.yaml",
        "release_time: 1 day",
        "release_time: !template 1 day",
        "Remove this !template",
    ),
    "a mapping inserted with ${ }": (
        "homeworks/01/publication.yaml",
        "number: 1",
        "number: ${ vars }",
        "can't be inserted into a string",
    ),
    "a metadata key not in the schema": (
        "homeworks/01/publication.yaml",
        "number: 1",
        "number: 1\n  topic: Loops",
        'unexpected extra key "topic"',
    ),
    "an artifact not in the schema": (
        "lectures/02-sorting/publication.yaml",
        "artifacts:",
        "artifacts:\n  code.zip:\n    recipe: touch code.zip",
        'unexpected extra key "code.zip"',
    ),
    "a frontmatter key other than vars and template": (
        "website/content/homeworks.md",
        "vars:",
        "title: Homeworks\nvars:",
        'unexpected extra key "title"',
    ),
    "a boolean written as no": (
        "homeworks/02/publication.yaml",
        "ready: false",
        "ready: no",
        "Cannot convert to bool: 'no'",
    ),
    "previous in an unordered collection": (
        "lectures/collection.yaml",
        "is_ordered: true",
        "is_ordered: false",
        "'previous' is undefined",
    ),
    "a schedule event in none of its weeks": (
        "website/schedule.yaml",
        "  - Recursion\n",
        "",
        "is in none of its weeks",
    ),
    "a week_order that isn't one of the choices": (
        "website/schedule.yaml",
        "announcements:",
        "week_order: newest_first\n\nannouncements:",
        'Expected "this_week_first" or "chronological", but got "newest_first"',
    ),
    "an announcement for a week the schedule doesn't have": (
        "website/schedule.yaml",
        "  - week: 1\n",
        "  - week: 11\n",
        "Week 11 is not in the schedule",
    ),
    "publication used in a plain value of the schedule": (
        "website/schedule.yaml",
        "content: Welcome to ${ course.name }!",
        "content: Welcome to ${ publication.metadata.number }!",
        "'publication' is only available in a template",
    ),
}


@pytest.mark.parametrize("mistake", MISTAKES)
def test_a_common_mistake_is_reported(mistake, course):
    path, old, new, message = MISTAKES[mistake]

    assert message in _problems(_mutated(course, path, old, new))


@pytest.mark.integration
def test_jinja_braces_and_a_key_named_like_a_method_in_a_page(course):
    _mutated(course, "automata.yaml", "vars:\n", "vars:\n  items: Bring a pencil\n")
    page = course / "website/content/homeworks.md"
    page.write_text(
        page.read_text() + '\n{{ course.name }} ${ vars.items } ${ vars["items"] }\n'
    )

    Automata(course).build(current_time=NOW)
    html = (course / "_build/homeworks.html").read_text()

    assert "{{ course.name }}" in html
    assert "built-in method" not in html
    assert html.count("Bring a pencil") == 2


def test_publications_are_in_the_order_of_their_keys_as_text(course):
    for key in ("10", "9"):
        shutil.copytree(course / "homeworks/02", course / "homeworks" / key)

    homeworks = Automata(course).discover().collections["homeworks"].publications

    assert list(homeworks) == ["01", "02", "10", "9"]


# pointers to the agent reference ======================================================


def test_the_package_docstring_says_where_the_reference_is():
    assert automata.__doc__ is not None
    assert "docs/agent_reference.rst" in automata.__doc__
    assert "doc/source/" in automata.__doc__


def test_the_readme_and_the_index_point_to_the_reference():
    assert "agent_reference" in (ROOT / "README.md").read_text()
    assert ":doc:`agent_reference`" in (ROOT / "doc/source/index.rst").read_text()


def test_every_one_liner_in_the_docs_names_the_agent_reference():
    one_liner = re.compile(r"automata\.__file__\)\.parent / 'docs' / '([^']+)'")
    named = {
        name
        for page in [ROOT / "README.md", *(ROOT / "doc" / "source").rglob("*.rst")]
        for name in one_liner.findall(page.read_text())
    }

    assert named == {"agent_reference.rst"}
    assert (ROOT / "doc" / "source" / "agent_reference.rst").exists()


# what automata status says about the example course ===================================


def test_status_reports_no_error_for_the_example_courses_left_out_notes(course):
    # lectures/01-intro's notes.pdf is missing_ok and has no file
    status = Automata(course).status(current_time=NOW)

    states = {a.key: a.state for a in status.artifacts}
    assert states["lectures/01-intro/notes.pdf"] == "left out"
    assert "missing" not in status.counts
