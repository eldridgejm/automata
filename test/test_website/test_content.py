"""Tests for loading pages and static content from a content directory."""

import os

import pytest

from automata.exceptions import Error
from automata.website import Page, load_content_directory


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content)


def test_markdown_and_html_files_are_pages_keyed_by_output_path(tmp_path):
    content = tmp_path / "content"
    _write(content / "index.md", "# Home")
    _write(content / "about.html", "<h1>About</h1>")
    _write(content / "notes" / "week-01.md", "# Week 1")

    pages, static = load_content_directory(content, content / "materials")

    assert pages == {
        "index.html": Page("# Home", content / "index.md"),
        "about.html": Page("<h1>About</h1>", content / "about.html"),
        "notes/week-01.html": Page("# Week 1", content / "notes" / "week-01.md"),
    }
    assert static == {}


def test_other_files_are_static_content_read_as_bytes(tmp_path):
    content = tmp_path / "content"
    _write(content / "images" / "logo.png", b"\x89PNG\r\n")
    _write(content / "style.css", "body {}")

    pages, static = load_content_directory(content, content / "materials")

    assert pages == {}
    assert static == {"images/logo.png": b"\x89PNG\r\n", "style.css": b"body {}"}


def test_no_render_files_are_static_with_the_suffix_removed(tmp_path):
    content = tmp_path / "content"
    _write(content / "raw.html.no_render", "<p>${ not interpolated }</p>")

    pages, static = load_content_directory(content, content / "materials")

    assert pages == {}
    assert static == {"raw.html": b"<p>${ not interpolated }</p>"}


def test_the_no_render_suffix_is_removed_even_without_another_suffix(tmp_path):
    content = tmp_path / "content"
    _write(content / "notes.no_render", "${ not interpolated }")

    _, static = load_content_directory(content, content / "materials")

    assert static == {"notes": b"${ not interpolated }"}


def test_a_file_named_only_with_the_no_render_suffix_is_static_as_is(tmp_path):
    content = tmp_path / "content"
    _write(content / ".no_render", "x")

    _, static = load_content_directory(
        content, content / "materials", include_hidden=[".no_render"]
    )

    # removing the suffix would leave no name
    assert static == {".no_render": b"x"}


def test_no_render_suffix_of_none_renders_everything_by_extension(tmp_path):
    content = tmp_path / "content"
    _write(content / "raw.html.no_render", "x")

    pages, static = load_content_directory(
        content, content / "materials", no_render_suffix=None
    )

    assert pages == {}
    assert static == {"raw.html.no_render": b"x"}


def test_the_materials_directory_is_skipped(tmp_path):
    content = tmp_path / "content"
    _write(content / "index.md", "# Home")
    _write(content / "materials" / "materials.json", "{}")
    _write(content / "materials" / "hw01" / "homework.md", "# HW")

    pages, static = load_content_directory(content, content / "materials")

    assert pages == {"index.html": Page("# Home", content / "index.md")}
    assert static == {}


@pytest.mark.parametrize(
    "first, second, output",
    [
        ("about.md", "about.html", "about.html"),
        ("data.csv", "data.csv.no_render", "data.csv"),
        ("page.html.no_render", "page.md", "page.html"),
    ],
)
def test_two_files_with_the_same_output_path_are_an_error(
    tmp_path, first, second, output
):
    content = tmp_path / "content"
    _write(content / first, "one")
    _write(content / second, "two")

    with pytest.raises(Error) as excinfo:
        load_content_directory(content, content / "materials")

    message = str(excinfo.value)
    assert str(content / first) in message
    assert str(content / second) in message
    assert f"would both become {output}" in message


def test_a_file_where_a_directory_would_be_is_an_error(tmp_path):
    # notes.no_render becomes notes, where the notes directory's pages go
    content = tmp_path / "content"
    _write(content / "notes.no_render", "one")
    _write(content / "notes" / "week1.md", "two")

    with pytest.raises(Error) as excinfo:
        load_content_directory(content, content / "materials")

    assert str(excinfo.value) == (
        f"{content / 'notes.no_render'} would become notes in the built site, but "
        f"{content / 'notes' / 'week1.md'} would be inside a directory with that "
        "name. Rename or remove one of them."
    )


def test_outputs_that_differ_only_in_case_are_an_error(tmp_path):
    # Notes.html and notes.html are the same file on a case-insensitive
    # filesystem (macOS's default)
    content = tmp_path / "content"
    _write(content / "Notes.md", "# From Notes.md")
    _write(content / "notes.html", "<h1>From notes.html</h1>")

    with pytest.raises(Error) as excinfo:
        load_content_directory(content, content / "materials")

    message = str(excinfo.value)
    assert str(content / "Notes.md") in message
    assert str(content / "notes.html") in message
    assert "would both become" in message
    assert "differ only in case" in message


def test_a_file_where_a_directory_differing_in_case_would_be_is_an_error(tmp_path):
    content = tmp_path / "content"
    _write(content / "Notes.no_render", "one")
    _write(content / "notes" / "week1.md", "two")

    with pytest.raises(Error, match="would be inside a directory with that name"):
        load_content_directory(content, content / "materials")


def test_a_file_at_a_reserved_path_is_an_error_naming_both(tmp_path):
    content = tmp_path / "content"
    _write(content / "materials" / "hw" / "hw01" / "hw.pdf", b"content's copy")

    with pytest.raises(Error) as excinfo:
        load_content_directory(
            content,
            tmp_path / "_build" / "materials",
            reserved={"materials/hw/hw01/hw.pdf": "the exported artifact hw.pdf"},
        )

    message = str(excinfo.value)
    assert "the exported artifact hw.pdf" in message
    assert str(content / "materials" / "hw" / "hw01" / "hw.pdf") in message
    assert "would both become materials/hw/hw01/hw.pdf" in message


def test_a_file_inside_a_reserved_path_is_an_error(tmp_path):
    # a directory artifact
    content = tmp_path / "content"
    _write(content / "materials" / "lab" / "notebooks" / "extra.ipynb", "{}")

    with pytest.raises(Error, match="the exported artifact notebooks"):
        load_content_directory(
            content,
            tmp_path / "_build" / "materials",
            reserved={"materials/lab/notebooks": "the exported artifact notebooks"},
        )


# symlinks =============================================================================


def test_a_symlinked_directory_in_the_content_directory_is_copied(tmp_path):
    # given a content directory with a symlink to a directory of images
    shared = tmp_path / "shared"
    _write(shared / "logo.png", b"PNG")
    content = tmp_path / "content"
    _write(content / "index.md", "# Hi\n")
    os.symlink(shared, content / "images")

    # when
    _, static_content = load_content_directory(content, content / "materials")

    # then
    assert static_content["images/logo.png"] == b"PNG"


def test_a_symlink_to_a_directory_containing_it_is_not_followed_again(tmp_path):
    content = tmp_path / "content"
    _write(content / "notes" / "week1.md", "# Week 1")
    os.symlink(content, content / "notes" / "loop")

    pages, static = load_content_directory(content, content / "materials")

    assert list(pages) == ["notes/week1.html"]
    assert static == {}


def test_two_symlinks_to_the_same_directory_are_both_copied(tmp_path):
    shared = tmp_path / "shared"
    _write(shared / "logo.png", b"PNG")
    content = tmp_path / "content"
    content.mkdir()
    os.symlink(shared, content / "a")
    os.symlink(shared, content / "b")

    _, static = load_content_directory(content, content / "materials")

    assert static == {"a/logo.png": b"PNG", "b/logo.png": b"PNG"}


def test_a_dangling_symlink_in_the_content_directory_is_skipped(tmp_path):
    content = tmp_path / "content"
    _write(content / "index.md", "# Hi\n")
    os.symlink(tmp_path / "nothing.png", content / "logo.png")

    pages, static = load_content_directory(content, content / "materials")

    assert list(pages) == ["index.html"]
    assert static == {}


# hidden and editor files ==============================================================


def test_an_emacs_lock_file_does_not_crash_loading(tmp_path):
    # given a content directory with Emacs's lock file for an unsaved buffer,
    # a symlink to nothing
    content = tmp_path / "content"
    _write(content / "index.md", "# Hi\n")
    os.symlink("someone@host.12345:1700000000", content / ".#index.md")

    # when
    pages, static = load_content_directory(content, content / "materials")

    # then
    assert list(pages) == ["index.html"]
    assert static == {}


def test_editor_backup_and_lock_files_are_skipped_even_if_included(tmp_path):
    content = tmp_path / "content"
    _write(content / "index.md~", "old")
    _write(content / "notes" / ".#week1.md", "lock")

    pages, static = load_content_directory(
        content, content / "materials", include_hidden=["**/.*"]
    )

    assert pages == {}
    assert static == {}


def test_hidden_files_and_directories_are_skipped(tmp_path):
    content = tmp_path / "content"
    _write(content / "index.md", "# Hi")
    _write(content / ".DS_Store", b"\0")
    _write(content / "images" / ".DS_Store", b"\0")
    _write(content / ".git" / "config", "[core]")
    _write(content / ".claude" / "notes.md", "# private")

    pages, static = load_content_directory(content, content / "materials")

    assert list(pages) == ["index.html"]
    assert static == {}


def test_nojekyll_and_well_known_are_published(tmp_path):
    content = tmp_path / "content"
    _write(content / ".nojekyll", "")
    _write(content / ".well-known" / "security.txt", "Contact: x")

    _, static = load_content_directory(content, content / "materials")

    assert static == {".nojekyll": b"", ".well-known/security.txt": b"Contact: x"}


def test_include_hidden_publishes_matching_hidden_files_and_directories(tmp_path):
    content = tmp_path / "content"
    _write(content / ".htaccess", "Options -Indexes")
    _write(content / "notes" / ".htaccess", "Deny from all")
    _write(content / ".config" / "site.json", "{}")
    _write(content / ".config" / ".secret", "x")
    _write(content / ".other", "x")

    _, static = load_content_directory(
        content,
        content / "materials",
        include_hidden=["**/.htaccess", ".config/"],
    )

    assert static == {
        ".htaccess": b"Options -Indexes",
        "notes/.htaccess": b"Deny from all",
        ".config/site.json": b"{}",
    }


def test_a_byte_order_mark_is_not_part_of_a_page(tmp_path):
    content = tmp_path / "content"
    _write(content / "index.md", b"\xef\xbb\xbf# Home")

    pages, _ = load_content_directory(content, content / "materials")

    assert pages["index.html"].content == "# Home"
