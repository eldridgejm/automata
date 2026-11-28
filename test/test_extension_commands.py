"""Tests for commands that extensions add to the CLI (automata EXTENSION NAME)."""

from pathlib import Path
from textwrap import dedent

import pytest
from typer.testing import CliRunner

from automata.cli import app_for_directory, main, requested_command

runner = CliRunner()


def _project(tmp_path: Path, extensions: dict[str, dict[str, str]]) -> Path:
    """A project with local extensions, each given as its files."""
    project = tmp_path / "project"
    project.mkdir()
    for name, files in extensions.items():
        for relative, content in files.items():
            path = project / "extensions" / name / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(dedent(content))
    listed = "".join(f"  - extensions/{name}\n" for name in extensions)
    (project / "automata.yaml").write_text(
        "course:\n"
        "  name: DSC 40B\n"
        "  title: Theoretical Foundations of Data Science II\n"
        "  term: Fall 2025\n"
        "  first_week_start: 2025-09-22\n"
        "  timezone: America/Los_Angeles\n"
        + (f"extensions:\n{listed}" if listed else "")
        + "website:\n"
        "  theme: {use: default, config: {rebuild_tailwind: false}}\n"
        "  content_directory: content\n"
        "  build_directory: _build\n"
    )
    (project / "content").mkdir(parents=True, exist_ok=True)
    return project


def _extension(commands: str, help: str | None = None) -> dict[str, str]:
    """A directory extension whose extension.py adds *commands* (Python source
    for the commands dict), with the functions below."""
    help_argument = "" if help is None else f", help={help!r}"
    return {
        "extension.py": f'''\
from automata.extensions import Extension
from automata.exceptions import Error


def list_objectives(project, week: int = 1):
    """List the learning objectives."""
    print(f"Week {{week}} objectives for {{project.config.course.name}}.")


def check():
    """Check the learning objectives."""
    print("All objectives are covered.")


def fail(project):
    """Fail with an automata error."""
    raise Error("It didn't work.")


extension = Extension(name="ignored", hooks={{}}, commands={commands}{help_argument})
''',
    }


_OBJECTIVES = _extension(
    '{"list": list_objectives, "check": check, "fail": fail}',
    help="Manage learning objectives.",
)


def _invoke(project: Path, *args: str):
    app, problem = app_for_directory(project)
    assert problem is None
    return runner.invoke(app, list(args))


# commands =============================================================================


def test_an_extensions_commands_are_a_group_named_after_it(tmp_path):
    project = _project(tmp_path, {"objectives": _OBJECTIVES})

    result = _invoke(project, "objectives", "list", "--week", "3")

    assert result.exit_code == 0, result.output
    assert "Week 3 objectives for DSC 40B." in result.output


def test_each_command_of_the_group_runs(tmp_path):
    project = _project(tmp_path, {"objectives": _OBJECTIVES})

    result = _invoke(project, "objectives", "check")

    assert result.exit_code == 0, result.output
    assert "All objectives are covered." in result.output


def test_the_groups_help_lists_its_commands_with_their_docstrings(tmp_path):
    project = _project(tmp_path, {"objectives": _OBJECTIVES})

    output = _invoke(project, "objectives", "--help").output

    assert "Manage learning objectives." in output
    assert "list" in output and "List the learning objectives." in output
    assert "check" in output and "Check the learning objectives." in output


def test_extension_groups_are_listed_in_the_help(tmp_path):
    project = _project(tmp_path, {"objectives": _OBJECTIVES})

    output = _invoke(project, "--help").output

    extensions = output[output.index("Extensions") :]
    assert "objectives" in extensions
    assert "Manage learning objectives." in extensions
    assert "build" in output  # the built-in commands are still there


def test_without_help_a_group_names_its_extension(tmp_path):
    project = _project(tmp_path, {"objectives": _extension('{"check": check}')})

    output = _invoke(project, "--help").output

    assert 'Commands from extension "objectives".' in output


def test_an_extension_without_commands_adds_no_group(tmp_path):
    project = _project(tmp_path, {"quiet": _extension("{}")})

    output = _invoke(project, "--help").output

    assert "quiet" not in output
    assert "Extensions" not in output


def test_project_is_not_a_command_line_option(tmp_path):
    project = _project(tmp_path, {"objectives": _OBJECTIVES})

    result = _invoke(project, "objectives", "list", "--help")

    assert "--week" in result.output
    assert "--project" not in result.output


def test_errors_from_extension_commands_are_reported_without_a_traceback(tmp_path):
    project = _project(tmp_path, {"objectives": _OBJECTIVES})

    result = _invoke(project, "objectives", "fail")

    assert result.exit_code == 1
    assert "Error: It didn't work." in result.output


def test_commands_may_be_written_with_postponed_annotations(tmp_path):
    # with `from __future__ import annotations`, the annotations are strings,
    # naming what the extension's module imports
    source = '''\
        from __future__ import annotations

        from pathlib import Path as P

        from automata.extensions import Extension


        def count(project, file: P, times: int = 1, label: str | None = None):
            """Count the weeks."""
            print(f"{file.stem}: {times * 2} {label} for {project.config.course.name}")


        extension = Extension(name="tools", hooks={}, commands={"count": count})
        '''
    project = _project(tmp_path, {"tools": {"extension.py": source}})

    result = _invoke(
        project, "tools", "count", "a/hw.csv", "--times", "4", "--label", "weeks"
    )

    assert result.exit_code == 0, result.output
    assert "hw: 8 weeks for DSC 40B" in result.output


# problems =============================================================================


@pytest.mark.parametrize("name", ["Check", "check_all", "2nd", ""])
def test_command_names_must_be_lowercase_words(tmp_path, name):
    project = _project(tmp_path, {"objectives": _extension(f'{{"{name}": check}}')})

    _, problem = app_for_directory(project)

    assert problem is not None
    assert f'Extension "objectives" adds a command named "{name}"' in str(problem)


@pytest.mark.parametrize("name", ["build", "pipeline"])
def test_an_extension_with_commands_cannot_be_named_like_a_built_in(tmp_path, name):
    project = _project(tmp_path, {name: _extension('{"check": check}')})

    app, problem = app_for_directory(project)

    assert problem is not None
    assert f'Extension "{name}" adds commands as "automata {name}"' in str(problem)
    assert "Rename the extension." in str(problem)
    # the built-in commands still work
    assert runner.invoke(app, ["build", "--help"]).exit_code == 0


def test_an_extension_with_commands_must_have_a_command_like_name(tmp_path):
    project = _project(tmp_path, {"My_Tools": _extension('{"check": check}')})

    _, problem = app_for_directory(project)

    assert problem is not None
    assert 'Extension "My_Tools" adds commands' in str(problem)
    assert "Rename the extension." in str(problem)


def test_an_extension_without_commands_may_be_named_like_a_built_in(tmp_path):
    project = _project(tmp_path, {"build": _extension("{}")})

    _, problem = app_for_directory(project)

    assert problem is None


def test_a_broken_project_still_has_the_built_in_commands(tmp_path):
    project = _project(tmp_path, {})
    (project / "automata.yaml").write_text("course: {}\n")

    app, problem = app_for_directory(project)

    assert problem is not None
    assert runner.invoke(app, ["check", "--help"]).exit_code == 0


def test_outside_a_project_there_are_only_the_built_in_commands(tmp_path):
    app, problem = app_for_directory(tmp_path)

    assert problem is not None  # (no automata.yaml)
    assert runner.invoke(app, ["build", "--help"]).exit_code == 0


# main: loading extensions only for their commands =====================================


@pytest.mark.parametrize(
    "argv, command",
    [
        (["objectives", "list", "--week", "x"], "objectives"),
        (["--help"], None),
        ([], None),
        (["pipeline", "clean"], "pipeline"),
    ],
)
def test_the_requested_command_is_the_first_argument_not_an_option(argv, command):
    assert requested_command(argv) == command


# importing extension.py (which loading the project does) leaves a mark
_COUNTING = {
    "extension.py": (
        "import pathlib\n"
        "from automata.extensions import Extension\n\n"
        'marks = pathlib.Path(__file__).parent / "marks"\n'
        'marks.write_text(marks.read_text() + "x" if marks.exists() else "x")\n'
        "def hello():\n"
        '    print("hello")\n\n'
        'extension = Extension(name="counting", hooks={}, commands={"hello": hello})\n'
    )
}


def _marks(project: Path) -> str:
    marks = project / "extensions" / "counting" / "marks"
    return marks.read_text() if marks.exists() else ""


def _main(*argv: str) -> int:
    with pytest.raises(SystemExit) as excinfo:
        main(list(argv))
    return excinfo.value.code or 0


def test_built_in_commands_load_the_project_once(tmp_path, monkeypatch):
    project = _project(tmp_path, {"counting": _COUNTING})
    monkeypatch.chdir(project)

    assert _main("check") == 0
    assert _marks(project) == "x"


def test_a_built_in_commands_help_loads_no_extensions(tmp_path, monkeypatch):
    project = _project(tmp_path, {"counting": _COUNTING})
    monkeypatch.chdir(project)

    assert _main("build", "--help") == 0
    assert _marks(project) == ""


def test_main_runs_an_extensions_command(tmp_path, monkeypatch, capsys):
    project = _project(tmp_path, {"counting": _COUNTING})
    monkeypatch.chdir(project)

    assert _main("counting", "hello") == 0
    assert "hello" in capsys.readouterr().out
    assert _marks(project) == "x"


def test_the_help_lists_the_extensions_commands(tmp_path, monkeypatch, capsys):
    project = _project(tmp_path, {"counting": _COUNTING})
    monkeypatch.chdir(project)

    assert _main("--help") == 0
    output = capsys.readouterr().out
    assert "counting" in output[output.index("Extensions") :]


def test_built_in_commands_work_when_extension_commands_are_broken(
    tmp_path, monkeypatch, capsys
):
    project = _project(tmp_path, {"build": _extension('{"check": check}')})
    monkeypatch.chdir(project)

    assert _main("check") == 0
    assert "Error" not in capsys.readouterr().err


def test_an_unknown_command_in_a_broken_project_reports_the_problem(
    tmp_path, monkeypatch, capsys
):
    # the command may be an extension's that couldn't be loaded
    project = _project(tmp_path, {})
    (project / "automata.yaml").write_text("course: {}\n")
    monkeypatch.chdir(project)

    assert _main("objectives", "list") == 1
    err = capsys.readouterr().err
    assert "Error:" in err and 'missing required key "website"' in err


def test_the_help_in_a_broken_project_lists_the_built_in_commands(
    tmp_path, monkeypatch, capsys
):
    project = _project(tmp_path, {})
    (project / "automata.yaml").write_text("course: {}\n")
    monkeypatch.chdir(project)

    assert _main("--help") == 0
    assert "build" in capsys.readouterr().out


def test_an_extensions_command_from_a_subdirectory_says_which_project(
    tmp_path, monkeypatch, capsys
):
    project = _project(tmp_path, {"counting": _COUNTING})
    (project / "content" / "notes").mkdir()
    monkeypatch.chdir(project / "content" / "notes")

    assert _main("counting", "hello") == 0
    assert f"Using project at {project}" in capsys.readouterr().err


def test_an_extensions_command_in_the_project_directory_does_not_say_which(
    tmp_path, monkeypatch, capsys
):
    project = _project(tmp_path, {"counting": _COUNTING})
    monkeypatch.chdir(project)

    assert _main("counting", "hello") == 0
    assert "Using project" not in capsys.readouterr().err


def test_an_unknown_command_outside_a_project_is_no_such_command(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)

    assert _main("biuld") == 1
    # it may be an extension's, which needs a project
    assert capsys.readouterr().err == (
        'Error: No such command "biuld". (Extension commands need a project: no '
        f"automata.yaml in {tmp_path} or above.)\n"
    )


def test_the_help_in_a_broken_project_says_why_extension_commands_are_missing(
    tmp_path, monkeypatch, capsys
):
    project = _project(tmp_path, {"build": _extension('{"check": check}')})
    monkeypatch.chdir(project)

    assert _main("--help") == 0
    captured = capsys.readouterr()
    assert "check" in captured.out
    assert "Warning:" in captured.err
    assert "automata has a command of that name" in captured.err


def test_the_help_outside_a_project_has_no_warning(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)

    assert _main("--help") == 0
    assert "Warning" not in capsys.readouterr().err
