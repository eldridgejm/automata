"""Unit tests for the automata.util.resolution module."""

import datetime
import zoneinfo

import pytest
import smartconfig
import smartconfig.exceptions

from automata.util.resolution import (
    ConfigError,
    TemplateError,
    date_or_datetime,
    describe_config_error,
    evaluate_template,
    located,
    resolve,
    times_in,
)
from automata.util.yaml import parse_yaml_with_source_map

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


# ConfigError and located ============================================================

_YAML = """\
website:
  theme:
    use: plain
    config:
      color: red
"""


def _raise(error):
    raise error


def test_an_unlocated_config_error_is_its_keypath_and_reason():
    error = ConfigError("Expected a color.", ("color",))

    assert str(error) == "color: Expected a color."
    assert error.reason == "Expected a color."
    assert error.keypath == ("color",)


def test_located_adds_the_prefix_and_the_file_and_line_from_the_source_map(tmp_path):
    _, source_map = parse_yaml_with_source_map(_YAML)
    file = tmp_path / "automata.yaml"

    with pytest.raises(ConfigError) as excinfo:
        with located(file, ("website", "theme", "config"), source_map):
            _raise(ConfigError("Expected a color.", ("color",)))

    assert str(excinfo.value) == (
        f"{file}:5: website.theme.config.color: Expected a color."
    )
    assert excinfo.value.keypath == ("website", "theme", "config", "color")
    assert excinfo.value.file == file
    assert excinfo.value.line == 5


def test_located_finds_the_line_in_an_included_file(tmp_path):
    _, source_map = parse_yaml_with_source_map("calendar:\n  __include__: c.yaml\n")
    _, included = parse_yaml_with_source_map(
        "events:\n  exams: {}\n", source=tmp_path / "c.yaml"
    )
    source_map.add_include(("calendar",), included)

    with pytest.raises(ConfigError) as excinfo:
        with located(tmp_path / "automata.yaml", ("calendar",), source_map):
            _raise(ConfigError("Expected events.", ("events", "exams")))

    assert str(excinfo.value) == (
        f"{tmp_path / 'c.yaml'}:2: calendar.events.exams: Expected events."
    )


def test_located_without_a_source_map_gives_the_file_alone(tmp_path):
    with pytest.raises(ConfigError) as excinfo:
        with located(tmp_path / "a.yaml", ("calendar",)):
            _raise(ConfigError("Expected events.", ("events",)))

    assert (
        str(excinfo.value)
        == f"{tmp_path / 'a.yaml'}: calendar.events: Expected events."
    )


def test_located_without_a_file_gives_the_keypath_alone():
    with pytest.raises(ConfigError) as excinfo:
        with located(prefix=("columns",)):
            _raise(ConfigError("Expected a list.", ("0",)))

    assert str(excinfo.value) == "columns.0: Expected a list."


def test_an_error_from_the_root_is_not_prefixed(tmp_path):
    # a template's error already has its keypath from the top of the file
    _, source_map = parse_yaml_with_source_map(_YAML)

    with pytest.raises(ConfigError) as excinfo:
        with located(tmp_path / "a.yaml", ("website",), source_map):
            _raise(
                ConfigError("Undefined.", ("website", "theme", "use"), from_root=True)
            )

    assert str(excinfo.value) == (
        f"{tmp_path / 'a.yaml'}:3: website.theme.use: Undefined."
    )


def test_an_error_is_located_once_by_the_innermost_located(tmp_path):
    with pytest.raises(ConfigError) as excinfo:
        with located(tmp_path / "outer.yaml", ("outer",)):
            with located(tmp_path / "inner.yaml", ("inner",)):
                _raise(ConfigError("Wrong.", ("key",)))

    assert str(excinfo.value) == f"{tmp_path / 'inner.yaml'}: inner.key: Wrong."


def test_an_error_raised_with_its_file_is_already_located(tmp_path):
    error = ConfigError("Wrong.", file=tmp_path / "a.yaml", line=3)

    with pytest.raises(ConfigError) as excinfo:
        with located(tmp_path / "other.yaml", ("prefix",)):
            _raise(error)

    assert str(excinfo.value) == f"{tmp_path / 'a.yaml'}:3: Wrong."


def test_located_keeps_the_type_of_the_error(tmp_path):
    class SpecificError(ConfigError):
        pass

    with pytest.raises(SpecificError):
        with located(tmp_path / "a.yaml"):
            _raise(SpecificError("Wrong."))


def test_located_leaves_other_errors_alone(tmp_path):
    with pytest.raises(ValueError, match="^boom$"):
        with located(tmp_path / "a.yaml", ("prefix",)):
            _raise(ValueError("boom"))


def test_a_location_gives_full_keypaths_and_their_lines(tmp_path):
    # for reasons that depend on where the value is (explain's "line N")
    _, source_map = parse_yaml_with_source_map(_YAML)
    location = located(tmp_path / "a.yaml", ("website", "theme"), source_map)

    assert location.keypath(("config", "color")) == (
        "website",
        "theme",
        "config",
        "color",
    )
    assert location.keypath(("website",), from_root=True) == ("website",)
    assert location.line_of(("website", "theme", "config")) == 4
    assert located(tmp_path / "a.yaml").line_of(("website",)) is None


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


@pytest.mark.parametrize(
    "value",
    ["2026-10-02T03:00:00Z", datetime.datetime(2026, 10, 2, 3, tzinfo=datetime.UTC)],
)
def test_a_date_field_given_a_time_with_an_offset_is_the_course_local_date(value):
    # given an instant that is Oct 2 in UTC but Oct 1, 20:00 in Los Angeles
    schema = {"type": "dict", "required_keys": {"date": {"type": "date"}}}

    # when it is read into a date field in the course's time zone
    with times_in(zoneinfo.ZoneInfo("America/Los_Angeles")):
        resolved = resolve({"date": value}, schema)

    # then the date is the course-local one
    assert resolved["date"] == datetime.date(2026, 10, 1)


_LOS_ANGELES = zoneinfo.ZoneInfo("America/Los_Angeles")


@pytest.mark.parametrize(
    "value", ["2026-03-08 02:30:00", datetime.datetime(2026, 3, 8, 2, 30)]
)
def test_a_time_skipped_by_daylight_saving_time_is_an_error(value):
    # given 02:30 on 2026-03-08, which doesn't exist in Los Angeles: its clocks
    # jump from 02:00 to 03:00

    # when it is read into a datetime field in that time zone
    with times_in(_LOS_ANGELES):
        with pytest.raises(smartconfig.exceptions.ResolutionError) as excinfo:
            resolve({"due": value}, _DATETIME)

    # then it is an error naming the field
    assert excinfo.value.keypath == ("due",)
    assert excinfo.value.reason == (
        "2026-03-08 02:30:00 doesn't exist in America/Los_Angeles: the clocks skip "
        "it when daylight saving time starts."
    )


def test_a_skipped_time_in_a_date_phrase_or_event_is_an_error():
    with times_in(_LOS_ANGELES):
        with pytest.raises(smartconfig.exceptions.ConversionError) as excinfo:
            date_or_datetime("2026-03-08 at 02:30")

    assert "doesn't exist in America/Los_Angeles" in str(excinfo.value)


def test_a_time_in_the_repeated_hour_is_not_an_error():
    # 01:30 on 2026-11-01 happens twice in Los Angeles; the first is meant
    with times_in(_LOS_ANGELES):
        resolved = resolve({"due": "2026-11-01 01:30:00"}, _DATETIME)

    assert resolved["due"] == datetime.datetime(2026, 11, 1, 1, 30)


def test_one_of_accepts_only_its_choices():
    import smartconfig.exceptions

    from automata.util.resolution import one_of

    convert = one_of("a", "b", "c")

    assert convert("b") == "b"
    for value, got in [("d", '"d"'), (None, "None")]:
        with pytest.raises(smartconfig.exceptions.ConversionError) as excinfo:
            convert(value)
        assert str(excinfo.value) == f'Expected "a", "b" or "c", but got {got}.'
