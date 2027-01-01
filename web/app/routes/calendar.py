"""The calendar: classes, personal blocks, exams and one-week changes."""
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import clock, planning
from ..db import all_rows, changing, get_db, get_settings, one_row
from ..removal import delete_repeating
from ..validation import DateText, NewId, ShortText, TimeText, Title, check_order, fail

router = APIRouter(prefix="/api")


class ClassBody(BaseModel):
    id: NewId | None = None
    subject_id: str
    weekday: int = Field(ge=0, le=6)
    start_time: TimeText
    end_time: TimeText
    room: ShortText = ""
    start_date: DateText | None = None
    end_date: DateText | None = None


class BusyBody(BaseModel):
    id: NewId | None = None
    title: Title
    weekdays: list[int] = Field(default=[], max_length=7)     # empty = one day only
    start_date: DateText
    end_date: DateText | None = None
    start_time: TimeText
    end_time: TimeText


class ExamBody(BaseModel):
    id: NewId | None = None
    subject_id: str
    title: Title
    exam_date: DateText
    start_time: TimeText | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=720)
    room: ShortText = ""


class OccurrenceBody(BaseModel):
    cancelled: bool = False
    date: DateText | None = None
    start_time: TimeText | None = None
    end_time: TimeText | None = None
    room: ShortText | None = None


class HolidayBody(BaseModel):
    id: NewId | None = None
    title: ShortText = ""
    start_date: DateText
    end_date: DateText | None = None


def local_now(conn):
    return clock.local_now(get_settings(conn)["timezone"])


def affected(conn, change):
    """Work sessions that clash after an edit, so the interface can say so."""
    rows = planning.add_problems(conn, planning.load_sessions(conn), local_now(conn))
    return {"change": change.summary(), "conflicts": [planning.session_view(s) for s in rows if s["problems"]]}


@router.get("/calendar")
def calendar(start: DateText, end: DateText, conn=Depends(get_db, scope="function")):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if not timedelta(0) <= last - first <= timedelta(days=62):
        fail(422, "Ask for at most two months at a time.")
    return planning.calendar_items(conn, first, last, local_now(conn))


# ---------- holidays and semester breaks ----------

def holiday_fields(conn, body):
    end = body.end_date or body.start_date
    if end < body.start_date:
        fail(422, "Check the break dates.", fields={"end_date": "Choose the first day or a later date."})
    today = local_now(conn).date()
    # Adding two years to 29 February lands on 28 February.
    limit = today.replace(year=today.year + 2, day=28 if (today.month, today.day) == (2, 29) else today.day)
    if end > limit.isoformat():
        field = "start_date" if body.start_date > limit.isoformat() else "end_date"
        fail(422, "Choose dates within the calendar.", fields={field: "You can plan up to two years ahead."})
    title = body.title or ("Holiday" if end == body.start_date else "Semester break")
    return {"title": title, "start_date": body.start_date, "end_date": end}


@router.get("/holidays")
def holidays(conn=Depends(get_db, scope="function")):
    return all_rows(conn, "SELECT * FROM holidays ORDER BY start_date, end_date, title")


@router.post("/holidays")
def add_holiday(body: HolidayBody, conn=Depends(get_db, scope="function")):
    fields = holiday_fields(conn, body)
    row_id = body.id or uuid.uuid4().hex
    with changing(conn, "Added " + fields["title"]) as change:
        if not one_row(conn, "SELECT 1 FROM holidays WHERE id = ?", row_id):
            change.insert("holidays", {"id": row_id, **fields})
    return {**affected(conn, change), "id": row_id}


@router.put("/holidays/{row_id}")
def edit_holiday(row_id: str, body: HolidayBody, conn=Depends(get_db, scope="function")):
    fields = holiday_fields(conn, body)
    with changing(conn, "Edited " + fields["title"]) as change:
        if not one_row(conn, "SELECT 1 FROM holidays WHERE id = ?", row_id):
            fail(404, "This holiday has already been removed.")
        change.update("holidays", row_id, fields)
    return affected(conn, change)


@router.delete("/holidays/{row_id}")
def remove_holiday(row_id: str, conn=Depends(get_db, scope="function")):
    with changing(conn, "Removed holiday or break") as change:
        if not one_row(conn, "SELECT 1 FROM holidays WHERE id = ?", row_id):
            fail(404, "This holiday has already been removed.")
        change.delete("holidays", row_id)
    return affected(conn, change)


# ---------- classes ----------

def class_row(conn, body):
    check_order(body.start_time, body.end_time)
    if not one_row(conn, "SELECT 1 FROM subjects WHERE id = ?", body.subject_id):
        fail(422, "Choose a subject.", fields={"subject_id": "Choose a subject."})
    row = body.model_dump(exclude={"id"})
    today = local_now(conn).date()
    row["start_date"] = body.start_date or (today - timedelta(days=today.weekday())).isoformat()
    return row


@router.get("/classes/{class_id}")
def get_class(class_id: str, conn=Depends(get_db, scope="function")):
    return one_row(conn, "SELECT * FROM class_meetings WHERE id = ?", class_id) or fail(404, "That class no longer exists.")


@router.post("/classes")
def add_class(body: ClassBody, conn=Depends(get_db, scope="function")):
    row, row_id = class_row(conn, body), body.id or uuid.uuid4().hex
    with changing(conn, "Added a class") as change:
        if not one_row(conn, "SELECT 1 FROM class_meetings WHERE id = ?", row_id):
            change.insert("class_meetings", {"id": row_id, **row})
    return affected(conn, change)


@router.put("/classes/{class_id}")
def edit_class_series(class_id: str, body: ClassBody, conn=Depends(get_db, scope="function")):
    before = get_class(class_id, conn)
    row = class_row(conn, body)
    if not body.start_date:
        row["start_date"] = before["start_date"]
    with changing(conn, "Changed every week of a class") as change:
        change.update("class_meetings", class_id, {**row, "edited": 1})
        if before["weekday"] != body.weekday:   # one-week changes were tied to the old day
            for e in all_rows(conn, "SELECT id FROM occurrence_exceptions WHERE owner_type = 'class' AND owner_id = ?", class_id):
                change.delete("occurrence_exceptions", e["id"])
    return affected(conn, change)


@router.delete("/classes/{class_id}")
def remove_class(class_id: str, conn=Depends(get_db, scope="function")):
    get_class(class_id, conn)
    with changing(conn, "Deleted a class") as change:
        delete_repeating(change, "class", "class_meetings", class_id)
    return affected(conn, change)


# ---------- personal blocks ----------

def busy_row(body):
    check_order(body.start_time, body.end_time)
    if any(not 0 <= d <= 6 for d in body.weekdays):
        fail(422, "Choose days of the week.")
    if body.end_date and body.end_date < body.start_date:
        fail(422, "The last day must be after the first day.", fields={"end_date": "Must be after the first day."})
    row = body.model_dump(exclude={"id", "weekdays"})
    row["weekdays"] = ",".join(str(d) for d in sorted(set(body.weekdays)))
    if not body.weekdays:
        row["end_date"] = None
    return row


@router.get("/busy/{block_id}")
def get_busy(block_id: str, conn=Depends(get_db, scope="function")):
    row = one_row(conn, "SELECT * FROM busy_blocks WHERE id = ?", block_id) or fail(404, "That block no longer exists.")
    return {**row, "weekdays": [int(d) for d in row["weekdays"].split(",") if d]}


@router.post("/busy")
def add_busy(body: BusyBody, conn=Depends(get_db, scope="function")):
    row, row_id = busy_row(body), body.id or uuid.uuid4().hex
    with changing(conn, f"Added {body.title}") as change:
        if not one_row(conn, "SELECT 1 FROM busy_blocks WHERE id = ?", row_id):
            change.insert("busy_blocks", {"id": row_id, **row})
    return affected(conn, change)


@router.put("/busy/{block_id}")
def edit_busy_series(block_id: str, body: BusyBody, conn=Depends(get_db, scope="function")):
    before, row = get_busy(block_id, conn), busy_row(body)
    with changing(conn, f"Changed {before['title']}") as change:
        change.update("busy_blocks", block_id, row)
        for e in all_rows(conn, "SELECT id, occurrence_date FROM occurrence_exceptions WHERE owner_type = 'busy' AND owner_id = ?", block_id):
            if date.fromisoformat(e["occurrence_date"]).weekday() not in body.weekdays:
                change.delete("occurrence_exceptions", e["id"])
    return affected(conn, change)


@router.delete("/busy/{block_id}")
def remove_busy(block_id: str, conn=Depends(get_db, scope="function")):
    title = get_busy(block_id, conn)["title"]
    with changing(conn, f"Deleted {title}") as change:
        delete_repeating(change, "busy", "busy_blocks", block_id)
    return affected(conn, change)


# ---------- only this week ----------

@router.put("/occurrences/{owner_type}/{owner_id}/{day}")
def edit_one_occurrence(owner_type: str, owner_id: str, day: DateText, body: OccurrenceBody, conn=Depends(get_db, scope="function")):
    """Change or cancel one date. The rest of the series stays as it was."""
    if owner_type not in ("class", "busy"):
        fail(404, "Unknown kind of event.")
    owner = get_class(owner_id, conn) if owner_type == "class" else get_busy(owner_id, conn)
    weekdays = [owner["weekday"]] if owner_type == "class" else owner["weekdays"]
    if date.fromisoformat(day).weekday() not in weekdays or day < owner["start_date"] or (owner["end_date"] and day > owner["end_date"]):
        fail(422, "This event does not happen on that date.")
    start, end = body.start_time or owner["start_time"], body.end_time or owner["end_time"]
    check_order(start, end)
    row = {"cancelled": int(body.cancelled), "new_date": body.date or day, "new_start": start, "new_end": end, "new_room": body.room}
    existing = one_row(conn, "SELECT id FROM occurrence_exceptions WHERE owner_type = ? AND owner_id = ? AND occurrence_date = ?", owner_type, owner_id, day)
    with changing(conn, "Cancelled one day" if body.cancelled else "Changed one day only") as change:
        if existing:
            change.update("occurrence_exceptions", existing["id"], row)
        else:
            change.insert("occurrence_exceptions", {"id": uuid.uuid4().hex, "owner_type": owner_type, "owner_id": owner_id, "occurrence_date": day, **row})
    return affected(conn, change)


# ---------- exams ----------

@router.get("/exams/{exam_id}")
def get_exam(exam_id: str, conn=Depends(get_db, scope="function")):
    return one_row(conn, "SELECT * FROM exams WHERE id = ?", exam_id) or fail(404, "That exam no longer exists.")


def exam_row(conn, body):
    if not one_row(conn, "SELECT 1 FROM subjects WHERE id = ?", body.subject_id):
        fail(422, "Choose a subject.", fields={"subject_id": "Choose a subject."})
    return body.model_dump(exclude={"id"})


@router.post("/exams")
def add_exam(body: ExamBody, conn=Depends(get_db, scope="function")):
    row, row_id = exam_row(conn, body), body.id or uuid.uuid4().hex
    with changing(conn, f"Added exam {body.title}") as change:
        if not one_row(conn, "SELECT 1 FROM exams WHERE id = ?", row_id):
            change.insert("exams", {"id": row_id, **row})
    return affected(conn, change)


@router.put("/exams/{exam_id}")
def edit_exam(exam_id: str, body: ExamBody, conn=Depends(get_db, scope="function")):
    get_exam(exam_id, conn)
    with changing(conn, f"Edited exam {body.title}") as change:
        change.update("exams", exam_id, exam_row(conn, body))
    return affected(conn, change)


@router.delete("/exams/{exam_id}")
def remove_exam(exam_id: str, conn=Depends(get_db, scope="function")):
    title = get_exam(exam_id, conn)["title"]
    with changing(conn, f"Deleted exam {title}") as change:
        change.delete("exams", exam_id)
    return affected(conn, change)
