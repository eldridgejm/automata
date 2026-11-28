"""Tests for automata.config module."""

import contextlib
import datetime
import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent, indent

import pytest
from smartconfig.types import Template

from automata import exceptions
from automata.config import (
    Config,
    is_ignored,
    load_extensions,
    read_config,
    read_config_with_source_map,
)
from automata.website import RENDER_CONTEXT_NAMES, template_field


def test_read_config_reads_valid_config(tmp_path: Path) -> None:
    """Test that read_config successfully reads a valid config file."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            vars:
              course_name: "DSC 101"
              semester: "Fall 2025"

            website:
              theme:
                use: "default"
                config:
                  short_title: "DSC 101"
                  long_title: "Introduction to Data Science"
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    assert isinstance(config, Config)
    assert config.vars["course_name"] == "DSC 101"
    assert config.vars["semester"] == "Fall 2025"
    assert config.website.content_directory == "./content"
    assert config.website.build_directory == "./build"
    assert config.website.theme["use"] == "default"
    assert config.website.theme["config"]["short_title"] == "DSC 101"


def test_read_config_applies_defaults(tmp_path: Path) -> None:
    """Test that read_config applies default values for optional fields."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            website:
              theme: "default"
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    # vars should default to {}
    assert config.vars == {}

    # extensions should default to []
    assert config.extensions == []

    # no directories are ignored
    assert config.ignore == []

    # recipes run one per CPU
    assert config.build.jobs is None

    # Other website defaults
    assert config.website.materials_directory_name == "materials"
    assert config.website.no_render_suffix == ".no_render"
    assert config.website.base_path == "/"


_MINIMAL = """
course:
  name: Test
  title: Test Course
  term: Fall 2025
  first_week_start: 2025-01-06
  timezone: America/Los_Angeles
website:
  theme: "default"
  content_directory: "./content"
  build_directory: "./build"
"""


def test_read_config_reads_build_jobs(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(_MINIMAL + "build:\n  jobs: 1\n")

    assert read_config(config_file).build.jobs == 1


@pytest.mark.parametrize("jobs", ["0", "-2"])
def test_build_jobs_must_be_at_least_one(tmp_path: Path, jobs: str) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(_MINIMAL + f"build:\n  jobs: {jobs}\n")

    with pytest.raises(exceptions.Error, match="build.jobs must be at least 1"):
        read_config(config_file)


def test_read_config_raises_on_missing_file(tmp_path: Path) -> None:
    """Test that read_config raises FileNotFoundError for missing files."""
    config_file = tmp_path / "nonexistent.yaml"

    with pytest.raises(FileNotFoundError):
        read_config(config_file)


def test_read_config_raises_on_invalid_yaml(tmp_path: Path) -> None:
    """Test that read_config raises an error for invalid YAML."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text("invalid: yaml: content: [")

    with pytest.raises(Exception):  # YAML parsing error
        read_config(config_file)


def test_read_config_raises_on_missing_required_fields(tmp_path: Path) -> None:
    """Test that read_config raises ResolutionError for missing required fields."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            vars:
              test: "value"
            # Missing required 'website' field
            """
        )
    )

    with pytest.raises(exceptions.Error):
        read_config(config_file)


def test_read_config_validates_nested_structure(tmp_path: Path) -> None:
    """Test that read_config validates nested configuration structure."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            website:
              theme: "default"
              content_directory: "./content"
              # Missing required build_directory
            """
        )
    )

    with pytest.raises(exceptions.Error):
        read_config(config_file)


def test_read_config_with_empty_vars(tmp_path: Path) -> None:
    """Test that read_config handles empty vars dict."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            vars: {}

            website:
              theme: "default"
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    assert config.vars == {}


def test_read_config_with_extensions_list(tmp_path: Path) -> None:
    """Test that read_config handles extensions as a list."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            extensions:
              - "default"
              - "./custom-theme"
              - use: "my-ext"
                config:
                  key: "value"

            website:
              theme: "default"
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    assert len(config.extensions) == 3
    assert config.extensions[0] == "default"
    assert config.extensions[1] == "./custom-theme"
    assert config.extensions[2]["use"] == "my-ext"
    assert config.extensions[2]["config"]["key"] == "value"


def test_read_config_performs_variable_interpolation(tmp_path: Path) -> None:
    """Test that read_config performs variable interpolation from vars."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            vars:
              course_name: "DSC 101"
              semester: "Fall 2025"

            website:
              theme:
                use: "default"
                config:
                  short_title: ${ vars.course_name }
                  long_title: "Introduction to Data Science - ${ vars.semester }"
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    assert config.vars["course_name"] == "DSC 101"
    assert config.vars["semester"] == "Fall 2025"
    assert config.website.theme["config"]["short_title"] == "DSC 101"
    assert (
        config.website.theme["config"]["long_title"]
        == "Introduction to Data Science - Fall 2025"
    )


def test_read_config_with_include(tmp_path: Path) -> None:
    """Test that read_config can include external files."""
    vars_file = tmp_path / "vars.yaml"
    vars_file.write_text(
        dedent(
            """
            course_name: "DSC 101"
            semester: "Fall 2025"
            """
        )
    )

    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            vars:
              __include__: vars.yaml

            website:
              theme:
                use: "default"
                config:
                  short_title: ${ vars.course_name }
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    assert config.vars["course_name"] == "DSC 101"
    assert config.vars["semester"] == "Fall 2025"
    assert config.website.theme["config"]["short_title"] == "DSC 101"


def test_read_config_website_elements_defaults_to_empty(tmp_path: Path) -> None:
    """Test that website.elements defaults to an empty dict."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            website:
              theme: "default"
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    assert config.website.elements == {}


def test_read_config_leaves_website_elements_as_written(tmp_path: Path) -> None:
    """Without element schemas (the first pass), website.elements is not
    resolved: it is read again, against the elements' schemas, once they are
    known."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            vars:
              course_name: "DSC 101"

            website:
              theme: "default"
              content_directory: "./content"
              build_directory: "./build"
              elements:
                listing:
                  title: ${ vars.course_name }
                  cell: !template "${ publication.metadata.name }"
            """
        )
    )

    config = read_config(config_file)

    assert config.website.elements == {
        "listing": {
            "title": "${ vars.course_name }",
            "cell": {"__template__": "${ publication.metadata.name }"},
        }
    }


def test_read_config_has_no_calendar_by_default(tmp_path: Path) -> None:
    """Without a calendar section, the calendar is None (not an empty one)."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            website:
              theme: "default"
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    assert config.calendar is None


def test_read_config_reads_the_calendar(tmp_path: Path) -> None:
    """The calendar is read against its schema: collection labels are
    Templates (or None), event labels are plain, and defaults are filled."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            calendar:
              collections:
                homeworks:
                  dates:
                    released: !template "HW ${ publication.metadata.number }"
                    due:
              events:
                exams:
                  dates:
                    - label: ${ course.name } Midterm
                      date: 2025-01-14
            website:
              theme: "default"
              content_directory: "./content"
              build_directory: "./build"
            """
        )
    )

    config = read_config(config_file)

    dates = config.calendar["collections"]["homeworks"]["dates"]
    assert isinstance(dates["released"], Template)
    assert dates["released"].source == "HW ${ publication.metadata.number }"
    assert dates["released"].parameters == ("publication", "vars", "course")
    assert dates["due"] is None
    assert config.calendar["collections"]["homeworks"]["color"] is None
    exam = config.calendar["events"]["exams"]["dates"][0]
    assert exam["label"] == "Test Midterm"
    assert exam["end"] is None


# load_extensions() ====================================================================


def _write_config(tmp_path: Path, website_theme: str, extensions: str = "[]") -> Path:
    config_file = tmp_path / "automata.yaml"
    config_file.write_text(
        dedent(
            """
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            extensions: {extensions}
            website:
              theme: {theme}
              content_directory: "./content"
              build_directory: "./build"
            """
        ).format(theme=website_theme, extensions=extensions)
    )
    return config_file


_DEFAULT_THEME = (
    '{use: default, config: {short_title: "DSC 101", long_title: "Intro", '
    "rebuild_tailwind: false}}"
)


def _make_extension_dir(path: Path, page_template: bool = False) -> None:
    (path / "templates").mkdir(parents=True)
    if page_template:
        (path / "templates" / "page.html").write_text("${ content }")


def test_load_extensions_returns_theme_and_extensions_separately(
    tmp_path: Path,
) -> None:
    _make_extension_dir(tmp_path / "extensions" / "practice-problems")
    config = read_config(
        _write_config(tmp_path, _DEFAULT_THEME, "[extensions/practice-problems]")
    )

    theme, extensions = load_extensions(config, cwd=tmp_path)

    assert theme.name == "default"
    assert theme.config["short_title"] == "DSC 101"
    assert [ext.name for ext in extensions] == ["practice-problems"]


def test_load_extensions_names_directory_theme_by_basename(tmp_path: Path) -> None:
    _make_extension_dir(tmp_path / "themes" / "my-theme", page_template=True)
    config = read_config(_write_config(tmp_path, "themes/my-theme/"))

    theme, _ = load_extensions(config, cwd=tmp_path)

    assert theme.name == "my-theme"


def test_load_extensions_raises_on_duplicate_names(tmp_path: Path) -> None:
    _make_extension_dir(tmp_path / "a" / "tools")
    _make_extension_dir(tmp_path / "b" / "tools")
    config = read_config(_write_config(tmp_path, _DEFAULT_THEME, "[a/tools, b/tools]"))

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path)

    assert '"tools"' in str(excinfo.value)


def test_load_extensions_raises_if_theme_listed_as_extension(tmp_path: Path) -> None:
    config = read_config(_write_config(tmp_path, _DEFAULT_THEME, "[default]"))

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path)

    assert "website.theme" in str(excinfo.value)


def test_load_extensions_raises_if_theme_lacks_page_template(tmp_path: Path) -> None:
    _make_extension_dir(tmp_path / "themes" / "bare")
    config = read_config(_write_config(tmp_path, "themes/bare"))

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path)

    message = str(excinfo.value)
    assert '"bare"' in message
    assert "page.html" in message


def test_load_extensions_rejects_an_extension_spec_of_the_wrong_type(
    tmp_path: Path,
) -> None:
    config = read_config(_write_config(tmp_path, _DEFAULT_THEME, "[42]"))

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path)

    assert "Invalid extension spec" in str(excinfo.value)


# find_config() ========================================================================


def test_find_config_searches_upward_from_a_file(tmp_path: Path) -> None:
    from automata.config import find_config

    (tmp_path / "automata.yaml").write_text("")
    page = tmp_path / "content" / "index.md"
    page.parent.mkdir()
    page.write_text("# Home")

    assert find_config(page) == tmp_path / "automata.yaml"


def test_find_config_finds_a_config_at_the_filesystem_root() -> None:
    from automata.config import find_config

    # given a filesystem whose only automata.yaml is at its root
    def is_file(path: Path) -> bool:
        return path == Path("/automata.yaml")

    # when it is searched for from a directory below the root
    found = find_config(Path("/course/content"), is_file=is_file)

    # then it is found
    assert found == Path("/automata.yaml")


# is_ignored() =========================================================================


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


def test_a_directory_outside_the_root_is_not_ignored(tmp_path):
    # given a directory outside the project
    (tmp_path / "project").mkdir()
    (tmp_path / "elsewhere").mkdir()

    # when it is checked against a pattern that matches everything
    ignored = is_ignored(tmp_path / "elsewhere", tmp_path / "project", ["*"])

    # then it is not ignored
    assert not ignored


# YAML errors ==========================================================================


def test_read_config_reports_a_yaml_syntax_error_with_file_and_line(
    tmp_path: Path,
) -> None:
    config_file = tmp_path / "automata.yaml"
    config_file.write_text("website:\n  theme: default\n   content_directory: x\n")

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    message = str(excinfo.value)
    assert f"Invalid YAML in {config_file}, line 3" in message


def test_read_config_reports_a_syntax_error_in_an_included_file(tmp_path: Path) -> None:
    (tmp_path / "schedule.yaml").write_text("a: [1, 2\nb: 3\n")
    config_file = _write_config(tmp_path, _DEFAULT_THEME)
    config_file.write_text(
        "vars:\n  schedule:\n    __include__: schedule.yaml\n" + config_file.read_text()
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    # located at the include, and worded as automata's own error (smartconfig
    # 0.6 would otherwise prefix the reason with the exception's type, "Error: ")
    assert str(excinfo.value).startswith(
        f"{config_file}:2: vars.schedule: Invalid YAML in "
        f"{tmp_path / 'schedule.yaml'}, line 2"
    )


def test_read_config_reports_a_missing_included_file(tmp_path: Path) -> None:
    config_file = _write_config(tmp_path, _DEFAULT_THEME)
    config_file.write_text(
        "vars:\n  schedule:\n    __include__: missing.yaml\n" + config_file.read_text()
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    assert str(excinfo.value) == (
        f"{config_file}:2: vars.schedule: Included file "
        f'"{tmp_path / "missing.yaml"}" not found.'
    )


# extension specs ======================================================================


@pytest.mark.parametrize(
    "theme, extensions, expected",
    [
        (
            "{config: {short_title: T}}",
            "[]",
            'website.theme must have a "use" key',
        ),
        (_DEFAULT_THEME, "[{config: {}}]", 'extensions.0 must have a "use" key'),
        (_DEFAULT_THEME, "[{use: 5}]", '"use" in extensions.0 must be a string'),
        (
            "{use: default, confg: {short_title: T}}",
            "[]",
            'website.theme has unknown key "confg"',
        ),
    ],
)
def test_load_extensions_reports_malformed_specs(
    tmp_path: Path, theme: str, extensions: str, expected: str
) -> None:
    config = read_config(_write_config(tmp_path, theme, extensions))

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path)

    assert expected in str(excinfo.value)


def test_read_config_reports_an_empty_file(tmp_path: Path) -> None:
    config_file = tmp_path / "automata.yaml"
    config_file.write_text("")

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    assert f"{config_file} is empty" in str(excinfo.value)


# where configuration errors are ======================================================


def test_automata_yaml_errors_name_the_file_and_keypath(tmp_path: Path) -> None:
    config_file = _write_config(tmp_path, _DEFAULT_THEME)
    config_file.write_text(config_file.read_text() + "  contnt: x\n")

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    assert str(excinfo.value) == (
        f"{config_file}:13: website.contnt: Dictionary contains unexpected extra key "
        f'"contnt".'
    )


def test_theme_config_errors_give_the_full_keypath(tmp_path: Path) -> None:
    config_file = _write_config(
        tmp_path,
        "{use: default, config: {short_title: T, long_title: T, "
        "navigation: [{text: Home}]}}",
    )
    config, source_map = read_config_with_source_map(config_file)

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path, source_map=source_map)

    assert str(excinfo.value) == (
        f"{config_file}:10: website.theme.config.navigation.0.url: Dictionary is "
        f'missing required key "url".'
    )


def test_extension_config_errors_give_the_full_keypath(tmp_path: Path) -> None:
    ext_dir = tmp_path / "extensions" / "sized"
    ext_dir.mkdir(parents=True)
    (ext_dir / "schema.json").write_text(
        '{"type": "dict", "optional_keys": {"size": {"type": "integer", "default": 1}}}'
    )
    config_file = _write_config(
        tmp_path, _DEFAULT_THEME, "[{use: extensions/sized, config: {size: big}}]"
    )
    config, source_map = read_config_with_source_map(config_file)

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path, source_map=source_map)

    assert str(excinfo.value) == (
        f"{config_file}:8: extensions.0.config.size: Cannot convert to integer: 'big'."
    )


def test_errors_in_included_files_give_that_file_and_line(tmp_path: Path) -> None:
    (tmp_path / "theme.yaml").write_text(
        "short_title: T\nlong_title: T\nnavigation:\n  - text: Home\n"
    )
    config_file = _write_config(
        tmp_path, "{use: default, config: {__include__: theme.yaml}}"
    )
    config, source_map = read_config_with_source_map(config_file)

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path, source_map=source_map)

    assert str(excinfo.value) == (
        f"{tmp_path / 'theme.yaml'}:4: website.theme.config.navigation.0.url: "
        f'Dictionary is missing required key "url".'
    )


def test_nested_includes_are_relative_to_the_including_file(tmp_path: Path) -> None:
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "theme.yaml").write_text(
        "short_title: T\nlong_title: T\nnavigation:\n  __include__: nav.yaml\n"
    )
    (tmp_path / "site" / "nav.yaml").write_text(
        "- text: Home\n  url: /\n- text: Notes\n"
    )
    config_file = _write_config(
        tmp_path, "{use: default, config: {__include__: site/theme.yaml}}"
    )
    config, source_map = read_config_with_source_map(config_file)

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path, source_map=source_map)

    assert str(excinfo.value) == (
        f"{tmp_path / 'site' / 'nav.yaml'}:3: website.theme.config.navigation.1.url: "
        f'Dictionary is missing required key "url".'
    )


@pytest.mark.parametrize(
    "schema_json, expected",
    [
        (
            '{"type": "dict", "required_keys": {"a": {"type": 5}}}',
            ":1: required_keys.a.type:",
        ),
        ('{"type": "dict",}', ": Invalid JSON:"),
        (
            '{\n  "type": "dict",\n  "required_keys": {\n    "a": {"type": 5}\n  }\n}',
            ":4: required_keys.a.type:",
        ),
    ],
)
def test_schema_json_errors_name_the_file(
    tmp_path: Path, schema_json: str, expected: str
) -> None:
    ext_dir = tmp_path / "extensions" / "broken"
    ext_dir.mkdir(parents=True)
    schema_file = ext_dir / "schema.json"
    schema_file.write_text(schema_json)
    config = read_config(_write_config(tmp_path, _DEFAULT_THEME, "[extensions/broken]"))

    with pytest.raises(exceptions.Error) as excinfo:
        load_extensions(config, cwd=tmp_path)

    assert str(excinfo.value).startswith(f"{schema_file}{expected}")


# the course and website, as in the tests below (11 lines)
_COURSE_YAML = """\
course:
  name: T
  title: T
  term: F
  first_week_start: 2026-01-05
  timezone: America/Los_Angeles
"""

_SITE_YAML = """\
website:
  theme: default
  content_directory: content
  build_directory: _build
"""


def _write_files(directory: Path, files: dict[str, str]) -> Path:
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


# undefined names ======================================================================


def _write_yaml(path: Path, text: str) -> Path:
    path.write_text(dedent(text))
    return path


_WEBSITE = """\
    course:
      name: Test
      title: Test Course
      term: Fall 2025
      first_week_start: 2025-01-06
      timezone: America/Los_Angeles
    website:
      theme: default
      content_directory: "./content"
      build_directory: "./build"
"""


def test_a_template_name_in_an_element_config_says_it_is_read_now(
    tmp_path: Path,
) -> None:
    config_file = tmp_path / "automata.yaml"
    config_file.write_text(
        dedent(_WEBSITE)
        + "  elements:\n"
        + "    listing:\n"
        + "      collection: homeworks\n"
        + "      columns:\n"
        + "        - heading: Topic\n"
        + '          cell_content: "${ publication.metadata.topic }"\n'
    )

    # (an element taking any configuration, so that the value is resolved)
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file, element_schemas={"listing": {"type": "any"}})

    assert str(excinfo.value) == (
        f"{config_file}:16: website.elements.listing.columns.0.cell_content: "
        "'publication' is only available in a template, which is filled in "
        "later. This value is read when this file is read."
    )


def test_an_undefined_name_in_an_included_file_shows_its_value(tmp_path: Path) -> None:
    _write_yaml(
        tmp_path / "schedule.yaml",
        """\
        primary_activity_collections:
          - collection: lectures
            for_each_publication:
              title: "Lecture ${ publication.metadata.number }"
        """,
    )
    config_file = tmp_path / "automata.yaml"
    config_file.write_text(
        dedent(_WEBSITE)
        + "  elements:\n"
        + "    schedule:\n"
        + "      __include__: schedule.yaml\n"
    )

    # (an element taking any configuration, so that the value is resolved)
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file, element_schemas={"schedule": {"type": "any"}})

    assert str(excinfo.value) == (
        f"{tmp_path / 'schedule.yaml'}:4: website.elements.schedule."
        "primary_activity_collections.0.for_each_publication.title: "
        "'publication' is only available in a template, which is filled in "
        "later. This value is read when this file is read."
    )


def test_an_undefined_name_in_a_list_shows_a_list_item(tmp_path: Path) -> None:
    config_file = _write_yaml(
        tmp_path / "automata.yaml",
        'vars:\n  items: ["${ item.name }"]\n' + dedent(_WEBSITE),
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    assert str(excinfo.value).startswith(
        f"{config_file}:2: vars.items.0: 'item' is undefined. Names available here: "
    )


def test_an_undefined_name_close_to_a_defined_one_is_a_typo(tmp_path: Path) -> None:
    config_file = _write_yaml(
        tmp_path / "automata.yaml",
        'vars:\n  course: DSC 40B\n  title: "${ vrs.course }"\n' + dedent(_WEBSITE),
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    assert str(excinfo.value) == (
        f"{config_file}:3: vars.title: 'vrs' is undefined. Did you mean \"vars\"?"
    )


def test_a_missing_key_gets_no_template_hint(tmp_path: Path) -> None:
    config_file = _write_yaml(
        tmp_path / "automata.yaml",
        'vars:\n  course: DSC 40B\n  title: "${ vars.cours }"\n' + dedent(_WEBSITE),
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    assert str(excinfo.value) == (
        f'{config_file}:3: vars.title: "vars" has no key "cours". '
        'Did you mean "course"?'
    )


def test_merge_keys_are_allowed_in_automata_yaml(tmp_path: Path) -> None:
    config_file = tmp_path / "automata.yaml"
    config_file.write_text(
        dedent(
            """\
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            vars:
              dirs: &dirs
                content_directory: "./content"
                build_directory: "./build"
            website:
              <<: *dirs
              theme: default
            """
        )
    )

    config = read_config(config_file)

    assert config.website.build_directory == "./build"


def test_a_key_merged_from_a_list_of_anchors_is_located_where_its_value_is(tmp_path):
    # given build.jobs merged from the first of two anchors (YAML takes the
    # first), whose jobs: 0 is on line 8
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML + "vars:\n"
            "  serial: &serial {jobs: 0}\n"
            "  parallel: &parallel {jobs: 4}\n"
            "build:\n"
            "  <<: [*serial, *parallel]\n" + _SITE_YAML
        },
    )

    # when the configuration is read
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config)

    # then the error is located on line 8
    assert str(excinfo.value).startswith(f"{config}:8: build.jobs: ")


def test_numeric_keys_are_read_as_strings(tmp_path: Path) -> None:
    config_file = _write_config(tmp_path, _DEFAULT_THEME)
    config_file.write_text(
        "vars:\n  topics: {1: Intro, 2: Sorting}\n" + config_file.read_text()
    )

    config = read_config(config_file)

    assert config.vars == {"topics": {"1": "Intro", "2": "Sorting"}}


def test_errors_in_a_file_included_at_the_root_give_that_file(tmp_path: Path) -> None:
    (tmp_path / "real.yaml").write_text(
        dedent(
            """\
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            website:
              theme: default
              contnt_directory: "./content"
              build_directory: "./build"
            """
        )
    )
    config_file = tmp_path / "automata.yaml"
    config_file.write_text("__include__: real.yaml\n")

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file)

    assert str(excinfo.value).startswith(
        f"{tmp_path / 'real.yaml'}:7: website.content_directory: "
    )


def test_nested_includes_work_with_a_relative_project_path(tmp_path: Path) -> None:
    project = tmp_path / "course"
    (project / "site").mkdir(parents=True)
    (project / "site" / "website.yaml").write_text(
        dedent(
            """\
            theme:
              __include__: theme.yaml
            content_directory: content
            build_directory: _build
            """
        )
    )
    (project / "site" / "theme.yaml").write_text("default\n")
    (project / "automata.yaml").write_text(
        "course: {name: T, title: Test, term: Fall 2025,\n"
        "         first_week_start: 2025-01-06, timezone: America/Los_Angeles}\n"
        "website:\n  __include__: site/website.yaml\n"
    )

    with contextlib.chdir(tmp_path):
        config = read_config(Path("course") / "automata.yaml")

    assert config.website.theme == "default"


def test_include_can_be_written_as_a_tag(tmp_path: Path) -> None:
    (tmp_path / "schedule.yaml").write_text("week_topics: [Intro]\n")
    config_file = _write_config(tmp_path, _DEFAULT_THEME)
    config_file.write_text(
        'vars:\n  schedule: !include "schedule.yaml"\n' + config_file.read_text()
    )

    config = read_config(config_file)

    assert config.vars["schedule"] == {"week_topics": ["Intro"]}


# includes: cycles, paths, and errors =================================================


def test_a_website_that_includes_itself_is_an_error_not_a_hang(tmp_path):
    # given a website.yaml that includes itself
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML + "website: !include website.yaml\n",
            "website.yaml": "!include website.yaml\n",
        },
    )

    # when the configuration is read
    output = _read_config_in_subprocess(config)

    # then it is an error
    assert output.startswith("Error:")


def test_a_cycle_of_files_included_at_the_root_is_an_error_not_a_hang(tmp_path):
    # given automata.yaml including a.yaml, which includes b.yaml, which
    # includes a.yaml
    config = _write_files(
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


def test_a_cycle_of_includes_under_vars_is_an_error_naming_the_files(tmp_path):
    # given vars.a, on line 12, including a.yaml, which includes b.yaml, which
    # includes a.yaml
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML
            + _SITE_YAML
            + "vars:\n  a: !include a.yaml\n",
            "a.yaml": "x: !include b.yaml\n",
            "b.yaml": "!include a.yaml\n",
        },
    )

    # when the configuration is read
    output = _read_config_in_subprocess(config)

    # then the error is located where a.yaml includes b.yaml (whose include is
    # its whole contents), and names the files in the cycle
    a, b = tmp_path / "a.yaml", tmp_path / "b.yaml"
    assert output.startswith(f"Error: {a}:1: vars.a.x: ")
    assert f'"{a}" includes "{b}" includes "{a}"' in output


def test_an_include_cycle_through_a_parent_directory_is_an_error(tmp_path):
    # given a website.yaml that includes itself by a path through its parent
    # directory, which is longer each time
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML + "website: !include sub/website.yaml\n",
            "sub/website.yaml": "!include ../sub/website.yaml\n",
        },
    )

    # when the configuration is read
    output = _read_config_in_subprocess(config)

    # then it is an error naming the file
    assert output.startswith("Error:")
    assert f'"{tmp_path / "sub" / "website.yaml"}" includes' in output


def test_a_file_included_twice_but_not_in_a_cycle_is_read(tmp_path):
    # given a file included in two places, once from another included file
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML
            + _SITE_YAML
            + "vars:\n  a: !include shared.yaml\n  b: !include b.yaml\n",
            "b.yaml": "shared: !include shared.yaml\n",
            "shared.yaml": "1\n",
        },
    )

    # when the configuration is read
    vars = read_config(config).vars

    # then both includes are read
    assert vars == {"a": 1, "b": {"shared": 1}}


def test_an_interpolated_absolute_include_in_an_included_file_is_read(tmp_path):
    # given a file outside the project, named by an absolute path in vars, and
    # included by an interpolated path in automata.yaml and in an included file
    shared = tmp_path / "elsewhere" / "shared.yaml"
    shared.parent.mkdir()
    shared.write_text("office: B240\n")
    config = _write_files(
        tmp_path / "project",
        {
            "automata.yaml": _COURSE_YAML + _SITE_YAML + "vars:\n"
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


def test_an_interpolated_relative_include_in_an_included_file_is_relative_to_it(
    tmp_path,
):
    # given an included file that includes a file named by an interpolated
    # relative path
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML + _SITE_YAML + "vars:\n"
            "  name: office.yaml\n"
            "  nested: !include sub/nested.yaml\n",
            "sub/nested.yaml": 'inner: !include "${ vars.name }"\n',
            "sub/office.yaml": "B240\n",
        },
    )

    # when the configuration is read
    vars = read_config(config).vars

    # then the path is relative to the included file
    assert vars["nested"] == {"inner": "B240"}


def test_an_include_written_raw_in_an_included_file_is_kept_as_written(tmp_path):
    # given an included file with a raw value that has an include
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML + _SITE_YAML + "vars:\n"
            "  sub: !include sub/x.yaml\n",
            "sub/x.yaml": "kept: !raw {__include__: foo.yaml}\n",
        },
    )

    # when the configuration is read
    vars = read_config(config).vars

    # then the raw value is as written
    assert vars["sub"] == {"kept": {"__include__": "foo.yaml"}}


def test_a_non_string_include_path_is_located(tmp_path):
    # given an include whose path, on line 12, is a list
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML
            + _SITE_YAML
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


def test_including_a_directory_is_reported_without_the_exception_type(tmp_path):
    # given an include, on line 12, of a directory
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML + _SITE_YAML + "vars:\n  a: !include sub\n",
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


def test_including_a_file_that_is_not_utf8_is_reported_without_the_exception_type(
    tmp_path,
):
    # given an include, on line 12, of a Latin-1 file
    config = _write_files(
        tmp_path,
        {
            "automata.yaml": _COURSE_YAML
            + _SITE_YAML
            + "vars:\n  a: !include latin1.yaml\n"
        },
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


def test_an_automata_yaml_that_is_not_utf8_is_an_automata_error(tmp_path):
    # given an automata.yaml in Latin-1
    config = tmp_path / "automata.yaml"
    config.write_bytes(
        (_COURSE_YAML + _SITE_YAML + "vars:\n  room: caf\xe9\n").encode("latin-1")
    )

    # when the configuration is read
    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config)

    # then the error names the file
    assert str(config) in str(excinfo.value)


# website.elements: the two passes =====================================================

# the elements' schemas, as the second pass is given them
_BADGE_SCHEMAS = {
    "badge": {
        "type": "dict",
        "required_keys": {"when": {"type": "date"}},
        "optional_keys": {
            "label": {"type": "string", "default": "Due"},
            "note": template_field({"type": "string"}, parameters=("publication",)),
        },
    },
}


def _write_elements(tmp_path: Path, elements: str) -> Path:
    """An automata.yaml whose website.elements is *elements* (indented by 4),
    starting on line 12, with vars.course_name "DSC 101"."""
    return _write_yaml(
        tmp_path / "automata.yaml",
        dedent(_WEBSITE)
        + "  elements:\n"
        + indent(dedent(elements), "    ")
        + 'vars:\n  course_name: "DSC 101"\n',
    )


def test_without_element_schemas_invalid_element_configs_are_not_errors(
    tmp_path: Path,
) -> None:
    config_file = _write_elements(
        tmp_path,
        """\
        badge:
          when: [not, a, date]
          label: "${ publication.metadata.name }"
        bagde:
          when: 2025-01-10
        """,
    )

    config = read_config(config_file)

    assert config.website.elements["badge"]["label"] == (
        "${ publication.metadata.name }"
    )
    assert "bagde" in config.website.elements


def test_without_element_schemas_elements_in_an_included_website_are_as_written(
    tmp_path: Path,
) -> None:
    _write_yaml(
        tmp_path / "website.yaml",
        """\
        theme: default
        content_directory: content
        build_directory: _build
        elements:
          badge:
            label: "${ publication.metadata.name }"
        """,
    )
    config_file = _write_yaml(
        tmp_path / "automata.yaml",
        dedent(_WEBSITE).split("website:")[0] + "website: !include website.yaml\n",
    )

    config = read_config(config_file)

    assert config.website.elements == {
        "badge": {"label": "${ publication.metadata.name }"}
    }
    assert config.website.build_directory == "_build"


def test_with_element_schemas_element_configs_are_resolved(tmp_path: Path) -> None:
    config_file = _write_elements(
        tmp_path,
        """\
        badge:
          when: 2025-01-10
        """,
    )

    config = read_config(config_file, element_schemas=_BADGE_SCHEMAS)

    # types converted, and defaults filled in
    assert config.website.elements == {
        "badge": {"when": datetime.date(2025, 1, 10), "label": "Due"}
    }


def test_with_element_schemas_plain_values_can_use_vars(tmp_path: Path) -> None:
    config_file = _write_elements(
        tmp_path,
        """\
        badge:
          when: 2025-01-10
          label: "${ vars.course_name } due"
        """,
    )

    config = read_config(config_file, element_schemas=_BADGE_SCHEMAS)

    assert config.website.elements["badge"]["label"] == "DSC 101 due"


def test_with_element_schemas_template_fields_are_templates(tmp_path: Path) -> None:
    config_file = _write_elements(
        tmp_path,
        """\
        badge:
          when: 2025-01-10
          note: !template "${ publication.metadata.name }"
        """,
    )

    config = read_config(config_file, element_schemas=_BADGE_SCHEMAS)

    note = config.website.elements["badge"]["note"]
    assert isinstance(note, Template)
    assert note.source == "${ publication.metadata.name }"
    # located where it was written, from the root of automata.yaml
    assert note.keypath == ("website", "elements", "badge", "note")
    assert note.parameters == ("publication", *RENDER_CONTEXT_NAMES)


def test_with_element_schemas_an_unknown_element_is_an_error(tmp_path: Path) -> None:
    config_file = _write_elements(
        tmp_path,
        """\
        bagde:
          when: 2025-01-10
        """,
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file, element_schemas=_BADGE_SCHEMAS)

    assert str(excinfo.value) == (
        f"{config_file}:12: website.elements configures unknown element(s): "
        "bagde. Available elements: badge."
    )


def test_with_element_schemas_an_unknown_element_in_an_included_website_is_located(
    tmp_path: Path,
) -> None:
    website = _write_yaml(
        tmp_path / "website.yaml",
        """\
        theme: default
        content_directory: content
        build_directory: _build
        elements:
          bagde: {}
        """,
    )
    config_file = _write_yaml(
        tmp_path / "automata.yaml",
        dedent(_WEBSITE).split("website:")[0] + "website: !include website.yaml\n",
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file, element_schemas=_BADGE_SCHEMAS)

    assert str(excinfo.value).startswith(
        f"{website}:5: website.elements configures unknown element(s): bagde."
    )


def test_with_element_schemas_an_invalid_config_is_located(tmp_path: Path) -> None:
    config_file = _write_elements(
        tmp_path,
        """\
        badge:
          label: Due
        """,
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file, element_schemas=_BADGE_SCHEMAS)

    assert str(excinfo.value) == (
        f"{config_file}:12: website.elements.badge.when: "
        'Dictionary is missing required key "when".'
    )


def test_with_element_schemas_an_invalid_config_in_an_included_file_is_located(
    tmp_path: Path,
) -> None:
    badge = _write_yaml(tmp_path / "badge.yaml", "label: Due\nwhen: [a, list]\n")
    config_file = _write_elements(
        tmp_path,
        """\
        badge: !include badge.yaml
        """,
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file, element_schemas=_BADGE_SCHEMAS)

    assert str(excinfo.value).startswith(f"{badge}:2: website.elements.badge.when: ")


def test_materials_in_an_element_config_are_only_in_a_template(
    tmp_path: Path,
) -> None:
    # an element's config can use the materials in a template (evaluated at
    # render), so the hint for the rest of automata.yaml (use vars) is wrong
    # there
    config_file = _write_elements(
        tmp_path,
        """\
        badge:
          label: "${ materials.homeworks }"
        """,
    )

    with pytest.raises(exceptions.Error) as excinfo:
        read_config(config_file, element_schemas={"badge": {"type": "any"}})

    assert str(excinfo.value) == (
        f"{config_file}:13: website.elements.badge.label: 'materials' is only "
        "available in a template, which is filled in later. This value is read "
        "when this file is read."
    )
