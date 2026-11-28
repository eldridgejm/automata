"""Tests for Automata.calendar(all_weeks=True) and its renderings."""

import io
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from textwrap import dedent

import pytest
from rich.console import Console
from rich.style import Style
from typer.testing import CliRunner

from automata import Automata, Calendar, EventEntry, PublicationEntry
from automata.cli import app
from automata.exceptions import Error

runner = CliRunner()

_CALENDAR_CONFIG = """\
calendar:
  collections:
    homeworks:
      dates:
        released: !template "Homework ${ publication.metadata.number } released"
        due:
    labs:
      color: "#123456"
      dates:
        date:
"""

_WEBSITE_CONFIG = """\
website:
  theme:
    use: default
    config: {short_title: T, long_title: Test, rebuild_tailwind: false}
  content_directory: content
  build_directory: _build
course:
  name: Test
  title: Test Course
  term: Winter 2025
  first_week_start: 2025-01-06
  timezone: America/Los_Angeles
"""


def _publication(path: Path, metadata: dict[str, object]) -> None:
    path.mkdir(parents=True)
    (path / "hw.txt").write_text("x")
    lines = ["metadata:"] + [f"  {k}: {v}" for k, v in metadata.items()]
    if not metadata:
        lines = ["metadata: {}"]
    lines += ["artifacts:", "  hw.txt: {}"]
    (path / "publication.yaml").write_text("\n".join(lines) + "\n")


def write_calendar_project(project: Path, calendar_config: str = _CALENDAR_CONFIG):
    """A project with dates in the weeks of Jan 6 and Jan 20, 2025.

    - homeworks hw01: released Mon Jan 6 09:00, due Fri Jan 10 23:59
    - homeworks hw02: released Mon Jan 20 09:00, due Fri Jan 24 23:59
    - labs lab01: date Wed Jan 8; lab02 has no date
    - lectures lec01: date Tue Jan 7 (but lectures aren't in the calendar config)
    """
    project.mkdir(parents=True)
    (project / "automata.yaml").write_text(calendar_config + _WEBSITE_CONFIG)
    (project / "content").mkdir()
    (project / "content" / "index.md").write_text("# Home")

    def collection(name: str, metadata_schema: str) -> Path:
        (project / name).mkdir()
        (project / name / "collection.yaml").write_text(
            "publication_schema:\n"
            "  required_artifacts: [hw.txt]\n"
            "  metadata_schema:\n" + metadata_schema
        )
        return project / name

    homeworks = collection(
        "homeworks",
        "    required_keys:\n"
        "      number: {type: integer}\n"
        "      released: {type: datetime}\n"
        "      due: {type: datetime}\n",
    )
    _publication(
        homeworks / "hw01",
        {"number": 1, "released": "2025-01-06 09:00:00", "due": "2025-01-10 23:59:00"},
    )
    _publication(
        homeworks / "hw02",
        {"number": 2, "released": "2025-01-20 09:00:00", "due": "2025-01-24 23:59:00"},
    )
    labs = collection("labs", "    optional_keys:\n      date: {type: date}\n")
    _publication(labs / "lab01", {"date": "2025-01-08"})
    _publication(labs / "lab02", {})
    lectures = collection("lectures", "    required_keys:\n      date: {type: date}\n")
    _publication(lectures / "lec01", {"date": "2025-01-07"})
    return project


JAN_15 = datetime(2025, 1, 15, 12, 0)


@pytest.fixture
def calendar(tmp_path) -> Calendar:
    project = write_calendar_project(tmp_path / "project")
    return Automata(project).calendar(all_weeks=True, current_time=JAN_15)


def _days_with_entries(calendar):
    return {
        day.date: [entry.label for entry in day.entries]
        for week in calendar.weeks
        for day in week.days
        if day.entries
    }


# the calendar =========================================================================


def test_configured_dates_are_placed_on_their_days(calendar):
    assert _days_with_entries(calendar) == {
        date(2025, 1, 6): ["Homework 1 released"],
        date(2025, 1, 8): ["lab01 date"],
        date(2025, 1, 10): ["hw01 due"],
        date(2025, 1, 20): ["Homework 2 released"],
        date(2025, 1, 24): ["hw02 due"],
    }


def test_weeks_start_on_the_weekday_of_the_courses_first_week(calendar):
    # the course's first week starts on Monday Jan 6
    assert [week.start for week in calendar.weeks] == [
        date(2025, 1, 6),
        date(2025, 1, 13),
        date(2025, 1, 20),
    ]
    assert all(len(week.days) == 7 for week in calendar.weeks)
    assert calendar.day_names == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _thursday_project(tmp_path, calendar_config: str = _CALENDAR_CONFIG) -> Path:
    """The calendar project, with the course's first week starting on Thursday
    Jan 2 (so its weeks are Thursday to Wednesday)."""
    project = write_calendar_project(tmp_path / "project", calendar_config)
    config = project / "automata.yaml"
    config.write_text(
        config.read_text().replace(
            "first_week_start: 2025-01-06", "first_week_start: 2025-01-02"
        )
    )
    return project


def test_weeks_start_on_the_weekday_of_a_first_week_starting_midweek(tmp_path):
    calendar = Automata(_thursday_project(tmp_path)).calendar(
        all_weeks=True, current_time=JAN_15
    )

    # Homework 1 is released Monday Jan 6, in the week of Thursday Jan 2
    assert [(week.start, week.number) for week in calendar.weeks] == [
        (date(2025, 1, 2), 1),
        (date(2025, 1, 9), 2),
        (date(2025, 1, 16), 3),
        (date(2025, 1, 23), 4),  # hw02 is due Friday Jan 24
    ]
    assert calendar.day_names == ["Thu", "Fri", "Sat", "Sun", "Mon", "Tue", "Wed"]


def test_weeks_before_the_first_are_aligned_with_it_and_unnumbered(tmp_path):
    project = _thursday_project(tmp_path)
    config = project / "automata.yaml"
    config.write_text(
        config.read_text().replace(
            "first_week_start: 2025-01-02", "first_week_start: 2025-01-16"
        )
    )

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert [(week.start, week.number) for week in calendar.weeks] == [
        (date(2025, 1, 2), None),
        (date(2025, 1, 9), None),
        (date(2025, 1, 16), 1),
        (date(2025, 1, 23), 2),
    ]


def test_a_calendar_week_has_the_days_of_the_schedule_week_of_its_number(tmp_path):
    from automata.config import course_week_number

    calendar = Automata(_thursday_project(tmp_path)).calendar(
        all_weeks=True, current_time=JAN_15
    )

    for week in calendar.weeks:
        for day in week.days:
            assert course_week_number(date(2025, 1, 2), 1, day.date) == week.number


def test_weeks_cannot_be_made_to_start_on_another_day(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    with pytest.raises(TypeError):
        Automata(project).calendar(  # type: ignore[call-arg]
            all_weeks=True, week_start="sunday", current_time=JAN_15
        )


def test_all_day_entries_come_first_then_entries_in_order_of_time(tmp_path):
    project = write_calendar_project(tmp_path / "project")
    (project / "labs" / "lab01" / "publication.yaml").write_text(
        "metadata:\n  date: 2025-01-10\nartifacts:\n  hw.txt: {}\n"
    )

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    days = [d for w in calendar.weeks for d in w.days if d.date == date(2025, 1, 10)]
    assert [(e.label, e.all_day) for e in days[0].entries] == [
        ("lab01 date", True),
        ("hw01 due", False),
    ]


def test_entries_know_whether_they_are_past(calendar):
    past = {
        entry.label: entry.past
        for week in calendar.weeks
        for day in week.days
        for entry in day.entries
    }

    assert past["hw01 due"] is True
    assert past["hw02 due"] is False


def test_labels_can_use_vars(tmp_path):
    label = '"${ vars.course } HW${ publication.metadata.number }"'
    config = _CALENDAR_CONFIG.replace(
        "        due:\n", f"        due: !template {label}\n"
    )
    project = write_calendar_project(
        tmp_path / "project", "vars: {course: DSC}\n" + config
    )

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert "DSC HW1" in str(_days_with_entries(calendar))


# filters ==============================================================================


def test_filtering_by_category(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True, categories=["labs"], current_time=JAN_15
    )

    assert _days_with_entries(calendar) == {date(2025, 1, 8): ["lab01 date"]}
    assert calendar.categories == ["labs"]


def test_filtering_by_key(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True, keys=["due"], current_time=JAN_15
    )

    assert _days_with_entries(calendar) == {
        date(2025, 1, 10): ["hw01 due"],
        date(2025, 1, 24): ["hw02 due"],
    }


def test_filtering_by_dates(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True,
        start=date(2025, 1, 7),
        end=date(2025, 1, 21),
        current_time=JAN_15,
    )

    assert _days_with_entries(calendar) == {
        date(2025, 1, 8): ["lab01 date"],
        date(2025, 1, 10): ["hw01 due"],
        date(2025, 1, 20): ["Homework 2 released"],
    }
    # the weeks shown still start on the course's weekday, Monday
    assert calendar.weeks[0].start == date(2025, 1, 6)


def test_a_category_not_in_the_calendar_config_is_an_error(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(
            all_weeks=True, categories=["lectures"], current_time=JAN_15
        )

    assert str(excinfo.value) == (
        'The calendar has no "lectures". Its collections are: homeworks, labs.'
    )


def test_a_calendar_with_no_dates_has_no_weeks(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True, keys=["nothing"], current_time=JAN_15
    )

    assert calendar.weeks == []


# configuration ========================================================================


def test_a_missing_calendar_config_is_an_error(tmp_path):
    project = write_calendar_project(tmp_path / "project", calendar_config="")

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    message = str(excinfo.value)
    assert message.startswith(
        f'{project / "automata.yaml"} has no "calendar" section, which names the '
        f"dates to show: each collection's metadata dates, and events."
    )
    assert "calendar:\n  collections:\n    homeworks:\n      dates:\n" in message
    assert "  events:\n    exams:\n      dates:\n" in message


def test_a_calendar_collection_that_does_not_exist_is_an_error(tmp_path):
    config = _CALENDAR_CONFIG + "    homework:\n      dates:\n        due:\n"
    project = write_calendar_project(tmp_path / "project", config)

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert str(excinfo.value) == (
        f"{project / 'automata.yaml'}:11: calendar.collections.homework: There is no "
        f'collection "homework". The collections are: homeworks, labs, lectures.'
    )


def test_a_key_that_no_publication_has_is_an_error(tmp_path):
    config = _CALENDAR_CONFIG.replace("        due:\n", "        dew:\n")
    project = write_calendar_project(tmp_path / "project", config)

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert str(excinfo.value) == (
        f"{project / 'automata.yaml'}:6: calendar.collections.homeworks.dates.dew: No "
        f'publication in "homeworks" has the metadata key "dew".'
    )


def test_a_value_that_is_not_a_date_is_an_error(tmp_path):
    project = write_calendar_project(tmp_path / "project")
    (project / "labs" / "lab01" / "publication.yaml").write_text(
        "metadata: {date: someday}\nartifacts:\n  hw.txt: {}\n"
    )
    (project / "labs" / "collection.yaml").write_text(
        "publication_schema:\n  required_artifacts: [hw.txt]\n"
        "  metadata_schema:\n    optional_keys:\n      date: {type: string}\n"
    )

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert str(excinfo.value) == (
        f"{project / 'automata.yaml'}:10: calendar.collections.labs.dates.date: In "
        f'publication "lab01", "date" is the string "someday", not a date.'
    )


def test_an_invalid_calendar_config_is_an_error_when_the_config_is_read(tmp_path):
    config = "calendar:\n  collections:\n    homeworks:\n      datez:\n        due:\n"
    project = write_calendar_project(tmp_path / "project", config)

    with pytest.raises(Error) as excinfo:
        Automata(project)

    assert str(excinfo.value).startswith(f"{project / 'automata.yaml'}:")
    assert str(excinfo.value).endswith(
        "calendar.collections.homeworks.dates: Dictionary is missing required key "
        '"dates".'
    )


def test_a_calendar_with_no_collections_and_no_events_is_an_error(tmp_path):
    project = write_calendar_project(tmp_path / "project", "calendar: {}\n")

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert str(excinfo.value) == (
        f"{project / 'automata.yaml'}:1: calendar: The calendar has no "
        '"collections" (whose metadata dates to show) and no "events" (dates of '
        "their own)."
    )


def test_a_collection_with_no_dates_is_an_error(tmp_path):
    config = "calendar:\n  collections:\n    homeworks:\n      dates: {}\n"
    project = write_calendar_project(tmp_path / "project", config)

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert str(excinfo.value) == (
        f"{project / 'automata.yaml'}:4: calendar.collections.homeworks.dates: "
        "Expected a mapping of metadata keys (whose dates to show) to labels, but "
        "got a dict."
    )


def test_an_invalid_color_is_an_error(tmp_path):
    config = _CALENDAR_CONFIG.replace('"#123456"', "red")
    project = write_calendar_project(tmp_path / "project", config)

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert str(excinfo.value) == (
        f"{project / 'automata.yaml'}:8: calendar.collections.labs.color: Expected "
        'a color like "#4e79a7", but got the string "red".'
    )


# labels ===============================================================================


def test_a_plain_collection_label_is_an_error_when_the_config_is_read(tmp_path):
    config = _CALENDAR_CONFIG.replace("        due:\n", "        due: HW due\n")
    project = write_calendar_project(tmp_path / "project", config)

    with pytest.raises(Error) as excinfo:
        Automata(project)

    message = str(excinfo.value)
    assert message.startswith(
        f"{project / 'automata.yaml'}:6: calendar.collections.homeworks.dates.due: "
    )
    assert "template" in message


def test_an_undefined_name_in_a_label_is_reported_when_the_calendar_is_made(
    tmp_path,
):
    config = _CALENDAR_CONFIG.replace("publication.metadata", "publicaton.metadata")
    project = write_calendar_project(tmp_path / "project", config)
    # reading automata.yaml doesn't evaluate the label
    automata = Automata(project)

    with pytest.raises(Error) as excinfo:
        automata.calendar(all_weeks=True, current_time=JAN_15)

    assert str(excinfo.value) == (
        f"{project / 'automata.yaml'}:5: calendar.collections.homeworks.dates."
        "released: 'publicaton' is undefined. Did you mean \"publication\"? (for "
        'publication "hw01")'
    )


def test_a_label_evaluating_to_a_template_marker_is_not_evaluated_again(tmp_path):
    config = _CALENDAR_CONFIG.replace(
        "        due:\n", '        due: !template "${ vars.literal }"\n'
    )
    project = write_calendar_project(
        tmp_path / "project", "vars: {literal: !raw '${ x }'}\n" + config
    )

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert _days_with_entries(calendar)[date(2025, 1, 10)] == ["${ x }"]


# colors ===============================================================================


def test_collections_have_their_configured_color_or_a_palette_color(calendar):
    colors = calendar.colors

    assert colors["labs"] == "#123456"
    assert colors["homeworks"].startswith("#")
    assert colors["homeworks"] != colors["labs"]


def test_colors_do_not_depend_on_filtering(tmp_path):
    project = write_calendar_project(tmp_path / "project")
    automata = Automata(project)

    all_colors = automata.calendar(all_weeks=True, current_time=JAN_15).colors
    homeworks_only = automata.calendar(
        all_weeks=True, categories=["homeworks"], current_time=JAN_15
    )

    assert homeworks_only.colors["homeworks"] == all_colors["homeworks"]


# renderings ===========================================================================


def test_the_calendar_as_a_dict_is_json(calendar):
    data = calendar.to_dict()

    assert json.loads(json.dumps(data)) == data
    assert data["weeks"][0]["start"] == "2025-01-06"
    assert data["weeks"][0]["days"][4]["entries"] == [
        {
            "type": "publication",
            "category": "homeworks",
            "label": "hw01 due",
            "when": "2025-01-10T23:59:00",
            "all_day": False,
            "past": True,
            "publication": "hw01",
            "key": "due",
        }
    ]
    assert data["categories"] == ["homeworks", "labs"]
    assert data["colors"]["labs"] == "#123456"


# the Powerline (Nerd Font) glyphs that round off the ends of a pill
_CAP_LEFT, _CAP_RIGHT = "\ue0b6", "\ue0b4"


def _terminal_text(calendar, width=220):
    console = Console(file=io.StringIO(), width=width, record=True)
    console.print(calendar.rich_table())
    return console.export_text()


def _segment(calendar, text, width=220):
    """The first rendered piece of the terminal calendar containing *text*."""
    console = Console(width=width, color_system="truecolor", force_terminal=True)
    return next(s for s in console.render(calendar.rich_table()) if text in s.text)


def test_the_calendar_renders_in_the_terminal(calendar):
    text = _terminal_text(calendar)

    assert "Mon" in text and "Sun" in text
    assert "Homework 1 released" in text
    assert "23:59" in text


def test_the_calendar_renders_as_an_html_page(calendar):
    html = calendar.to_html()

    assert html.startswith("<!doctype html>")
    assert "Homework 2 released" in html
    assert "#123456" in html


def test_the_calendar_renders_as_an_html_fragment(calendar):
    html = calendar.to_html(standalone=False)

    assert "<html" not in html
    assert "<table" in html
    assert "hw02 due" in html


def test_the_calendar_renders_as_a_pdf(calendar, tmp_path):
    path = tmp_path / "calendar.pdf"

    pages = calendar.write_pdf(path)

    assert pages == 1
    assert path.read_bytes().startswith(b"%PDF")


def test_a_long_calendar_renders_as_a_multi_page_pdf(tmp_path):
    project = write_calendar_project(tmp_path / "project")
    for n in range(3, 40):
        day = f"{datetime(2025, 1, 6) + timedelta(days=3 * n):%Y-%m-%d}"
        _publication(
            project / "homeworks" / f"hw{n:02}",
            {"number": n, "released": f"{day} 09:00:00", "due": f"{day} 23:59:00"},
        )

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert calendar.write_pdf(tmp_path / "calendar.pdf") > 1


def _pdf_text(path: Path) -> str:
    """The text drawn in the PDF at *path* (its content streams, inflated)."""
    import zlib

    data = path.read_bytes()
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S)
    text = []
    for stream in streams:
        try:
            content = zlib.decompress(stream)
        except zlib.error:
            content = stream
        text += re.findall(rb"\((.*?)\) ?Tj", content)
    return " ".join(t.decode("latin-1") for t in text)


def test_every_rendering_starts_its_days_on_the_courses_weekday(tmp_path):
    calendar = Automata(_thursday_project(tmp_path)).calendar(
        all_weeks=True, current_time=JAN_15
    )

    header = _terminal_text(calendar).splitlines()
    day_line = next(line for line in header if "Thu" in line)
    assert day_line.index("Thu") < day_line.index("Fri") < day_line.index("Wed")
    assert re.search(
        r"<th>Thu</th>\s*<th>Fri</th>.*<th>Wed</th>", calendar.to_html(), re.S
    )
    calendar.write_pdf(tmp_path / "calendar.pdf")
    pdf = _pdf_text(tmp_path / "calendar.pdf")
    assert pdf.index("WEEK") < pdf.index("THU") < pdf.index("FRI") < pdf.index("WED")


def test_json_weeks_are_the_courses_weeks(tmp_path):
    calendar = Automata(_thursday_project(tmp_path)).calendar(
        all_weeks=True, current_time=JAN_15
    )

    data = calendar.to_dict()

    assert [(w["start"], w["number"]) for w in data["weeks"]] == [
        ("2025-01-02", 1),
        ("2025-01-09", 2),
        ("2025-01-16", 3),
        ("2025-01-23", 4),
    ]
    assert "week_start" not in data


def test_icalendar_by_default_has_the_dates_from_the_current_course_week_on(
    tmp_path,
):
    # Wednesday Jan 15 is in the course week starting Thursday Jan 9, so the
    # labs' Jan 8 is left out, and hw01's Jan 10 due date is in
    project = _thursday_project(tmp_path)

    ics = Automata(project).calendar(current_time=JAN_15).to_ics()

    assert "hw01/due" in ics
    assert "lab01/date" not in ics


def test_an_event_across_two_course_weeks_is_on_both_and_one_icalendar_event(
    tmp_path, machine_in_utc
):
    # Tuesday Jan 14 to Friday Jan 17 crosses from the course week of Thursday
    # Jan 9 into that of Thursday Jan 16
    events = (
        "  events:\n    holidays:\n      dates:\n"
        "        - {label: Break, date: 2025-01-14, end: 2025-01-17}\n"
        "        - {label: Talk, date: 2025-01-15 at 16:00:00}\n"
    )
    project = _thursday_project(tmp_path, _CALENDAR_CONFIG + events)

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    on = {
        week.start: [d.date for d in week.days if "Break" in str(d.entries)]
        for week in calendar.weeks
    }
    assert on[date(2025, 1, 9)] == [date(2025, 1, 14), date(2025, 1, 15)]
    assert on[date(2025, 1, 16)] == [date(2025, 1, 16), date(2025, 1, 17)]
    events_ = _events(calendar.to_ics())
    breaks = [e for e in events_ if "SUMMARY:Break" in e]
    assert len(breaks) == 1
    assert "DTSTART;VALUE=DATE:20250114\r\n" in breaks[0]
    assert "DTEND;VALUE=DATE:20250118\r\n" in breaks[0]
    talk = next(e for e in events_ if "SUMMARY:Talk" in e)
    assert "DTSTART:20250116T000000Z\r\n" in talk


# row heights ==========================================================================


def test_every_week_is_as_tall_as_the_busiest(calendar):
    assert calendar.max_entries == 1


def test_html_rows_are_the_same_height(calendar):
    import re

    heights = re.findall(
        r'<tr class="week-row" style="height: ([\d.]+)em">', calendar.to_html()
    )

    assert len(heights) == len(calendar.weeks)
    assert len(set(heights)) == 1


def test_terminal_rows_are_the_same_height(calendar):
    lines = _terminal_text(calendar).splitlines()
    # each week's row is between two separators (the first under the header)
    separators = [i for i, line in enumerate(lines) if line.startswith(("├", "╰"))]
    heights = {b - a for a, b in zip(separators, separators[1:], strict=False)}

    assert len(separators) == len(calendar.weeks) + 1
    assert len(heights) == 1


# which weeks are shown ================================================================


def test_by_default_the_calendar_starts_with_the_current_week(tmp_path):
    # Jan 15 is a Wednesday: its course week starts on Monday Jan 13
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(current_time=JAN_15)

    assert [week.start for week in calendar.weeks] == [
        date(2025, 1, 13),
        date(2025, 1, 20),
    ]
    assert _days_with_entries(calendar) == {
        date(2025, 1, 20): ["Homework 2 released"],
        date(2025, 1, 24): ["hw02 due"],
    }


def test_from_overrides_the_default_start(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(start=date(2025, 1, 1), current_time=JAN_15)

    assert calendar.weeks[0].start == date(2024, 12, 30)


def test_a_calendar_with_no_dates_from_this_week_on_has_no_weeks(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(current_time=datetime(2025, 3, 1))

    assert calendar.weeks == []


# the HTML legend ======================================================================


def test_html_entries_name_their_category(calendar):
    import re

    html = calendar.to_html()

    assert re.search(r'<div class="entry[^"]*" data-category="labs"', html)


def test_the_html_legend_toggles_categories(calendar):
    html = calendar.to_html(standalone=False)

    assert '<button type="button" data-category="homeworks" aria-pressed="true"' in html
    # the script that hides and shows a collection's entries is in the fragment,
    # so that it works when the calendar is embedded in another page
    assert "<script>" in html
    assert "aria-pressed" in html.split("<script>")[1]


# today ================================================================================


def test_today_is_highlighted_by_default(calendar):
    html = calendar.to_html()

    # Jan 15 is today
    assert '<td class="today"><div class="date">Jan 15</div>' in html
    assert ".automata-calendar td.today { background:" in html


def test_highlighting_today_can_be_turned_off(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True, highlight_today=False, current_time=JAN_15
    )

    assert 'class="today"' not in calendar.to_html()
    assert f"{_CAP_LEFT}Jan 15" not in _terminal_text(calendar)


# past days ============================================================================


def test_past_days_are_grayed_out(calendar):
    html = calendar.to_html()

    # Jan 15 is today: Jan 14 is past, Jan 16 isn't
    assert '<td class="past-day"><div class="date">Jan 14</div>' in html
    assert '<td><div class="date">Jan 16</div>' in html
    assert ".automata-calendar td.past-day { background:" in html


def test_past_days_are_grayed_out_even_without_highlighting_today(tmp_path):
    project = write_calendar_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True, highlight_today=False, current_time=JAN_15
    )

    assert '<td class="past-day"><div class="date">Jan 14</div>' in calendar.to_html()


def test_html_week_numbers_are_bold_but_not_their_dates(tmp_path):
    from test_course import _calendar_project

    calendar = Automata(_calendar_project(tmp_path)).calendar(all_weeks=True)
    html = calendar.to_html()

    assert (
        '<th class="week">Week 1<br><span class="week-date">Jan 6</span></th>' in html
    )
    assert ".automata-calendar .week-date { font-weight: normal;" in html


def test_html_labels_are_darker_than_past_days(calendar):
    import re

    html = calendar.to_html()
    # (the light theme's colors, which come first)
    labels = re.search(r"--cal-label: (#\w+);", html)[1]
    past = re.search(r"--cal-past: (#\w+);", html)[1]

    def lightness(color):
        return sum(int(color[i : i + 2], 16) for i in (1, 3, 5))

    assert lightness(labels) < lightness(past)


def test_the_html_page_has_a_light_and_dark_toggle(calendar):
    html = calendar.to_html()

    assert '<button type="button" class="theme-toggle"' in html
    # the choice overrides the system's, in either direction
    assert ':root[data-theme="dark"]' in html
    assert ':root:not([data-theme="light"])' in html
    assert "localStorage" in html


def test_the_html_fragment_has_no_theme_toggle(calendar):
    # an embedded calendar follows its page's theme
    assert "theme-toggle" not in calendar.to_html(standalone=False)


# the terminal =========================================================================


def test_terminal_today_is_a_pill(calendar):
    assert f"{_CAP_LEFT}Jan 15{_CAP_RIGHT}" in _terminal_text(calendar)
    assert _segment(calendar, "Jan 15").style.bgcolor is not None


def test_terminal_past_days_are_dim(calendar):
    assert _segment(calendar, "Jan 14").style.dim
    assert not (_segment(calendar, "Jan 16").style or Style()).dim


def test_terminal_future_entries_are_pills_in_their_collections_color(calendar):
    from rich.color import Color

    segment = _segment(calendar, "Homework 2 released")

    assert segment.style.bgcolor == Color.parse(calendar.colors["homeworks"])
    assert f"{_CAP_LEFT}Homework 2 released" in _terminal_text(calendar)


def test_terminal_past_entries_are_dim_and_not_pills(calendar):
    segment = _segment(calendar, "Homework 1 released")

    assert segment.style.dim
    assert segment.style.bgcolor is None


def test_terminal_entries_are_shortened_at_word_boundaries(calendar):
    import re

    # at this width, "Homework 1 released 09:00" doesn't fit in a column
    text = _segment(calendar, "Homework", width=130).text.strip()

    assert re.fullmatch(r"Homework( \d)?…", text)


# iCalendar ============================================================================


def _events(ics):
    return [block for block in ics.split("BEGIN:VEVENT\r\n")[1:]]


def test_the_calendar_renders_as_icalendar(calendar):
    ics = calendar.to_ics()

    assert ics.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:")
    assert ics.endswith("END:VCALENDAR\r\n")
    assert "X-WR-CALNAME:Test\\, Winter 2025\r\n" in ics
    entries = [e for w in calendar.weeks for d in w.days for e in d.entries]
    assert len(_events(ics)) == len(entries)


def test_icalendar_timed_dates_are_in_utc(calendar, machine_in_utc):
    # (converted from the course's time zone, Los Angeles: 09:00 is 17:00 UTC)
    event = next(e for e in _events(calendar.to_ics()) if "hw01/released" in e)

    assert "DTSTART:20250106T170000Z\r\n" in event
    assert "SUMMARY:Homework 1 released\r\n" in event


def test_icalendar_dates_without_times_are_all_day(calendar):
    event = next(e for e in _events(calendar.to_ics()) if "lab01/date" in e)

    assert "DTSTART;VALUE=DATE:20250108\r\n" in event
    assert "DTEND;VALUE=DATE:20250109\r\n" in event


def test_icalendar_events_have_stable_ids(calendar, tmp_path):
    # so that a calendar app subscribed to the file updates events when dates
    # change, rather than duplicating them
    event = next(e for e in _events(calendar.to_ics()) if "lab01" in e)

    assert "UID:labs/lab01/date@test-winter-2025.automata\r\n" in event
    assert "CATEGORIES:labs\r\n" in event


def test_icalendar_text_is_escaped_and_long_lines_are_folded(tmp_path):
    label = "Lab: setup, tools; and a label long enough that its line must be folded"
    config = _CALENDAR_CONFIG.replace(
        "        date:\n", f'        date: !template "{label}"\n'
    )
    project = write_calendar_project(tmp_path / "project", config)

    ics = Automata(project).calendar(all_weeks=True, current_time=JAN_15).to_ics()

    lines = ics.split("\r\n")
    assert all(len(line.encode()) <= 75 for line in lines)
    unfolded = ics.replace("\r\n ", "")
    assert f"SUMMARY:{label.replace(',', '\\,').replace(';', '\\;')}\r\n" in unfolded


# standalone events ====================================================================

_EVENTS_CONFIG = """\
  events:
    exams:
      color: "#e15759"
      dates:
        - label: Midterm
          date: 2025-01-14
        - label: Final
          date: ${ vars.final } at 08:00:00
    holidays:
      dates:
        - label: Break
          date: 2025-01-16
          end: 2025-01-17
"""


def write_events_project(project: Path, events: str = _EVENTS_CONFIG) -> Path:
    """The calendar project, with exams on Jan 14 and Jan 23 (08:00), and a
    break from Jan 16 through Jan 17."""
    return write_calendar_project(
        project, "vars: {final: 2025-01-23}\n" + _CALENDAR_CONFIG + events
    )


def _entries(calendar):
    return [e for w in calendar.weeks for d in w.days for e in d.entries]


def _event_error(tmp_path, events: str) -> str:
    project = write_events_project(tmp_path / "project", events)
    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(all_weeks=True, current_time=JAN_15)
    return str(excinfo.value).replace(str(project / "automata.yaml"), "automata.yaml")


def test_events_are_placed_on_their_days(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    days = _days_with_entries(calendar)
    assert days[date(2025, 1, 14)] == ["Midterm"]
    assert days[date(2025, 1, 23)] == ["Final"]
    # a multi-day event is on each of its days
    assert days[date(2025, 1, 16)] == ["Break"]
    assert days[date(2025, 1, 17)] == ["Break"]


def test_events_are_all_day_unless_given_a_time(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    entries = {e.label: e for e in _entries(calendar)}
    assert entries["Midterm"].all_day is True
    assert entries["Final"].all_day is False
    assert entries["Final"].when == datetime(2025, 1, 23, 8, 0)
    assert entries["Final"].text == "Final 08:00"


def test_publication_entries_know_their_publication(calendar):
    due = next(e for e in _entries(calendar) if e.label == "hw01 due")

    assert isinstance(due, PublicationEntry)
    assert (due.category, due.collection, due.publication, due.key) == (
        "homeworks",
        "homeworks",
        "hw01",
        "due",
    )


def test_event_entries_know_their_group_and_position(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    final = next(e for e in _entries(calendar) if e.label == "Final")
    assert isinstance(final, EventEntry)
    assert (final.category, final.position, final.end) == ("exams", 1, None)


def test_event_entries_as_dicts(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    entry = next(e for e in _entries(calendar) if e.label == "Break")
    assert entry.to_dict() == {
        "type": "event",
        "category": "holidays",
        "label": "Break",
        "when": "2025-01-16T00:00:00",
        "all_day": True,
        "past": False,
        "position": 0,
        "end": "2025-01-17",
    }


def test_a_multi_day_event_is_past_only_after_its_last_day(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True, current_time=datetime(2025, 1, 17, 12, 0)
    )

    assert all(not e.past for e in _entries(calendar) if e.label == "Break")


def test_event_dates_can_be_phrases(tmp_path):
    events = (
        "  events:\n    exams:\n      dates:\n"
        "        - {label: Quiz, date: first monday after 2025-01-01}\n"
    )
    project = write_events_project(tmp_path / "project", events)

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    # (all-day, so before the homework's release at 09:00)
    assert _days_with_entries(calendar)[date(2025, 1, 6)] == [
        "Quiz",
        "Homework 1 released",
    ]


def test_event_labels_are_plain_values_read_with_the_config(tmp_path):
    events = (
        "  events:\n    exams:\n      dates:\n"
        '        - label: "${ course.name } Midterm"\n'
        "          date: 2025-01-14\n"
    )
    project = write_events_project(tmp_path / "project", events)

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert _days_with_entries(calendar)[date(2025, 1, 14)] == ["Test Midterm"]


def test_a_template_event_label_is_an_error_when_the_config_is_read(tmp_path):
    events = (
        "  events:\n    exams:\n      dates:\n"
        '        - label: !template "${ course.name } Midterm"\n'
        "          date: 2025-01-14\n"
    )
    project = write_events_project(tmp_path / "project", events)

    with pytest.raises(Error) as excinfo:
        Automata(project)

    message = str(excinfo.value)
    assert message.startswith(
        f"{project / 'automata.yaml'}:15: calendar.events.exams.dates.0.label: "
    )
    assert "not a template" in message


def test_a_calendar_can_have_only_events(tmp_path):
    project = write_calendar_project(
        tmp_path / "project",
        "calendar:\n  events:\n    exams:\n      dates:\n"
        "        - {label: Midterm, date: 2025-01-14}\n",
    )

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert _days_with_entries(calendar) == {date(2025, 1, 14): ["Midterm"]}
    assert calendar.categories == ["exams"]


def test_event_groups_are_categories_like_collections(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    assert calendar.categories == ["exams", "holidays", "homeworks", "labs"]
    assert calendar.colors["exams"] == "#e15759"
    assert calendar.colors["holidays"].startswith("#")
    assert len(set(calendar.colors.values())) == 4


def test_filtering_by_an_event_group(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True, categories=["holidays"], current_time=JAN_15
    )

    assert _days_with_entries(calendar) == {
        date(2025, 1, 16): ["Break"],
        date(2025, 1, 17): ["Break"],
    }


def test_filtering_by_key_leaves_out_events(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True, keys=["due"], current_time=JAN_15
    )

    assert {e.label for e in _entries(calendar)} == {"hw01 due", "hw02 due"}


def test_filtering_by_dates_keeps_the_days_of_a_multi_day_event_in_range(tmp_path):
    project = write_events_project(tmp_path / "project")

    calendar = Automata(project).calendar(
        all_weeks=True,
        start=date(2025, 1, 17),
        end=date(2025, 1, 17),
        current_time=JAN_15,
    )

    assert _days_with_entries(calendar) == {date(2025, 1, 17): ["Break"]}


def test_an_event_is_one_icalendar_event_even_over_several_days(tmp_path):
    project = write_events_project(tmp_path / "project")
    calendar = Automata(project).calendar(all_weeks=True, current_time=JAN_15)

    breaks = [e for e in _events(calendar.to_ics()) if "SUMMARY:Break" in e]

    assert len(breaks) == 1
    assert "DTSTART;VALUE=DATE:20250116\r\n" in breaks[0]
    assert "DTEND;VALUE=DATE:20250118\r\n" in breaks[0]
    assert "UID:holidays/0@test-winter-2025.automata\r\n" in breaks[0]
    assert "CATEGORIES:holidays\r\n" in breaks[0]


def test_html_event_entries_name_their_category(tmp_path):
    project = write_events_project(tmp_path / "project")

    html = Automata(project).calendar(all_weeks=True, current_time=JAN_15).to_html()

    assert 'data-category="exams"' in html
    assert 'title="exams"' in html


def test_the_old_calendar_shape_is_an_error_when_the_config_is_read(tmp_path):
    config = "calendar:\n  homeworks:\n    dates:\n      due:\n"
    project = write_calendar_project(tmp_path / "project", config)

    with pytest.raises(Error) as excinfo:
        Automata(project)

    assert str(excinfo.value) == (
        f"{project / 'automata.yaml'}:2: calendar.homeworks: Dictionary contains "
        'unexpected extra key "homeworks".'
    )


def test_a_category_not_in_the_calendar_config_lists_the_event_groups_too(tmp_path):
    project = write_events_project(tmp_path / "project")

    with pytest.raises(Error) as excinfo:
        Automata(project).calendar(
            all_weeks=True, categories=["lectures"], current_time=JAN_15
        )

    assert str(excinfo.value) == (
        'The calendar has no "lectures". Its collections are: homeworks, labs; '
        "its event groups are: exams, holidays."
    )


def test_an_event_group_named_like_a_collection_is_an_error(tmp_path):
    events = (
        "  events:\n    labs:\n      dates:\n        - {label: X, date: 2025-01-14}\n"
    )

    assert _event_error(tmp_path, events) == (
        "automata.yaml:13: calendar.events.labs: The calendar has both a collection "
        'and an event group named "labs".'
    )


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (
            "{date: 2025-01-14}",
            "calendar.events.exams.dates.0.label: Dictionary is missing required key "
            '"label".',
        ),
        (
            "{label: X, date: 2025-01-14, time: noon}",
            "calendar.events.exams.dates.0.time: Dictionary contains unexpected "
            'extra key "time".',
        ),
        (
            "{label: X, date: someday}",
            'calendar.events.exams.dates.0.date: Cannot read "someday" as a date',
        ),
        (
            "{label: X, date: 2025-01-14, end: 2025-01-13}",
            "calendar.events.exams.dates.0.end: The event ends (2025-01-13) before "
            "it starts (2025-01-14).",
        ),
        (
            '{label: X, date: "2025-01-14 09:00:00", end: 2025-01-15}',
            "calendar.events.exams.dates.0.end: An event with an end is all-day, "
            'but "date" has a time.',
        ),
    ],
)
def test_an_invalid_event_is_an_error(tmp_path, event, expected):
    events = f"  events:\n    exams:\n      dates:\n        - {event}\n"

    assert expected in _event_error(tmp_path, events)


def test_event_dates_must_be_a_list(tmp_path):
    events = "  events:\n    exams:\n      dates:\n        midterm: 2025-01-14\n"

    assert _event_error(tmp_path, events).endswith(
        "calendar.events.exams.dates: Expected a list, but got a dict with key "
        '"midterm".'
    )


def test_an_event_group_with_no_events_is_an_error(tmp_path):
    events = "  events:\n    exams:\n      dates: []\n"

    assert _event_error(tmp_path, events) == (
        "automata.yaml:14: calendar.events.exams.dates: Expected a list of events, "
        'each with a "label" and a "date", but got a list.'
    )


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


def entries(calendar) -> list:
    """The calendar's entries, day by day (a multi-day one on each day)."""
    return [e for week in calendar.weeks for day in week.days for e in day.entries]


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
_AFTER_BOTH = datetime(2026, 11, 1, 9, 30, tzinfo=UTC)  # 01:30 PST


def test_a_time_in_the_repeated_hour_before_now_is_past(tmp_path):
    # given events at 08:45Z and 09:15Z, in the repeated hour
    root = write_project(tmp_path / "project", _FALL_BACK)

    # when the calendar is made at 09:30Z, after both
    calendar = Automata(root).calendar(all_weeks=True, current_time=_AFTER_BOTH)

    # then both are past
    assert {e.label: e.past for e in entries(calendar)} == {"A": True, "B": True}


def test_times_in_the_repeated_hour_are_in_order(tmp_path):
    # given events at 08:45Z (A) and 09:15Z (B), in the repeated hour
    root = write_project(tmp_path / "project", _FALL_BACK)

    # when the calendar is made
    calendar = Automata(root).calendar(all_weeks=True, current_time=_AFTER_BOTH)

    # then A, the earlier, comes first
    assert [e.label for e in entries(calendar)] == ["A", "B"]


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
    now = datetime(2026, 10, 1)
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


def test_filtering_by_key_leaves_event_groups_out_of_the_legend(tmp_path):
    # given a calendar with homework due dates and exams
    root = write_project(
        tmp_path / "project",
        _HOMEWORKS_AND_EXAMS,
        homeworks={"hw01": "'2026-10-02 23:59:00'"},
    )

    # when only due dates are shown (which leaves out events)
    calendar = Automata(root).calendar(
        all_weeks=True, keys=["due"], current_time=datetime(2026, 10, 1)
    )

    # then the legend has only the homeworks
    assert {e.category for e in entries(calendar)} == {"homeworks"}
    assert calendar.categories == ["homeworks"]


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
        current_time=datetime(2026, 10, 1),
    )

    # then the legend lists exams once
    assert calendar.categories == ["exams"]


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
        Automata(root).calendar(all_weeks=True, current_time=datetime(2026, 10, 1))

    # then the error names the collection there is
    message = str(excinfo.value)
    assert 'There is no collection "homework"' in message
    assert message.endswith("The collections are: homeworks.")
