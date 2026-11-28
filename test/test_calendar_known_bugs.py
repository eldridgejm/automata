"""Tests for bugs in the calendar, the schedule and the course time zone.

Each test asserts the correct behavior and is marked xfail(strict=True) until
its bug is fixed.
"""

import datetime
import json
import re
import zoneinfo
from pathlib import Path
from textwrap import dedent

import pytest
from typer.testing import CliRunner

from automata import Automata
from automata.cli import app
from automata.exceptions import Error
from automata.util.resolution import resolve, times_in

runner = CliRunner()


def write_project(
    root: Path,
    calendar: str = "",
    course_name: str = "Test",
    homeworks: dict[str, str] | None = None,
) -> Path:
    """A minimal project in *root*: the *calendar* section (YAML, or none), a
    course named *course_name* (Fall 2026, in Los Angeles), and, if given, a
    homeworks collection with a publication per entry of *homeworks* (its key
    and its "due" datetime, as YAML). None, no collection; {}, an empty one."""
    root.mkdir(parents=True)
    (root / "content").mkdir()
    (root / "content" / "index.md").write_text("# Home")
    (root / "automata.yaml").write_text(
        calendar
        + dedent(f"""\
            website:
              theme:
                use: default
                config: {{short_title: T, long_title: Test, rebuild_tailwind: false}}
              content_directory: content
              build_directory: _build
            course:
              name: {course_name}
              title: Test Course
              term: Fall 2026
              first_week_start: 2026-09-28
              timezone: America/Los_Angeles
        """)
    )
    if homeworks is not None:
        (root / "homeworks").mkdir()
        (root / "homeworks" / "collection.yaml").write_text(
            "publication_schema:\n"
            "  required_artifacts: []\n"
            "  metadata_schema:\n"
            "    required_keys: {due: {type: datetime}}\n"
        )
        for key, due in homeworks.items():
            (root / "homeworks" / key).mkdir()
            (root / "homeworks" / key / "publication.yaml").write_text(
                f"metadata: {{due: {due}}}\nartifacts: {{}}\n"
            )
    return root


def init_project(root: Path, week_order: str | None = None) -> Path:
    """The project `automata init` makes in *root* (its first week starts Mon
    2027-01-04, and it has a week: null "Welcome to ..." announcement), with
    five week topics, and *week_order* if given."""
    Automata.init(root)
    schedule = root / "website" / "schedule.yaml"
    text = schedule.read_text().replace(
        "  - Third Topic\n", "  - Third Topic\n  - Fourth Topic\n  - Fifth Topic\n"
    )
    if week_order is not None:
        text = f"week_order: {week_order}\n" + text
    schedule.write_text(text)
    return root


def render_home_page(root: Path, current_time: datetime.datetime) -> str:
    """The project's home page (with the schedule), rendered at *current_time*."""
    project = Automata(root)
    exported = project.export_materials(project.build_materials(project.discover()))
    project.render_website(exported, current_time=current_time)
    return (root / "_build" / "index.html").read_text()


def entries(calendar) -> list:
    """The calendar's entries, day by day (a multi-day one on each day)."""
    return [e for week in calendar.weeks for day in week.days for e in day.entries]


_EXAMS = dedent("""\
    calendar:
      events:
        exams:
          dates:
            - label: Midterm
              date: 2026-10-27
            - label: Final
              date: 2026-12-08
""")


_HOMEWORKS_AND_EXAMS = dedent("""\
    calendar:
      collections:
        homeworks:
          dates:
            due:
      events:
        exams:
          dates:
            - label: Midterm
              date: 2026-10-27
""")


_FALL_BACK = dedent("""\
    calendar:
      events:
        exams:
          dates:
            - label: A
              date: "2026-11-01T08:45:00Z"
            - label: B
              date: "2026-11-01T09:15:00Z"
""")
# A is 01:45 PDT, and B 30 minutes later, 01:15 PST: on 2026-11-01, Los Angeles
# falls back from 02:00 PDT to 01:00 PST, so the hour from 01:00 happens twice
_AFTER_BOTH = datetime.datetime(2026, 11, 1, 9, 30, tzinfo=datetime.UTC)  # 01:30 PST


@pytest.mark.xfail(
    strict=True, reason="bug: iCalendar UIDs are the same in every course"
)
def test_icalendar_uids_differ_between_courses(tmp_path):
    # given two courses, each with a midterm as the first exam
    calendar = dedent("""\
        calendar:
          events:
            exams:
              dates:
                - label: Midterm
                  date: 2026-10-27
    """)
    now = datetime.datetime(2026, 10, 1)
    uids = []
    for name in ["DSC 40B", "DSC 80"]:
        root = write_project(
            tmp_path / name.replace(" ", ""), calendar, course_name=name
        )

        # when each course's calendar is written as iCalendar
        ics = Automata(root).calendar(all_weeks=True, current_time=now).to_ics()
        uids.append(set(re.findall(r"^UID:(.*)\r$", ics, re.M)))

    # then the two midterms have different UIDs (RFC 5545: globally unique)
    assert uids[0] and uids[1]
    assert not uids[0] & uids[1]


@pytest.mark.xfail(
    strict=True,
    reason="bug: chronological schedule draws 'past weeks' between past weeks",
)
def test_chronological_schedule_has_no_past_weeks_divider_between_past_weeks(tmp_path):
    # given a chronological schedule of five weeks, during week 3
    root = init_project(tmp_path / "project", week_order="chronological")

    # when the home page is rendered
    html = render_home_page(root, datetime.datetime(2027, 1, 20, 12))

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


@pytest.mark.xfail(
    strict=True,
    reason="bug: a date field takes an offset time's date in its own offset",
)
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


@pytest.mark.xfail(
    strict=True, reason="bug: a week: null announcement is hidden before the first week"
)
def test_a_null_week_announcement_is_shown_before_the_term_starts(tmp_path):
    # given the project automata init makes, whose first week starts 2027-01-04
    # and whose schedule has a week: null "Welcome to ..." announcement
    root = init_project(tmp_path / "project")

    # when the home page is rendered a week before the term starts
    html = render_home_page(root, datetime.datetime(2026, 12, 28, 12))

    # then the announcement is shown
    assert "Welcome to" in html


@pytest.mark.xfail(
    strict=True, reason="bug: --ics counts a multi-day event once per day"
)
def test_writing_icalendar_reports_the_number_of_events_written(tmp_path, monkeypatch):
    # given a calendar whose only event spans two days
    root = write_project(
        tmp_path / "project",
        dedent("""\
            calendar:
              events:
                holidays:
                  dates:
                    - label: Thanksgiving break
                      date: 2026-11-26
                      end: 2026-11-27
        """),
    )
    monkeypatch.chdir(root)

    # when it is written as iCalendar
    result = runner.invoke(app, ["calendar", "--all-weeks", "--ics", "out.ics"])

    # then the file has one event, and the message says so
    assert result.exit_code == 0
    assert (root / "out.ics").read_text().count("BEGIN:VEVENT") == 1
    assert "Wrote out.ics (1 event)" in result.output


@pytest.mark.xfail(
    strict=True, reason="bug: --to alone keeps the default start, so shows nothing"
)
def test_to_without_from_shows_the_dates_up_to_it(tmp_path, monkeypatch):
    # given a midterm on Oct 27, and a current time in late November
    monkeypatch.chdir(write_project(tmp_path / "project", _EXAMS))

    # when the calendar is asked for the dates up to Oct 31
    result = runner.invoke(
        app,
        [
            "calendar",
            "--to",
            "2026-10-31",
            "--json",
            "--current-time",
            "2026-11-20T12:00:00",
        ],
    )

    # then the midterm is shown
    assert result.exit_code == 0
    weeks = json.loads(result.stdout)["weeks"]
    labels = [e["label"] for w in weeks for d in w["days"] for e in d["entries"]]
    assert labels == ["Midterm"]


@pytest.mark.xfail(strict=True, reason="bug: --to before --from is silently accepted")
def test_to_before_from_is_an_error(tmp_path, monkeypatch):
    # given a calendar with exams
    monkeypatch.chdir(write_project(tmp_path / "project", _EXAMS))

    # when --to is before --from
    result = runner.invoke(
        app, ["calendar", "--from", "2026-12-09", "--to", "2026-12-07"]
    )

    # then it is an error
    assert result.exit_code == 1
    assert "Error" in result.output


@pytest.mark.xfail(
    strict=True, reason="bug: --key leaves out events but not their legend"
)
def test_filtering_by_key_leaves_event_groups_out_of_the_legend(tmp_path):
    # given a calendar with homework due dates and exams
    root = write_project(
        tmp_path / "project",
        _HOMEWORKS_AND_EXAMS,
        homeworks={"hw01": "'2026-10-02 23:59:00'"},
    )

    # when only due dates are shown (which leaves out events)
    calendar = Automata(root).calendar(
        all_weeks=True, keys=["due"], current_time=datetime.datetime(2026, 10, 1)
    )

    # then the legend has only the homeworks
    assert {e.category for e in entries(calendar)} == {"homeworks"}
    assert calendar.categories == ["homeworks"]


@pytest.mark.xfail(
    strict=True, reason="bug: a category named twice is in the legend twice"
)
def test_a_category_named_twice_is_in_the_legend_once(tmp_path):
    # given a calendar with exams
    root = write_project(
        tmp_path / "project",
        _HOMEWORKS_AND_EXAMS,
        homeworks={"hw01": "'2026-10-02 23:59:00'"},
    )

    # when exams are asked for twice
    calendar = Automata(root).calendar(
        all_weeks=True,
        categories=["exams", "exams"],
        current_time=datetime.datetime(2026, 10, 1),
    )

    # then the legend lists exams once
    assert calendar.categories == ["exams"]


@pytest.mark.xfail(
    strict=True, reason="bug: 'The collections are: .' leaves out empty collections"
)
def test_an_unknown_calendar_collection_lists_the_empty_collections_too(tmp_path):
    # given a calendar naming "homework", in a project whose only collection is
    # "homeworks", which has no publications yet
    root = write_project(
        tmp_path / "project",
        dedent("""\
            calendar:
              collections:
                homework:
                  dates:
                    due:
        """),
        homeworks={},
    )

    # when the calendar is made
    with pytest.raises(Error) as excinfo:
        Automata(root).calendar(
            all_weeks=True, current_time=datetime.datetime(2026, 10, 1)
        )

    # then the error names the collection there is
    message = str(excinfo.value)
    assert 'There is no collection "homework"' in message
    assert message.endswith("The collections are: homeworks.")


@pytest.mark.xfail(
    strict=True, reason="bug: times in the fall-back hour compare naively"
)
def test_a_time_in_the_repeated_hour_before_now_is_past(tmp_path):
    # given events at 08:45Z and 09:15Z, in the repeated hour
    root = write_project(tmp_path / "project", _FALL_BACK)

    # when the calendar is made at 09:30Z, after both
    calendar = Automata(root).calendar(all_weeks=True, current_time=_AFTER_BOTH)

    # then both are past
    assert {e.label: e.past for e in entries(calendar)} == {"A": True, "B": True}


@pytest.mark.xfail(strict=True, reason="bug: times in the fall-back hour sort naively")
def test_times_in_the_repeated_hour_are_in_order(tmp_path):
    # given events at 08:45Z (A) and 09:15Z (B), in the repeated hour
    root = write_project(tmp_path / "project", _FALL_BACK)

    # when the calendar is made
    calendar = Automata(root).calendar(all_weeks=True, current_time=_AFTER_BOTH)

    # then A, the earlier, comes first
    assert [e.label for e in entries(calendar)] == ["A", "B"]
