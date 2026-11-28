"""Tests for the schedule element functionality.

These tests focus on the internal logic and functionality of the Schedule element,
testing it directly rather than through the full render() pipeline. Hand-built
configurations are first resolved against SCHEDULE_SCHEMA, as the element does:
a !template is a Template only once the configuration is resolved.

An activity collection's for_each_publication is one template (the helpers wrap
it), and so is each list of extra activities; inside them, only for_each_link's
text and url are templates of their own.
"""

import datetime

import jinja2
import pytest
import smartconfig.exceptions
import smartconfig.types

import automata.materials
import automata.website
from automata.builtin.elements import Schedule
from automata.builtin.elements._schedule import SCHEDULE_SCHEMA
from automata.util.resolution import TemplateError, format_keypath, resolve
from automata.website import RenderContext

# Fixtures ===========================================================================


@pytest.fixture
def render_context():
    """Create a minimal RenderContext for testing."""
    # Create empty materials universe
    materials = automata.materials.Universe(collections={})

    # Simple url_for function
    def url_for(path):
        return f"/{path}"

    return RenderContext(
        materials=materials,
        url_for=url_for,
        current_time=datetime.datetime(2024, 1, 15, 12, 0, 0),
        course={"first_week_start": datetime.date(2024, 1, 8)},
    )


@pytest.fixture
def jinja_env():
    """Create a minimal Jinja2 environment for testing."""
    return jinja2.Environment(loader=jinja2.DictLoader({}))


@pytest.fixture
def schedule_element(jinja_env, render_context):
    """Create a Schedule element instance for testing."""
    return Schedule(jinja_env, render_context)


# helpers ==============================================================================


def _weekly_config(**overrides):
    config = {
        "week_topics": ["One", "Two", "Three"],
        "primary_activity_collections": [],
        "secondary_activity_collections": [],
        "events": [],
        "announcements": [],
    }
    config.update(overrides)
    return config


def _template(value):
    """*value* as written with !template."""
    return {"__template__": value}


def _lectures_config(for_each_publication, **overrides):
    """A schedule whose primary activities are one per lecture, with
    *for_each_publication* written as a template."""
    return _weekly_config(
        primary_activity_collections=[
            {
                "collection": "lectures",
                "for_each_publication": _template(for_each_publication),
            }
        ],
        **overrides,
    )


def _for_each_publication(config):
    """The value of *config*'s lectures' for_each_publication, as written."""
    return config["primary_activity_collections"][0]["for_each_publication"][
        "__template__"
    ]


def _lectures(**metadata_by_key):
    """A universe with a "lectures" collection, one publication per keyword."""
    return automata.materials.Universe(
        collections={
            "lectures": automata.materials.Collection(
                publication_schema=None,
                publications={
                    key: automata.materials.Publication(metadata=metadata, artifacts={})
                    for key, metadata in metadata_by_key.items()
                },
            )
        }
    )


def _template_vars(schedule_element, config):
    """The element's template variables for *config*, resolved first."""
    return schedule_element.template_vars(resolve(config, SCHEDULE_SCHEMA))


def _primary_activities(tvars):
    """All primary activities, whatever their week, in the order of the weeks."""
    return [
        activity
        for activities in tvars["primary_activities"].values()
        for activity in activities
    ]


def _resolution_error(config):
    """The error resolving *config* against the schedule's schema."""
    with pytest.raises(smartconfig.exceptions.ResolutionError) as excinfo:
        resolve(config, SCHEDULE_SCHEMA)
    return excinfo.value


# validation when the configuration is resolved ========================================

# these need no publications: the whole structure is checked when the configuration
# is resolved, before any publication is looked at


def _lecture_with_resource(resource):
    return _lectures_config(
        {
            "start_displaying_on": "${ publication.metadata.date }",
            "title": "Lecture",
            "resources": [resource],
        }
    )


def test_a_resource_without_a_type_is_an_error_when_resolved():
    error = _resolution_error(_lecture_with_resource({"html": "<p>Content</p>"}))

    assert "Resource config missing required 'type' field" in error.reason
    assert format_keypath(error.keypath) == (
        "primary_activity_collections.0.for_each_publication.resources.0"
    )


def test_an_unknown_resource_type_is_an_error_when_resolved():
    error = _resolution_error(
        _lecture_with_resource({"type": "invalid_type", "content": "Some content"})
    )

    assert "Unsupported resource type: invalid_type" in error.reason


def test_an_activity_without_a_title_is_an_error_when_resolved():
    config = _lectures_config(
        {"start_displaying_on": datetime.date(2024, 1, 8), "resources": []}
    )

    error = _resolution_error(config)

    assert "title" in str(error)


def test_an_unknown_key_in_a_resource_is_an_error_when_resolved():
    error = _resolution_error(
        _lecture_with_resource({"type": "html", "html": "<p>x</p>", "colour": "red"})
    )

    assert "colour" in str(error)


@pytest.mark.parametrize(
    "resource",
    [
        {"type": "html", "title": "Materials"},  # no html
        {"type": "markdown", "title": "Reading"},  # no markdown
        {"type": "metadata_links", "title": "Videos"},  # no key or for_each_link
        {"type": "artifact_links", "title": "Slides"},  # no links
        {"type": "artifact_links", "links": [{"text": "pdf"}]},  # no artifact
    ],
)
def test_resources_missing_required_keys_are_errors_when_resolved(resource):
    _resolution_error(_lecture_with_resource(resource))


def test_a_for_each_link_text_must_be_a_template():
    error = _resolution_error(
        _lecture_with_resource(
            {
                "type": "metadata_links",
                "metadata_key_for_links": "videos",
                "for_each_link": {
                    "text": "Video",
                    "url": {"__template__": "${ link.url }"},
                },
            }
        )
    )

    assert isinstance(error, smartconfig.exceptions.TemplateRequiredError)
    assert format_keypath(error.keypath) == (
        "primary_activity_collections.0.for_each_publication.resources.0."
        "for_each_link.text"
    )


def test_an_icon_cannot_be_a_template():
    error = _resolution_error(
        _lecture_with_resource(
            {"type": "html", "html": "<p>x</p>", "icon": {"__template__": "book"}}
        )
    )

    assert isinstance(error, smartconfig.exceptions.UnexpectedTemplateError)
    assert format_keypath(error.keypath).endswith("resources.0.icon")


def test_a_template_on_a_field_inside_the_block_is_an_error_when_resolved():
    # given: a !template on the title, inside for_each_publication's template
    config = _lectures_config(
        {
            "start_displaying_on": "2024-01-08",
            "title": _template("Lecture ${ publication.metadata.number }"),
            "resources": [],
        }
    )

    error = _resolution_error(config)

    # then: the error names the template it is in
    assert isinstance(error, smartconfig.exceptions.UnexpectedTemplateError)
    assert format_keypath(error.keypath) == (
        "primary_activity_collections.0.for_each_publication.title"
    )
    assert error.enclosing == (
        "primary_activity_collections",
        "0",
        "for_each_publication",
    )


def test_for_each_publication_must_be_a_template():
    config = _weekly_config(
        primary_activity_collections=[
            {
                "collection": "lectures",
                "for_each_publication": {
                    "start_displaying_on": "2024-01-08",
                    "title": "Lecture",
                    "resources": [],
                },
            }
        ]
    )

    error = _resolution_error(config)

    assert isinstance(error, smartconfig.exceptions.TemplateRequiredError)
    assert format_keypath(error.keypath) == (
        "primary_activity_collections.0.for_each_publication"
    )


def test_an_unknown_key_in_an_activity_is_an_error_when_resolved():
    error = _resolution_error(
        _lectures_config(
            {
                "start_displaying_on": "2024-01-08",
                "title": "Lecture",
                "resources": [],
                "colour": "red",
            }
        )
    )

    assert format_keypath(error.keypath) == (
        "primary_activity_collections.0.for_each_publication.colour"
    )


@pytest.mark.parametrize(
    "resource",
    [
        {"type": "artifact_links", "title": "Slides", "links": []},
        {
            "type": "metadata_links",
            "metadata_key_for_links": "videos",
            "for_each_link": {
                "text": {"__template__": "${ link.text }"},
                "url": {"__template__": "${ link.url }"},
            },
        },
    ],
)
def test_extra_activities_cannot_use_publication_resources(resource):
    config = _weekly_config(
        extra_primary_activities=_template(
            [
                {
                    "title": "Review session",
                    "start_displaying_on": "2024-01-10",
                    "resources": [resource],
                }
            ]
        )
    )

    error = _resolution_error(config)

    assert format_keypath(error.keypath) == (
        "extra_primary_activities.0.resources.0.type"
    )
    assert resource["type"] in error.reason


def test_extra_activities_must_be_a_template():
    config = _weekly_config(
        extra_primary_activities=[
            {
                "title": "Review session",
                "start_displaying_on": "2024-01-10",
                "resources": [],
            }
        ]
    )

    error = _resolution_error(config)

    assert isinstance(error, smartconfig.exceptions.TemplateRequiredError)
    assert format_keypath(error.keypath) == "extra_primary_activities"


def test_extra_activity_errors_give_the_activity_index():
    good = {
        "title": "Review session",
        "start_displaying_on": "2024-01-10",
        "resources": [],
    }
    # an extra activity without a title
    bad = {"start_displaying_on": "2024-01-10", "resources": []}

    error = _resolution_error(
        _weekly_config(extra_secondary_activities=_template([good, bad]))
    )

    assert format_keypath(error.keypath) == "extra_secondary_activities.1.title"


def test_the_schema_checks_the_whole_configuration_without_publications(
    schedule_element,
):
    # given: a for_each_link written without !template, and no publications
    schedule_element.context.materials = _lectures()
    config = _lecture_with_resource(
        {
            "type": "metadata_links",
            "metadata_key_for_links": "videos",
            "for_each_link": {"text": "Video", "url": "v.mp4"},
        }
    )

    # when / then
    with pytest.raises(smartconfig.exceptions.TemplateRequiredError):
        schedule_element.render(resolve(config, SCHEDULE_SCHEMA))


# dates ================================================================================


def test_dates_are_converted_from_templates_per_publication(schedule_element):
    schedule_element.context.materials = _lectures(
        lecture01={"date": "2024-01-10", "due": "2024-01-12 23:59:00"},
        lecture02={"date": "2024-01-17", "due": "2024-01-19 23:59:00"},
    )
    config = _lectures_config(
        {
            "title": "Lecture",
            "start_displaying_on": "2 days before ${ publication.metadata.date }",
            "week_range_start": "${ publication.metadata.date }",
            "week_range_end": "1 week after ${ publication.metadata.date }",
            "due_datetime": "${ publication.metadata.due }",
            "resources": [],
        }
    )

    activities = _primary_activities(_template_vars(schedule_element, config))

    by_start = sorted(activities, key=lambda a: a.start_displaying_on)
    assert [a.start_displaying_on for a in by_start] == [
        datetime.date(2024, 1, 8),
        datetime.date(2024, 1, 15),
    ]
    assert [a.week_range_start for a in by_start] == [
        datetime.date(2024, 1, 10),
        datetime.date(2024, 1, 17),
    ]
    assert [a.week_range_end for a in by_start] == [
        datetime.date(2024, 1, 17),
        datetime.date(2024, 1, 24),
    ]
    assert [a.due_datetime for a in by_start] == [
        datetime.datetime(2024, 1, 12, 23, 59),
        datetime.datetime(2024, 1, 19, 23, 59),
    ]


def test_for_each_publication_is_a_template_when_resolved():
    config = _lectures_config(
        {"title": "Lecture", "start_displaying_on": "2024-01-08", "resources": []}
    )

    resolved = resolve(config, SCHEDULE_SCHEMA)

    activity = resolved["primary_activity_collections"][0]["for_each_publication"]
    assert isinstance(activity, smartconfig.types.Template)
    assert activity.keypath == (
        "primary_activity_collections",
        "0",
        "for_each_publication",
    )


def test_a_constant_date_is_converted_for_every_publication(schedule_element):
    schedule_element.context.materials = _lectures(lecture01={}, lecture02={})
    config = _lectures_config(
        {"title": "Lecture", "start_displaying_on": "2024-01-08", "resources": []}
    )

    activities = _primary_activities(_template_vars(schedule_element, config))

    assert [a.start_displaying_on for a in activities] == [
        datetime.date(2024, 1, 8),
        datetime.date(2024, 1, 8),
    ]


def test_a_date_that_does_not_convert_is_reported_with_the_publication(
    schedule_element,
):
    # given: a constant that isn't a date, found only when it is evaluated
    schedule_element.context.materials = _lectures(lecture01={})
    config = _lectures_config(
        {"title": "Lecture", "start_displaying_on": "not a date", "resources": []}
    )

    with pytest.raises(TemplateError) as excinfo:
        _template_vars(schedule_element, config)

    assert format_keypath(excinfo.value.keypath) == (
        "primary_activity_collections.0.for_each_publication.start_displaying_on"
    )
    assert excinfo.value.reason.startswith('Cannot read "not a date" as a date')
    assert excinfo.value.reason.endswith('(for publication "lecture01")')


def test_omitted_optional_dates_are_none(schedule_element):
    schedule_element.context.materials = _lectures(lecture01={})
    config = _lectures_config(
        {"title": "Lecture", "start_displaying_on": "2024-01-08", "resources": []}
    )

    [activity] = _primary_activities(_template_vars(schedule_element, config))

    assert activity.week_range_start is None
    assert activity.week_range_end is None
    assert activity.due_datetime is None


# activity placement logic =============================================================


def test_activities_placed_in_correct_week(schedule_element):
    """Test that activities are placed in the correct week based on display date."""
    schedule_element.context.materials = _lectures(
        lecture01={"number": 1, "date": datetime.date(2024, 1, 8)},  # week 1
        lecture02={"number": 2, "date": datetime.date(2024, 1, 17)},  # week 2
    )
    schedule_element.context.current_time = datetime.datetime(2024, 1, 20, 12, 0, 0)
    config = _lectures_config(
        {
            "start_displaying_on": "${ publication.metadata.date }",
            "title": "Lecture",
            "resources": [],
        }
    )

    tvars = _template_vars(schedule_element, config)

    # Lecture 1 (Jan 8) should be in week 1, Lecture 2 (Jan 17) should be in week 2
    assert len(tvars["primary_activities"][1]) == 1
    assert len(tvars["primary_activities"][2]) == 1


def test_activities_outside_week_range_placed_in_none_week(schedule_element):
    """Test that activities with dates outside all weeks are placed under None."""
    schedule_element.context.materials = _lectures(
        lecture01={"number": 1, "date": datetime.date(2024, 2, 20)}  # after week 3
    )
    schedule_element.context.current_time = datetime.datetime(2024, 2, 25, 12, 0, 0)
    config = _lectures_config(
        {
            "start_displaying_on": "${ publication.metadata.date }",
            "title": "Lecture",
            "resources": [],
        }
    )

    tvars = _template_vars(schedule_element, config)

    assert len(tvars["primary_activities"][None]) == 1
    assert len(tvars["primary_activities"][1]) == 0


# titles ===============================================================================


def test_a_plain_title_is_the_same_for_every_publication(schedule_element):
    schedule_element.context.materials = _lectures(
        lab01={"number": 1}, lab02={"number": 2}
    )
    config = _lectures_config(
        {"title": "Lab", "start_displaying_on": "2024-01-08", "resources": []}
    )

    activities = _primary_activities(_template_vars(schedule_element, config))

    assert [a.title for a in activities] == ["Lab", "Lab"]


def test_a_template_title_is_evaluated_per_publication(schedule_element):
    schedule_element.context.materials = _lectures(
        lab01={"number": 1}, lab02={"number": 2}
    )
    config = _lectures_config(
        {
            "title": "Lab ${ publication.metadata.number }",
            "start_displaying_on": "2024-01-08",
            "resources": [],
        }
    )

    activities = _primary_activities(_template_vars(schedule_element, config))

    assert sorted(a.title for a in activities) == ["Lab 1", "Lab 2"]


# resources ============================================================================


def test_a_markdown_template_can_use_url_for(schedule_element):
    schedule_element.context.materials = _lectures(lecture01={"number": 1})
    config = _lecture_with_resource(
        {
            "type": "markdown",
            "markdown": "[Notes ${ publication.metadata.number }]"
            "(${ url_for('notes.html') })",
        }
    )
    _for_each_publication(config)["start_displaying_on"] = "2024-01-08"

    [activity] = _primary_activities(_template_vars(schedule_element, config))

    assert activity.resources[0]["markdown"] == "[Notes 1](/notes.html)"


def test_links_text_and_url_can_be_templates(schedule_element):
    schedule_element.context.materials = _lectures(lecture01={"number": 1})
    config = _lecture_with_resource(
        {
            "type": "links",
            "title": "Lecture ${ publication.metadata.number }",
            "links": [
                {
                    "text": "Code ${ publication.metadata.number }",
                    "url": "https://example.com",
                }
            ],
        }
    )
    _for_each_publication(config)["start_displaying_on"] = "2024-01-08"

    [activity] = _primary_activities(_template_vars(schedule_element, config))

    resource = activity.resources[0]
    assert resource["title"] == "Lecture 1"
    assert resource["links"] == [{"text": "Code 1", "url": "https://example.com"}]


def test_metadata_links_resources_are_expanded(schedule_element):
    """Test that metadata_links resources are expanded correctly via template_vars."""
    schedule_element.context.materials = _lectures(
        lecture01={
            "number": 1,
            "date": "2024-01-08",
            "videos": [
                {"text": "Introduction", "url": "intro.mp4"},
                {"text": "Setup Guide", "url": "setup.mp4"},
            ],
        }
    )
    config = _lectures_config(
        {
            "start_displaying_on": datetime.date(2024, 1, 8),
            "title": "Lecture",
            "resources": [
                {
                    "type": "metadata_links",
                    "title": "Videos",
                    "icon": "video",
                    "style": "buttons",
                    "metadata_key_for_links": "videos",
                    "for_each_link": {
                        "text": {"__template__": "${ link.text }"},
                        "url": {"__template__": "${ link.url }"},
                    },
                }
            ],
        }
    )

    tvars = _template_vars(schedule_element, config)

    # the metadata_links resource was converted to links
    activity = tvars["primary_activities"][1][0]
    assert activity.resources == [
        {
            "type": "links",
            "title": "Videos",
            "icon": "video",
            "style": "buttons",
            "links": [
                {"text": "Introduction", "url": "intro.mp4"},
                {"text": "Setup Guide", "url": "setup.mp4"},
            ],
        }
    ]


def test_metadata_links_with_missing_metadata_key(schedule_element):
    """Test that metadata_links returns empty list when metadata key is missing."""
    schedule_element.context.materials = _lectures(
        lecture01={"number": 1, "date": "2024-01-08"}
    )
    config = _lectures_config(
        {
            "start_displaying_on": datetime.date(2024, 1, 8),
            "title": "Lecture",
            "resources": [
                {
                    "type": "metadata_links",
                    "title": "Videos",
                    "metadata_key_for_links": "videos",
                    "for_each_link": {
                        "text": {"__template__": "${ link.text }"},
                        "url": {"__template__": "${ link.url }"},
                    },
                }
            ],
        }
    )

    tvars = _template_vars(schedule_element, config)

    resource = tvars["primary_activities"][1][0].resources[0]
    assert resource["type"] == "links"
    assert resource["links"] == []


def _artifact_lectures(artifacts):
    return automata.materials.Universe(
        collections={
            "lectures": automata.materials.Collection(
                publication_schema=None,
                publications={
                    "lecture01": automata.materials.Publication(
                        metadata={"number": 1, "date": "2024-01-08"},
                        artifacts={
                            name: automata.materials.ExportedArtifact(path=path)
                            for name, path in artifacts.items()
                        },
                    )
                },
            )
        }
    )


def test_artifact_links_are_converted_to_links(schedule_element):
    """Test that artifact_links are converted to regular links correctly."""
    schedule_element.context.materials = _artifact_lectures(
        {
            "slides.pdf": "/lectures/lecture01/slides.pdf",
            "slides.pptx": "/lectures/lecture01/slides.pptx",
        }
    )
    config = _lectures_config(
        {
            "start_displaying_on": datetime.date(2024, 1, 8),
            "title": "Lecture",
            "resources": [
                {
                    "type": "artifact_links",
                    "title": "Slides",
                    "icon": "file",
                    "style": "buttons",
                    "links": [
                        {"text": "pdf", "artifact": "slides.pdf"},
                        {"text": "pptx", "artifact": "slides.pptx"},
                    ],
                }
            ],
        }
    )

    tvars = _template_vars(schedule_element, config)

    resource = tvars["primary_activities"][1][0].resources[0]
    assert resource == {
        "type": "links",
        "title": "Slides",
        "icon": "file",
        "style": "buttons",
        "links": [
            {"text": "pdf", "url": "/lectures/lecture01/slides.pdf"},
            {"text": "pptx", "url": "/lectures/lecture01/slides.pptx"},
        ],
    }


def test_artifact_links_filters_nonexistent_artifacts(schedule_element):
    """Test that artifact_links only includes links for existing artifacts."""
    schedule_element.context.materials = _artifact_lectures(
        {"slides.pdf": "/lectures/lecture01/slides.pdf"}
    )
    config = _lectures_config(
        {
            "start_displaying_on": datetime.date(2024, 1, 8),
            "title": "Lecture",
            "resources": [
                {
                    "type": "artifact_links",
                    "title": "Slides",
                    "links": [
                        {"text": "pdf", "artifact": "slides.pdf"},
                        {"text": "pptx", "artifact": "slides.pptx"},
                        {"text": "odp", "artifact": "slides.odp"},
                    ],
                }
            ],
        }
    )

    tvars = _template_vars(schedule_element, config)

    resource = tvars["primary_activities"][1][0].resources[0]
    assert resource["links"] == [
        {"text": "pdf", "url": "/lectures/lecture01/slides.pdf"}
    ]


def test_an_artifact_links_title_can_be_a_template(schedule_element):
    schedule_element.context.materials = _artifact_lectures({})
    config = _lecture_with_resource(
        {
            "type": "artifact_links",
            "title": "Slides ${ publication.metadata.number }",
            "links": [],
        }
    )

    [activity] = _primary_activities(_template_vars(schedule_element, config))

    assert activity.resources[0]["title"] == "Slides 1"


# week order ===========================================================================


def test_chronological_week_order_lists_weeks_from_first_to_last(schedule_element):
    # current time is in week 2, so this_week_first would start with week 2
    schedule_element.context.current_time = datetime.datetime(2024, 1, 17)

    tvars = _template_vars(schedule_element, _weekly_config(week_order="chronological"))

    assert [week.number for week in tvars["weeks"]] == [1, 2, 3]


def test_this_week_first_week_order_starts_with_the_current_week(schedule_element):
    schedule_element.context.current_time = datetime.datetime(2024, 1, 17)

    tvars = _template_vars(
        schedule_element, _weekly_config(week_order="this_week_first")
    )

    assert [week.number for week in tvars["weeks"]][0] == 2


@pytest.mark.parametrize(
    ("week_order", "got"), [("alphabetical", '"alphabetical"'), (3, "3")]
)
def test_unknown_week_order_is_an_error_when_the_config_is_resolved(week_order, got):
    error = _resolution_error(_weekly_config(week_order=week_order))

    assert format_keypath(error.keypath) == "week_order"
    assert error.reason == (
        f'Expected "this_week_first" or "chronological", but got {got}.'
    )


def test_week_order_defaults_to_this_week_first():
    assert resolve(_weekly_config(), SCHEDULE_SCHEMA)["week_order"] == (
        "this_week_first"
    )


# extra activities =====================================================================


def _extra_activity(**overrides):
    activity = {
        "title": "Review session",
        "start_displaying_on": "2024-01-10",
        "resources": [],
    }
    activity.update(overrides)
    return activity


def test_extra_activity_templates_can_use_the_render_context(schedule_element):
    # given: an element, a collection and url_for, all used in the template
    schedule_element.context.elements = {"greeting": lambda: "Hello"}
    schedule_element.context.materials = _lectures(lecture01={})
    config = _weekly_config(
        extra_primary_activities=_template(
            [
                _extra_activity(
                    title="${ elements.greeting() }",
                    resources=[
                        {
                            "type": "html",
                            "html": "${ materials.collections | length } "
                            "collection at ${ url_for('review.html') }",
                        }
                    ],
                )
            ]
        )
    )

    # when
    [activity] = _primary_activities(_template_vars(schedule_element, config))

    # then
    assert activity.title == "Hello"
    assert activity.resources[0]["html"] == "1 collection at /review.html"


def test_extra_activity_templates_cannot_use_the_publication(schedule_element):
    config = _weekly_config(
        extra_primary_activities=_template(
            [_extra_activity(title="${ publication.metadata.x }")]
        )
    )

    with pytest.raises(TemplateError) as excinfo:
        _template_vars(schedule_element, config)

    assert "publication" in excinfo.value.reason
    assert format_keypath(excinfo.value.keypath) == "extra_primary_activities.0.title"


def test_extra_activities_with_constant_values(schedule_element):
    config = _weekly_config(
        extra_secondary_activities=_template(
            [
                _extra_activity(
                    due_datetime="2024-01-12 23:59:00",
                    resources=[{"type": "markdown", "markdown": "Bring **questions**"}],
                )
            ]
        )
    )

    tvars = _template_vars(schedule_element, config)

    [activity] = tvars["secondary_activities"][1]
    assert activity.title == "Review session"
    assert activity.start_displaying_on == datetime.date(2024, 1, 10)
    assert activity.due_datetime == datetime.datetime(2024, 1, 12, 23, 59)
    assert activity.resources[0]["markdown"] == "Bring **questions**"


def test_an_extra_activity_date_that_does_not_convert_is_reported_when_rendered(
    schedule_element,
):
    config = _weekly_config(
        extra_primary_activities=_template(
            [_extra_activity(), _extra_activity(start_displaying_on="not a date")]
        )
    )

    with pytest.raises(TemplateError) as excinfo:
        _template_vars(schedule_element, config)

    assert format_keypath(excinfo.value.keypath) == (
        "extra_primary_activities.1.start_displaying_on"
    )


def test_omitted_extra_activities_are_none(schedule_element):
    config = {
        "week_topics": ["One"],
        "primary_activity_collections": [],
        "secondary_activity_collections": [],
    }

    tvars = _template_vars(schedule_element, config)

    assert _primary_activities(tvars) == []
    assert all(not a for a in tvars["secondary_activities"].values())


# publication errors ===================================================================


def test_publication_errors_give_the_keypath_and_the_publication(schedule_element):
    schedule_element.context.materials = _lectures(
        lecture01={"date": "2024-01-08"}, lecture02={}
    )
    config = _lectures_config(
        {
            "start_displaying_on": "${ publication.metadata.date }",
            "title": "Lecture",
            "resources": [],
        }
    )

    with pytest.raises(TemplateError) as excinfo:
        _template_vars(schedule_element, config)

    assert format_keypath(excinfo.value.keypath) == (
        "primary_activity_collections.0.for_each_publication.start_displaying_on"
    )
    assert excinfo.value.reason.endswith('(for publication "lecture02")')


def test_publication_metadata_typos_suggest_the_key(schedule_element):
    schedule_element.context.materials = _lectures(lecture01={"topic": "Sorting"})
    config = _lectures_config(
        {
            "start_displaying_on": "2024-01-08",
            "title": "${ publication.metadata.topc }",
            "resources": [],
        }
    )

    with pytest.raises(TemplateError) as excinfo:
        _template_vars(schedule_element, config)

    assert excinfo.value.reason == (
        'The dict has no key "topc". Did you mean "topic"? (for publication '
        '"lecture01")'
    )
    assert format_keypath(excinfo.value.keypath) == (
        "primary_activity_collections.0.for_each_publication.title"
    )


def test_an_undefined_name_in_a_template_is_reported_once_by_the_element(
    render_context,
):
    # given: a typo in a template's name, found only when it is evaluated; the
    # element's own template is a stand-in
    jinja_env = jinja2.Environment(
        loader=jinja2.DictLoader({"elements/schedule.html": ""})
    )
    schedule_element = Schedule(jinja_env, render_context)
    schedule_element.context.materials = _lectures(lecture01={"topic": "Sorting"})
    config = _lectures_config(
        {
            "start_displaying_on": "2024-01-08",
            "title": "${ publicaton.metadata.topic }",
            "resources": [],
        }
    )

    # when: the configuration is resolved and rendered, as website.render does
    with pytest.raises(smartconfig.exceptions.ResolutionError) as excinfo:
        schedule_element.render(resolve(config, SCHEDULE_SCHEMA))

    # then: the keypath is the template's, without a doubled prefix
    assert format_keypath(excinfo.value.keypath) == (
        "primary_activity_collections.0.for_each_publication.title"
    )
    assert 'Did you mean "publication"?' in excinfo.value.reason
    assert excinfo.value.reason.endswith('(for publication "lecture01")')


def test_unknown_collection_in_schedule_is_reported(schedule_element):
    config = _lectures_config(
        {"start_displaying_on": "2024-01-08", "title": "Lecture", "resources": []}
    )

    with pytest.raises(automata.website.exceptions.WebsiteError) as excinfo:
        _template_vars(schedule_element, config)

    assert 'unknown collection "lectures"' in str(excinfo.value)


# announcements ========================================================================


def _announcement_contents(tvars, week_number):
    return [a.content for a in tvars["announcements"][week_number]]


def test_announcements_are_shown_in_their_week(schedule_element):
    config = _weekly_config(
        announcements=[{"week": 3, "content": "Midterm next week", "urgent": False}]
    )

    tvars = _template_vars(schedule_element, config)

    assert _announcement_contents(tvars, 3) == ["Midterm next week"]


def test_an_announcement_is_read_when_the_configuration_is_resolved():
    # given: content using another key of the configuration
    config = _weekly_config(
        announcements=[{"week": 3, "content": "${ week_topics.0 } is first"}]
    )

    resolved = resolve(config, SCHEDULE_SCHEMA)

    assert resolved["announcements"][0]["content"] == "One is first"


def test_an_announcement_result_is_not_evaluated_again(schedule_element):
    # given: content whose value contains ${
    config = _weekly_config(
        announcements=[{"week": 3, "content": "Write ${ '${' } x } for a variable"}]
    )

    tvars = _template_vars(schedule_element, config)

    assert _announcement_contents(tvars, 3) == ["Write ${ x } for a variable"]


def test_an_announcement_cannot_be_a_template():
    error = _resolution_error(
        _weekly_config(
            announcements=[{"week": 3, "content": _template("See ${ url_for('s') }")}]
        )
    )

    assert isinstance(error, smartconfig.exceptions.UnexpectedTemplateError)
    assert format_keypath(error.keypath) == "announcements.0.content"


@pytest.mark.parametrize(
    "start, shown",
    [
        (datetime.date(2024, 1, 14), True),
        (datetime.date(2024, 1, 15), True),  # the current date
        (datetime.date(2024, 1, 16), False),
    ],
)
def test_announcements_are_hidden_until_start_displaying_on(
    schedule_element, start, shown
):
    config = _weekly_config(
        announcements=[
            {
                "week": 3,
                "content": "Midterm next week",
                "urgent": False,
                "start_displaying_on": start,
            }
        ]
    )

    tvars = _template_vars(schedule_element, config)

    expected = ["Midterm next week"] if shown else []
    assert _announcement_contents(tvars, 3) == expected


def test_start_displaying_on_for_announcements_reads_dates_and_phrases():
    config = {
        "week_topics": ["One"],
        "primary_activity_collections": [],
        "secondary_activity_collections": [],
        "announcements": [
            {"week": 1, "content": "a", "start_displaying_on": "2024-01-10"},
            {
                "week": 1,
                "content": "b",
                "start_displaying_on": "2 days after 2024-01-10",
            },
            {"week": 1, "content": "c"},
        ],
    }

    resolved = resolve(config, SCHEDULE_SCHEMA)

    starts = [a["start_displaying_on"] for a in resolved["announcements"]]
    assert starts == [datetime.date(2024, 1, 10), datetime.date(2024, 1, 12), None]


def test_an_announcement_for_a_week_not_in_the_schedule_is_an_error(schedule_element):
    config = _weekly_config(
        announcements=[
            {"week": 1, "content": "Welcome", "urgent": False},
            {"week": 5, "content": "Too late", "urgent": False},
        ]
    )

    with pytest.raises(smartconfig.exceptions.ResolutionError) as excinfo:
        _template_vars(schedule_element, config)

    assert format_keypath(excinfo.value.keypath) == "announcements.1.week"
    assert excinfo.value.reason == (
        "Week 5 is not in the schedule, which has weeks 1 to 3. Use one of them "
        "(or null, for the latest week so far), or add a week to week_topics."
    )


# metadata_links resources =============================================================


def _videos_schedule(schedule_element, resource):
    """A schedule of two lectures (topics Sorting and Graphs, one video each) and
    *resource*."""
    schedule_element.context.materials = _lectures(
        **{
            "01": {
                "topic": "Sorting",
                "videos": [{"title": "Part 1", "url": "v1.mp4"}],
            },
            "02": {
                "topic": "Graphs",
                "videos": [{"title": "Part 1", "url": "v2.mp4"}],
            },
        }
    )
    schedule_element.context.vars = {"course": "DSC 40B"}
    return _lectures_config(
        {
            "start_displaying_on": "${ '2024-01-08' if publication.metadata.topic "
            "== 'Sorting' else '2024-01-15' }",
            "title": "Lecture",
            "resources": [resource],
        }
    )


def _metadata_links(**overrides):
    resource = {
        "type": "metadata_links",
        "metadata_key_for_links": "videos",
        "for_each_link": {
            "text": {"__template__": "${ link.title }"},
            "url": {"__template__": "${ link.url }"},
        },
        "icon": None,
        "style": "numbered",
        "title": None,
    }
    resource.update(overrides)
    return resource


def _resources_by_week(tvars):
    """The first resource of the first activity in weeks 1 and 2."""
    return [tvars["primary_activities"][week][0].resources[0] for week in (1, 2)]


def test_a_metadata_links_title_is_evaluated_per_publication(schedule_element):
    config = _videos_schedule(
        schedule_element,
        _metadata_links(title="Videos for ${ publication.metadata.topic }"),
    )

    tvars = _template_vars(schedule_element, config)

    assert [r["title"] for r in _resources_by_week(tvars)] == [
        "Videos for Sorting",
        "Videos for Graphs",
    ]


def test_for_each_link_has_the_link_the_publication_and_vars(schedule_element):
    config = _videos_schedule(
        schedule_element,
        _metadata_links(
            for_each_link={
                "text": {
                    "__template__": "${ vars.course } ${ publication.metadata.topic }"
                    ": ${ link.title }"
                },
                "url": {"__template__": "${ url_for(link.url) }"},
            }
        ),
    )

    tvars = _template_vars(schedule_element, config)

    assert [r["links"] for r in _resources_by_week(tvars)] == [
        [{"text": "DSC 40B Sorting: Part 1", "url": "/v1.mp4"}],
        [{"text": "DSC 40B Graphs: Part 1", "url": "/v2.mp4"}],
    ]


def test_for_each_link_errors_give_its_keypath(schedule_element):
    config = _videos_schedule(
        schedule_element,
        _metadata_links(
            for_each_link={
                "text": {"__template__": "${ link.nope }"},
                "url": {"__template__": "${ link.url }"},
            }
        ),
    )

    with pytest.raises(TemplateError) as excinfo:
        _template_vars(schedule_element, config)

    assert format_keypath(excinfo.value.keypath) == (
        "primary_activity_collections.0.for_each_publication.resources.0."
        "for_each_link.text"
    )
    assert excinfo.value.reason.endswith('(for publication "01")')


# what lands in no week ================================================================


def test_an_event_outside_the_weeks_is_warned_about(schedule_element, caplog):
    # given three weeks from Jan 8, 2024, and a final exam the week after them
    config = _weekly_config(
        events=[{"name": "Final", "date": datetime.date(2024, 1, 31)}]
    )

    # when the schedule is made
    tvars = _template_vars(schedule_element, config)

    # then the final is in no week, so not shown, and the build says so
    assert [e.name for e in tvars["events"][None]] == ["Final"]
    assert caplog.messages == [
        'The schedule\'s event "Final" (2024-01-31) is in none of its weeks '
        "(2024-01-08 to 2024-01-28), so it is not shown. Add a week to "
        "week_topics, or move the event."
    ]


def test_a_shown_activity_outside_the_weeks_is_warned_about(schedule_element, caplog):
    # given a lecture after the three weeks, once it is shown
    schedule_element.context.materials = _lectures(
        lecture01={"number": 1, "date": datetime.date(2024, 2, 20)}
    )
    schedule_element.context.current_time = datetime.datetime(2024, 2, 25, 12)
    config = _lectures_config(
        {
            "start_displaying_on": "${ publication.metadata.date }",
            "title": "Lecture 1",
            "resources": [],
        }
    )

    # when the schedule is made
    _template_vars(schedule_element, config)

    # then the build says it is not shown
    assert caplog.messages == [
        'The schedule\'s activity "Lecture 1" is in none of its weeks '
        "(2024-01-08 to 2024-01-28), so it is not shown. Add a week to "
        "week_topics, or change its dates."
    ]


def test_an_activity_not_shown_yet_is_not_warned_about(schedule_element, caplog):
    # given a lecture after the three weeks, before it is shown
    schedule_element.context.materials = _lectures(
        lecture01={"number": 1, "date": datetime.date(2024, 2, 20)}
    )
    config = _lectures_config(
        {
            "start_displaying_on": "${ publication.metadata.date }",
            "title": "Lecture 1",
            "resources": [],
        }
    )

    # when the schedule is made on Jan 15
    _template_vars(schedule_element, config)

    # then there is nothing to say
    assert caplog.messages == []
