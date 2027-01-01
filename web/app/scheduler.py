"""Find time to work. Plain rules, no AI, no database.

Give these functions the busy times and they return the same answer every
time, which makes them easy to test and easy to explain to a student.
"""
from datetime import datetime, time, timedelta

STEP = 15  # suggestions start on a quarter hour


def round_up(moment):
    moment = moment.replace(second=0, microsecond=0)
    extra = moment.minute % STEP
    return moment + timedelta(minutes=STEP - extra) if extra else moment


def free_gaps(start, end, study_hours, busy):
    """Free stretches inside study hours, as (start, end) pairs.

    study_hours: {"weekday": ["09:00", "21:00"], "weekend": [...]}
    busy: (start, end) pairs, in any order, overlaps allowed.
    """
    gaps = []
    busy = sorted(busy)
    day = start.date()
    while day <= end.date():
        opens, closes = study_hours["weekend" if day.weekday() >= 5 else "weekday"]
        cursor = max(start, datetime.combine(day, time.fromisoformat(opens)))
        finish = min(end, datetime.combine(day, time.fromisoformat(closes)))
        for busy_start, busy_end in busy:
            if busy_end <= cursor or busy_start >= finish:
                continue
            if busy_start > cursor:
                gaps.append((cursor, busy_start))
            cursor = max(cursor, busy_end)
        if cursor < finish:
            gaps.append((cursor, finish))
        day += timedelta(days=1)
    return gaps


def minutes(gap):
    return int((gap[1] - gap[0]).total_seconds() // 60)


def slots_in(gap, duration, declined):
    """Possible start times in one gap, skipping anything the student declined."""
    length = timedelta(minutes=duration)
    start = round_up(gap[0])
    while start + length <= gap[1]:
        clash = next((d for d in declined if d[0] < start + length and start < d[1]), None)
        if clash:
            start = round_up(clash[1])
            continue
        yield start
        start += length


def suggest(now, cutoff, duration, study_hours, busy, declined=(), still_to_plan=0):
    """Pick the earliest gap that fits, and say what is left after it.

    still_to_plan is the time needed by the other unfinished steps. The result
    is a dict; "slot" is None when nothing fits and "shortfall" says why.
    """
    gaps = free_gaps(now, cutoff, study_hours, busy) if cutoff > now else []
    total = sum(minutes(g) for g in gaps)
    options = []
    for gap in gaps:
        for number, start in enumerate(slots_in(gap, duration, declined)):
            if number < 2:                      # at most two choices from one long gap
                options.append(start)
    result = {"slot": None, "options": options[:8], "free_minutes": total, "shortfall": None, "split": []}

    if options:
        slot = options[0]
        end = slot + timedelta(minutes=duration)
        left = sum(minutes((max(g[0], end), g[1])) for g in gaps if g[1] > end)
        result.update(slot=slot, free_after=left, leaves_room=left >= still_to_plan)
        return result

    if cutoff <= now:
        result["shortfall"] = "past"
    elif total < duration:
        result["shortfall"] = "too_little"
    elif declined and any(True for g in gaps for _ in slots_in(g, duration, ())):
        result["shortfall"] = "declined"
    else:
        result["shortfall"] = "no_single_gap"
        result["split"] = split(gaps, duration)
    return result


def split(gaps, duration):
    """Cover the work with several shorter sessions, earliest first."""
    parts = []
    for gap in gaps:
        start = round_up(gap[0])
        usable = int((gap[1] - start).total_seconds() // 60)
        use = min(usable, duration)
        if use >= STEP:
            parts.append((start, use))
            duration -= use
        if duration <= 0:
            return parts
    return []                                   # the usable pieces do not add up
