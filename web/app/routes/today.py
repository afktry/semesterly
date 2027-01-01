"""Today, reminders and the focus timer."""
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import clock, focus, planning, reminders
from ..db import all_rows, changing, get_db, get_settings, one_row, save_setting
from ..validation import NewId, fail

router = APIRouter(prefix="/api")


def local_now(conn):
    return clock.local_now(get_settings(conn)["timezone"])


class Order(BaseModel):
    ids: list[str] = Field(max_length=200)


class ReminderKeys(BaseModel):
    keys: list[str] = Field(max_length=200)


class ReminderHide(BaseModel):
    key: str = Field(max_length=300)
    minutes: int = Field(default=60, ge=5, le=1440)


class StartFocus(BaseModel):
    id: NewId
    assignment_id: str
    step_id: str | None = None
    minutes: int = Field(ge=1, le=180)


@router.get("/today")
def today(conn=Depends(get_db, scope="function")):
    now = local_now(conn)
    return {**planning.today(conn, now), "grown": focus.grown_today(conn, get_settings(conn)["timezone"], now.date())}


@router.put("/today/order")
def set_order(body: Order, conn=Depends(get_db, scope="function")):
    """The student's own order, for today only. An empty list goes back to the suggested one."""
    save_setting(conn, "today_order", {"date": local_now(conn).date().isoformat(), "ids": body.ids})
    return {"ok": True}


# ---------- reminders ----------

@router.get("/reminders")
def list_reminders(conn=Depends(get_db, scope="function")):
    return reminders.due_reminders(conn, local_now(conn))


@router.post("/reminders/seen")
def mark_seen(body: ReminderKeys, conn=Depends(get_db, scope="function")):
    """Remember which reminders were shown, so a refresh does not alert again."""
    for key in body.keys:
        conn.execute("INSERT INTO reminder_state (key, seen_at) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET seen_at = COALESCE(seen_at, excluded.seen_at)", (key, clock.stamp()))
    return {"ok": True}


@router.post("/reminders/hide")
def hide(body: ReminderHide, conn=Depends(get_db, scope="function")):
    """Session reminders can be dismissed. Deadline reminders only snooze:
    marking the assignment submitted is the one thing that ends them."""
    forever = body.key.startswith("session:")
    until = None if forever else clock.stamp(clock.now_utc() + timedelta(minutes=body.minutes))
    conn.execute("""INSERT INTO reminder_state (key, seen_at, hidden_until, dismissed) VALUES (?, ?, ?, ?)
                    ON CONFLICT (key) DO UPDATE SET hidden_until = excluded.hidden_until, dismissed = excluded.dismissed""",
                 (body.key, clock.stamp(), until, int(forever)))
    return {"ok": True}


# ---------- focus ----------

def find_focus(conn, focus_id):
    return one_row(conn, "SELECT * FROM focus_sessions WHERE id = ?", focus_id) or fail(404, "That focus session no longer exists.")


@router.get("/focus")
def current_focus(conn=Depends(get_db, scope="function")):
    return {"focus": focus.view(conn, focus.active(conn))}


@router.post("/focus")
def start_focus(body: StartFocus, conn=Depends(get_db, scope="function")):
    """Start Work. A To do assignment becomes In progress."""
    if existing := one_row(conn, "SELECT * FROM focus_sessions WHERE id = ?", body.id):
        return {"focus": focus.view(conn, existing), "change": None}
    a = one_row(conn, "SELECT * FROM assignments WHERE id = ?", body.assignment_id) or fail(404, "That assignment no longer exists.")
    if body.step_id and not one_row(conn, "SELECT 1 FROM steps WHERE id = ? AND assignment_id = ?", body.step_id, a["id"]):
        fail(422, "That step belongs to another assignment.")
    if a["status"] == "submitted":
        fail(409, "This is already submitted.")
    if running := focus.active(conn):
        fail(409, "A focus session is already open. End it first.", focus=focus.view(conn, running))
    with changing(conn, f"Started {a['title']}") as change:
        if a["status"] == "todo":
            change.update("assignments", a["id"], {"status": "in_progress"})
        conn.execute("INSERT INTO focus_sessions (id, assignment_id, step_id, planned_minutes, started_at) VALUES (?, ?, ?, ?, ?)",
                     (body.id, a["id"], body.step_id, body.minutes, clock.stamp()))
    return {"focus": focus.view(conn, find_focus(conn, body.id)), "change": change.summary()}


def end_row(conn, row):
    if not row["ended_at"]:
        conn.execute("UPDATE focus_sessions SET ended_at = ?, focused_seconds = ? WHERE id = ?", (clock.stamp(), focus.elapsed_seconds(row), row["id"]))


@router.post("/focus/{focus_id}/{action}")
def control_focus(focus_id: str, action: str, conn=Depends(get_db, scope="function")):
    """Pause, resume and end only affect the timer. Only complete-work finishes the work."""
    row, change = find_focus(conn, focus_id), None
    running = not row["ended_at"] and focus.elapsed_seconds(row) < row["planned_minutes"] * 60
    if action == "pause":
        if running and not row["paused_at"]:
            conn.execute("UPDATE focus_sessions SET paused_at = ? WHERE id = ?", (clock.stamp(), focus_id))
    elif action == "resume":
        if row["paused_at"] and not row["ended_at"]:
            gap = int((clock.now_utc() - clock.parse_stamp(row["paused_at"])).total_seconds())
            conn.execute("UPDATE focus_sessions SET paused_at = NULL, paused_seconds = paused_seconds + ? WHERE id = ?", (gap, focus_id))
    elif action == "end":
        end_row(conn, row)
    elif action == "complete-work":
        view = focus.view(conn, row)
        with changing(conn, f"Finished {view['title']}") as change:
            end_row(conn, row)
            if row["step_id"]:
                change.update("steps", row["step_id"], {"completed_at": clock.stamp()})
            else:
                change.update("assignments", row["assignment_id"], {"work_completed_at": clock.stamp()})
    else:
        fail(404, "Unknown action.")
    return {"focus": focus.view(conn, find_focus(conn, focus_id)), "change": change.summary() if change else None}
