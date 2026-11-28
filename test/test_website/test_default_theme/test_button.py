"""Tests for the button element."""

from bs4 import BeautifulSoup
from conftest import render


def test_button_is_a_link_without_a_nested_button(tmpsite, theme):
    # given
    tmpsite.make_page(
        "index.html",
        '${ elements.button({"label": "Slides", "url": "slides.pdf"}) }',
    )

    # when
    render(tmpsite, theme=theme)

    # then: one <a>, since a <button> inside an <a> is invalid HTML
    soup = BeautifulSoup(tmpsite.get_output("index.html"), "html.parser")
    link = soup.find("a", href="slides.pdf")
    assert link is not None
    assert link.get_text(strip=True) == "Slides"
    assert soup.find("button", string=lambda s: s and "Slides" in s) is None


def test_button_shows_a_dollar_brace_in_its_label_and_url_literally(tmpsite, theme):
    # given: a label and url that are "${ nobody }" once the page has run
    tmpsite.make_page(
        "index.html",
        "${ elements.button({"
        '"label": "Price: ${ \'${ nobody }\' }", '
        '"url": "${ \'${ nobody }\' }.pdf"}) }',
    )

    # when
    render(tmpsite, theme=theme)

    # then: the theme does not evaluate them a second time
    soup = BeautifulSoup(tmpsite.get_output("index.html"), "html.parser")
    link = soup.find("a", href="${ nobody }.pdf")
    assert link is not None
    assert link.get_text(strip=True) == "Price: ${ nobody }"


def test_button_url_is_escaped_in_its_attribute(tmpsite, theme):
    tmpsite.make_page(
        "index.html",
        '${ elements.button({"label": "Go", "url": \'a.html?x="1"&y=2\'}) }',
    )

    render(tmpsite, theme=theme)

    soup = BeautifulSoup(tmpsite.get_output("index.html"), "html.parser")
    assert soup.find("a", string=lambda s: s and "Go" in s)["href"] == (
        'a.html?x="1"&y=2'
    )
