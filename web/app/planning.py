"""Rules about the plan: deadlines, conflicts, suggestions and the Today page.

Nothing here is saved. Everything is worked out from the stored rows each time,
so an edit in one place can never leave an old answer somewhere else.
"""
from datetime import date, datetime, time, timedelta

from . import scheduler
from .db import all_rows, get_settings, one_row
from .occurrences import Block, at, expand, holidays_between

HORIZON_DAYS = 60       # how far ahead the scheduler looks
DEFAULT_STEP_MINUTES = 30


# ---------- wording ----------

def say_time(moment):
    return moment.strftime("%I:%M %p").lstrip("0").lower()


def say_day(moment):
    return f"{moment.strftime('%a')} {moment.day} {moment.strftime('%b')}"


def say_minutes(count):
    hours, rest = divmod(int(count), 60)
    return " ".join(p for p in (f"{hours} h" if hours else "", f"{rest} min" if rest or not hours else "") if p)


# ---------- assignments ----------

def cutoff(assignment):
    """The moment the work must be finished. Date-only means the end of that day."""
    if assignment["due_time"]:
        return at(assignment["due_date"], assignment["due_time"])
    return datetime.combine(date.fromisoformat(assignment["due_date"]) + timedelta(days=1), time())


def say_due(assignment):
    moment = at(assignment["due_date"], assignment["due_time"] or "00:00")
    return f"{say_day(moment)}, {say_time(moment)}" if assignment["due_time"] else f"{say_day(moment)} (date only)"


def status_label(assignment):
    if assignment["status"] == "submitted":
        return "Submitted"
    if assignment["work_completed_at"]:
        return "Work complete, awaiting submission"
    return "In progress" if assignment["status"] == "in_progress" else "To do"


def work_done(assignment):
    return assignment["status"] == "submitted" or bool(assignment["work_completed_at"])


def load_assignments(conn, only=None):
    """Assignments with their steps, subject and the values worked out from them."""
    where, args = ("WHERE a.id = ?", [only]) if only else ("", [])
    rows = all_rows(conn, f"""
        SELECT a.*, s.name AS subject_name, s.code AS subject_code, s.color
        FROM assignments a JOIN subjects s ON s.id = a.subject_id {where}
        ORDER BY a.due_date, COALESCE(a.due_time, '24:00'), a.created_at""", *args)
    steps, focused = {}, {}
    for step in all_rows(conn, "SELECT * FROM steps ORDER BY position, id"):
        steps.setdefault(step["assignment_id"], []).append(step)
    for row in all_rows(conn, "SELECT assignment_id, SUM(focused_seconds) AS total FROM focus_sessions WHERE ended_at IS NOT NULL GROUP BY assignment_id"):
        focused[row["assignment_id"]] = (row["total"] or 0) // 60
    default = get_settings(conn)["session_minutes"]
    for a in rows:
        a["steps"] = steps.get(a["id"], [])
        a["focused_minutes"] = focused.get(a["id"], 0)
        a["status_label"] = status_label(a)
        a["work_done"] = work_done(a)
        a["due_label"] = say_due(a)
        a["remaining_minutes"], a["estimate_is_guess"] = remaining_minutes(a, default)
    return rows


def remaining_minutes(assignment, default):
    """Work still to do, and whether that number is our guess or the student's."""
    if assignment["work_done"]:
        return 0, False
    if assignment["steps"]:
        left = [s for s in assignment["steps"] if not s["completed_at"]]
        guess = any(not s["estimated_minutes"] for s in left)
        return sum(s["estimated_minutes"] or DEFAULT_STEP_MINUTES for s in left), guess
    estimate = assignment["estimated_minutes"]
    return max(15, (estimate or default) - assignment["focused_minutes"]), not estimate


# ---------- sessions and conflicts ----------

def load_sessions(conn, only=None):
    where, args = ("WHERE w.id = ?", [only]) if only else ("", [])
    rows = all_rows(conn, f"""
        SELECT w.*, a.title AS assignment_title, a.due_date, a.due_time, a.status, a.work_completed_at,
               a.subject_id, s.name AS subject_name, s.code AS subject_code, s.color,
               t.title AS step_title, t.completed_at AS step_completed_at
        FROM work_sessions w
        JOIN assignments a ON a.id = w.assignment_id
        JOIN subjects s ON s.id = a.subject_id
        LEFT JOIN steps t ON t.id = w.step_id {where}
        ORDER BY w.start_date, w.start_time""", *args)
    for row in rows:
        row["start"] = at(row["start_date"], row["start_time"])
        row["end"] = row["start"] + timedelta(minutes=row["duration_minutes"])
        row["done"] = work_done(row) or bool(row["step_completed_at"])
        row["title"] = f"{row['step_title']} ({row['assignment_title']})" if row["step_title"] else row["assignment_title"]
    return rows


def exam_blocks(conn, first, last):
    """Exams with a known time. An exam without a time is shown but blocks nothing."""
    blocks = []
    for row in all_rows(conn, """SELECT e.*, s.name AS subject_name FROM exams e JOIN subjects s ON s.id = e.subject_id
                                 WHERE start_time IS NOT NULL AND exam_date BETWEEN ? AND ?""", first.isoformat(), last.isoformat()):
        start = at(row["exam_date"], row["start_time"])
        blocks.append(Block("exam", row["id"], row["title"], start, start + timedelta(minutes=row["duration_minutes"] or 180)))
    return blocks


def commitments(conn, start, end, sessions=None, skip_session=None):
    """Everything that makes the student unavailable between two moments."""
    first, last = start.date() - timedelta(days=1), end.date()
    blocks = expand(conn, first, last) + exam_blocks(conn, first, last)
    for s in load_sessions(conn) if sessions is None else sessions:
        if not s["done"] and s["id"] != skip_session:
            blocks.append(Block("session", s["id"], s["title"], s["start"], s["end"]))
    return [b for b in blocks if b.overlaps(start, end)]


KIND_WORDS = {"class": "class", "busy": "personal block", "exam": "exam", "session": "work session"}


def problems(session, blocks):
    """What is wrong with this session's time, in words the student can act on."""
    found = []
    for block in blocks:
        if (block.kind, block.id) != ("session", session["id"]) and block.overlaps(session["start"], session["end"]):
            found.append({"kind": block.kind, "message":
                          f"Overlaps {KIND_WORDS[block.kind]} {block.title}, {say_time(block.start)} to {say_time(block.end)}"})
    if session["end"] > cutoff(session):
        found.append({"kind": "deadline", "message": f"Ends after the deadline, {say_due(session)}"})
    return found


def add_problems(conn, sessions, now):
    """Mark each open session as conflicted, unfinished or fine."""
    open_ones = [s for s in sessions if not s["done"]]
    upcoming = [s for s in open_ones if s["end"] > now]
    blocks = commitments(conn, min(s["start"] for s in upcoming), max(s["end"] for s in upcoming), sessions) if upcoming else []
    latest = {}
    for s in open_ones:
        key = (s["assignment_id"], s["step_id"])
        latest[key] = max(latest.get(key, s["start"]), s["start"])
    for s in sessions:
        s["problems"] = problems(s, blocks) if not s["done"] and s["end"] > now else []
        # A past session only needs replanning if nothing later covers the same work.
        replaced = latest.get((s["assignment_id"], s["step_id"]), s["start"]) > s["start"]
        s["unfinished"] = not s["done"] and s["end"] <= now and not replaced
    return sessions


def suggest_for(conn, now, assignment_id, step_id=None, duration=None, skip_session=None, declined=()):
    """Ask the scheduler for a time and explain the answer."""
    settings = get_settings(conn)
    a = load_assignments(conn, assignment_id)[0]
    step = next((s for s in a["steps"] if s["id"] == step_id), None)
    guessed = False
    if not duration:
        own = step["estimated_minutes"] if step else a["estimated_minutes"]
        duration = own or (DEFAULT_STEP_MINUTES if step else settings["session_minutes"])
        guessed = not own
    limit = cutoff(a)
    horizon = min(limit, now + timedelta(days=HORIZON_DAYS))
    blocks = commitments(conn, now, horizon, skip_session=skip_session) if horizon > now else []
    others = sum(s["estimated_minutes"] or DEFAULT_STEP_MINUTES for s in a["steps"] if not s["completed_at"] and s["id"] != step_id) if step else 0
    declined_ranges = [(d, d + timedelta(minutes=duration)) for d in declined]
    found = scheduler.suggest(now, horizon, duration, settings["study_hours"], [(b.start, b.end) for b in blocks], declined_ranges, others)

    def slot(start, length=duration):
        end = start + timedelta(minutes=length)
        return {"date": start.date().isoformat(), "time": start.strftime("%H:%M"), "minutes": length,
                "label": f"{say_day(start)}, {say_time(start)} to {say_time(end)}"}

    answer = {
        "slot": None, "reason": "", "minutes": duration, "minutes_guessed": guessed, "due_label": say_due(a),
        "assumption": None if a["due_time"] else "No due time was given, so this assumes you can work until the end of the due date. Add a due time for a precise cutoff.",
        "options": [slot(o) for o in found["options"]],
        "split": [slot(start, length) for start, length in found["split"]],
        "shortfall": None,
    }
    if found["slot"]:
        answer["slot"] = slot(found["slot"])
        reason = f"This is your earliest free {say_minutes(duration)} within your study hours, clear of classes, exams, personal blocks and other sessions."
        reason += f" It leaves {say_minutes(found['free_after'])} free before the deadline ({say_due(a)})"
        if others:
            reason += f" for the other steps, which need about {say_minutes(others)}." if found["leaves_room"] else f", but the other steps need about {say_minutes(others)}, so time is tight."
        else:
            reason += "."
        answer["reason"] = reason
    else:
        free = say_minutes(found["free_minutes"])
        answer["shortfall"] = {"kind": found["shortfall"], "message": {
            "past": f"The deadline ({say_due(a)}) has passed. Change the due date if you got an extension, or submit what you have.",
            "too_little": f"This needs {say_minutes(duration)}, but only {free} is free in your study hours before {say_due(a)}. Shorten the work, move another commitment or widen your study hours.",
            "declined": "You have passed on every slot that fits before the deadline. Look at them again or pick a time yourself.",
            "no_single_gap": f"No single {say_minutes(duration)} gap is left before {say_due(a)}, though {free} is free in smaller pieces. " + ("You can split the work." if found["split"] else "Those pieces are too short to use well. Move another commitment."),
        }[found["shortfall"]]}
    return answer


# ---------- calendar ----------

def item(kind, row_id, title, day, start=None, end=None, **extra):
    return {"kind": kind, "id": row_id, "title": title, "date": day, "start": start, "end": end, **extra}


def weekly_classes(rows):
    """Group regular periods only when they share a weekday and term dates."""
    return _join_lab_periods(rows, weekly=True)


def _join_lab_periods(items, *, weekly=False):
    """Group contiguous labs for display. Keep source IDs and times for individual edits."""
    result = []
    ending = {}
    start, end = ("start_time", "end_time") if weekly else ("start", "end")
    for entry in items:  # callers supply start order within each date or weekday
        if weekly:
            lab = entry["component"] == "lab"
            key = (entry["weekday"], entry["subject_id"], entry["start_date"], entry["end_date"])
        else:
            lab = entry["kind"] == "class" and entry["subject"]["component"] == "lab"
            key = (entry["date"], entry["subject"]["id"]) if lab else None
        block = ending.pop((*key, entry[start]), None) if lab else None
        if block is None:
            block = entry.copy()
            result.append(block)
            if weekly:
                block["slots"] = []
        else:
            if "periods" not in block:
                block["periods"] = [block.copy()]
            block["periods"].append(entry)
            block[end] = entry[end]
            if not weekly:
                block["changed"] |= entry["changed"]
            block["room"] = " → ".join(dict.fromkeys(p["room"] for p in block["periods"] if p["room"]))
        if weekly and entry["slot"]:
            block["slots"].append(entry["slot"])
        if lab:
            ending[(*key, block[end])] = block
    return result


def calendar_items(conn, first, last, now):
    """Everything to draw between two dates, in one shape for every view."""
    colors = {s["id"]: s for s in all_rows(conn, "SELECT id, code, name, color, component FROM subjects")}
    items = []
    for holiday in holidays_between(conn, first, last):
        day = max(first, date.fromisoformat(holiday["start_date"]))
        until = min(last, date.fromisoformat(holiday["end_date"]))
        while day <= until:
            items.append(item("holiday", holiday["id"], holiday["title"], day.isoformat(),
                              start_date=holiday["start_date"], end_date=holiday["end_date"]))
            day += timedelta(days=1)
    for b in expand(conn, first, last):
        subject = colors.get(b.extra["subject_id"])
        items.append(item(b.kind, b.id, b.title, b.start.date().isoformat(), b.start.strftime("%H:%M"), b.end.strftime("%H:%M"),
                          subject=subject, room=b.extra["room"], recurring=b.extra["recurring"],
                          occurrence_date=b.extra["occurrence_date"], changed=b.extra["changed"]))
    items = _join_lab_periods(items)
    for e in all_rows(conn, "SELECT * FROM exams WHERE exam_date BETWEEN ? AND ?", first.isoformat(), last.isoformat()):
        end = (at(e["exam_date"], e["start_time"]) + timedelta(minutes=e["duration_minutes"] or 180)).strftime("%H:%M") if e["start_time"] else None
        items.append(item("exam", e["id"], e["title"], e["exam_date"], e["start_time"], end, subject=colors[e["subject_id"]], room=e["room"]))
    for a in load_assignments(conn):
        if first.isoformat() <= a["due_date"] <= last.isoformat():
            items.append(item("deadline", a["id"], a["title"], a["due_date"], a["due_time"], None, subject=colors[a["subject_id"]],
                              done=a["status"] == "submitted", status_label=a["status_label"]))
    for s in add_problems(conn, load_sessions(conn), now):
        if s["start"].date() <= last and s["end"].date() >= first:
            items.append(item("session", s["id"], s["title"], s["start_date"], s["start_time"], s["end"].strftime("%H:%M"),
                              subject=colors[s["subject_id"]], done=s["done"], assignment_id=s["assignment_id"], step_id=s["step_id"],
                              minutes=s["duration_minutes"], problems=[p["message"] for p in s["problems"]], unfinished=s["unfinished"]))
    return sorted(items, key=lambda i: (i["date"], i["start"] or "", i["title"]))


# ---------- Today ----------

def session_view(s):
    return {"id": s["id"], "title": s["title"], "assignment_id": s["assignment_id"], "step_id": s["step_id"], "date": s["start_date"],
            "time": s["start_time"], "minutes": s["duration_minutes"], "done": s["done"], "due_label": say_due(s),
            "label": f"{say_day(s['start'])}, {say_time(s['start'])} to {say_time(s['end'])}",
            "problems": [p["message"] for p in s.get("problems", [])], "unfinished": s.get("unfinished", False)}


def today(conn, now):
    settings = get_settings(conn)
    day = now.date()
    sessions = add_problems(conn, load_sessions(conn), now)
    assignments = [a for a in load_assignments(conn) if a["status"] != "submitted"]
    week = calendar_items(conn, day, day + timedelta(days=7), now)
    current = now.strftime("%H:%M")

    next_class = next((i for i in week if i["kind"] == "class" and (i["date"], i["end"]) > (day.isoformat(), current)), None)
    # Before the term starts, show the return date instead of next week's class card.
    classes_resume = None
    holidays = [i for i in week if i["kind"] == "holiday" and i["date"] == day.isoformat()]
    if next_class and next_class["date"] > day.isoformat() and (holidays or not one_row(
        conn, "SELECT 1 FROM class_meetings WHERE start_date <= ? AND (end_date IS NULL OR end_date >= ?) LIMIT 1",
        day.isoformat(), day.isoformat()
    )):
        classes_resume = next_class["date"]
        next_class = None
    actions = [rank(a, sessions, now) for a in assignments]
    actions.sort(key=lambda x: x["urgency"])
    order = settings["today_order"]
    if order["date"] == day.isoformat():
        place = {row_id: n for n, row_id in enumerate(order["ids"])}
        actions.sort(key=lambda x: place.get(x["assignment_id"], len(place)))

    free = free_now(conn, now, settings, sessions)
    if free:
        free["fits"] = [{"assignment_id": x["assignment_id"], "step_id": x["step_id"], "title": x["next_title"], "minutes": x["next_minutes"]}
                        for x in actions if x["next_minutes"] and x["next_minutes"] <= free["minutes"]][:3]
    return {
        "date": day.isoformat(), "time": current,
        "next_class": next_class,
        "classes_resume": classes_resume,
        "holidays": holidays,
        "free_now": free,
        "schedule": [i for i in week if i["date"] == day.isoformat() and i["kind"] not in ("deadline", "holiday")],
        "replan": [session_view(s) for s in sessions if s["problems"] or s["unfinished"]],
        "actions": actions,
        "exams": [i for i in week if i["kind"] == "exam" and (i["date"], i["end"] or "24:00") > (day.isoformat(), current)],
        "own_order": order["date"] == day.isoformat() and bool(order["ids"]),
        "deadlines": [{"assignment_id": a["id"], "title": a["title"], "due_label": a["due_label"], "due_date": a["due_date"], "due_time": a["due_time"],
                       "status_label": a["status_label"], "color": a["color"], "subject_name": a["subject_name"], "overdue": cutoff(a) <= now}
                      for a in assignments if a["due_date"] <= (day + timedelta(days=7)).isoformat()],
    }


def free_now(conn, now, settings, sessions):
    """If the student is free right now, how long have they got?"""
    midnight = datetime.combine(now.date() + timedelta(days=1), time())
    blocks = [b for b in commitments(conn, now, midnight, sessions) if b.kind != "session"]
    gap = next((g for g in scheduler.free_gaps(now, midnight, settings["study_hours"], [(b.start, b.end) for b in blocks]) if g[0] <= now), None)
    if not gap or scheduler.minutes(gap) < 10:
        return None
    following = next((b for b in sorted(blocks, key=lambda b: b.start) if b.start == gap[1]), None)
    return {"minutes": scheduler.minutes(gap), "until": gap[1].strftime("%H:%M"), "then": following.title if following else "the end of your study hours"}


def rank(a, sessions, now):
    """How urgent one assignment is, and a sentence saying why."""
    limit = cutoff(a)
    hours = (limit - now).total_seconds() / 3600
    mine = [s for s in sessions if s["assignment_id"] == a["id"] and not s["done"]]
    planned = sum(s["duration_minutes"] for s in mine if s["end"] > now and s["end"] <= limit)
    missing = max(0, a["remaining_minutes"] - planned)
    soon = next((s for s in mine if s["start_date"] == now.date().isoformat() and s["end"] > now), None)
    step = next((s for s in a["steps"] if not s["completed_at"]), None)
    if soon and soon["step_id"]:
        step = next((s for s in a["steps"] if s["id"] == soon["step_id"]), step)

    steps_done = bool(a["steps"]) and not step and not a["work_done"]
    needs_replan = any(s["problems"] or s["unfinished"] for s in mine)
    if hours <= 0:
        level, reason = 0, f"Overdue since {say_due(a)}. Submit it, or change the date if you have an extension."
    elif a["work_done"]:
        level, reason = (1 if hours <= 48 else 6), f"The work is done but not submitted. Due {say_due(a)}."
    elif steps_done:
        level, reason = (1 if hours <= 48 else 4), f"All steps are done. Mark the work complete, then submit it. Due {say_due(a)}."
    elif soon and soon["start"] <= now:
        level, reason = 1, f"You planned to work on this now, until {say_time(soon['end'])}."
    elif hours <= 72 and missing:
        level, reason = 2, f"Due {say_due(a)}. It needs about {say_minutes(a['remaining_minutes'])} and only {say_minutes(planned)} is planned."
    elif needs_replan:
        level, reason = 3, f"A planned session needs a new time. Due {say_due(a)}."
    elif soon:
        level, reason = 3, f"Planned for today at {say_time(soon['start'])}. Due {say_due(a)}."
    elif missing:
        level, reason = 4, f"Due {say_due(a)}. {say_minutes(missing)} of work has no time planned yet."
    else:
        level, reason = 5, f"Due {say_due(a)}. Enough time is planned."
    # What it takes to finish the next piece: one step, or the whole assignment.
    next_minutes = 0 if a["work_done"] else (step["estimated_minutes"] or DEFAULT_STEP_MINUTES) if step else a["remaining_minutes"]
    return {
        "assignment_id": a["id"], "step_id": step["id"] if step and not a["work_done"] else None, "title": a["title"],
        "next_title": f"{step['title']} ({a['title']})" if step and not a["work_done"] else a["title"],
        "next_minutes": next_minutes, "subject_name": a["subject_name"], "color": a["color"], "reason": reason,
        "status_label": a["status_label"], "work_done": a["work_done"], "steps_done": steps_done, "overdue": hours <= 0, "short_of_time": bool(missing) and 0 < hours <= 72,
        "urgency": [level, limit.isoformat()],
    }
