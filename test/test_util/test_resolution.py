"""Unit tests for the automata.util.resolution module."""

import datetime

import pytest
import smartconfig
import smartconfig.exceptions
from smartconfig.types import Template

from automata import materials
from automata.materials import resolve_for_each_publication
from automata.util.resolution import (
    TemplateError,
    date_or_datetime,
    describe_config_error,
    evaluate_template,
    is_template,
    resolve,
    resolve_for_each,
    string_or_template_string,
    unwrap_templates,
)

# unwrap_templates() tests
# ============================================================================


def test_unwrap_templates_converts_template():
    """Test that templates are converted to the value as written."""
    config = Template("hello world")
    result = unwrap_templates(config)

    assert isinstance(result, str)
    assert result == "hello world"


def test_unwrap_templates_handles_dict():
    """Test that templates inside dicts are converted."""
    config = {
        "key1": Template("value1"),
        "key2": "regular_string",
        "key3": 123,
    }
    result = unwrap_templates(config)

    assert isinstance(result, dict)
    assert result["key1"] == "value1"
    assert isinstance(result["key1"], str)
    assert result["key2"] == "regular_string"
    assert result["key3"] == 123


def test_unwrap_templates_handles_nested_dict():
    """Test that templates in nested dicts are converted."""
    config: smartconfig.types.Configuration = {
        "outer": {
            "inner": Template("nested_value"),
            "regular": "string",
        }
    }
    result = unwrap_templates(config)

    assert isinstance(result, dict)
    assert isinstance(result["outer"], dict)
    assert result["outer"]["inner"] == "nested_value"
    assert isinstance(result["outer"]["inner"], str)


def test_unwrap_templates_handles_list():
    """Test that templates in lists are converted."""
    config = [
        Template("item1"),
        "item2",
        123,
        {"key": Template("value")},
    ]
    result = unwrap_templates(config)

    assert isinstance(result, list)
    assert result[0] == "item1"
    assert isinstance(result[0], str)
    assert result[1] == "item2"
    assert result[2] == 123
    assert isinstance(result[3], dict)
    assert result[3]["key"] == "value"


def test_unwrap_templates_handles_primitives():
    """Test that primitive types are returned unchanged."""
    assert unwrap_templates("string") == "string"
    assert unwrap_templates(123) == 123
    assert unwrap_templates(45.67) == 45.67
    assert unwrap_templates(True) is True
    assert unwrap_templates(None) is None


def test_unwrap_templates_with_preserve_function():
    """Test that preserve function prevents unwrapping of specific nodes."""
    config: smartconfig.types.Configuration = {
        "convert_me": Template("will_convert"),
        "keep_me": Template("will_keep"),
    }

    def preserve(node):
        if isinstance(node, Template):
            return node.source == "will_keep"
        return False

    result = unwrap_templates(config, preserve=preserve)

    assert isinstance(result, dict)
    assert result["convert_me"] == "will_convert"
    assert isinstance(result["convert_me"], str)

    assert isinstance(result["keep_me"], Template)
    assert result["keep_me"].source == "will_keep"


def test_unwrap_templates_preserve_entire_dict():
    """Test that preserve function can preserve entire dict structures."""
    config: smartconfig.types.Configuration = {
        "preserve_this": {
            "foo": Template("keep foo"),
            "bar": Template("keep bar"),
        },
        "convert_this": {
            "inner": Template("change"),
        },
    }

    def preserve(node):
        # Preserve dicts that have both "foo" and "bar" keys
        if isinstance(node, dict) and "foo" in node and "bar" in node:
            return True
        return False

    result = unwrap_templates(config, preserve=preserve)

    assert isinstance(result, dict)
    assert isinstance(result["preserve_this"], dict)
    assert isinstance(result["preserve_this"]["foo"], Template)
    assert result["preserve_this"]["foo"].source == "keep foo"
    assert isinstance(result["preserve_this"]["bar"], Template)
    assert result["preserve_this"]["bar"].source == "keep bar"
    assert isinstance(result["convert_this"], dict)
    assert result["convert_this"]["inner"] == "change"
    assert isinstance(result["convert_this"]["inner"], str)


def test_unwrap_templates_gives_a_resolved_template_as_written():
    """A !template resolves to a Template; unwrapping gives it as written."""
    config = {"title": {"__template__": "Homework ${ publication.metadata.number }"}}
    resolved = resolve(config, {"type": "any"})

    assert unwrap_templates(resolved) == {
        "title": "Homework ${ publication.metadata.number }"
    }


@pytest.mark.parametrize(
    "value",
    [
        {"__template__": "Lecture ${ publication.metadata.number }"},
        Template("Lecture ${ publication.metadata.number }"),
    ],
)
def test_string_or_template_string_accepts_a_template(value):
    """A template field accepts a !template as written, and a Template that has
    already been resolved (an element's configuration is resolved when
    automata.yaml is read, and again when the element is rendered)."""
    schema = {"type": "dict", "required_keys": {"title": string_or_template_string()}}

    resolved = resolve({"title": value}, schema)

    assert unwrap_templates(resolved) == {
        "title": "Lecture ${ publication.metadata.number }"
    }


def test_string_or_template_string_accepts_a_plain_string():
    schema = {"type": "dict", "required_keys": {"title": string_or_template_string()}}

    assert resolve({"title": "Lecture"}, schema) == {"title": "Lecture"}


# resolve_for_each() tests
# ============================================================================


def test_resolve_for_each_with_static_config():
    """Test basic iteration over items with simple static config."""
    items = [1, 2, 3]
    # Use a config that doesn't need interpolation
    config: smartconfig.types.Configuration = {"static_value": "test"}
    schema = {"type": "dict", "required_keys": {"static_value": {"type": "string"}}}

    result = resolve_for_each(items, config, schema)

    # Should get one result per item
    assert len(result) == 3
    # Each result should have the static value
    assert all(r["static_value"] == "test" for r in result)  # type: ignore


def test_resolve_for_each_with_iterpolation():
    """Test iteration with config that uses the loop variable for interpolation."""
    items = ["apple", "banana", "cherry"]
    config: smartconfig.types.Configuration = {
        "fruit": "${item}",
        "length": "${ item | length }",
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "fruit": {"type": "string"},
            "length": {"type": "integer"},
        },
    }

    result = resolve_for_each(items, config, schema)

    assert len(result) == 3
    assert isinstance(result, list)
    assert isinstance(result[0], dict)
    assert result[0]["fruit"] == "apple"
    assert result[0]["length"] == 5
    assert isinstance(result[1], dict)
    assert result[1]["fruit"] == "banana"
    assert result[1]["length"] == 6
    assert isinstance(result[2], dict)
    assert result[2]["fruit"] == "cherry"
    assert result[2]["length"] == 6


def test_resolve_for_each_with_custom_loop_variable():
    """Test that a custom loop variable name can be used."""
    items = [10, 20, 30]
    config: smartconfig.types.Configuration = {
        "value": "${num}",
        "double": "${ num * 2 }",
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "value": {"type": "integer"},
            "double": {"type": "integer"},
        },
    }

    result = resolve_for_each(
        items,
        config,
        schema,
        loop_variable="num",
    )

    assert len(result) == 3
    assert isinstance(result, list)
    assert isinstance(result[0], dict)
    assert result[0]["value"] == 10
    assert result[0]["double"] == 20
    assert isinstance(result[1], dict)
    assert result[1]["value"] == 20
    assert result[1]["double"] == 40
    assert isinstance(result[2], dict)
    assert result[2]["value"] == 30
    assert result[2]["double"] == 60


def test_resolve_for_each_with_additional_vars():
    """Test that additional variables can be provided for resolution."""
    items = ["x", "y"]
    config: smartconfig.types.Configuration = {
        "item_plus_suffix": "${ item + suffix }",
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "item_plus_suffix": {"type": "string"},
        },
    }

    result = resolve_for_each(
        items,
        config,
        schema,
        vars={"suffix": "_bar"},
    )

    assert len(result) == 2
    assert isinstance(result, list)
    assert isinstance(result[0], dict)
    assert result[0]["item_plus_suffix"] == "x_bar"
    assert isinstance(result[1], dict)
    assert result[1]["item_plus_suffix"] == "y_bar"


def test_resolve_for_each_with_fixup():
    """Test that the fixup function modifies each resolved config."""
    items = [3, 2]
    config: smartconfig.types.Configuration = {
        "number": "${ item }",
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "number": {"type": "integer"},
        },
    }

    def fixup(resolved_config, item):
        resolved_config["number"] = resolved_config["number"] ** 2
        return resolved_config

    result = resolve_for_each(
        items,
        config,
        schema,
        fixup=fixup,
    )

    assert len(result) == 2
    assert isinstance(result, list)
    assert isinstance(result[0], dict)
    assert result[0]["number"] == 9
    assert isinstance(result[1], dict)
    assert result[1]["number"] == 4


def test_resolve_for_each_fixup_receives_item():
    """Test that the fixup function receives the item as the second argument."""
    items = ["apple", "banana", "cherry"]
    config: smartconfig.types.Configuration = {
        "fruit": "${item}",
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "fruit": {"type": "string"},
        },
    }

    def fixup(resolved_config, item):
        # Use the item parameter to add computed information
        resolved_config["item_length"] = len(item)
        return resolved_config

    result = resolve_for_each(
        items,
        config,
        schema,
        fixup=fixup,
    )

    assert len(result) == 3
    assert result[0]["fruit"] == "apple"
    assert result[0]["item_length"] == 5
    assert result[1]["fruit"] == "banana"
    assert result[1]["item_length"] == 6
    assert result[2]["fruit"] == "cherry"
    assert result[2]["item_length"] == 6


# resolve_for_each_publication() tests
# ============================================================================


def test_resolve_for_each_publication_basic():
    """Test basic iteration over publications with simple config."""
    publications = [
        materials.Publication(metadata={"title": "Pub1"}, artifacts={}),
        materials.Publication(metadata={"title": "Pub2"}, artifacts={}),
    ]
    config: smartconfig.types.Configuration = {
        "publication_title": "${ publication.metadata.title }"
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "publication_title": {"type": "string"},
        },
    }

    result = resolve_for_each_publication(publications, config, schema)

    assert len(result) == 2
    assert isinstance(result, list)
    assert isinstance(result[0], dict)
    assert result[0]["publication_title"] == "Pub1"
    assert isinstance(result[1], dict)
    assert result[1]["publication_title"] == "Pub2"


def test_resolve_for_each_publication_with_use_metadata():
    """Test that the use_metadata function works in resolution."""
    publications = [
        materials.Publication(
            metadata={"name": "TestPub", "due": "2024-12-31"}, artifacts={}
        )
    ]
    config: smartconfig.types.Configuration = {
        "publication_name": {"__use_metadata__": "name"},
        "publication_due": {"__use_metadata__": "due"},
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "publication_name": {"type": "string"},
            "publication_due": {"type": "string"},
        },
    }

    result = resolve_for_each_publication(publications, config, schema)

    assert len(result) == 1
    assert isinstance(result, list)
    assert isinstance(result[0], dict)
    assert result[0]["publication_name"] == "TestPub"
    assert result[0]["publication_due"] == "2024-12-31"


def test_resolve_for_each_publication_fixup_receives_publication():
    """Test that the fixup function receives the publication as the second argument."""
    publications = [
        materials.Publication(
            metadata={"title": "Pub1", "number": 1}, artifacts={"hw.pdf": None}
        ),
        materials.Publication(
            metadata={"title": "Pub2", "number": 2},
            artifacts={"hw.pdf": None, "sol.pdf": None},
        ),
    ]
    config: smartconfig.types.Configuration = {
        "title": "${ publication.metadata.title }",
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "title": {"type": "string"},
        },
    }

    def fixup(resolved_config, publication):
        # Use the publication parameter to add computed information
        resolved_config["artifact_count"] = len(publication.artifacts)
        return resolved_config

    result = resolve_for_each_publication(publications, config, schema, fixup=fixup)

    assert len(result) == 2
    assert result[0]["title"] == "Pub1"
    assert result[0]["artifact_count"] == 1
    assert result[1]["title"] == "Pub2"
    assert result[1]["artifact_count"] == 2


# date phrases in date and datetime fields
# ============================================================================


def _resolve_field(value, type_, **kwargs):
    from automata.util.resolution import resolve

    schema = {"type": "dict", "required_keys": {"when": {"type": type_}}}
    return resolve({"when": value}, schema, **kwargs)["when"]


def test_date_field_accepts_an_offset_phrase():
    import datetime

    assert _resolve_field("7 days after 2026-01-01", "date") == datetime.date(
        2026, 1, 8
    )


def test_datetime_field_accepts_a_date_with_an_at_time():
    import datetime

    assert _resolve_field("2026-10-06 at 23:59:00", "datetime") == datetime.datetime(
        2026, 10, 6, 23, 59
    )


def test_datetime_field_accepts_an_offset_phrase_with_an_at_time():
    import datetime

    result = _resolve_field("7 days before 2026-10-06 at 00:00:00", "datetime")

    assert result == datetime.datetime(2026, 9, 29, 0, 0)


def test_date_field_accepts_first_weekday_phrases():
    import datetime

    # 2026-09-24 is a Thursday; the next Tuesday or Thursday is 2026-09-29
    for phrase in [
        "first tuesday, thursday after 2026-09-24",
        "first tuesday or thursday after 2026-09-24",
    ]:
        assert _resolve_field(phrase, "date") == datetime.date(2026, 9, 29)


def test_date_phrases_can_use_interpolated_values():
    import datetime

    result = _resolve_field(
        "${ due } at 23:59:00", "datetime", global_variables={"due": "2026-10-06"}
    )

    assert result == datetime.datetime(2026, 10, 6, 23, 59)


def test_iso_strings_and_date_objects_convert_as_before():
    import datetime

    assert _resolve_field("2026-10-06", "date") == datetime.date(2026, 10, 6)
    assert _resolve_field("2026-10-06 23:59:00", "datetime") == datetime.datetime(
        2026, 10, 6, 23, 59
    )
    assert _resolve_field(datetime.date(2026, 10, 6), "date") == datetime.date(
        2026, 10, 6
    )


def test_explicit_datetime_parse_still_works():
    import datetime

    result = _resolve_field({"__datetime.parse__": "3 days after 2026-01-01"}, "date")

    assert result == datetime.date(2026, 1, 4)


def test_unreadable_date_phrase_gives_a_clear_error():
    import pytest

    with pytest.raises(smartconfig.exceptions.ResolutionError) as excinfo:
        _resolve_field("7 dyas before 2026-10-06", "datetime")

    message = str(excinfo.value)
    assert "7 dyas before 2026-10-06" in message
    assert "date phrase" in message
    assert '"when"' in message  # names the field


def test_phrases_in_untyped_fields_stay_strings():
    assert _resolve_field("7 days after 2026-01-01", "any") == "7 days after 2026-01-01"


# describe_config_error ================================================================


def test_config_errors_give_file_line_keypath_and_reason(tmp_path):
    message = describe_config_error(
        "Expected a dict.", ("website", "theme"), file=tmp_path / "a.yaml", line=2
    )

    assert message == f"{tmp_path / 'a.yaml'}:2: website.theme: Expected a dict."


def test_config_errors_without_a_line_give_file_keypath_and_reason(tmp_path):
    message = describe_config_error(
        "Expected a dict.", ("website",), file=tmp_path / "a.yaml"
    )

    assert message == f"{tmp_path / 'a.yaml'}: website: Expected a dict."


# datetimes need a time ================================================================

_DATETIME = {"type": "dict", "required_keys": {"due": {"type": "datetime"}}}
_DATE = {"type": "dict", "required_keys": {"due": {"type": "date"}}}


def _datetime_error(value) -> str:
    with pytest.raises(smartconfig.exceptions.ResolutionError) as excinfo:
        resolve({"due": value}, _DATETIME)
    return excinfo.value.reason


_NO_TIME = (
    "Cannot implicitly convert date '2025-01-10' into datetime. Please include a "
    "time component."
)


def test_a_bare_date_is_not_a_datetime():
    # YAML reads an unquoted 2025-01-10 as a date
    assert _datetime_error(datetime.date(2025, 1, 10)) == _NO_TIME


def test_a_quoted_date_is_not_a_datetime():
    assert _datetime_error("2025-01-10") == _NO_TIME


def test_a_date_phrase_without_a_time_is_not_a_datetime():
    assert _datetime_error("3 days before 2025-01-13") == _NO_TIME


@pytest.mark.parametrize(
    "value, expected",
    [
        ("2025-01-10 12:00:00", datetime.datetime(2025, 1, 10, 12)),
        (datetime.datetime(2025, 1, 10, 12), datetime.datetime(2025, 1, 10, 12)),
        ("3 days after 2025-01-10 at 23:59:00", datetime.datetime(2025, 1, 13, 23, 59)),
        # no seconds
        ("3 days after 2025-01-10 at 23:59", datetime.datetime(2025, 1, 13, 23, 59)),
        # a time from the reference datetime, written without a colon
        ("3 days after 2025-01-10T09", datetime.datetime(2025, 1, 13, 9)),
    ],
)
def test_datetimes_with_a_time_are_accepted(value, expected):
    assert resolve({"due": value}, _DATETIME) == {"due": expected}


def test_a_phrase_relative_to_a_datetime_takes_its_time():
    # e.g. release_time: 3 days after ${ this.metadata.midterm }, with no "at"
    midterm = datetime.datetime(2025, 6, 10, 13, 0)

    result = resolve(
        {"due": "3 days after ${ midterm }"},
        _DATETIME,
        global_variables={"midterm": midterm},
    )

    assert result == {"due": datetime.datetime(2025, 6, 13, 13, 0)}


@pytest.mark.parametrize(
    "value", [datetime.date(2025, 1, 10), "2025-01-10", "7 days before 2025-01-17"]
)
def test_date_fields_still_accept_dates(value):
    assert resolve({"due": value}, _DATE) == {"due": datetime.date(2025, 1, 10)}


# timezones ============================================================================


def _local(instant: datetime.datetime) -> datetime.datetime:
    """*instant* (aware) as a naive local time."""
    return instant.astimezone().replace(tzinfo=None)


def test_a_datetime_with_an_offset_becomes_local_time():
    result = resolve({"due": "2025-01-01 00:00:00-08:00"}, _DATETIME)

    pacific = datetime.timezone(datetime.timedelta(hours=-8))
    assert result == {"due": _local(datetime.datetime(2025, 1, 1, tzinfo=pacific))}
    assert result["due"].tzinfo is None


def test_a_datetime_phrase_with_an_offset_becomes_local_time():
    result = resolve({"due": "1 day after 2025-01-01 00:00:00+00:00"}, _DATETIME)

    utc = datetime.timezone.utc
    assert result == {"due": _local(datetime.datetime(2025, 1, 2, tzinfo=utc))}


# date_or_datetime =====================================================================


@pytest.mark.parametrize(
    "value, expected",
    [
        (datetime.date(2026, 1, 1), datetime.date(2026, 1, 1)),
        (datetime.datetime(2026, 1, 1, 9), datetime.datetime(2026, 1, 1, 9)),
        ("2026-01-01", datetime.date(2026, 1, 1)),
        ("3 days after 2026-01-01", datetime.date(2026, 1, 4)),
        ("2026-01-01 at 9:00", datetime.datetime(2026, 1, 1, 9)),
        ("3 days after 2026-01-01T09", datetime.datetime(2026, 1, 4, 9)),
    ],
)
def test_date_or_datetime_keeps_a_date_a_date(value, expected):
    result = date_or_datetime(value)

    assert result == expected
    assert type(result) is type(expected)


def test_date_or_datetime_gives_local_time():
    result = date_or_datetime("2025-01-01 00:00:00+00:00")

    utc = datetime.timezone.utc
    assert result == _local(datetime.datetime(2025, 1, 1, tzinfo=utc))


@pytest.mark.parametrize("value", ["someday", 5])
def test_date_or_datetime_rejects_what_is_not_a_date(value):
    with pytest.raises(smartconfig.exceptions.ConversionError):
        date_or_datetime(value)


def test_date_or_datetime_explains_an_unreadable_phrase():
    with pytest.raises(smartconfig.exceptions.ConversionError) as excinfo:
        date_or_datetime("someday")

    assert 'Cannot read "someday" as a date or a date phrase' in str(excinfo.value)


# is_template ==========================================================================


@pytest.mark.parametrize(
    "value",
    [Template("Lab ${ publication.n }"), {"__template__": "Lab ${ publication.n }"}],
)
def test_is_template_recognizes_a_template_or_its_wrapper(value):
    assert is_template(value)


@pytest.mark.parametrize(
    "value", ["Lab ${ publication.n }", {"title": "Lab"}, ["__template__"], None, 5]
)
def test_is_template_rejects_other_values(value):
    assert not is_template(value)


# evaluate_template ====================================================================


def _calendar_label(source: str):
    """A label as the calendar reads it: a template field resolved by resolve()."""
    schema = {
        "type": "dict",
        "required_keys": {
            "label": {
                "type": "template",
                "schema": {"type": "string"},
                "parameters": ["publication", "vars", "course"],
            }
        },
    }
    return resolve({"label": {"__template__": source}}, schema)["label"]


def test_evaluate_template_evaluates_with_the_parameters():
    label = _calendar_label("${ course.name } Lab ${ publication.n }")

    result = evaluate_template(
        label, {"publication": {"n": 3}, "vars": {}, "course": {"name": "DSC 40B"}}
    )

    assert result == "DSC 40B Lab 3"


def test_evaluate_template_converts_to_the_inner_type():
    schema = {
        "type": "dict",
        "required_keys": {
            "due": {
                "type": "template",
                "schema": {"type": "date"},
                "parameters": ["publication"],
            }
        },
    }
    due = resolve({"due": {"__template__": "1 day before ${ publication.d }"}}, schema)[
        "due"
    ]

    result = evaluate_template(due, {"publication": {"d": "2026-01-05"}})

    assert result == datetime.date(2026, 1, 4)


def test_evaluate_template_raises_a_template_error_with_the_same_reason_and_keypath():
    label = _calendar_label("Lab ${ publication.n }")

    with pytest.raises(TemplateError) as excinfo:
        evaluate_template(label, {"publication": {"n": 3}})

    error = excinfo.value
    assert isinstance(error, smartconfig.exceptions.ResolutionError)
    assert isinstance(error.__cause__, smartconfig.exceptions.ResolutionError)
    assert error.reason == error.__cause__.reason
    assert "Missing parameters: vars, course." in error.reason
    assert tuple(error.keypath) == tuple(error.__cause__.keypath)


def test_evaluate_template_keeps_the_template_keypath():
    label = _calendar_label("Lab ${ publication.n }")

    with pytest.raises(TemplateError) as excinfo:
        evaluate_template(label, {"publication": {}, "vars": {}, "course": {}})

    assert tuple(excinfo.value.keypath[:1]) == ("label",)


def test_evaluate_template_keeps_did_you_mean():
    label = _calendar_label("Lab ${ publicaton.n }")

    with pytest.raises(TemplateError) as excinfo:
        evaluate_template(label, {"publication": {"n": 3}, "vars": {}, "course": {}})

    assert isinstance(
        excinfo.value.__cause__, smartconfig.exceptions.UndefinedNameError
    )
    assert 'Did you mean "publication"?' in excinfo.value.reason
