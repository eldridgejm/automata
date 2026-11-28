"""Known bugs in website rendering, elements, themes, extensions and hooks.

Each test asserts the correct behavior and is marked xfail(strict=True) until
its bug is fixed.
"""

import datetime
import json
import os
import pathlib

import jinja2
import pytest

import automata.website
from automata import Automata
from automata.exceptions import Error
from automata.extensions import THEMES_GROUP, Extension, extension_from_entry_point
from automata.materials import Universe
from automata.website import Element, RenderContext
from automata.website._elements import _md_to_html
from automata.website._frontmatter import read_frontmatter

# helpers ==============================================================================

NOW = datetime.datetime(2026, 10, 1, 12, tzinfo=datetime.timezone.utc)

COURSE = {"name": "DSC 1", "title": "Test Course"}

# an automata.yaml with the default theme, its Tailwind rebuild off; THEME_CONFIG
# is more of the theme's config (indented six spaces), EXTRA more top-level keys
AUTOMATA_YAML = """\
course:
  name: "DSC 1"
  title: "Test Course"
  term: "Fall 2026"
  first_week_start: 2026-09-21
  timezone: America/Los_Angeles
vars: {}
website:
  theme:
    use: "default"
    config:
      rebuild_tailwind: false
THEME_CONFIG
  content_directory: "website/content"
  build_directory: "_build"
  base_path: "/"
EXTRA
"""


def make_project(
    root: pathlib.Path,
    files: dict[str, str | bytes] | None = None,
    theme_config: str = "",
    extra: str = "",
) -> pathlib.Path:
    """Write a project to *root*: automata.yaml and *files* (by path in it)."""
    (root / "website" / "content").mkdir(parents=True, exist_ok=True)
    (root / "automata.yaml").write_text(
        AUTOMATA_YAML.replace("THEME_CONFIG\n", theme_config).replace("EXTRA", extra)
    )
    for name, content in (files or {}).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content)
    return root


def build_project(root: pathlib.Path) -> pathlib.Path:
    """Build the project at *root*; return its build directory."""
    Automata(root).build(current_time=NOW)
    return root / "_build"


def default_theme() -> Extension:
    """The default theme, without its Tailwind rebuild."""
    return extension_from_entry_point(
        "default", config={"rebuild_tailwind": False}, group=THEMES_GROUP
    )


def render_pages(
    tmp_path: pathlib.Path,
    pages: dict[str, str],
    extensions: list[Extension] = (),
) -> pathlib.Path:
    """Render *pages* with the default theme and *extensions* and no materials;
    return the build directory."""
    materials = tmp_path / "materials"
    materials.mkdir(exist_ok=True)
    (materials / "materials.json").write_text('{"collections": {}}')
    build = tmp_path / "build"
    automata.website.render(
        build,
        materials,
        pages=pages,
        course=COURSE,
        current_time=NOW,
        theme=default_theme(),
        extensions=list(extensions),
    )
    return build


def page_body(html: str) -> str:
    """The content of a page rendered with the default theme's page.html."""
    start = html.index('<div class="prose dark:prose-invert">')
    start += len('<div class="prose dark:prose-invert">')
    return html[start : html.index("</div>", start)].strip()


@pytest.mark.xfail(strict=True, reason="bug: a UTF-8 BOM hides the frontmatter")
def test_frontmatter_is_read_from_a_page_that_starts_with_a_bom():
    # given a page saved with a byte order mark
    content = "﻿---\nvars:\n  title: Syllabus\n---\n# body\n"

    # when
    frontmatter, body = read_frontmatter(content)

    # then
    assert frontmatter.vars == {"title": "Syllabus"}
    assert body == "# body\n"


@pytest.mark.xfail(strict=True, reason="bug: md_to_html unbalances several paragraphs")
def test_md_to_html_keeps_the_tags_of_several_paragraphs_balanced():
    # given Markdown with two paragraphs

    # when
    html = _md_to_html("First paragraph.\n\nSecond paragraph.")

    # then
    assert html == "<p>First paragraph.</p>\n<p>Second paragraph.</p>"


@pytest.mark.xfail(strict=True, reason="bug: elements strip indentation inside <pre>")
def test_an_element_keeps_the_indentation_of_a_code_block():
    # given an element whose template renders Markdown with md_to_html
    class Snippet(Element):
        schema = {"type": "dict", "required_keys": {"md": {"type": "string"}}}
        template = "snippet.html"

    environment = jinja2.Environment(
        loader=jinja2.DictLoader(
            {"snippet.html": "<div>{{ element_config.md | md_to_html }}</div>"}
        )
    )
    context = RenderContext(materials=Universe({}), url_for=lambda path: path)
    markdown = "```\ndef f():\n    return 1\n```"

    # when
    html = Snippet(environment, context).render({"md": markdown})

    # then
    assert "<pre><code>def f():\n    return 1\n</code></pre>" in html


@pytest.mark.xfail(strict=True, reason="bug: a pipeline hook returning None crashes")
def test_an_extra_pages_hook_that_returns_none_is_an_error_naming_it(tmp_path):
    # given an on_render_extra_pages hook that forgets to return its args
    def add_page(args):
        args.extra_content = {**(args.extra_content or {}), "extra.md": "# Extra"}

    extension = Extension(name="my-ext", hooks={"on_render_extra_pages": add_page})

    # when / then
    with pytest.raises(Error, match="add_page|my-ext|on_render_extra_pages"):
        render_pages(tmp_path, {"index.html": "# Hi"}, [extension])


@pytest.mark.xfail(strict=True, reason="bug: script hooks get relative paths")
def test_a_script_hook_of_a_project_opened_by_a_relative_path_gets_absolute_paths(
    tmp_path,
):
    # given a project, with a directory extension whose on_render_post hook
    # writes its AUTOMATA_EXTENSION_DIR, whether that exists from where it runs,
    # and the build_directory it is given
    hook = (
        'printf "%s\\n" "$AUTOMATA_EXTENSION_DIR" > hook.txt; '
        'if [ -d "$AUTOMATA_EXTENSION_DIR" ]; then echo exists; else echo missing; '
        "fi >> hook.txt; "
        "cat >> hook.txt"
    )
    root = make_project(
        tmp_path / "course",
        {"website/content/index.md": "# Hi\n", "ext/hooks/on_render_post": hook},
        extra="extensions:\n  - ./ext\n",
    )
    # (relative to the current directory, so as not to change it)
    relative_root = pathlib.Path(os.path.relpath(root))

    # when
    Automata(relative_root).build(current_time=NOW)

    # then
    extension_dir, exists, payload = (root / "hook.txt").read_text().splitlines()
    assert pathlib.Path(extension_dir).is_absolute()
    assert exists == "exists"
    build_directory = pathlib.Path(json.loads(payload)["build_directory"])
    assert build_directory.is_absolute()
    assert build_directory.resolve() == (root / "_build").resolve()
