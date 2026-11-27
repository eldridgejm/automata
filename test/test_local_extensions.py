"""Tests for directory extensions that include Python code (extension.py)."""

from pathlib import Path
from textwrap import dedent

import pytest

from automata import Automata
from automata.config import load_extensions, read_config
from automata.exceptions import Error
from automata.extensions import apply_extension, extension_from_directory
from automata.hooks import Hooks, RenderPostHookArgs


def _write_project(project: Path, extensions: str) -> Path:
    """Write a minimal project listing the given extensions."""
    project.mkdir(parents=True, exist_ok=True)
    (project / "automata.yaml").write_text(
        dedent("""\
            course:
              name: Test
              title: Test Course
              term: Fall 2025
              first_week_start: 2025-01-06
              timezone: America/Los_Angeles
            extensions:
            {extensions}
            website:
              theme:
                use: "default"
                config:
                  short_title: "Test"
                  long_title: "Test Course"
                  rebuild_tailwind: false
              content_directory: "content"
              build_directory: "_build"
        """).format(extensions=extensions)
    )
    (project / "content").mkdir(exist_ok=True)
    (project / "content" / "index.md").write_text("# Home")
    return project


def _write_extension(directory: Path, files: dict[str, str]) -> Path:
    for relative, content in files.items():
        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dedent(content))
    return directory


def _load(project: Path):
    """Load the project's extensions (theme first)."""
    theme, extensions = load_extensions(
        read_config(project / "automata.yaml"), cwd=project
    )
    return theme, extensions


_GREETING_ELEMENT = """\
    from automata.extensions import Extension
    from automata.website import Element


    class Greeting(Element):
        schema = {"type": "any"}

        def __call__(self, config=None):
            return f"<p class='greeting'>Hello, {config['name']}!</p>"


    def make_extension(config):
        return Extension(
            name="greeter", elements={"greeting": Greeting}, config=config
        )
"""


# basic behavior =======================================================================


def test_extension_py_can_provide_an_element_used_in_a_page(tmp_path):
    # given
    project = _write_project(tmp_path / "project", "  - extensions/greeter")
    _write_extension(
        project / "extensions" / "greeter", {"extension.py": _GREETING_ELEMENT}
    )
    (project / "content" / "index.md").write_text(
        '${ elements.greeting({"name": "DSC 40B"}) }'
    )

    # when
    Automata(project).build()

    # then
    index = (project / "_build" / "index.html").read_text()
    assert "Hello, DSC 40B!" in index


def test_extension_is_named_after_its_directory(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/greeter")
    _write_extension(
        project / "extensions" / "greeter", {"extension.py": _GREETING_ELEMENT}
    )

    _, (ext,) = _load(project)

    assert ext.name == "greeter"


def test_directory_without_extension_py_is_just_files(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/plain")
    _write_extension(
        project / "extensions" / "plain",
        {"templates/extra.html": "extra", "helpers.py": "raise RuntimeError()"},
    )

    _, (ext,) = _load(project)

    assert ext.templates == {"extra.html": "extra"}


# config ===============================================================================


def test_make_extension_receives_config_validated_against_module_schema(tmp_path):
    project = _write_project(
        tmp_path / "project",
        "  - use: extensions/configured\n    config: {title: Hi}",
    )
    _write_extension(
        project / "extensions" / "configured",
        {
            "extension.py": """\
                from automata.extensions import Extension

                schema = {
                    "type": "dict",
                    "required_keys": {"title": {"type": "string"}},
                    "optional_keys": {"size": {"type": "integer", "default": 3}},
                }

                def make_extension(config):
                    return Extension(name="configured", hooks={}, config=config)
            """
        },
    )

    _, (ext,) = _load(project)

    assert ext.config == {"title": "Hi", "size": 3}


def test_make_extension_config_can_be_validated_by_schema_json(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/configured")
    _write_extension(
        project / "extensions" / "configured",
        {
            "schema.json": '{"type": "dict", "optional_keys": '
            '{"size": {"type": "integer", "default": 3}}}',
            "extension.py": """\
                from automata.extensions import Extension

                def make_extension(config):
                    return Extension(name="configured", hooks={}, config=config)
            """,
        },
    )

    _, (ext,) = _load(project)

    assert ext.config == {"size": 3}


def test_schema_in_both_extension_py_and_schema_json_is_an_error(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/configured")
    _write_extension(
        project / "extensions" / "configured",
        {
            "schema.json": '{"type": "dict"}',
            "extension.py": """\
                from automata.extensions import Extension

                schema = {"type": "dict"}

                def make_extension(config):
                    return Extension(name="configured", hooks={}, config=config)
            """,
        },
    )

    with pytest.raises(Error) as excinfo:
        _load(project)

    assert "configured" in str(excinfo.value)
    assert "schema" in str(excinfo.value)


# combining files and Python ===========================================================


def test_python_contributions_are_added_to_the_files_and_override_them(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/combined")
    _write_extension(
        project / "extensions" / "combined",
        {
            "templates/extra.html": "from file",
            "templates/other.html": "other from file",
            "static/style.css": "from file",
            "extension.py": """\
                from automata.extensions import Extension

                extension = Extension(
                    name="combined",
                    templates={"extra.html": "from python", "new.html": "new"},
                    static_files={"script.js": "from python"},
                    pages={"notes.md": "# Notes"},
                )
            """,
        },
    )

    _, (ext,) = _load(project)

    assert ext.templates == {
        "extra.html": "from python",
        "other.html": "other from file",
        "new.html": "new",
    }
    assert sorted(ext.static_files) == ["script.js", "style.css"]
    assert ext.static_files["script.js"] == "from python"
    assert ext.pages == {"notes.md": "# Notes"}


def test_script_hook_and_python_hook_for_same_point_both_run(tmp_path):
    # given
    project = _write_project(tmp_path / "project", "  - extensions/both")
    _write_extension(
        project / "extensions" / "both",
        {
            "hooks/on_render_post": "cat > /dev/null && touch script-ran",
            "extension.py": """\
                from pathlib import Path

                from automata.extensions import Extension

                def make_extension(config):
                    def post(args):
                        (Path(args.build_directory).parent / "python-ran").touch()

                    return Extension(name="both", hooks={"on_render_post": post})
            """,
        },
    )
    _, (ext,) = _load(project)
    hooks = Hooks()
    apply_extension(ext, hooks)

    # when
    hooks.on_render_post(RenderPostHookArgs(build_directory=project / "_build"))

    # then
    assert (project / "script-ran").exists()
    assert (project / "python-ran").exists()


def test_extension_py_can_add_a_publish_strategy(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/publisher")
    _write_extension(
        project / "extensions" / "publisher",
        {
            "extension.py": """\
                from automata.extensions import Extension
                from automata.publish import Strategy

                def publish(build_directory, config, project_directory):
                    return None

                extension = Extension(
                    name="publisher",
                    publishers={"mine": Strategy(publish, dry_run=False)},
                )
            """,
        },
    )

    _, (ext,) = _load(project)

    assert list(ext.publishers) == ["mine"]
    assert "mine" in Automata(project).strategies


def test_extension_py_can_export_a_plain_extension(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/plainpy")
    _write_extension(
        project / "extensions" / "plainpy",
        {
            "extension.py": """\
                from automata.extensions import Extension

                extension = Extension(
                    name="plainpy", templates={"plain.html": "plain"}
                )
            """,
        },
    )

    _, (ext,) = _load(project)

    assert ext.templates["plain.html"] == "plain"


# imports ==============================================================================


def test_extension_py_can_import_sibling_modules_relatively(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/greeter")
    _write_extension(
        project / "extensions" / "greeter",
        {
            "elements.py": _GREETING_ELEMENT.split("def make_extension")[0],
            "extension.py": """\
                from automata.extensions import Extension

                from .elements import Greeting

                def make_extension(config):
                    return Extension(name="greeter", elements={"greeting": Greeting})
            """,
        },
    )

    _, (ext,) = _load(project)

    assert "greeting" in ext.elements


def test_two_extensions_with_same_module_names_do_not_collide(tmp_path):
    def files(value):
        return {
            "helpers.py": f"VALUE = {value!r}\n",
            "extension.py": """\
                from automata.extensions import Extension

                from .helpers import VALUE

                def make_extension(config):
                    return Extension(name=VALUE, templates={VALUE + ".html": VALUE})
            """,
        }

    project = _write_project(
        tmp_path / "project", "  - extensions/first\n  - extensions/second"
    )
    _write_extension(project / "extensions" / "first", files("first"))
    _write_extension(project / "extensions" / "second", files("second"))

    _, (first, second) = _load(project)

    assert "first.html" in first.templates
    assert "second.html" in second.templates


def test_reloading_picks_up_changes_to_extension_py(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/changing")
    ext_dir = project / "extensions" / "changing"

    def write(value):
        _write_extension(
            ext_dir,
            {
                "helpers.py": f"VALUE = {value!r}\n",
                "extension.py": """\
                    from automata.extensions import Extension

                    from .helpers import VALUE

                    def make_extension(config):
                        return Extension(name="changing", hooks={}, config={"v": VALUE})
                """,
            },
        )

    write("before")
    _, (ext_before,) = _load(project)
    write("after")
    _, (ext_after,) = _load(project)

    assert ext_before.config == {"v": "before"}
    assert ext_after.config == {"v": "after"}


# errors ===============================================================================


def test_extension_py_without_factory_or_extension_is_an_error(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/empty")
    _write_extension(project / "extensions" / "empty", {"extension.py": "x = 1\n"})

    with pytest.raises(Error) as excinfo:
        _load(project)

    message = str(excinfo.value)
    assert "empty" in message
    assert "make_extension" in message


def test_error_while_importing_extension_py_names_the_extension(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/broken")
    _write_extension(
        project / "extensions" / "broken",
        {"extension.py": "import a_module_that_does_not_exist\n"},
    )

    with pytest.raises(Error) as excinfo:
        _load(project)

    message = str(excinfo.value)
    assert "broken" in message
    assert "a_module_that_does_not_exist" in message


# extension_from_directory(allow_python=...) ===========================================


def test_extension_from_directory_ignores_extension_py_by_default(tmp_path):
    ext_dir = _write_extension(
        tmp_path / "theme",
        {"templates/page.html": "${ content }", "extension.py": "raise RuntimeError()"},
    )

    ext = extension_from_directory("theme", ext_dir)

    assert ext.templates == {"page.html": "${ content }"}


def test_extension_from_directory_loads_extension_py_when_allowed(tmp_path):
    ext_dir = _write_extension(
        tmp_path / "greeter", {"extension.py": _GREETING_ELEMENT}
    )

    ext = extension_from_directory(
        "greeter", ext_dir, require_templates=False, allow_python=True
    )

    assert "greeting" in ext.elements


def test_extension_from_directory_cannot_import_python_from_a_zip(tmp_path):
    import zipfile

    archive = tmp_path / "theme.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("theme/templates/page.html", "${ content }")
        zf.writestr("theme/extension.py", "extension = None\n")
    directory = zipfile.Path(archive, "theme/")

    with pytest.raises(Error) as excinfo:
        extension_from_directory("theme", directory, allow_python=True)

    assert "not a filesystem path" in str(excinfo.value)


# schemas in extension.py ==============================================================


@pytest.mark.parametrize(
    "schema, expected",
    [
        (
            '{"type": "dict", "required_keys": {"size": {"type": "integr"}}}',
            # smartconfig 0.6 lists the valid types
            "schema.required_keys.size.type: Invalid type: integr. Valid types: any, "
            "dict, list, template, boolean, date, datetime, float, integer, string. "
            "A type other than any, dict, list or template must be the name of a "
            "converter.",
        ),
        (
            '{"type": "dict", "requried_keys": {"size": {"type": "integer"}}}',
            "schema.requried_keys: Unexpected key.",
        ),
    ],
)
def test_an_invalid_schema_in_extension_py_blames_extension_py(
    tmp_path, schema, expected
):
    project = _write_project(
        tmp_path / "project", "  - {use: extensions/sized, config: {size: 3}}"
    )
    extension_dir = _write_extension(
        project / "extensions" / "sized",
        {
            "extension.py": f"""\
                from automata.extensions import Extension

                schema = {schema}

                def make_extension(config):
                    return Extension(name="sized", hooks={{}}, config=config)
            """,
        },
    )

    with pytest.raises(Error) as excinfo:
        _load(project)

    assert str(excinfo.value) == f"{extension_dir / 'extension.py'}: {expected}"


def test_a_schema_without_make_extension_is_an_error(tmp_path):
    project = _write_project(tmp_path / "project", "  - extensions/sized")
    _write_extension(
        project / "extensions" / "sized",
        {
            "extension.py": """\
                from automata.extensions import Extension

                schema = {"type": "dict"}

                extension = Extension(name="sized", hooks={})
            """,
        },
    )

    with pytest.raises(Error) as excinfo:
        _load(project)

    assert str(excinfo.value) == (
        'Extension "sized" defines a config schema but no make_extension(config), '
        "so the schema is never used. Export make_extension(config), or remove "
        "the schema."
    )


# overriding the theme =================================================================


def test_a_directory_extensions_template_overrides_the_themes(tmp_path):
    # given: an extension (like dsc40b's website/overrides) replacing a part of
    # the default theme's page
    project = _write_project(tmp_path / "project", "  - extensions/overrides")
    _write_extension(
        project / "extensions" / "overrides",
        {"templates/parts/head-custom.html": '<meta name="custom" content="yes">'},
    )

    # when
    Automata(project).build()

    # then
    index = (project / "_build" / "index.html").read_text()
    assert '<meta name="custom" content="yes">' in index


def test_a_later_extensions_template_overrides_an_earlier_ones(tmp_path):
    project = _write_project(
        tmp_path / "project", "  - extensions/first\n  - extensions/second"
    )
    for name in ("first", "second"):
        _write_extension(
            project / "extensions" / name,
            {"templates/parts/head-custom.html": f'<meta content="{name}">'},
        )

    Automata(project).build()

    index = (project / "_build" / "index.html").read_text()
    assert '<meta content="second">' in index
    assert 'content="first"' not in index
