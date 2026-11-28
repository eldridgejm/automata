"""Tests for bugs in the calendar, the schedule and the course time zone.

Each test asserts the correct behavior and is marked xfail(strict=True) until
its bug is fixed.
"""

import datetime
import re
from pathlib import Path

import pytest

from automata import Automata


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
