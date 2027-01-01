"""The slot-finding rules on their own. No database needed."""
from datetime import datetime

from app import scheduler

HOURS = {"weekday": ["09:00", "21:00"], "weekend": ["10:00", "20:00"]}


def t(day, clock):
    return datetime.fromisoformat(f"2026-01-{day:02d}T{clock}")


def find(now, cutoff, minutes, busy=(), **more):
    return scheduler.suggest(now, cutoff, minutes, HOURS, busy, **more)


def test_earliest_gap_on_a_quarter_hour():
    assert find(t(5, "10:07"), t(9, "17:00"), 60)["slot"] == t(5, "10:15")


def test_never_outside_study_hours_or_after_the_deadline():
    assert find(t(5, "20:30"), t(9, "17:00"), 60)["slot"] == t(6, "09:00")      # not 8:30 pm to 9:30 pm
    assert find(t(10, "06:00"), t(11, "17:00"), 60)["slot"] == t(10, "10:00")   # weekend hours
    result = find(t(5, "09:00"), t(5, "09:45"), 60)
    assert result["slot"] is None and result["shortfall"] == "too_little"


def test_skips_busy_time_even_when_it_overlaps():
    busy = [(t(5, "09:00"), t(5, "11:00")), (t(5, "10:00"), t(5, "12:30")), (t(5, "13:00"), t(5, "14:00"))]
    assert find(t(5, "08:00"), t(9, "17:00"), 60, busy)["slot"] == t(5, "14:00")
    assert find(t(5, "08:00"), t(9, "17:00"), 30, busy)["slot"] == t(5, "12:30")


def test_a_gap_that_exactly_fits_is_used():
    busy = [(t(5, "09:00"), t(5, "10:00")), (t(5, "11:00"), t(5, "21:00"))]
    assert find(t(5, "09:00"), t(5, "21:00"), 60, busy)["slot"] == t(5, "10:00")


def test_declined_slots_are_not_offered_again():
    declined = [(t(5, "09:00"), t(5, "10:00"))]
    assert find(t(5, "09:00"), t(5, "12:00"), 60, declined=declined)["slot"] == t(5, "10:00")
    everything = [(t(5, "09:00"), t(5, "12:00"))]
    assert find(t(5, "09:00"), t(5, "12:00"), 60, declined=everything)["shortfall"] == "declined"


def test_split_when_only_short_gaps_are_left():
    busy = [(t(5, "09:30"), t(5, "10:00")), (t(5, "10:30"), t(5, "21:00"))]
    result = find(t(5, "09:00"), t(5, "21:00"), 60, busy)
    assert result["shortfall"] == "no_single_gap"
    assert result["split"] == [(t(5, "09:00"), 30), (t(5, "10:00"), 30)]


def test_says_when_other_steps_will_not_fit():
    assert find(t(5, "09:00"), t(5, "12:00"), 60, still_to_plan=120)["leaves_room"] is True
    assert find(t(5, "09:00"), t(5, "12:00"), 60, still_to_plan=121)["leaves_room"] is False


def test_past_deadline():
    assert find(t(6, "09:00"), t(5, "12:00"), 60)["shortfall"] == "past"
