"""Unit tests for the automata.util.weeks module."""

import datetime

from automata.util.weeks import (
    Week,
    find_week,
    make_n_weeks,
    order_weeks_by_recency,
)

# ============================================================================
# Week class tests
# ============================================================================


def test_week_initialization():
    """Test that Week is initialized correctly."""
    start = datetime.date(2024, 1, 1)
    week = Week(number=1, start_date=start)

    assert week.number == 1
    assert week.start_date == start


def test_week_contains_date_within_week():
    """Test that contains() returns True for dates within the week."""
    start = datetime.date(2024, 1, 1)  # Monday
    week = Week(number=1, start_date=start)

    # Test dates within the week (7 days from start, exclusive end)
    assert week.contains(datetime.date(2024, 1, 1))  # First day
    assert week.contains(datetime.date(2024, 1, 3))  # Middle of week
    assert week.contains(datetime.date(2024, 1, 7))  # Last day (Sunday)


def test_week_contains_date_outside_week():
    """Test that contains() returns False for dates outside the week."""
    start = datetime.date(2024, 1, 1)  # Monday
    week = Week(number=1, start_date=start)

    # Test dates outside the week
    assert not week.contains(datetime.date(2023, 12, 31))  # Day before
    assert not week.contains(datetime.date(2024, 1, 8))  # Next week


def test_week_contains_boundary_conditions():
    """Test boundary conditions for contains()."""
    start = datetime.date(2024, 1, 1)
    week = Week(number=1, start_date=start)

    # Exactly at start (inclusive)
    assert week.contains(start)

    # Exactly 7 days later (exclusive)
    end = start + datetime.timedelta(weeks=1)
    assert not week.contains(end)


# ============================================================================
# make_n_weeks() tests
# ============================================================================


def test_make_n_weeks_with_correct_numbers():
    """Test that weeks are generated with incrementing numbers."""
    start = datetime.date(2024, 1, 1)
    weeks = make_n_weeks(start, n=3, first_week_number=1)

    assert weeks[0].number == 1
    assert weeks[1].number == 2
    assert weeks[2].number == 3


def test_make_n_weeks_with_correct_dates():
    """Test that weeks are generated with incrementing dates."""
    start = datetime.date(2024, 1, 1)
    weeks = make_n_weeks(start, n=3, first_week_number=1)

    assert weeks[0].start_date == datetime.date(2024, 1, 1)
    assert weeks[1].start_date == datetime.date(2024, 1, 8)
    assert weeks[2].start_date == datetime.date(2024, 1, 15)


def test_make_n_weeks_with_custom_first_week_number():
    """Test that first_week_number parameter works correctly."""
    start = datetime.date(2024, 1, 1)
    weeks = make_n_weeks(start, n=2, first_week_number=5)

    assert weeks[0].number == 5
    assert weeks[1].number == 6


# ============================================================================
# order_weeks_by_recency() tests
# ============================================================================


def test_order_weeks_by_recency_past_weeks_most_recent_first():
    """Test that past weeks are ordered with most recent first."""
    weeks = [
        Week(1, datetime.date(2024, 1, 1)),
        Week(2, datetime.date(2024, 1, 8)),
        Week(3, datetime.date(2024, 1, 15)),
    ]

    current = datetime.date(2024, 1, 20)
    past, future = order_weeks_by_recency(weeks, current)

    # All weeks are in the past, should be reversed
    assert len(past) == 3
    assert len(future) == 0
    assert past[0].number == 3
    assert past[1].number == 2
    assert past[2].number == 1


def test_order_weeks_by_recency_future_weeks_soonest_first():
    """Test that future weeks are ordered with soonest first."""
    weeks = [
        Week(1, datetime.date(2024, 1, 15)),
        Week(2, datetime.date(2024, 1, 8)),
        Week(3, datetime.date(2024, 1, 1)),
    ]

    current = datetime.date(2023, 12, 31)
    past, future = order_weeks_by_recency(weeks, current)

    # All weeks are in the future, should be sorted ascending
    assert len(past) == 0
    assert len(future) == 3
    assert future[0].number == 3
    assert future[1].number == 2
    assert future[2].number == 1


def test_order_weeks_by_recency_mixed_past_and_future():
    """Test ordering with mix of past and future weeks."""
    weeks = [
        Week(1, datetime.date(2024, 1, 1)),
        Week(2, datetime.date(2024, 1, 8)),
        Week(3, datetime.date(2024, 1, 15)),
        Week(4, datetime.date(2024, 1, 22)),
        Week(5, datetime.date(2024, 1, 29)),
    ]

    current = datetime.date(2024, 1, 16)
    past, future = order_weeks_by_recency(weeks, current)

    # Week 3 (Jan 15) is past, weeks 4, 5 are future
    assert len(past) == 3  # weeks 1, 2, 3
    assert len(future) == 2  # weeks 4, 5

    # Past weeks should be most recent first
    assert past[0].number == 3
    assert past[1].number == 2
    assert past[2].number == 1

    # Future weeks should be soonest first
    assert future[0].number == 4
    assert future[1].number == 5


def test_order_weeks_by_recency_empty_list():
    """Test ordering an empty list of weeks."""
    weeks = []
    current = datetime.date(2024, 1, 1)
    past, future = order_weeks_by_recency(weeks, current)

    assert past == []
    assert future == []


def test_order_weeks_by_recency_single_week():
    """Test ordering a single week."""
    weeks = [Week(1, datetime.date(2024, 1, 1))]
    current = datetime.date(2024, 1, 5)
    past, future = order_weeks_by_recency(weeks, current)

    assert len(past) == 1
    assert len(future) == 0
    assert past[0].number == 1


# ============================================================================
# find_week() tests
# ============================================================================


def test_find_week_finds_current():
    """Test finding the week that contains current_date."""
    weeks = [
        Week(1, datetime.date(2024, 1, 1)),
        Week(2, datetime.date(2024, 1, 8)),
        Week(3, datetime.date(2024, 1, 15)),
    ]

    current = datetime.date(2024, 1, 10)
    current_week = find_week(weeks, current)

    assert current_week is not None
    assert current_week.number == 2


def test_find_week_returns_none_when_not_found():
    """Test that None is returned when date is outside all weeks."""
    weeks = [
        Week(1, datetime.date(2024, 1, 1)),
        Week(2, datetime.date(2024, 1, 8)),
    ]

    current = datetime.date(2024, 2, 1)
    current_week = find_week(weeks, current)

    assert current_week is None


def test_find_week_on_start_date():
    """Test finding week when current_date is exactly the start date."""
    weeks = [
        Week(1, datetime.date(2024, 1, 1)),
        Week(2, datetime.date(2024, 1, 8)),
    ]

    current = datetime.date(2024, 1, 1)
    current_week = find_week(weeks, current)

    assert current_week is not None
    assert current_week.number == 1


def test_find_week_empty_weeks_list():
    """Test with empty weeks list."""
    weeks = []
    current = datetime.date(2024, 1, 1)
    current_week = find_week(weeks, current)

    assert current_week is None


def test_find_week_first_matching():
    """Test that it returns the first week when multiple weeks could match."""
    # Edge case: overlapping weeks (shouldn't happen normally but test behavior)
    weeks = [
        Week(1, datetime.date(2024, 1, 1)),
        Week(2, datetime.date(2024, 1, 3)),  # Overlapping week
    ]

    current = datetime.date(2024, 1, 5)
    current_week = find_week(weeks, current)

    # Should return the first matching week
    assert current_week.number == 1
