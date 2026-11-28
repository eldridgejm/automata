"""Known bugs in website rendering, elements, themes, extensions and hooks.

Each test asserts the correct behavior and is marked xfail(strict=True) until
its bug is fixed.
"""

import datetime
import json
import os
import pathlib
import re

import jinja2
import pytest

import automata.website
from automata import Automata
from automata.exceptions import Error
from automata.extensions import THEMES_GROUP, Extension, extension_from_entry_point
from automata.hooks import RenderExtraPagesHookArgs
from automata.materials import Universe
from automata.website import Element, RenderContext, evaluate, template_field
from automata.website._content import load_content_directory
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


@pytest.mark.xfail(strict=True, reason="bug: elements see an empty frontmatter")
def test_an_elements_template_sees_the_frontmatter_of_the_page_calling_it(tmp_path):
    # given an element whose template shows the page's title
    class Title(Element):
        template = "elements/title.html"
        schema = {"type": "any"}

    extension = Extension(
        name="titles",
        elements={"title": Title},
        templates={
            "elements/title.html": "[${ frontmatter.vars.get('title', 'EMPTY') }]"
        },
    )
    page = "---\nvars:\n  title: Syllabus\n---\n${ elements.title() }\n"

    # when
    build = render_pages(tmp_path, {"index.html": page}, [extension])

    # then
    assert "[Syllabus]" in page_body((build / "index.html").read_text())


@pytest.mark.xfail(strict=True, reason="bug: template fields get an empty frontmatter")
def test_an_elements_template_field_is_given_the_frontmatter_of_the_page(tmp_path):
    # given an element with a template field, evaluated with the render context
    class Label(Element):
        schema = {
            "type": "dict",
            "required_keys": {"label": template_field({"type": "string"})},
        }

        def render(self, config):
            return f"<b>{evaluate(config['label'], self.context)}</b>"

    extension = Extension(name="labels", elements={"label": Label})
    config = {"label": {"__template__": "${ frontmatter.vars.title }"}}
    call = "${ elements.label(" + repr(config) + ") }"
    page = "---\nvars:\n  title: Syllabus\n---\n" + call + "\n"

    # when
    build = render_pages(tmp_path, {"index.html": page}, [extension])

    # then
    assert "<b>Syllabus</b>" in page_body((build / "index.html").read_text())


@pytest.mark.xfail(strict=True, reason="bug: url_for prefixes non-http absolute URLs")
def test_navigation_links_to_absolute_urls_of_any_scheme_are_kept(tmp_path):
    # given navigation links that aren't paths in the site
    urls = [
        "mailto:staff@example.edu",
        "HTTPS://campuswire.com/p/x",
        "//cdn.example.com/notes.pdf",
    ]
    navigation = "      navigation:\n" + "".join(
        f'        - text: Link\n          url: "{url}"\n' for url in urls
    )
    root = make_project(
        tmp_path, {"website/content/index.md": "# Hi\n"}, theme_config=navigation
    )

    # when
    html = (build_project(root) / "index.html").read_text()

    # then
    assert re.findall(r'<a href="([^"]*)" class="flex justify-end', html) == urls


@pytest.mark.xfail(strict=True, reason="bug: a symlinked directory in content crashes")
def test_a_symlinked_directory_in_the_content_directory_is_copied(tmp_path):
    # given a content directory with a symlink to a directory of images
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "logo.png").write_bytes(b"PNG")
    content = tmp_path / "content"
    content.mkdir()
    (content / "index.md").write_text("# Hi\n")
    os.symlink(shared, content / "images")

    # when
    _, static_content = load_content_directory(content, content / "materials")

    # then
    assert static_content["images/logo.png"] == b"PNG"


@pytest.mark.xfail(strict=True, reason="bug: a dangling symlink in content crashes")
def test_a_dangling_symlink_in_the_content_directory_does_not_crash_loading(tmp_path):
    # given a content directory with Emacs's lock file for an unsaved buffer,
    # a symlink to nothing
    content = tmp_path / "content"
    content.mkdir()
    (content / "index.md").write_text("# Hi\n")
    os.symlink("someone@host.12345:1700000000", content / ".#index.md")

    # when
    pages, _ = load_content_directory(content, content / "materials")

    # then
    assert "index.html" in pages


@pytest.mark.xfail(strict=True, reason="bug: {# starts a Jinja comment in pages")
def test_a_page_with_an_opening_comment_delimiter_is_kept_as_written(tmp_path):
    # given a page with a MathJax macro, whose argument is {#1}
    math = "$$\\newcommand{\\id}[1]{#1} \\id{x}$$"
    root = make_project(tmp_path, {"website/content/index.md": math + "\n"})

    # when
    html = (build_project(root) / "index.html").read_text()

    # then
    assert math in page_body(html)


@pytest.mark.xfail(strict=True, reason="bug: {# ... #} in pages deletes text")
def test_text_between_comment_delimiters_in_a_page_is_kept(tmp_path):
    # given a page with a heading id {#intro}, and a #} further on
    page = "## Intro {#intro}\n\nKeep this paragraph. (C#} is not a language.)\n"
    root = make_project(tmp_path, {"website/content/index.md": page})

    # when
    html = (build_project(root) / "index.html").read_text()

    # then
    assert "Keep this paragraph." in page_body(html)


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


@pytest.mark.xfail(strict=True, reason="bug: outputs differing only in case collide")
def test_pages_whose_outputs_differ_only_in_case_are_an_error(tmp_path):
    # given a case-insensitive filesystem (macOS's default)
    (tmp_path / "probe").write_text("")
    if not (tmp_path / "PROBE").exists():
        pytest.skip("the filesystem is case-sensitive")

    # and two pages that become Notes.html and notes.html, the same file there
    root = make_project(
        tmp_path / "course",
        {
            "website/content/index.md": "# Hi\n",
            "website/content/Notes.md": "# From Notes.md\n",
            "website/content/notes.html": "<h1>From notes.html</h1>\n",
        },
    )

    # when / then
    with pytest.raises(Error, match="would both become"):
        build_project(root)


@pytest.mark.xfail(strict=True, reason="bug: bytes extra_content can leave the site")
def test_extra_content_bytes_outside_the_site_are_an_error(tmp_path):
    # given an on_render_extra_pages hook adding bytes at a path outside the site
    def add_file(args):
        return RenderExtraPagesHookArgs(
            build_directory=args.build_directory,
            extra_content={"../outside.txt": b"escaped"},
        )

    extension = Extension(name="gen", hooks={"on_render_extra_pages": add_file})

    # when / then
    with pytest.raises(Error, match="isn't a relative path inside the site"):
        render_pages(tmp_path, {"index.html": "# Hi"}, [extension])
    assert not (tmp_path / "outside.txt").exists()
