"""What a subject page keeps for studying: syllabus topics, notes, links and files."""
import re
import shutil
import sqlite3
import uuid
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, Response
from urllib.parse import quote
from pydantic import BaseModel
from starlette.datastructures import UploadFile

from .. import clock
from ..db import all_rows, changing, data_dir, get_db, one_row
from ..validation import Link, LongText, NewId, Title, fail
from .subjects import find as find_subject

router = APIRouter(prefix="/api")

MAX_BYTES = 20 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024    # what a Word file may grow to when it is opened
FILE_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
}
RESOURCE = "SELECT r.*, a.title AS assignment_title FROM resources r LEFT JOIN assignments a ON a.id = r.assignment_id"


class NewTopics(BaseModel):
    id: NewId
    text: LongText                  # one topic per line


class TopicEdit(BaseModel):
    title: Title | None = None
    covered: bool | None = None


class TopicMove(BaseModel):
    direction: Literal["up", "down"]


class NewMaterial(BaseModel):
    id: NewId
    kind: Literal["note", "link"]   # files arrive through upload_file
    title: Title
    body: LongText = ""
    url: Link = ""
    assignment_id: str | None = None


class MaterialEdit(BaseModel):
    title: Title | None = None
    body: LongText | None = None
    url: Link | None = None
    assignment_id: str | None = None


# ---------- everything on the page, or a search ----------

@router.get("/subjects/{subject_id}/materials")
def list_materials(subject_id: str, q: str = Query("", max_length=200), assignment_id: str = "", conn=Depends(get_db, scope="function")):
    """Topics and materials. `q` narrows both, `assignment_id` narrows the materials."""
    find_subject(conn, subject_id)
    # % and _ mean "anything" to LIKE, so put a backslash before the ones the student typed.
    like = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%"
    topics = all_rows(conn, r"SELECT * FROM topics WHERE subject_id = ? AND title LIKE ? ESCAPE '\' ORDER BY position, id", subject_id, like)
    rows = all_rows(conn, RESOURCE + r"""
        WHERE r.subject_id = ? AND (r.title LIKE ? ESCAPE '\' OR r.body LIKE ? ESCAPE '\') AND ? IN ('', r.assignment_id)
        ORDER BY r.created_at DESC, r.rowid DESC""", subject_id, like, like, assignment_id)
    return {"topics": topics, "resources": [show(r) for r in rows]}


# ---------- syllabus topics ----------

def find_topic(conn, topic_id):
    return one_row(conn, "SELECT * FROM topics WHERE id = ?", topic_id) or fail(404, "That topic no longer exists.")


@router.post("/subjects/{subject_id}/topics")
def add_topics(subject_id: str, body: NewTopics, conn=Depends(get_db, scope="function")):
    """Add one topic, or a pasted list with one topic on each line."""
    find_subject(conn, subject_id)
    titles = [line.strip() for line in body.text.splitlines() if line.strip()]
    if not titles:
        fail(422, "Check the highlighted fields.", fields={"text": "Type at least one topic."})
    if len(titles) > 200:
        fail(422, "Check the highlighted fields.", fields={"text": "Add up to 200 topics at a time."})
    if long := next((t for t in titles if len(t) > 200), None):
        fail(422, "Check the highlighted fields.", fields={"text": f'This line is over 200 characters: "{long[:40]}…"'})
    label = f"Added topic {titles[0]}" if len(titles) == 1 else f"Added {len(titles)} topics"
    with changing(conn, label) as change:
        last = one_row(conn, "SELECT COALESCE(MAX(position), 0) AS n FROM topics WHERE subject_id = ?", subject_id)["n"]
        for n, title in enumerate(titles, 1):
            topic_id = f"{body.id}-{n}"     # the same form sent twice makes the same ids, so nothing is doubled
            if not one_row(conn, "SELECT 1 FROM topics WHERE id = ?", topic_id):
                change.insert("topics", {"id": topic_id, "subject_id": subject_id, "title": title, "position": last + n})
    return {"change": change.summary()}


@router.patch("/topics/{topic_id}")
def edit_topic(topic_id: str, body: TopicEdit, conn=Depends(get_db, scope="function")):
    topic, fields, label = find_topic(conn, topic_id), {}, "Renamed topic"
    if body.title:
        fields["title"] = body.title
    if body.covered is not None:
        fields["covered_at"] = (topic["covered_at"] or clock.stamp()) if body.covered else None
        label = "Marked covered:" if body.covered else "Marked not covered:"
    with changing(conn, f"{label} {topic['title']}") as change:
        change.update("topics", topic_id, fields)
    return {"item": find_topic(conn, topic_id), "change": change.summary()}


@router.post("/topics/{topic_id}/move")
def move_topic(topic_id: str, body: TopicMove, conn=Depends(get_db, scope="function")):
    """Swap a topic with its neighbour, then number the list again from the top."""
    topic = find_topic(conn, topic_id)
    with changing(conn, f"Moved topic {topic['title']}") as change:
        rows = all_rows(conn, "SELECT id, position FROM topics WHERE subject_id = ? ORDER BY position, id", topic["subject_id"])
        old = next((n for n, row in enumerate(rows) if row["id"] == topic_id), 0)
        new = old + (1 if body.direction == "down" else -1)
        if 0 <= new < len(rows):
            rows[old], rows[new] = rows[new], rows[old]
            for number, row in enumerate(rows, 1):
                if row["position"] != number:
                    change.update("topics", row["id"], {"position": number})
    return {"item": find_topic(conn, topic_id), "change": change.summary()}


@router.delete("/topics/{topic_id}")
def remove_topic(topic_id: str, conn=Depends(get_db, scope="function")):
    topic = find_topic(conn, topic_id)
    with changing(conn, f"Deleted topic {topic['title']}") as change:
        change.delete("topics", topic_id)
    return {"change": change.summary()}


# ---------- notes and links ----------

def find_row(conn, material_id):
    return one_row(conn, f"{RESOURCE} WHERE r.id = ?", material_id) or fail(404, "That material no longer exists.")


def show(row):
    """What the browser may see: not the name on disk, but whether the file is still there."""
    from .. import accounts
    stored_name = row.pop("stored_name")
    return {**row, "available": row["kind"] != "file" or accounts.hosted() or (files_dir() / stored_name).is_file()}


def check_assignment(conn, subject_id, assignment_id):
    """Materials can only be attached to an assignment of the same subject."""
    if not assignment_id:
        return None
    if not one_row(conn, "SELECT 1 FROM assignments WHERE id = ? AND subject_id = ?", assignment_id, subject_id):
        fail(422, "Check the highlighted fields.", fields={"assignment_id": "Choose an assignment from this subject."})
    return assignment_id


def check_url(kind, url):
    if kind == "link" and not url:
        fail(422, "Check the highlighted fields.", fields={"url": "Enter a web link."})


@router.post("/subjects/{subject_id}/materials")
def add_material(subject_id: str, body: NewMaterial, conn=Depends(get_db, scope="function")):
    find_subject(conn, subject_id)
    check_url(body.kind, body.url)
    row = {"id": body.id, "subject_id": subject_id, "assignment_id": check_assignment(conn, subject_id, body.assignment_id),
           "kind": body.kind, "title": body.title, "created_at": clock.stamp()}
    row |= {"body": body.body} if body.kind == "note" else {"url": body.url}
    with changing(conn, f"Added {body.kind} {body.title}") as change:
        if not one_row(conn, "SELECT 1 FROM resources WHERE id = ?", body.id):
            change.insert("resources", row)
    return {"item": show(find_row(conn, body.id)), "change": change.summary()}


@router.patch("/materials/{material_id}")
def edit_material(material_id: str, body: MaterialEdit, conn=Depends(get_db, scope="function")):
    before = find_row(conn, material_id)
    fields = body.model_dump(exclude_unset=True)
    # Only notes have text and only links have an address. Every kind has a title.
    own = {"title"} | {"note": {"body"}, "link": {"url"}, "file": set()}[before["kind"]]
    changes = {name: fields[name] for name in own if fields.get(name) is not None}
    if "url" in changes:
        check_url(before["kind"], changes["url"])
    if "assignment_id" in fields:           # null or "" means "not for an assignment"
        changes["assignment_id"] = check_assignment(conn, before["subject_id"], fields["assignment_id"])
    with changing(conn, f"Edited {before['title']}") as change:
        change.update("resources", material_id, changes)
    return {"item": show(find_row(conn, material_id)), "change": change.summary()}


@router.delete("/materials/{material_id}")
def remove_material(material_id: str, conn=Depends(get_db, scope="function")):
    """Only the row goes. A file stays on disk so Undo can bring it back."""
    row = find_row(conn, material_id)
    with changing(conn, f"Deleted {row['title']}") as change:
        change.delete("resources", material_id)
    return {"change": change.summary()}


# ---------- private files ----------

def files_dir():
    return data_dir() / "files"


async def uploaded_file(request: Request):
    """Read the upload, and stop as soon as it is too big, whatever size it claims to be."""
    received = 0

    async def counted():
        nonlocal received
        message = await request.receive()
        received += len(message.get("body", b""))
        if received > MAX_BYTES + 10_000:       # a little room for the form around the file
            too_big()
        return message

    async with Request(request.scope, counted).form(max_files=1, max_fields=5) as form:
        yield form.get("file")


def too_big():
    fail(413, "Check the highlighted fields.", fields={"file": "This file is over 20 MB. Choose a smaller one."})


def looks_right(file, extension):
    """Check what is inside, because anyone can rename a file to .pdf."""
    file.seek(0)
    start = file.read(8)
    if extension == ".pdf":
        return start.startswith(b"%PDF-")
    if extension == ".doc":
        return start == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    # A .docx is a zip. We read its list of contents and never unpack it, and
    # refuse one that would unpack to something enormous (a "zip bomb").
    if not start.startswith(b"PK\x03\x04"):
        return False
    try:
        parts = zipfile.ZipFile(file).infolist()
    except Exception:                       # damaged zips fail in many ways, and all mean "not a Word file"
        return False
    return (any(p.filename == "word/document.xml" for p in parts)
            and len(parts) <= 5000 and sum(p.file_size for p in parts) <= MAX_UNPACKED)


@router.post("/subjects/{subject_id}/materials/file")
def upload_file(subject_id: str, id: NewId, assignment_id: str | None = None, upload=Depends(uploaded_file), conn=Depends(get_db, scope="function")):
    find_subject(conn, subject_id)
    assignment_id = check_assignment(conn, subject_id, assignment_id)
    if not isinstance(upload, UploadFile) or not upload.filename:
        fail(422, "Check the highlighted fields.", fields={"file": "Choose a file."})
    # The uploaded name is only ever shown as text. It never decides where the file goes.
    name = re.sub(r"[\x00-\x1f\x7f]", "", re.split(r"[\\/]", upload.filename)[-1]).strip()
    extension = Path(name).suffix.lower()
    if extension not in FILE_TYPES:
        fail(422, "Check the highlighted fields.", fields={"file": "Choose a PDF or Word file (.pdf, .docx or .doc)."})
    if upload.size > MAX_BYTES:
        too_big()
    if not looks_right(upload.file, extension):
        fail(422, "Check the highlighted fields.", fields={"file": f"This is not a working {extension} file. Open it, save it again as PDF or Word, then try again."})

    title = Path(name).stem[:190] + extension
    stored_name = uuid.uuid4().hex + extension
    from .. import accounts, cloud
    hosted = accounts.hosted()
    if hosted and upload.size > 4 * 1024 * 1024:
        fail(413, "Files on the hosted app must be 4 MB or smaller.")
    try:
        if not hosted:
            final, partial = files_dir() / stored_name, files_dir() / f"{stored_name}.part"
            files_dir().mkdir(exist_ok=True)
        with changing(conn, f"Added file {title}") as change:
            if not one_row(conn, "SELECT 1 FROM resources WHERE id = ?", id):
                upload.file.seek(0)
                if hosted:
                    cloud.file_request("POST", stored_name, content=upload.file.read())
                else:
                    with partial.open("wb") as out:
                        shutil.copyfileobj(upload.file, out)
                    partial.replace(final)
                change.insert("resources", {"id": id, "subject_id": subject_id, "assignment_id": assignment_id, "kind": "file", "title": title,
                                            "stored_name": stored_name, "mime": FILE_TYPES[extension], "size": upload.size, "created_at": clock.stamp()})
    except BaseException as error:
        if not hosted:
            final.unlink(missing_ok=True)
        if isinstance(error, OSError):
            fail(507, "The file could not be stored. Check that the disk has free space, then try again.")
        raise
    finally:
        if not hosted:
            partial.unlink(missing_ok=True)
    try:
        if not hosted:
            remove_unused_files(conn)
    except sqlite3.OperationalError:
        pass                                # the upload is saved, and the next one tidies up instead
    return {"item": show(find_row(conn, id)), "change": change.summary()}


@router.get("/materials/{material_id}/file")
def download_file(material_id: str, conn=Depends(get_db, scope="function")):
    row = find_row(conn, material_id)
    if row["kind"] != "file":
        fail(404, "This material has no file to download.")
    path = Path(row["stored_name"])
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", row["title"])      # characters Windows does not allow
    if not name.lower().endswith(path.suffix):                      # the student may have renamed it
        name += path.suffix
    from .. import accounts, cloud
    if accounts.hosted():
        return Response(cloud.file_request("GET", row["stored_name"]), media_type=row["mime"],
                        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name)})
    path = files_dir() / path
    if not path.is_file():
        fail(404, "This file is missing from Semesterly's files folder. Delete it here and upload it again.")
    # FileResponse always sends this as a download and encodes the name safely.
    return FileResponse(path, media_type=row["mime"], filename=name, headers={"X-Content-Type-Options": "nosniff"})


def remove_unused_files(conn):
    from ..db import database_override
    # A concurrent cloud request can still hold a version that references a file.
    if database_override.get() is not None:
        return
    """Delete stored files that no material uses and no Undo could bring back.

    BEGIN IMMEDIATE makes other uploads wait, so a file that is being saved at
    this moment is never mistaken for an unused one.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        used = {r["stored_name"] for r in all_rows(conn, "SELECT stored_name FROM resources")}
        history = " ".join(r["rows"] for r in all_rows(conn, "SELECT rows FROM change_log"))
        for path in files_dir().glob("*"):
            ours = re.fullmatch(r"([0-9a-f]{32}\.(pdf|docx|doc))(\.part)?", path.name)
            if ours and ours[1] not in used and ours[1] not in history:
                try:
                    path.unlink()
                except OSError:
                    pass                    # open in another program, so the next upload tries again
    finally:
        conn.execute("ROLLBACK")            # nothing in the database was changed
