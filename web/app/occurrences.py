"""Turn weekly classes and personal blocks into real dates.

The calendar, the conflict checks and the scheduler all call `expand`, so they
can never disagree about when a class happens.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from .db import all_rows


@dataclass
class Block:
    """Something that takes up time, from start to end (student's local time)."""
    kind: str
    id: str
    title: str
    start: datetime
    end: datetime
    extra: dict = field(default_factory=dict)

    def overlaps(self, start, end):
        return self.start < end and start < self.end


def at(day, clock_time):
    """Join '2026-01-09' and '17:00' into one datetime."""
    return datetime.combine(date.fromisoformat(day), time.fromisoformat(clock_time))


def _dates(row, weekdays, first, last):
    begin = max(first, date.fromisoformat(row["start_date"]))
    finish = min(last, date.fromisoformat(row["end_date"])) if row["end_date"] else last
    day = begin
    while day <= finish:
        if day.weekday() in weekdays:
            yield day.isoformat()
        day += timedelta(days=1)


def holidays_between(conn, first, last):
    return all_rows(conn, """SELECT * FROM holidays WHERE start_date <= ? AND end_date >= ?
                             ORDER BY start_date, end_date, title""", last.isoformat(), first.isoformat())


def expand(conn, first, last):
    """Every class and personal block between two dates (inclusive)."""
    breaks = holidays_between(conn, first, last)
    changes = {}
    for row in all_rows(conn, "SELECT * FROM occurrence_exceptions"):
        changes.setdefault((row["owner_type"], row["owner_id"]), {})[row["occurrence_date"]] = row

    sources = []
    for row in all_rows(conn, """SELECT m.*, s.name AS subject_name, s.code AS subject_code, s.color
                                 FROM class_meetings m JOIN subjects s ON s.id = m.subject_id"""):
        sources.append(("class", row, {row["weekday"]}, row["subject_name"]))
    for row in all_rows(conn, "SELECT * FROM busy_blocks"):
        if row["weekdays"]:
            sources.append(("busy", row, {int(d) for d in row["weekdays"].split(",")}, row["title"]))
        else:
            one_day = {**row, "end_date": row["start_date"]}
            sources.append(("busy", one_day, set(range(7)), row["title"]))

    blocks = []
    for kind, row, weekdays, title in sources:
        exceptions = changes.get((kind, row["id"]), {})

        def add(day, normal_day, start, end, room, changed):
            # Apply breaks to the actual date, including one-off moves. A class
            # moved out of a break still takes place on its replacement date.
            if kind == "class" and any(h["start_date"] <= day <= h["end_date"] for h in breaks):
                return
            blocks.append(Block(kind, row["id"], title, at(day, start), at(day, end), {
                "occurrence_date": normal_day,
                "changed": changed,
                "room": room or "",
                "recurring": kind == "class" or bool(row.get("weekdays")),
                "subject_id": row.get("subject_id"),
            }))

        for day in _dates(row, weekdays, first, last):
            if day not in exceptions:
                add(day, day, row["start_time"], row["end_time"], row.get("room"), False)
        for normal_day, change in exceptions.items():
            day = change["new_date"] or normal_day
            if not change["cancelled"] and first.isoformat() <= day <= last.isoformat():
                room = change["new_room"] if change["new_room"] is not None else row.get("room")
                add(day, normal_day, change["new_start"] or row["start_time"], change["new_end"] or row["end_time"], room, True)
    return sorted(blocks, key=lambda b: (b.start, b.end))
