"""In-app reminders, worked out fresh every time they are asked for.

Because the list comes from the current deadlines and sessions, moving a date
or submitting the work replaces or removes its reminders with no extra step.
"""
import json
from datetime import timedelta

from . import clock
from .db import all_rows, get_settings
from .occurrences import at
from .planning import cutoff, load_assignments, load_sessions, say_day, say_minutes, say_time


def offsets_for(assignment, settings):
    own = assignment["reminder_offsets"]
    return sorted(json.loads(own) if own else settings["deadline_offsets"], reverse=True)


def deadline_times(assignment, settings):
    """(minutes before, when it fires). A date-only deadline counts from 9 am that day."""
    anchor = at(assignment["due_date"], assignment["due_time"] or "09:00")
    return [(offset, anchor - timedelta(minutes=offset)) for offset in offsets_for(assignment, settings)]


def due_reminders(conn, now):
    """Reminders whose time has come, newest first, and not hidden by the student."""
    settings = get_settings(conn)
    zone = settings["timezone"]
    state = {row["key"]: row for row in all_rows(conn, "SELECT * FROM reminder_state")}
    found = []

    for a in load_assignments(conn):
        if a["status"] == "submitted":
            continue
        fired = [(offset, when) for offset, when in deadline_times(a, settings) if when <= now]
        if cutoff(a) <= now:
            fired.append((0, cutoff(a)))
        if fired:                               # only the latest one, so a deadline never alerts twice at once
            offset, when = max(fired, key=lambda f: f[1])
            overdue = cutoff(a) <= now
            found.append({
                "key": f"deadline:{a['id']}:{a['due_date']}T{a['due_time'] or ''}:{offset}", "kind": "deadline",
                "assignment_id": a["id"], "step_id": None, "session_id": None, "title": a["title"], "when": when,
                "message": f"Overdue since {a['due_label']}" if overdue else f"Due {a['due_label']}",
                "note": "The work is done. Submit it, then mark it submitted here." if a["work_done"] else "",
                "work_done": a["work_done"],
            })

    before = timedelta(minutes=settings["session_offset"])
    for s in load_sessions(conn):
        if s["done"] or s["start"] - before > now or s["end"] < now - timedelta(days=2):
            continue
        found.append({
            "key": f"session:{s['id']}:{s['start_date']}T{s['start_time']}", "kind": "session",
            "assignment_id": s["assignment_id"], "step_id": s["step_id"], "session_id": s["id"], "title": s["title"], "when": s["start"] - before,
            "message": f"Planned session ended {say_day(s['end'])} at {say_time(s['end'])}" if s["end"] <= now
                       else f"Planned for {say_time(s['start'])}, {say_minutes(s['duration_minutes'])}",
            "note": "", "work_done": False,
        })

    shown = []
    for r in found:
        saved = state.get(r["key"]) or {}
        if saved.get("dismissed") or (saved.get("hidden_until") and clock.parse_stamp(saved["hidden_until"]) > clock.now_utc()):
            continue
        # Seen for the first time well after it was due: the app was closed.
        first_seen = clock.to_local(saved["seen_at"], zone) if saved.get("seen_at") else now
        r["missed"] = first_seen - r["when"] > timedelta(minutes=5)
        r["seen"] = bool(saved.get("seen_at"))
        r["when_label"] = f"{say_day(r['when'])}, {say_time(r['when'])}"
        r["when"] = r["when"].isoformat(timespec="minutes")
        shown.append(r)
    return sorted(shown, key=lambda r: r["when"], reverse=True)


def schedule_for(assignment, settings, now):
    """The full reminder list for one assignment, for its details page."""
    if assignment["status"] == "submitted":
        return []
    return [{"label": f"{say_day(when)}, {say_time(when)}", "offset": offset, "passed": when <= now}
            for offset, when in deadline_times(assignment, settings)]
