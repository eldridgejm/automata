"""Tests for the schedule element rendering in the default theme.

These tests focus on how the default theme renders the schedule element,
testing through the full render() pipeline and inspecting HTML output.
"""

import re
from datetime import datetime
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Tag
from conftest import render

from automata import Automata
from automata.website.exceptions import PageError


def find_week(html: str, week: int) -> Tag:
    """Helper to find a week section in the rendered HTML by week number."""
    soup = BeautifulSoup(html, "html.parser")
    # the week sections have IDs like "week-1", "week-2", etc.
    week_id = f"week-{week}"
    week_section = soup.find(id=week_id)
    assert week_section is not None, f"Week section with ID '{week_id}' not found."
    return week_section


def test_schedule_element_renders_basic_week(tmpsite, theme):
    """Test rendering a basic schedule with one week."""
    # given: empty materials for now
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {},
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture {{ publication.metadata.number }}",
                        "resources": []
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Week" in output
    assert "Introduction" in output


def test_schedule_element_renders_multiple_weeks(tmpsite, theme):
    """Test rendering multiple weeks with topics."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {},
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Intro", "Python", "Data"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture",
                        "resources": []
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Intro" in output
    assert "Python" in output
    assert "Data" in output


def test_schedule_element_renders_html_resource(tmpsite, theme):
    """Test rendering HTML resource type."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {"number": 1, "date": "2024-01-08"},
                            "artifacts": {},
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture {{ publication.metadata.number }}",
                        "resources": [
                            {
                                "type": "html",
                                "title": "Materials",
                                "html": "<a href='slides.pdf'>Slides</a>"
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Materials" in output
    assert "Slides" in output
    assert "href='slides.pdf'" in output or 'href="slides.pdf"' in output


def test_schedule_element_renders_markdown_resource(tmpsite, theme):
    """Test rendering Markdown resource type."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {"number": 1, "date": "2024-01-08"},
                            "artifacts": {},
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture {{ publication.metadata.number }}",
                        "resources": [
                            {
                                "type": "markdown",
                                "title": "Reading",
                                "markdown": (
                                    "Read **Chapter 1** in the [textbook](book.pdf)"
                                ),
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Reading" in output
    assert "<strong>Chapter 1</strong>" in output or "<b>Chapter 1</b>" in output
    assert "textbook" in output
    assert 'href="book.pdf"' in output or "href='book.pdf'" in output


def test_schedule_element_renders_metadata_links_resource(tmpsite, theme):
    """Test rendering metadata links resource type."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {
                                "number": 1,
                                "date": "2024-01-08",
                                "videos": [
                                    {"text": "Introduction", "url": "intro.mp4"},
                                    {"text": "Setup Guide", "url": "setup.mp4"},
                                ],
                            },
                            "artifacts": {},
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture ${ publication.metadata.number }",
                        "resources": [
                            {
                                "type": "metadata_links",
                                "title": "Videos",
                                "metadata_key_for_links": "videos",
                                "for_each_link": {
                                    "text": {"__template__": "${ link.text }"},
                                    "url": {"__template__": "${ link.url }"}
                                }
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Videos" in output
    assert "Introduction" in output
    assert "Setup Guide" in output
    assert 'href="intro.mp4"' in output or "href='intro.mp4'" in output
    assert 'href="setup.mp4"' in output or "href='setup.mp4'" in output


def test_schedule_element_renders_artifact_links_resource(tmpsite, theme):
    """Test rendering artifact links resource type when all artifacts exist."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {"number": 1, "date": "2024-01-08"},
                            "artifacts": {
                                "slides.pdf": {
                                    "path": "/lectures/lecture01/slides.pdf",
                                },
                                "slides.pptx": {
                                    "path": "/lectures/lecture01/slides.pptx",
                                },
                            },
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture ${ publication.metadata.number }",
                        "resources": [
                            {
                                "type": "artifact_links",
                                "title": "Slides",
                                "links": [
                                    {"text": "pdf", "artifact": "slides.pdf"},
                                    {"text": "pptx", "artifact": "slides.pptx"}
                                ]
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Slides" in output
    assert "pdf" in output
    assert "pptx" in output
    assert "/lectures/lecture01/slides.pdf" in output
    assert "/lectures/lecture01/slides.pptx" in output


def test_schedule_element_artifact_links_only_shows_existing_artifacts(tmpsite, theme):
    """Test that artifact links only shows links for artifacts that exist."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {"number": 1, "date": "2024-01-08"},
                            "artifacts": {
                                "slides.pdf": {
                                    "path": "/lectures/lecture01/slides.pdf",
                                },
                                "slides.pptx": {
                                    "path": "/lectures/lecture01/slides.pptx",
                                },
                                # slides.odp does NOT exist
                            },
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture ${ publication.metadata.number }",
                        "resources": [
                            {
                                "type": "artifact_links",
                                "title": "Slides",
                                "links": [
                                    {"text": "pdf", "artifact": "slides.pdf"},
                                    {"text": "pptx", "artifact": "slides.pptx"},
                                    {"text": "odp", "artifact": "slides.odp"}
                                ]
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    # Title should appear since some artifacts exist
    assert "Slides" in output
    # Buttons for existing artifacts should appear
    assert "pdf" in output
    assert "pptx" in output
    assert "/lectures/lecture01/slides.pdf" in output
    assert "/lectures/lecture01/slides.pptx" in output
    # Button for non-existent artifact should NOT appear
    assert "odp" not in output.lower()


def test_schedule_element_html_resource_does_not_render_when_whitespace_only(
    tmpsite, theme
):
    """Test that HTML resource with only whitespace does not render."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {"number": 1, "date": "2024-01-08"},
                            "artifacts": {},
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture {{ publication.metadata.number }}",
                        "resources": [
                            {
                                "type": "html",
                                "title": "Whitespace Resource",
                                "html": "   \\n\\t  "
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then - title should not appear since content is only whitespace
    output = tmpsite.get_output("index.html")
    assert "Whitespace Resource" not in output


def test_schedule_element_markdown_resource_does_not_render_when_whitespace_only(
    tmpsite, theme
):
    """Test that Markdown resource with only whitespace does not render."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {"number": 1, "date": "2024-01-08"},
                            "artifacts": {},
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture {{ publication.metadata.number }}",
                        "resources": [
                            {
                                "type": "markdown",
                                "title": "Whitespace Reading",
                                "markdown": "\\n\\n   \\n\\t\\t  "
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then - title should not appear since content is only whitespace
    output = tmpsite.get_output("index.html")
    assert "Whitespace Reading" not in output


def test_schedule_element_metadata_links_resource_does_not_render_when_no_links(
    tmpsite, theme
):
    """Test that metadata links resource does not render when there are no links."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {
                                "number": 1,
                                "date": "2024-01-08",
                                "videos": [],  # Empty list
                            },
                            "artifacts": {},
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture ${ publication.metadata.number }",
                        "resources": [
                            {
                                "type": "metadata_links",
                                "title": "Videos",
                                "metadata_key_for_links": "videos",
                                "for_each_link": {
                                    "text": {"__template__": "${ link.text }"},
                                    "url": {"__template__": "${ link.url }"}
                                }
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then - title should not appear since there are no items
    output = tmpsite.get_output("index.html")
    assert "Videos" not in output


def test_schedule_element_metadata_links_resource_no_render_when_missing_key(
    tmpsite, theme
):
    """
    Test that metadata links resource does not render when metadata key is missing.
    """
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {
                                "number": 1,
                                "date": "2024-01-08",
                                # videos key is missing
                            },
                            "artifacts": {},
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture ${ publication.metadata.number }",
                        "resources": [
                            {
                                "type": "metadata_links",
                                "title": "Videos",
                                "metadata_key_for_links": "videos",
                                "for_each_link": {
                                    "text": {"__template__": "${ link.text }"},
                                    "url": {"__template__": "${ link.url }"}
                                }
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then - title should not appear since metadata key is missing
    output = tmpsite.get_output("index.html")
    assert "Videos" not in output


def test_schedule_element_artifact_links_does_not_render_when_no_artifacts(
    tmpsite, theme
):
    """Test that artifact links does not render when no artifacts."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {"number": 1, "date": "2024-01-08"},
                            "artifacts": {},  # No artifacts
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture ${ publication.metadata.number }",
                        "resources": [
                            {
                                "type": "artifact_links",
                                "title": "Slides",
                                "links": [
                                    {"text": "pdf", "artifact": "slides.pdf"},
                                    {"text": "pptx", "artifact": "slides.pptx"}
                                ]
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then - title should not appear since there are no artifacts
    output = tmpsite.get_output("index.html")
    assert "Slides" not in output


def test_schedule_element_resource_with_icon(tmpsite, theme):
    """Test that resources can display Lucide icons."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "lecture01": {
                            "metadata": {"number": 1, "date": "2024-01-08"},
                            "artifacts": {},
                        }
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": {
                        "start_displaying_on": "${ publication.metadata.date }",
                        "title": "Lecture {{ publication.metadata.number }}",
                        "resources": [
                            {
                                "type": "html",
                                "title": "Slides",
                                "html": "<p>Lecture content</p>",
                                "icon": "file-text"
                            }
                        ]
                    }}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Slides" in output
    assert 'data-lucide="file-text"' in output


def test_schedule_element_renders_extra_primary_listings(tmpsite, theme):
    """Test rendering extra_primary_activities that are not tied to a publication."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {},
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [],
            "secondary_activity_collections": [],
            "extra_primary_activities": {"__template__": [
                {
                    "title": "Exam Review Session",
                    "start_displaying_on": "2024-01-10",
                    "resources": [
                        {
                            "type": "markdown",
                            "title": "Review Materials",
                            "icon": "file-text",
                            "markdown": "Review session on **Wednesday**"
                        }
                    ]
                }
            ]}
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Exam Review Session" in output
    assert "Review Materials" in output
    assert "Review session on" in output
    assert "<strong>Wednesday</strong>" in output or "<b>Wednesday</b>" in output
    assert 'data-lucide="file-text"' in output


def test_schedule_element_renders_extra_secondary_listings(tmpsite, theme):
    """Test rendering extra_secondary_activities (not tied to a publication)."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "lectures": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {},
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [],
            "secondary_activity_collections": [],
            "extra_secondary_activities": {"__template__": [
                {
                    "title": "Office Hours",
                    "start_displaying_on": "2024-01-09",
                    "resources": [
                        {
                            "type": "html",
                            "title": "Location",
                            "icon": "map-pin",
                            "html": "CSE Building Room 101"
                        }
                    ]
                }
            ]}
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Office Hours" in output
    assert "Location" in output
    assert 'data-lucide="map-pin"' in output
    assert "CSE Building Room 101" in output


def render_extra_activity(tmpsite, theme, activity, current_time=None):
    """Render a schedule with one extra secondary activity, given as a template
    string, and return the parsed page."""
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [],
            "secondary_activity_collections": [],
            "extra_secondary_activities": {"__template__": [%s]}
        }) }
        """
        % activity,
    )
    render(tmpsite, theme=theme, current_time=current_time)
    return BeautifulSoup(tmpsite.get_output("index.html"), "html.parser")


def test_schedule_element_renders_a_single_numbered_link_without_a_list(tmpsite, theme):
    # given: a links resource with one link
    activity = """{
        "title": "Lecture 1",
        "start_displaying_on": "2024-01-09",
        "resources": [
            {
                "type": "links",
                "title": "Videos",
                "style": "numbered",
                "links": [{"text": "Introduction", "url": "intro.mp4"}]
            }
        ]
    }"""

    # when
    soup = render_extra_activity(tmpsite, theme, activity)

    # then: the link is there, but not numbered
    assert soup.find("a", href="intro.mp4") is not None
    assert soup.find("ol") is None


def test_schedule_element_renders_several_numbered_links_as_a_list(tmpsite, theme):
    # given
    activity = """{
        "title": "Lecture 1",
        "start_displaying_on": "2024-01-09",
        "resources": [
            {
                "type": "links",
                "title": "Videos",
                "style": "numbered",
                "links": [
                    {"text": "Introduction", "url": "intro.mp4"},
                    {"text": "Setup Guide", "url": "setup.mp4"}
                ]
            }
        ]
    }"""

    # when
    soup = render_extra_activity(tmpsite, theme, activity)

    # then
    ol = soup.find("ol")
    assert ol is not None
    assert len(ol.find_all("li")) == 2


def test_schedule_element_marks_a_deadline_within_a_day_as_due_soon(tmpsite, theme):
    # given: due at 11:59 PM on the 10th, and it is 9 AM on the 10th
    activity = """{
        "title": "Homework 1",
        "start_displaying_on": "2024-01-08",
        "due_datetime": "2024-01-10 23:59:00",
        "resources": []
    }"""

    # when
    soup = render_extra_activity(
        tmpsite, theme, activity, current_time=datetime(2024, 1, 10, 9, 0)
    )

    # then
    due = soup.find(class_="due-soon")
    assert due is not None
    assert "Due Wednesday, Jan. 10 at 11:59 PM" in due.get_text()
    assert soup.find(class_="due-upcoming") is None


def test_schedule_element_marks_a_deadline_days_away_as_upcoming(tmpsite, theme):
    # given: due on the 12th, and it is the 9th
    activity = """{
        "title": "Homework 1",
        "start_displaying_on": "2024-01-08",
        "due_datetime": "2024-01-12 23:59:00",
        "resources": []
    }"""

    # when
    soup = render_extra_activity(
        tmpsite, theme, activity, current_time=datetime(2024, 1, 9, 9, 0)
    )

    # then
    due = soup.find(class_="due-upcoming")
    assert due is not None
    assert "Due Friday, Jan. 12 at 11:59 PM" in due.get_text()
    assert soup.find(class_="due-soon") is None


def test_schedule_element_marks_a_past_deadline_as_past(tmpsite, theme):
    # given: due on the 9th, and it is the 11th
    activity = """{
        "title": "Homework 1",
        "start_displaying_on": "2024-01-08",
        "due_datetime": "2024-01-09 23:59:00",
        "resources": []
    }"""

    # when
    soup = render_extra_activity(
        tmpsite, theme, activity, current_time=datetime(2024, 1, 11, 9, 0)
    )

    # then
    due = soup.find(class_="due-past")
    assert due is not None
    assert "Was due Tuesday, Jan. 9" in due.get_text()


def test_schedule_element_marks_a_deadline_past_once_its_time_has_passed(
    tmpsite, theme
):
    # given: due at 9 AM on the 10th, and it is 3 PM on the 10th
    activity = """{
        "title": "Homework 1",
        "start_displaying_on": "2024-01-08",
        "due_datetime": "2024-01-10 09:00:00",
        "resources": []
    }"""

    # when
    soup = render_extra_activity(
        tmpsite, theme, activity, current_time=datetime(2024, 1, 10, 15, 0)
    )

    # then
    assert soup.find(class_="due-past") is not None
    assert soup.find(class_="due-soon") is None


# templates ============================================================================

_ONE_LECTURE = {
    "collections": {
        "lectures": {
            "publication_schema": {
                "required_artifacts": [],
                "optional_artifacts": None,
                "metadata_schema": None,
                "allow_unspecified_artifacts": True,
                "is_ordered": False,
            },
            "publications": {
                "lecture01": {
                    "metadata": {"number": 1, "date": "2024-01-08"},
                    "artifacts": {},
                }
            },
        }
    }
}


def render_lecture_activity(tmpsite, theme, activity):
    """Render a schedule with one activity per lecture, *activity* given as a
    template string (the value of for_each_publication's template), and return
    the parsed page."""
    tmpsite.write_materials_json(_ONE_LECTURE)
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [
                {
                    "collection": "lectures",
                    "for_each_publication": {"__template__": %s}
                }
            ],
            "secondary_activity_collections": []
        }) }
        """
        % activity,
    )
    render(tmpsite, theme=theme)
    return BeautifulSoup(tmpsite.get_output("index.html"), "html.parser")


def test_schedule_element_renders_a_markdown_template_using_url_for(tmpsite, theme):
    # given: a markdown resource whose template uses the publication and url_for
    activity = """{
        "start_displaying_on": "${ publication.metadata.date }",
        "title": "Lecture ${ publication.metadata.number }",
        "resources": [
            {
                "type": "markdown",
                "title": "Notes",
                "markdown": "[Notes ${ publication.metadata.number }]"
                    ~ "(${ url_for('n.html') })"
            }
        ]
    }"""

    # when
    soup = render_lecture_activity(tmpsite, theme, activity)

    # then
    link = soup.find("a", href="/n.html")
    assert link is not None
    assert link.get_text() == "Notes 1"
    assert "Lecture 1" in soup.get_text()


def test_schedule_element_reports_an_undefined_name_in_a_template_once(tmpsite, theme):
    # given: a typo in a template, found when it is evaluated for a publication
    activity = """{
        "start_displaying_on": "${ publication.metadata.date }",
        "title": "Lecture ${ publication.metadata.numbr }",
        "resources": []
    }"""

    # when
    with pytest.raises(PageError) as excinfo:
        render_lecture_activity(tmpsite, theme, activity)

    # then: the template's keypath is given once, with the publication
    message = str(excinfo.value)
    keypath = "primary_activity_collections.0.for_each_publication.title"
    assert message.count(keypath) == 1
    assert f"{keypath}." not in message
    assert 'Did you mean "number"?' in message
    assert '(for publication "lecture01")' in message


def test_schedule_element_rejects_an_announcement_template(tmpsite, theme):
    # given: an announcement written as a template, which it can't be
    tmpsite.write_materials_json(_ONE_LECTURE)
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [],
            "secondary_activity_collections": [],
            "announcements": [{"week": 1, "content": {"__template__": "Hi"}}]
        }) }
        """,
    )

    # when
    with pytest.raises(PageError) as excinfo:
        render(tmpsite, theme=theme, current_time=datetime(2024, 1, 9))

    # then
    message = str(excinfo.value)
    assert "announcements.0.content: This value is not a template" in message


def test_schedule_element_shows_a_dollar_brace_in_an_announcement_literally(
    tmpsite, theme
):
    # given: an announcement that is "${ nobody }" once evaluated
    tmpsite.write_materials_json(_ONE_LECTURE)
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [],
            "secondary_activity_collections": [],
            "announcements": [{"week": 1, "content": CONTENT}]
        }) }
        """.replace("CONTENT", "\"Write `${ '${ nobody }' }` in **bold**\""),
    )

    # when
    render(tmpsite, theme=theme, current_time=datetime(2024, 1, 9))

    # then: it is not evaluated a second time, and is still markdown
    week = find_week(tmpsite.get_output("index.html"), 1)
    code = week.find("code")
    assert code is not None
    assert code.get_text() == "${ nobody }"
    bold = week.find("strong")
    assert bold is not None
    assert bold.get_text() == "bold"


def init_project(root: Path, week_order: str | None = None) -> Path:
    """The project `automata init` makes in *root* (its first week starts Mon
    2027-01-04, and it has a week: null "Welcome to ..." announcement), with
    five week topics, and *week_order* if given. Tailwind isn't rebuilt."""
    Automata.init(root)
    config = root / "automata.yaml"
    config.write_text(
        config.read_text().replace(
            '    use: "default"\n    config:\n',
            '    use: "default"\n    config:\n      rebuild_tailwind: false\n',
        )
    )
    schedule = root / "website" / "schedule.yaml"
    text = schedule.read_text().replace(
        "  - Third Topic\n", "  - Third Topic\n  - Fourth Topic\n  - Fifth Topic\n"
    )
    if week_order is not None:
        text = f"week_order: {week_order}\n" + text
    schedule.write_text(text)
    return root


def render_home_page(root: Path, current_time: datetime) -> str:
    """The project's home page (with the schedule), rendered at *current_time*."""
    project = Automata(root)
    exported = project.export_materials(project.build_materials(project.discover()))
    project.render_website(exported, current_time=current_time)
    return (root / "_build" / "index.html").read_text()


def test_chronological_schedule_has_no_past_weeks_divider_between_past_weeks(tmp_path):
    # given a chronological schedule of five weeks, during week 3
    root = init_project(tmp_path / "project", week_order="chronological")

    # when the home page is rendered
    html = render_home_page(root, datetime(2027, 1, 20, 12))

    # then weeks 1, 2 and 3 come one after another, with no divider among them
    sequence = [
        m.group(1) or f"week {m.group(2)}"
        for m in re.finditer(
            r"<i>(past weeks|future weeks)</i>|id=\"week-(\d+)\"", html
        )
    ]
    assert "week 1" in sequence
    start = sequence.index("week 1")
    assert sequence[start : start + 3] == ["week 1", "week 2", "week 3"]


def test_a_null_week_announcement_is_shown_before_the_term_starts(tmp_path):
    # given the project automata init makes, whose first week starts 2027-01-04
    # and whose schedule has a week: null "Welcome to ..." announcement
    root = init_project(tmp_path / "project")

    # when the home page is rendered a week before the term starts
    html = render_home_page(root, datetime(2026, 12, 28, 12))

    # then the announcement is shown
    assert "Welcome to" in html


# weeks with no primary activities ----------------------------------------------------


def render_week_without_primary_activities(tmpsite, theme, extra_config=""):
    """Render a three-week schedule on Jan 17, 2024 (in its second week) with one
    secondary activity in each week, and one primary activity, in the third week, that
    is not displayed yet. Return the page."""
    secondary = ",".join(
        """{
            "title": "Homework %d",
            "start_displaying_on": "2024-01-08",
            "week_range_start": "%s",
            "resources": []
        }"""
        % (i + 1, date)
        for i, date in enumerate(["2024-01-09", "2024-01-16", "2024-01-23"])
    )
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction", "Graphs", "Trees"],
            "primary_activity_collections": [],
            "secondary_activity_collections": [],
            "extra_primary_activities": {"__template__": [
                {"title": "Lecture 5", "start_displaying_on": "2024-01-21",
                 "week_range_start": "2024-01-22", "resources": []}
            ]},
            "extra_secondary_activities": {"__template__": [%s]},
            %s
        }) }
        """
        % (secondary, extra_config),
    )
    render(tmpsite, theme=theme, current_time=datetime(2024, 1, 17, 12))
    return tmpsite.get_output("index.html")


def no_primary_activities_column(html: str, week: int) -> Tag | None:
    return find_week(html, week).find(class_="no-primary-activities")


def test_schedule_week_without_primary_activities_says_so(tmpsite, theme):
    # when
    html = render_week_without_primary_activities(tmpsite, theme)

    # then: the column stays on the left, saying so
    for week in (1, 2):
        column = no_primary_activities_column(html, week)
        assert column is not None
        assert "No lectures this week :(" in column.get_text()


def test_schedule_week_with_primary_activities_to_come_says_so(tmpsite, theme):
    # when
    html = render_week_without_primary_activities(tmpsite, theme)

    # then
    assert "Lecture 5" not in html
    column = no_primary_activities_column(html, 3)
    assert column is not None
    assert "Lectures not yet posted..." in column.get_text()


def test_schedule_week_without_primary_activities_message_is_configurable(
    tmpsite, theme
):
    # when
    html = render_week_without_primary_activities(
        tmpsite,
        theme,
        """
        "no_primary_activities_message": "Nothing to see here.",
        "primary_activities_not_yet_displayed_message": "Coming soon.",
        "no_primary_activities_messages": [
            {"week": 2, "message": "No lectures: *Thanksgiving*"}
        ],
        """,
    )

    # then
    assert "Nothing to see here." in no_primary_activities_column(html, 1).get_text()
    assert "Coming soon." in no_primary_activities_column(html, 3).get_text()
    column = no_primary_activities_column(html, 2)
    assert "No lectures: Thanksgiving" in column.get_text()
    assert column.find("em") is not None


def test_schedule_week_without_primary_activities_message_can_be_hidden(tmpsite, theme):
    # when
    html = render_week_without_primary_activities(
        tmpsite, theme, '"no_primary_activities_message": None,'
    )

    # then: the column stays, empty
    column = no_primary_activities_column(html, 1)
    assert column is not None
    assert column.get_text().strip() == ""


def test_schedule_week_with_primary_activities_has_no_message(tmpsite, theme):
    # given
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Introduction"],
            "primary_activity_collections": [],
            "secondary_activity_collections": [],
            "extra_primary_activities": {"__template__": [
                {"title": "Lecture 1", "start_displaying_on": "2024-01-08",
                 "resources": []}
            ]}
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme, current_time=datetime(2024, 1, 9, 12))

    # then
    html = tmpsite.get_output("index.html")
    assert "Lecture 1" in html
    assert find_week(html, 1).find(class_="no-primary-activities") is None
    assert "No lectures this week" not in html


def test_a_schedule_passed_from_a_page_with_an_unknown_week_order_is_an_error(
    tmpsite, theme
):
    tmpsite.write_materials_json({"collections": {}})
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.schedule({
            "week_topics": ["Intro"],
            "primary_activity_collections": [],
            "secondary_activity_collections": [],
            "week_order": "newest_first"
        }) }
        """,
    )

    with pytest.raises(PageError) as excinfo:
        render(tmpsite, theme=theme)

    assert str(excinfo.value).endswith(
        "the configuration passed to elements.schedule: week_order: Expected "
        '"this_week_first" or "chronological", but got "newest_first".'
    )
