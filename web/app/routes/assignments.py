"""Assignments, their smaller steps, and planned work sessions."""
import json
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from .. import clock, planning, reminders
from ..db import all_rows, changing, get_db, get_settings, one_row
from ..occurrences import at
from ..removal import delete_assignment
from ..validation import DateText, Link, LongText, NewId, TimeText, Title, fail

router = APIRouter(prefix="/api")
Minutes = Field(default=None, ge=5, le=6000)
Offsets = Field(default=None, max_length=6)


class NewAssignment(BaseModel):
    id: NewId                       # made once per form by the browser; see add_assignment
    title: Title
    subject_id: str = Field(min_length=1)
    due_date: DateText
    due_time: TimeText | None = None
    instructions: LongText = ""
    link: Link = ""
    estimated_minutes: int | None = Minutes


class AssignmentEdit(BaseModel):
    title: Title | None = None
    subject_id: str | None = None
    due_date: DateText | None = None
    due_time: TimeText | None = None
    instructions: LongText | None = None
    link: Link | None = None
    estimated_minutes: int | None = Minutes
    reminder_offsets: list[int] | None = Offsets


class NewStep(BaseModel):
    id: NewId
    title: Title
    estimated_minutes: int | None = Minutes


class StepEdit(BaseModel):
    title: Title | None = None
    estimated_minutes: int | None = Minutes
    completed: bool | None = None


class NewSession(BaseModel):
    id: NewId
    assignment_id: str
    step_id: str | None = None
    date: DateText
    time: TimeText
    minutes: int = Field(ge=5, le=720)
    allow_problems: bool = False


class SessionEdit(BaseModel):
    date: DateText
    time: TimeText
    minutes: int = Field(ge=5, le=720)
    allow_problems: bool = False


class Part(BaseModel):
    id: NewId
    date: DateText
    time: TimeText
    minutes: int = Field(ge=5, le=720)


class SplitPlan(BaseModel):
    assignment_id: str
    step_id: str | None = None
    replaces: str | None = None     # the session these shorter ones take over from
    parts: list[Part] = Field(min_length=1, max_length=12)


def local_now(conn):
    return clock.local_now(get_settings(conn)["timezone"])


def find(conn, assignment_id):
    """One assignment with everything its details page shows."""
    found = planning.load_assignments(conn, assignment_id)
    if not found:
        fail(404, "That assignment no longer exists.")
    a = found[0]
    settings, now = get_settings(conn), local_now(conn)
    a["reminders"] = reminders.schedule_for(a, settings, now)
    a["reminder_offsets"] = reminders.offsets_for(a, settings)
    a["overdue"] = a["status"] != "submitted" and planning.cutoff(a) <= now
    sessions = planning.add_problems(conn, planning.load_sessions(conn), now)
    a["sessions"] = [planning.session_view(s) for s in sessions if s["assignment_id"] == assignment_id]
    a["resources"] = all_rows(conn, "SELECT id, kind, title, url, mime, size FROM resources WHERE assignment_id = ? ORDER BY created_at", assignment_id)
    return a


def reply(conn, assignment_id, change):
    return {"item": find(conn, assignment_id), "change": change.summary() if change else None}


def need_subject(conn, subject_id):
    if not one_row(conn, "SELECT 1 FROM subjects WHERE id = ?", subject_id):
        fail(422, "Choose a subject.", fields={"subject_id": "Choose a subject."})


# ---------- assignments ----------

@router.get("/assignments")
def list_assignments(conn=Depends(get_db, scope="function")):
    now = local_now(conn)
    rows = planning.load_assignments(conn)
    for a in rows:
        a["overdue"] = a["status"] != "submitted" and planning.cutoff(a) <= now
    return rows


@router.get("/assignments/{assignment_id}")
def get_assignment(assignment_id: str, conn=Depends(get_db, scope="function")):
    return find(conn, assignment_id)


@router.post("/assignments")
def add_assignment(body: NewAssignment, conn=Depends(get_db, scope="function")):
    """Save a new assignment.

    The browser makes the id once per form. If Save is pressed twice, or a
    retry follows a lost reply, the same id arrives again and we return the
    assignment that is already there instead of making a copy.
    """
    need_subject(conn, body.subject_id)
    with changing(conn, f"Added {body.title}") as change:
        if not one_row(conn, "SELECT 1 FROM assignments WHERE id = ?", body.id):
            change.insert("assignments", {**body.model_dump(), "created_at": clock.stamp()})
    return reply(conn, body.id, change)


@router.patch("/assignments/{assignment_id}")
def edit_assignment(assignment_id: str, body: AssignmentEdit, conn=Depends(get_db, scope="function")):
    before = find(conn, assignment_id)
    fields = body.model_dump(exclude_unset=True)
    for name in ("title", "subject_id", "due_date", "instructions", "link"):
        if name in fields and fields[name] is None:
            del fields[name]
    if "subject_id" in fields:
        need_subject(conn, fields["subject_id"])
    if fields.get("reminder_offsets") is not None:
        if any(not 0 <= n <= 60 * 24 * 60 for n in fields["reminder_offsets"]):
            fail(422, "Reminders can be up to 60 days before the deadline.")
        fields["reminder_offsets"] = json.dumps(sorted(set(fields["reminder_offsets"]), reverse=True))
    moved = fields.get("due_date", before["due_date"]) != before["due_date"] or ("due_time" in fields and fields["due_time"] != before["due_time"])
    with changing(conn, f"{'Moved the deadline of' if moved else 'Edited'} {before['title']}") as change:
        change.update("assignments", assignment_id, fields)
        if "subject_id" in fields:              # attached files follow the assignment
            for row in all_rows(conn, "SELECT id FROM resources WHERE assignment_id = ?", assignment_id):
                change.update("resources", row["id"], {"subject_id": fields["subject_id"]})
    return reply(conn, assignment_id, change)


@router.delete("/assignments/{assignment_id}")
def remove_assignment(assignment_id: str, conn=Depends(get_db, scope="function")):
    title = find(conn, assignment_id)["title"]
    with changing(conn, f"Deleted {title}") as change:
        delete_assignment(change, assignment_id)
    return {"change": change.summary()}


@router.post("/assignments/{assignment_id}/{action}")
def set_progress(assignment_id: str, action: str, conn=Depends(get_db, scope="function")):
    """The buttons that move an assignment along. Finishing and submitting are separate."""
    a, now = find(conn, assignment_id), clock.stamp()
    steps = {
        "start": ("Started", {"status": "in_progress"} if a["status"] == "todo" else {}),
        "complete-work": ("Finished work on", {"work_completed_at": now, "status": "in_progress" if a["status"] == "todo" else a["status"]}),
        "reopen-work": ("Reopened work on", {"work_completed_at": None}),
        "submit": ("Marked submitted:", {"status": "submitted", "submitted_at": now, "work_completed_at": a["work_completed_at"] or now}),
        "unsubmit": ("Marked not submitted:", {"status": "in_progress", "submitted_at": None}),
    }
    if action not in steps:
        fail(404, "Unknown action.")
    if a["status"] == "submitted" and action in ("complete-work", "reopen-work", "start"):
        fail(409, "This is already submitted. Mark it as not submitted first.")
    words, fields = steps[action]
    with changing(conn, f"{words} {a['title']}") as change:
        change.update("assignments", assignment_id, fields)
    return reply(conn, assignment_id, change)


# ---------- steps ----------

@router.post("/assignments/{assignment_id}/steps/new")
def add_step(assignment_id: str, body: NewStep, conn=Depends(get_db, scope="function")):
    find(conn, assignment_id)
    with changing(conn, f"Added step {body.title}") as change:
        if not one_row(conn, "SELECT 1 FROM steps WHERE id = ?", body.id):
            last = one_row(conn, "SELECT COALESCE(MAX(position), 0) AS n FROM steps WHERE assignment_id = ?", assignment_id)["n"]
            change.insert("steps", {**body.model_dump(), "assignment_id": assignment_id, "position": last + 1})
    return reply(conn, assignment_id, change)


def find_step(conn, step_id):
    return one_row(conn, "SELECT * FROM steps WHERE id = ?", step_id) or fail(404, "That step no longer exists.")


@router.patch("/steps/{step_id}")
def edit_step(step_id: str, body: StepEdit, conn=Depends(get_db, scope="function")):
    step = find_step(conn, step_id)
    fields = body.model_dump(exclude_unset=True)
    label = "Edited step"
    if "completed" in fields:
        done = fields.pop("completed")
        fields["completed_at"] = (step["completed_at"] or clock.stamp()) if done else None
        label = "Finished step" if done else "Reopened step"
    if fields.get("title", "") is None:
        del fields["title"]
    with changing(conn, f"{label} {step['title']}") as change:
        change.update("steps", step_id, fields)
    return reply(conn, step["assignment_id"], change)


@router.delete("/steps/{step_id}")
def remove_step(step_id: str, conn=Depends(get_db, scope="function")):
    step = find_step(conn, step_id)
    with changing(conn, f"Deleted step {step['title']}") as change:
        change.delete_where("focus_sessions", "step_id", step_id)
        change.delete_where("work_sessions", "step_id", step_id)
        change.delete("steps", step_id)
    return reply(conn, step["assignment_id"], change)


# ---------- planned work sessions ----------

def check_session(conn, session_id, assignment_id, step_id, body):
    """Stop once and explain if the chosen time clashes. The student may save anyway."""
    a = planning.load_assignments(conn, assignment_id)
    if not a:
        fail(404, "That assignment no longer exists.")
    if step_id and all(s["id"] != step_id for s in a[0]["steps"]):
        fail(422, "That step belongs to another assignment.")
    start = at(body.date, body.time)
    session = {**a[0], "id": session_id, "start": start, "end": start + planning.timedelta(minutes=body.minutes)}
    found = planning.problems(session, planning.commitments(conn, start, session["end"], skip_session=session_id))
    if start < local_now(conn):
        found.append({"kind": "past", "message": "Starts in the past"})
    if found and not body.allow_problems:
        fail(409, "This time has a conflict.", problems=[p["message"] for p in found])


def session_reply(conn, session_id, change):
    rows = planning.add_problems(conn, planning.load_sessions(conn), local_now(conn))
    return {"item": next((planning.session_view(s) for s in rows if s["id"] == session_id), None), "change": change.summary()}


def session_row(row_id, assignment_id, step_id, part):
    return {"id": row_id, "assignment_id": assignment_id, "step_id": step_id, "start_date": part.date,
            "start_time": part.time, "duration_minutes": part.minutes, "created_at": clock.stamp()}


@router.post("/sessions")
def add_session(body: NewSession, conn=Depends(get_db, scope="function")):
    check_session(conn, body.id, body.assignment_id, body.step_id, body)
    with changing(conn, "Planned a work session") as change:
        if not one_row(conn, "SELECT 1 FROM work_sessions WHERE id = ?", body.id):
            change.insert("work_sessions", session_row(body.id, body.assignment_id, body.step_id, body))
    return session_reply(conn, body.id, change)


@router.post("/sessions/split")
def split_session(body: SplitPlan, conn=Depends(get_db, scope="function")):
    if not planning.load_assignments(conn, body.assignment_id):
        fail(404, "That assignment no longer exists.")
    with changing(conn, f"Split work into {len(body.parts)} sessions") as change:
        if body.replaces and one_row(conn, "SELECT 1 FROM work_sessions WHERE id = ? AND assignment_id = ?", body.replaces, body.assignment_id):
            change.delete("work_sessions", body.replaces)
        for part in body.parts:
            if not one_row(conn, "SELECT 1 FROM work_sessions WHERE id = ?", part.id):
                change.insert("work_sessions", session_row(part.id, body.assignment_id, body.step_id, part))
    return {"change": change.summary()}


@router.patch("/sessions/{session_id}")
def move_session(session_id: str, body: SessionEdit, conn=Depends(get_db, scope="function")):
    """Move planned work. The assignment and its due date are never touched here."""
    s = one_row(conn, "SELECT * FROM work_sessions WHERE id = ?", session_id) or fail(404, "That session no longer exists.")
    check_session(conn, session_id, s["assignment_id"], s["step_id"], body)
    with changing(conn, "Moved a work session") as change:
        change.update("work_sessions", session_id, {"start_date": body.date, "start_time": body.time, "duration_minutes": body.minutes})
    return session_reply(conn, session_id, change)


@router.delete("/sessions/{session_id}")
def remove_session(session_id: str, conn=Depends(get_db, scope="function")):
    one_row(conn, "SELECT 1 FROM work_sessions WHERE id = ?", session_id) or fail(404, "That session no longer exists.")
    with changing(conn, "Removed a work session") as change:
        change.delete("work_sessions", session_id)
    return {"change": change.summary()}


@router.get("/suggest")
def suggest(assignment_id: str, step_id: str | None = None, minutes: int | None = Query(None, ge=5, le=720), session_id: str | None = None,
            declined: list[str] = Query(default=[]), conn=Depends(get_db, scope="function")):
    """A time for this work. `declined` lists start times the student passed on."""
    a = find(conn, assignment_id)
    if step_id and all(s["id"] != step_id for s in a["steps"]):
        fail(404, "That step no longer exists.")
    try:
        passed = [datetime.fromisoformat(d) for d in declined[:200]]
    except ValueError:
        fail(422, "Bad declined time.")
    return planning.suggest_for(conn, local_now(conn), assignment_id, step_id, minutes, session_id, passed)
