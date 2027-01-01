"""The only place Semesterly asks what time it is.

Keeping this in one file lets the tests move time forward on purpose, so
reminders and timers can be checked without waiting for hours.
"""
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_offset = timedelta(0)


def test_clock_enabled():
    """The clock can only be moved when this variable is set by a test."""
    return os.environ.get("SEMESTERLY_TEST_CLOCK") == "1"


def set_test_time(moment):
    global _offset
    if not test_clock_enabled():
        raise RuntimeError("The test clock is off.")
    _offset = moment - datetime.now(timezone.utc)


def now_utc():
    return datetime.now(timezone.utc) + (_offset if test_clock_enabled() else timedelta(0))


def stamp(moment=None):
    """A UTC moment as text for an *_at column, e.g. 2026-01-09T11:30:00Z."""
    return (moment or now_utc()).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def local_now(time_zone):
    """The student's wall-clock time, without a zone, to compare with the plan."""
    return now_utc().astimezone(ZoneInfo(time_zone)).replace(tzinfo=None, second=0, microsecond=0)


def to_local(text, time_zone):
    return parse_stamp(text).astimezone(ZoneInfo(time_zone)).replace(tzinfo=None)
