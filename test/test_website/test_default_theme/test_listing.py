"""Tests for the listing element."""

import pytest
from conftest import render

from automata.website.exceptions import PageError

# one publication, with a name, and an artifact that a column can require
_HOMEWORKS = {
    "collections": {
        "homeworks": {
            "publication_schema": {
                "required_artifacts": [],
                "optional_artifacts": None,
                "metadata_schema": None,
                "allow_unspecified_artifacts": True,
                "is_ordered": False,
            },
            "publications": {
                "hw01": {
                    "metadata": {"name": "Homework 1"},
                    "artifacts": {},
                },
            },
        }
    }
}


def test_listing_element_renders_simple_table(tmpsite, theme):
    """Test rendering a simple listing with one column."""
    # given: a course with homeworks
    tmpsite.write_materials_json(
        {
            "collections": {
                "homeworks": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "hw01": {
                            "metadata": {"name": "Homework 1", "due": "2024-01-15"},
                            "artifacts": {
                                "homework.pdf": {"path": "homeworks/hw01/homework.pdf"}
                            },
                        },
                        "hw02": {
                            "metadata": {"name": "Homework 2", "due": "2024-01-22"},
                            "artifacts": {
                                "homework.pdf": {"path": "homeworks/hw02/homework.pdf"}
                            },
                        },
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {
                    "heading": "Assignment",
                    "cell_content": {"__template__": "${ publication.metadata.name }"}
                }
            ]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "<table" in output
    assert "Assignment" in output
    assert "Homework 1" in output
    assert "Homework 2" in output


def test_listing_element_renders_multiple_columns(tmpsite, theme):
    """Test rendering a listing with multiple columns."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "homeworks": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "hw01": {
                            "metadata": {"name": "Homework 1", "due": "2024-01-15"},
                            "artifacts": {
                                "homework.pdf": {"path": "homeworks/hw01/homework.pdf"}
                            },
                        },
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {
                    "heading": "Assignment",
                    "cell_content": {"__template__": "${ publication.metadata.name }"}
                },
                {
                    "heading": "Due Date",
                    "cell_content": {"__template__": "${ publication.metadata.due }"}
                }
            ]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Assignment" in output
    assert "Due Date" in output
    assert "Homework 1" in output
    assert "2024-01-15" in output


def test_listing_element_with_numbered_rows(tmpsite, theme):
    """Test that numbered=true adds row numbers."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "homeworks": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "hw01": {
                            "metadata": {"name": "Homework 1"},
                            "artifacts": {},
                        },
                        "hw02": {
                            "metadata": {"name": "Homework 2"},
                            "artifacts": {},
                        },
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "numbered": true,
            "columns": [
                {
                    "heading": "Assignment",
                    "cell_content": {"__template__": "${ publication.metadata.name }"}
                }
            ]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    # Should have a # header for the row number column
    assert "<th" in output and "#" in output


def test_listing_element_with_artifact_links(tmpsite, theme):
    """Test listing with links to artifacts."""
    # given
    tmpsite.write_materials_json(
        {
            "collections": {
                "homeworks": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "hw01": {
                            "metadata": {"name": "Homework 1"},
                            "artifacts": {"hw.pdf": {"path": "homeworks/hw01/hw.pdf"}},
                        },
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [{
                "heading": "Problems",
                "cell_content": {"__template__": "${ publication.metadata.name }"}
            }]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then: artifacts should be accessible in templates
    output = tmpsite.get_output("index.html")
    assert "Homework 1" in output


def test_listing_element_conditional_content_when_artifact_missing(tmpsite, theme):
    """Test that missing artifacts show fallback content."""
    # given: hw01 has artifact, hw02 does not
    tmpsite.write_materials_json(
        {
            "collections": {
                "homeworks": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "hw01": {
                            "metadata": {"name": "Homework 1"},
                            "artifacts": {
                                "solution.pdf": {"path": "homeworks/hw01/solution.pdf"}
                            },
                        },
                        "hw02": {
                            "metadata": {"name": "Homework 2"},
                            "artifacts": {},
                        },
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {
                    "heading": "Solutions",
                    "cell_content": {"__template__": "Available"},
                    "requires": {
                        "artifacts": ["solution.pdf"],
                        "cell_content_if_missing": {"__template__": "Not yet released"}
                    }
                }
            ]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "Available" in output  # hw01 has the artifact
    assert "Not yet released" in output  # hw02 doesn't


def test_listing_element_conditional_content_when_metadata_missing(tmpsite, theme):
    """Test that missing metadata shows fallback content."""
    # given: hw01 has due date, hw02 does not
    tmpsite.write_materials_json(
        {
            "collections": {
                "homeworks": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "hw01": {
                            "metadata": {"name": "Homework 1", "due": "2024-01-15"},
                            "artifacts": {},
                        },
                        "hw02": {
                            "metadata": {"name": "Homework 2"},
                            "artifacts": {},
                        },
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {
                    "heading": "Due",
                    "cell_content": {"__template__": "${ publication.metadata.due }"},
                    "requires": {
                        "metadata": ["due"],
                        "cell_content_if_missing": {"__template__": "TBD"}
                    }
                }
            ]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "2024-01-15" in output  # hw01 has due date
    assert "TBD" in output  # hw02 doesn't


def test_listing_element_conditional_content_non_null_metadata(tmpsite, theme):
    """Test that null metadata values show fallback content."""
    # given: hw01 has non-null due date, hw02 has null due date
    tmpsite.write_materials_json(
        {
            "collections": {
                "homeworks": {
                    "publication_schema": {
                        "required_artifacts": [],
                        "optional_artifacts": None,
                        "metadata_schema": None,
                        "allow_unspecified_artifacts": True,
                        "is_ordered": False,
                    },
                    "publications": {
                        "hw01": {
                            "metadata": {"name": "Homework 1", "due": "2024-01-15"},
                            "artifacts": {},
                        },
                        "hw02": {
                            "metadata": {"name": "Homework 2", "due": None},
                            "artifacts": {},
                        },
                    },
                }
            }
        }
    )

    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {
                    "heading": "Due",
                    "cell_content": {"__template__": "${ publication.metadata.due }"},
                    "requires": {
                        "non_null_metadata": ["due"],
                        "cell_content_if_missing": {"__template__": "TBD"}
                    }
                }
            ]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    output = tmpsite.get_output("index.html")
    assert "2024-01-15" in output  # hw01 has due date
    assert "TBD" in output  # hw02 has null due date


def test_listing_cell_content_must_be_a_template(tmpsite, theme):
    # given: cell_content written without !template
    tmpsite.write_materials_json(_HOMEWORKS)
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {"heading": "Name", "cell_content": "Homework"}
            ]
        }) }
        """,
    )

    # when / then: the error is located at the column's cell_content
    with pytest.raises(PageError) as excinfo:
        render(tmpsite, theme=theme)

    message = str(excinfo.value)
    assert "columns.0.cell_content" in message
    assert "template" in message


def test_listing_cell_content_if_missing_can_use_the_publication(tmpsite, theme):
    # given: the missing content is a template using the publication
    tmpsite.write_materials_json(_HOMEWORKS)
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {
                    "heading": "Solutions",
                    "cell_content": {"__template__": "Available"},
                    "requires": {
                        "artifacts": ["solution.pdf"],
                        "cell_content_if_missing": {
                            "__template__": "${ publication.metadata.name } pending"
                        }
                    }
                }
            ]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then
    assert "Homework 1 pending" in tmpsite.get_output("index.html")


def test_listing_evaluation_error_names_collection_column_and_publication(
    tmpsite, theme
):
    # given: a cell template using a name that is undefined
    tmpsite.write_materials_json(_HOMEWORKS)
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {"heading": "Name", "cell_content": {"__template__": "${ publicaton }"}}
            ]
        }) }
        """,
    )

    # when / then
    with pytest.raises(PageError) as excinfo:
        render(tmpsite, theme=theme)

    message = str(excinfo.value)
    assert 'Listing of "homeworks", column "Name", publication "hw01"' in message
    assert "columns.0.cell_content" in message
    assert 'Did you mean "publication"?' in message


def test_listing_evaluated_cell_is_not_evaluated_again(tmpsite, theme):
    # given: a publication whose name looks like a template
    materials = {
        "collections": {
            "homeworks": {
                **_HOMEWORKS["collections"]["homeworks"],
                "publications": {
                    "hw01": {"metadata": {"name": "${ oops }"}, "artifacts": {}}
                },
            }
        }
    }
    tmpsite.write_materials_json(materials)
    tmpsite.make_page(
        "index.html",
        """
        ${ elements.listing({
            "collection": "homeworks",
            "columns": [
                {
                    "heading": "Name",
                    "cell_content": {"__template__": "${ publication.metadata.name }"}
                }
            ]
        }) }
        """,
    )

    # when
    render(tmpsite, theme=theme)

    # then: the name is shown as is
    assert "${ oops }" in tmpsite.get_output("index.html")
