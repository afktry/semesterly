"""The focus timer.

Only the start time and the pauses are stored. The time left is calculated from
the clock, so closing the tab or refreshing cannot make it drift.
"""
from . import clock
from .db import all_rows, one_row


def elapsed_seconds(row):
    stop = clock.parse_stamp(row["ended_at"] or row["paused_at"] or clock.stamp())
    seconds = int((stop - clock.parse_stamp(row["started_at"])).total_seconds()) - row["paused_seconds"]
    return max(0, min(seconds, row["planned_minutes"] * 60))


def view(conn, row):
    if not row:
        return None
    a = one_row(conn, "SELECT title, status, work_completed_at FROM assignments WHERE id = ?", row["assignment_id"])
    step = one_row(conn, "SELECT title, completed_at FROM steps WHERE id = ?", row["step_id"]) if row["step_id"] else None
    elapsed = elapsed_seconds(row)
    left = row["planned_minutes"] * 60 - elapsed
    state = "ended" if row["ended_at"] else "expired" if left <= 0 else "paused" if row["paused_at"] else "running"
    return {
        "id": row["id"], "assignment_id": row["assignment_id"], "step_id": row["step_id"],
        "title": step["title"] if step else a["title"], "assignment_title": a["title"],
        "planned_minutes": row["planned_minutes"], "elapsed_seconds": elapsed, "seconds_left": left, "state": state,
        "work_done": a["status"] == "submitted" or bool(a["work_completed_at"]) or bool(step and step["completed_at"]),
    }


def active(conn):
    """The timer that has not been ended yet, if there is one."""
    return one_row(conn, "SELECT * FROM focus_sessions WHERE ended_at IS NULL ORDER BY started_at DESC LIMIT 1")


def grown_today(conn, time_zone, today):
    """One plant per finished focus session today, sized by the minutes focused."""
    rows = all_rows(conn, "SELECT ended_at, focused_seconds FROM focus_sessions WHERE ended_at IS NOT NULL ORDER BY ended_at DESC LIMIT 60")
    return [r["focused_seconds"] // 60 for r in reversed(rows)
            if r["focused_seconds"] >= 60 and clock.to_local(r["ended_at"], time_zone).date() == today]
