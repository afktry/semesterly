"""Settings, undo, sample data and the test clock."""
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, available_timezones

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import clock, supabase
from ..db import UndoBlocked, all_rows, changing, get_db, get_settings, one_row, save_setting, undo
from ..removal import delete_subject
from ..validation import TimeText, fail
from .subjects import next_color

router = APIRouter(prefix="/api")


class StudyHours(BaseModel):
    weekday: tuple[TimeText, TimeText]
    weekend: tuple[TimeText, TimeText]


class SettingsEdit(BaseModel):
    timezone: str | None = None
    study_hours: StudyHours | None = None
    deadline_offsets: list[int] | None = Field(default=None, max_length=6)
    session_offset: int | None = Field(default=None, ge=0, le=1440)
    session_minutes: int | None = Field(default=None, ge=15, le=480)


class TestTime(BaseModel):
    now: datetime


@router.get("/settings")
def read_settings(conn=Depends(get_db, scope="function")):
    settings = get_settings(conn)
    return {**settings, "now": clock.now_utc().isoformat(timespec="milliseconds"), "sample": bool(one_row(conn, "SELECT 1 FROM subjects WHERE source = 'sample'"))}


@router.post("/supabase/check")
def check_supabase():
    return supabase.check_connection()


@router.get("/timezones")
def zones():
    return sorted(z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/", "posix", "right")))


@router.patch("/settings")
def edit_settings(body: SettingsEdit, conn=Depends(get_db, scope="function")):
    fields = body.model_dump(exclude_none=True)
    if "timezone" in fields and fields["timezone"] not in available_timezones():
        fail(422, "Choose a time zone from the list.")
    for name, (start, end) in fields.get("study_hours", {}).items():
        if end <= start:
            fail(422, "Study hours must end after they start.", fields={f"{name}_end": "Must be after the start."})
    if any(not 0 <= n <= 86400 for n in fields.get("deadline_offsets", [])):
        fail(422, "Reminders can be up to 60 days before the deadline.")
    for key, value in fields.items():
        save_setting(conn, key, value)
    return read_settings(conn)


# ---------- undo ----------

@router.get("/changes")
def recent_changes(conn=Depends(get_db, scope="function")):
    zone = get_settings(conn)["timezone"]
    rows = all_rows(conn, "SELECT id, label, created_at FROM change_log WHERE undone_at IS NULL ORDER BY id DESC LIMIT 15")
    return [{**r, "at": clock.to_local(r["created_at"], zone).isoformat(timespec="minutes")} for r in rows]


@router.post("/changes/{change_id}/undo")
def undo_change(change_id: int, conn=Depends(get_db, scope="function")):
    try:
        return {"label": undo(conn, change_id)}
    except UndoBlocked as problem:
        fail(409, str(problem))


# ---------- sample data ----------

SAMPLE = [  # Invented for the demo. These are not real VIT courses, codes or timings.
    ("SAMPLE101", "Sample: Physics Lab", [(0, "10:00", "11:40"), (2, "14:00", "15:40")]),
    ("SAMPLE102", "Sample: Calculus", [(0, "09:00", "09:50"), (1, "11:00", "11:50"), (3, "09:00", "09:50")]),
    ("SAMPLE103", "Sample: Programming", [(1, "14:00", "15:40"), (4, "10:00", "10:50")]),
    ("SAMPLE104", "Sample: English", [(2, "11:00", "11:50"), (4, "12:00", "12:50")]),
]


@router.post("/sample")
def load_sample(conn=Depends(get_db, scope="function")):
    today = clock.local_now(get_settings(conn)["timezone"]).date()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    with changing(conn, "Loaded sample subjects") as change:
        if one_row(conn, "SELECT 1 FROM subjects WHERE source = 'sample'"):
            fail(409, "The sample subjects are already loaded.")
        for code, name, meetings in SAMPLE:
            subject_id = uuid.uuid4().hex
            change.insert("subjects", {"id": subject_id, "code": code, "name": name, "color": next_color(conn), "source": "sample", "created_at": clock.stamp()})
            for weekday, start, end in meetings:
                change.insert("class_meetings", {"id": uuid.uuid4().hex, "subject_id": subject_id, "weekday": weekday, "start_time": start,
                                                 "end_time": end, "room": "Sample room", "start_date": monday, "source": "sample"})
    return {"change": change.summary()}


@router.delete("/sample")
def clear_sample(conn=Depends(get_db, scope="function")):
    with changing(conn, "Removed sample subjects") as change:
        for row in all_rows(conn, "SELECT id FROM subjects WHERE source = 'sample'"):
            delete_subject(change, row["id"])
    return {"change": change.summary()}


# ---------- tests only ----------

@router.post("/test/clock")
def move_clock(body: TestTime):
    if not clock.test_clock_enabled():
        fail(404, "Not found.")
    clock.set_test_time(body.now.astimezone(timezone.utc) if body.now.tzinfo else body.now.replace(tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(timezone.utc))
    return {"now": clock.stamp()}
