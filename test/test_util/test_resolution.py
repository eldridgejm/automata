"""Unit tests for the automata.util.resolution module."""

import datetime

import pytest
import smartconfig
import smartconfig.exceptions
from smartconfig.types import Template

from automata.util.resolution import (
    TemplateError,
    date_or_datetime,
    describe_config_error,
    evaluate_template,
    is_template,
    resolve,
)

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
