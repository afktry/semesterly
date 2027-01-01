"""Deleting something also deletes what belongs to it. Undo brings it all back."""
from .db import all_rows


def delete_assignment(change, assignment_id):
    for table in ("focus_sessions", "work_sessions", "steps", "resources"):
        change.delete_where(table, "assignment_id", assignment_id)
    change.delete("assignments", assignment_id)


def delete_repeating(change, owner_type, table, row_id):
    """A class or personal block, with its one-week exceptions."""
    for row in all_rows(change.conn, "SELECT id FROM occurrence_exceptions WHERE owner_type = ? AND owner_id = ?", owner_type, row_id):
        change.delete("occurrence_exceptions", row["id"])
    change.delete(table, row_id)


def delete_subject(change, subject_id):
    for row in all_rows(change.conn, "SELECT id FROM assignments WHERE subject_id = ?", subject_id):
        delete_assignment(change, row["id"])
    for row in all_rows(change.conn, "SELECT id FROM class_meetings WHERE subject_id = ?", subject_id):
        delete_repeating(change, "class", "class_meetings", row["id"])
    for table in ("exams", "topics", "resources"):
        change.delete_where(table, "subject_id", subject_id)
    change.delete("subjects", subject_id)
