"""Tests for reading page frontmatter."""

import pytest

from automata.website._frontmatter import Frontmatter, read_frontmatter


@pytest.mark.parametrize(
    "page, template, content",
    [
        # no frontmatter
        ("# Hi", "page.html", "# Hi"),
        # ordinary frontmatter
        ("---\ntemplate: x.html\n---\n# Hi", "x.html", "# Hi"),
        # empty frontmatter
        ("---\n---\n# Hi", "page.html", "# Hi"),
        # frontmatter that is only a comment
        ("---\n# just a note\n---\n# Hi", "page.html", "# Hi"),
        # frontmatter at the end of the file, without a final newline
        ("---\ntemplate: x.html\n---", "x.html", ""),
        # a --- that doesn't close the frontmatter on a line of its own
        ("---\ntemplate: x.html\n---\nA\n---\nB", "x.html", "A\n---\nB"),
        # trailing whitespace after either ---
        ("--- \ntemplate: x.html\n---\t \n# Hi", "x.html", "# Hi"),
    ],
)
def test_frontmatter_is_read(page, template, content):
    frontmatter, rest = read_frontmatter(page)

    assert frontmatter.template == template
    assert rest == content


def test_frontmatter_is_read_from_a_page_that_starts_with_a_bom():
    # given a page saved with a byte order mark
    content = "\ufeff---\nvars:\n  title: Syllabus\n---\n# body\n"

    # when
    frontmatter, body = read_frontmatter(content)

    # then
    assert frontmatter.vars == {"title": "Syllabus"}
    assert body == "# body\n"


def test_unclosed_frontmatter_is_content():
    frontmatter, rest = read_frontmatter("---\ntemplate: x.html\n# Hi")

    assert frontmatter == Frontmatter(vars={})
    assert rest == "---\ntemplate: x.html\n# Hi"


# variables ============================================================================


def test_global_vars_are_available_in_frontmatter():
    frontmatter, _ = read_frontmatter(
        '---\nvars:\n  title: "${ vars.course } Syllabus"\n---\n',
        vars={"course": "DSC 40B"},
    )

    assert frontmatter.vars == {"title": "DSC 40B Syllabus"}


def test_frontmatter_refers_to_itself_as_this():
    frontmatter, _ = read_frontmatter(
        "---\nvars:\n  course: DSC 40B\n"
        '  title: "${ this.vars.course } Syllabus"\n---\n',
        vars={"course": "global"},
    )

    assert frontmatter.vars["title"] == "DSC 40B Syllabus"
