"""Timetable import: read a picture, review the rows, preview, confirm."""
import base64
import binascii
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..db import changing, get_db
from ..timetable import catalog, extract, reconcile
from ..validation import DateText, ShortText, fail
from .calendar import affected, local_now

router = APIRouter(prefix="/api/timetable")


class Picture(BaseModel):
    image: str                  # base64, because a form upload could be written to a temporary file
    name: ShortText = ""        # only used to choose a made-up answer in test mode


class Row(BaseModel):
    """One line of the review. It may be incomplete: reconcile.describe() says what is wrong."""
    key: ShortText = ""         # the browser's own label for the row
    code: ShortText = ""
    name: ShortText = ""
    weekday: int | None = Field(default=None, ge=0, le=6)
    start_time: ShortText = ""
    end_time: ShortText = ""
    room: ShortText = ""
    slot: ShortText = ""
    component: Literal["theory", "lab"] | None = None
    source: Literal["import", "manual"] = "manual"
    edited: bool = False        # the student corrected what the picture reader said
    include: bool = True
    filled: Literal["", "time", "day"] = ""     # what the slot timings filled in


class Review(BaseModel):
    rows: list[Row] = Field(max_length=300)
    campus: ShortText = ""
    term: ShortText = ""
    fill_slots: bool = False


class Preview(Review):
    start_date: DateText | None = None
    end_date: DateText | None = None


class Confirm(Preview):
    version: str
    choices: dict[str, Literal["keep", "replace", "both"]] = {}
    remove: list[str] = []


class CatalogFile(BaseModel):
    filename: ShortText
    text: str = Field(max_length=1_000_000)


@router.get("")
def setup(conn=Depends(get_db, scope="function")):
    """What the import screen needs before anything is sent anywhere."""
    return {"reader": extract.reader(), "loaded": catalog.loaded(conn)}


@router.post("/read")
def read_picture(body: Picture):
    """The only place in Semesterly that contacts an AI service, and only when the student presses Send."""
    if len(body.image) > extract.MAX_BYTES * 4 // 3 + 4:
        fail(413, "This picture is larger than 8 MB. Choose a smaller one, or take a screenshot of it.")
    try:
        data = base64.b64decode(body.image, validate=True)
    except binascii.Error:
        fail(422, "This file is not a picture Semesterly can open. Use a PNG, JPEG or WebP picture.")
    return extract.read_timetable(data, body.name)


@router.post("/check")
def check_rows(body: Review, conn=Depends(get_db, scope="function")):
    """Say what is wrong or worth checking in each row. Saves nothing."""
    rows = [row.model_dump() for row in body.rows]
    if body.fill_slots:
        rows = catalog.fill_from_slots(conn, rows, body.campus, body.term)
    return {"rows": reconcile.describe(conn, rows, body.campus, body.term)}


def work_out(conn, body):
    today = local_now(conn).date()
    start = body.start_date or (today - timedelta(days=today.weekday())).isoformat()
    if body.end_date and body.end_date < start:
        fail(422, "The last day must be after the first day.", fields={"end_date": "Must be after the first day."})
    rows = reconcile.describe(conn, [row.model_dump() for row in body.rows], body.campus, body.term)
    if not any(row["include"] for row in rows):
        fail(422, "Tick at least one class to add.")
    if any(row["include"] and row["errors"] for row in rows):
        fail(422, "Some classes still need fixing. Look for the red messages.", rows=rows)
    diff = reconcile.compare(conn, rows, start, body.end_date)
    return diff, start, reconcile.fingerprint(diff, start, body.end_date)


@router.post("/preview")
def preview(body: Preview, conn=Depends(get_db, scope="function")):
    diff, start, version = work_out(conn, body)
    return {**diff, "version": version, "start_date": start, "end_date": body.end_date}


@router.post("/confirm")
def confirm(body: Confirm, conn=Depends(get_db, scope="function")):
    """Save exactly what the preview showed, all together, so one Undo reverts it."""
    with changing(conn, "Imported timetable") as change:
        diff, start, version = work_out(conn, body)         # worked out again: never trust a diff from the browser
        if version != body.version or not set(body.remove) <= {c["id"] for c in diff["missing"]}:
            fail(409, "Your calendar changed since this preview, so nothing was saved. Go back and preview the changes again.")
        counts = reconcile.apply(change, diff, body.choices, set(body.remove), start, body.end_date)
    return {"counts": counts, **affected(conn, change)}


# ---------- course names and slot timings ----------

@router.post("/catalog")
def load_catalog(body: CatalogFile, conn=Depends(get_db, scope="function")):
    counts, problems = catalog.load_file(conn, body.filename, body.text)
    return {"counts": counts, "problems": problems, "loaded": catalog.loaded(conn)}


@router.delete("/catalog")
def clear_catalog(conn=Depends(get_db, scope="function")):
    """Forget every loaded list. Subjects and classes that were already added stay."""
    catalog.clear(conn)
    return {"loaded": catalog.loaded(conn)}
