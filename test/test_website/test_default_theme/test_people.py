import re

from conftest import render


def test_people_element_renders_single_group(tmpsite, theme):
    """Test rendering a single group with one person."""
    # given
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.people([
            {
                "group": "instructors",
                "members": [
                    {
                        "name": "Alice Smith",
                        "role": "professor",
                        "photo": "/images/alice.jpg",
                        "website": "https://alice.example.com",
                        "about": "Alice is an expert in algorithms."
                    }
                ]
            }
        ]) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "<h2>Instructors</h2>" in output
    assert "Alice Smith" in output
    assert "Professor" in output
    assert "/images/alice.jpg" in output
    assert "https://alice.example.com" in output
    assert "Alice is an expert in algorithms." in output


def test_people_element_renders_multiple_groups(tmpsite, theme):
    """Test rendering multiple groups with multiple people."""
    # given
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.people([
            {
                "group": "instructors",
                "members": [
                    {"name": "Alice Smith", "role": "professor"},
                    {"name": "Bob Jones", "role": "lecturer"}
                ]
            },
            {
                "group": "teaching assistants",
                "members": [
                    {"name": "Charlie Brown"}
                ]
            }
        ]) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "<h2>Instructors</h2>" in output
    assert "Alice Smith" in output
    assert "Bob Jones" in output
    assert "<h2>Teaching assistants</h2>" in output
    assert "Charlie Brown" in output


def test_people_element_person_without_optional_fields(tmpsite, theme):
    """Test rendering a person with only required fields."""
    # given
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.people([
            {
                "group": "students",
                "members": [
                    {"name": "Jane Doe"}
                ]
            }
        ]) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Jane Doe" in output
    assert "<h2>Students</h2>" in output


def test_people_element_person_with_website_creates_link(tmpsite, theme):
    """Test that person with website gets a linked name."""
    # given
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.people([
            {
                "group": "staff",
                "members": [
                    {"name": "John Doe", "website": "https://john.example.com"}
                ]
            }
        ]) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert '<a href="https://john.example.com">John Doe</a>' in output


def test_people_element_displays_photo_when_provided(tmpsite, theme):
    """Test that photo is displayed when provided."""
    # given
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.people([
            {
                "group": "team",
                "members": [
                    {"name": "Sarah Lee", "photo": "/photos/sarah.png"}
                ]
            }
        ]) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert '<img src="/photos/sarah.png"' in output


def _people(tmpsite, theme, group="TAs", role="TA"):
    tmpsite.make_page(
        "index.html",
        "${ elements.people([{'group': '%s', 'members': [{'name': 'Bo Li', "
        "'role': '%s', 'photo': '/images/bo.jpg', 'about': 'Hi.'}]}]) }"
        % (group, role),
    )
    render(tmpsite, theme=theme)
    return tmpsite.get_output("index.html")


def test_people_keeps_the_capitals_of_roles_and_groups(tmpsite, theme):
    # .capitalize() would make "TA" "Ta", and "TAs" "Tas"
    output = _people(tmpsite, theme)

    assert "<b>TA</b>" in output
    assert "<h2>TAs</h2>" in output


def test_people_capitalizes_the_first_letter_of_lowercase_roles(tmpsite, theme):
    output = _people(tmpsite, theme, group="tutors", role="tutor")

    assert "<b>Tutor</b>" in output
    assert "<h2>Tutors</h2>" in output


def test_people_lays_out_with_tailwind_not_bootstrap(tmpsite, theme):
    # the theme doesn't load Bootstrap, so its grid classes did nothing, and
    # photos stretched to the page's width
    import re

    output = _people(tmpsite, theme)

    assert not re.search(r'class="[^"]*\b(row|col-\d+)\b', output)
    photo = re.search(r'<img[^>]*src="/images/bo.jpg"[^>]*>', output)[0]
    for name in ["size-32", "object-cover", "rounded-full"]:
        assert name in photo
    assert 'alt="Bo Li"' in photo


def test_people_values_are_escaped_in_their_attributes(tmpsite, theme):
    from bs4 import BeautifulSoup

    # given a name with a quote, and URLs with & and quotes
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.people([
            {
                "group": "instructors",
                "members": [
                    {
                        "name": 'Alice "Al" Smith',
                        "photo": '/images/a.jpg?size=2&x="y"',
                        "website": 'https://example.com/?a=1&b="2"',
                    }
                ]
            }
        ]) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then the attributes hold the values as given
    soup = BeautifulSoup(tmpsite.get_output("index.html"), "html.parser")
    image = soup.find("img")
    assert image["alt"] == 'Alice "Al" Smith'
    assert image["src"] == '/images/a.jpg?size=2&x="y"'
    link = soup.find("a", string='Alice "Al" Smith')
    assert link["href"] == 'https://example.com/?a=1&b="2"'


def test_people_photo_is_a_path_in_the_site(tmpsite, theme):
    # given a person with a photo in the site, on a page in a subdirectory,
    # with a relative base path
    tmpsite.make_page(
        "staff/index.md",
        """
        ${ elements.people([
            {
                "group": "instructors",
                "members": [{"name": "Alice Smith", "photo": "images/alice.jpg"}]
            }
        ]) }
        """,
    )

    # when
    render(tmpsite, theme=theme, base_path=".")

    # then the photo is found from the page
    output = tmpsite.get_output("staff/index.html")
    assert 'src="../images/alice.jpg"' in output
    # (and, in Markdown, it isn't wrapped in a paragraph)
    assert "<p><img" not in output


def test_people_photo_at_a_url_is_used_as_written(tmpsite, theme):
    tmpsite.make_page(
        "index.md",
        """
        ${ elements.people([
            {
                "group": "instructors",
                "members": [
                    {"name": "Alice Smith", "photo": "https://example.com/a.jpg"}
                ]
            }
        ]) }
        """,
    )

    render(tmpsite, theme=theme, base_path="/course/")

    assert 'src="https://example.com/a.jpg"' in tmpsite.get_output("index.html")


def test_people_name_in_markdown_is_not_wrapped_in_a_paragraph(tmpsite, theme):
    # given the element in a Markdown page, with a linked and an unlinked name
    tmpsite.make_page(
        "index.md",
        """
        ${ elements.people([
            {
                "group": "instructors",
                "members": [
                    {"name": "Alice Smith", "website": "https://alice.example.com"},
                    {"name": "Bob Jones"}
                ]
            }
        ]) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert re.search(r'<h4 class="mt-0">\s*<a href="https://alice', output), output
    assert re.search(r'<h4 class="mt-0">\s*Bob Jones\s*</h4>', output), output
