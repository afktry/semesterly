"""Subjects: the course a class, assignment, exam or file belongs to."""
import uuid
from collections import Counter

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import clock, planning
from ..db import all_rows, changing, get_db, one_row
from ..removal import delete_subject
from ..timetable.components import subject_name
from ..validation import NewId, ShortText, Title, fail

router = APIRouter(prefix="/api/subjects")

# Dark enough for white text and for a visible stripe on a light page.
COLORS = ["#2F6DB5", "#A23B72", "#3B7A57", "#B4561F", "#6A4FA3", "#1F7A8C", "#8A6D1B", "#B03A48"]


def next_color(conn):
    used = [r["color"] for r in all_rows(conn, "SELECT color FROM subjects")]
    return min(COLORS, key=lambda c: (used.count(c), COLORS.index(c)))


class NewSubject(BaseModel):
    id: NewId | None = None
    name: Title
    code: ShortText = ""


class SubjectEdit(BaseModel):
    name: Title | None = None
    code: ShortText | None = None
    color: str | None = None


def find(conn, subject_id):
    return one_row(conn, "SELECT * FROM subjects WHERE id = ?", subject_id) or fail(404, "That subject no longer exists.")


@router.get("")
def list_subjects(conn=Depends(get_db, scope="function")):
    subjects = all_rows(conn, """
        SELECT s.*,
          (SELECT COUNT(*) FROM class_meetings m WHERE m.subject_id = s.id) AS class_count,
          (SELECT COUNT(*) FROM assignments a WHERE a.subject_id = s.id AND a.status != 'submitted') AS open_assignments,
          (SELECT COUNT(*) FROM topics t WHERE t.subject_id = s.id) AS topic_count,
          (SELECT COUNT(*) FROM topics t WHERE t.subject_id = s.id AND t.covered_at IS NOT NULL) AS topics_covered
        FROM subjects s ORDER BY s.name COLLATE NOCASE""")
    rows = all_rows(conn, """SELECT m.*, s.component FROM class_meetings m JOIN subjects s ON m.subject_id=s.id
                             ORDER BY m.weekday, m.start_time""")
    counts = Counter(r["subject_id"] for r in planning.weekly_classes(rows))
    return [{**s, "weekly_class_count": counts[s["id"]]} for s in subjects]


@router.post("")
def add_subject(body: NewSubject, conn=Depends(get_db, scope="function")):
    row_id = body.id or uuid.uuid4().hex
    if existing := one_row(conn, "SELECT * FROM subjects WHERE id = ?", row_id):
        return {"item": existing, "change": None}
    if one_row(conn, "SELECT 1 FROM subjects WHERE name = ? COLLATE NOCASE AND code = ? COLLATE NOCASE", body.name, body.code):
        fail(409, "You already have this subject.", fields={"name": "You already have this subject."})
    with changing(conn, f"Added subject {body.name}") as change:
        change.insert("subjects", {"id": row_id, "code": body.code.upper(), "name": body.name, "color": next_color(conn), "created_at": clock.stamp()})
    return {"item": find(conn, row_id), "change": change.summary()}


@router.get("/{subject_id}")
def subject_page(subject_id: str, conn=Depends(get_db, scope="function")):
    subject = find(conn, subject_id)
    rows = all_rows(conn, "SELECT * FROM class_meetings WHERE subject_id = ? ORDER BY weekday, start_time", subject_id)
    return {
        "subject": subject,
        "classes": rows,
        "weekly_classes": planning.weekly_classes([{**r, "component": subject["component"]} for r in rows]),
        "assignments": [a for a in planning.load_assignments(conn) if a["subject_id"] == subject_id],
        "exams": all_rows(conn, "SELECT * FROM exams WHERE subject_id = ? ORDER BY exam_date, start_time", subject_id),
    }


@router.patch("/{subject_id}")
def edit_subject(subject_id: str, body: SubjectEdit, conn=Depends(get_db, scope="function")):
    subject = find(conn, subject_id)
    fields = body.model_dump(exclude_none=True)
    if "name" in fields:
        fields["name"] = subject_name(fields["name"], subject["component"])
    if "color" in fields and fields["color"] not in COLORS:
        fail(422, "Choose one of the listed colors.")
    if "code" in fields:
        fields["code"] = fields["code"].upper()
    with changing(conn, "Edited subject") as change:
        change.update("subjects", subject_id, fields)
    return {"item": find(conn, subject_id), "change": change.summary()}


@router.delete("/{subject_id}")
def remove_subject(subject_id: str, conn=Depends(get_db, scope="function")):
    name = find(conn, subject_id)["name"]
    with changing(conn, f"Deleted subject {name}") as change:
        delete_subject(change, subject_id)
    return {"change": change.summary()}
