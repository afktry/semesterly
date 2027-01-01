"""Syllabus topics, notes, links and private files. The files here are tiny fakes."""
import io
import sqlite3
import uuid
import zipfile
from urllib.parse import quote

import pytest

from app import db
from app.routes import materials
from conftest import ok

PDF = b"%PDF-1.4\nfixture"
DOC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 40


def docx(**parts):
    """A zip that has the one part every Word file has."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (parts or {"word/document.xml": "<w:document/>"}).items():
            z.writestr(name, data)
    return out.getvalue()


def new_id():
    return str(uuid.uuid4())


def page(client, subject, **query):
    return ok(client.get(f"/api/subjects/{subject['id']}/materials", params=query))


def titles(client, subject, **query):
    return [r["title"] for r in page(client, subject, **query)["resources"]]


def add(client, subject, kind="note", **more):
    body = {"id": new_id(), "kind": kind, "title": "Week 1", **more}
    return ok(client.post(f"/api/subjects/{subject['id']}/materials", json=body))["item"]


def upload(client, subject, name="Unit 1.pdf", data=PDF, **query):
    return client.post(f"/api/subjects/{subject['id']}/materials/file", params={"id": new_id(), **query}, files={"file": (name, data)})


def undo(client, result):
    return ok(client.post(f"/api/changes/{result['change']['id']}/undo"))


def on_disk():
    return sorted(p.name for p in materials.files_dir().glob("*"))


def field_error(response, name, status=422):
    assert response.status_code == status, response.text
    return response.json()["fields"][name]


@pytest.fixture
def assignment(client, subject):
    return ok(client.post("/api/assignments", json={"id": new_id(), "title": "Lab report", "subject_id": subject["id"], "due_date": "2026-01-09"}))["item"]


@pytest.fixture
def other(client):
    """An assignment that belongs to a different subject."""
    maths = ok(client.post("/api/subjects", json={"name": "Maths"}))["item"]
    return ok(client.post("/api/assignments", json={"id": new_id(), "title": "Problem set", "subject_id": maths["id"], "due_date": "2026-01-09"}))["item"]


# ---------- topics ----------

def add_topics(client, subject, text, form_id=None):
    return client.post(f"/api/subjects/{subject['id']}/topics", json={"id": form_id or new_id(), "text": text})


def topic_names(client, subject):
    return [t["title"] for t in page(client, subject)["topics"]]


def test_paste_topics_once(client, subject):
    form_id = new_id()
    result = ok(add_topics(client, subject, "Waves\r\n\n  Optics  \nHeat\n", form_id))
    assert ok(add_topics(client, subject, "Waves\nOptics\nHeat", form_id))["change"] is None     # a repeated Save adds nothing
    ok(add_topics(client, subject, "Light"))
    assert topic_names(client, subject) == ["Waves", "Optics", "Heat", "Light"]
    undo(client, result)
    assert topic_names(client, subject) == ["Light"]


def test_topic_text_is_checked(client, subject):
    assert "at least one" in field_error(add_topics(client, subject, " \n "), "text")
    assert "200 characters" in field_error(add_topics(client, subject, "Fine\n" + "x" * 201), "text")
    assert "200 topics" in field_error(add_topics(client, subject, "a\n" * 201), "text")
    assert topic_names(client, subject) == []


def test_cover_rename_and_delete_a_topic(client, subject):
    ok(add_topics(client, subject, "Waves\nOptics"))
    waves = page(client, subject)["topics"][0]
    assert ok(client.patch(f"/api/topics/{waves['id']}", json={"covered": True}))["item"]["covered_at"]
    listed = ok(client.get("/api/subjects"))[0]
    assert (listed["topics_covered"], listed["topic_count"]) == (1, 2)
    renamed = ok(client.patch(f"/api/topics/{waves['id']}", json={"title": "Wave motion"}))["item"]
    assert renamed["title"] == "Wave motion" and renamed["covered_at"]
    assert ok(client.patch(f"/api/topics/{waves['id']}", json={"covered": False}))["item"]["covered_at"] is None
    assert field_error(client.patch(f"/api/topics/{waves['id']}", json={"title": "  "}), "title")
    deleted = ok(client.delete(f"/api/topics/{waves['id']}"))
    assert topic_names(client, subject) == ["Optics"]
    undo(client, deleted)
    assert topic_names(client, subject) == ["Wave motion", "Optics"]
    assert client.delete("/api/topics/unknown").status_code == 404


def test_reorder_topics(client, subject):
    ok(add_topics(client, subject, "A\nB\nC\nD"))
    a, b, c, d = page(client, subject)["topics"]

    def move(topic, direction):
        return ok(client.post(f"/api/topics/{topic['id']}/move", json={"direction": direction}))

    ok(client.delete(f"/api/topics/{b['id']}"))         # leaves a gap in the numbers
    moved = move(d, "up")
    assert topic_names(client, subject) == ["A", "D", "C"]
    assert move(a, "up")["change"] is None              # already first
    assert move(c, "down")["change"] is None            # already last
    undo(client, moved)
    assert topic_names(client, subject) == ["A", "C", "D"]
    assert client.post(f"/api/topics/{a['id']}/move", json={"direction": "sideways"}).status_code == 422


# ---------- notes and links ----------

def test_note_and_link(client, subject, assignment):
    note = add(client, subject, title="Formulas", body="v = u + at\nsecond line")
    link = add(client, subject, "link", title="Slides", url="https://example.com/a?b=1", assignment_id=assignment["id"])
    assert link["assignment_title"] == "Lab report" and "stored_name" not in link
    assert titles(client, subject) == ["Slides", "Formulas"]
    assert titles(client, subject, assignment_id=assignment["id"]) == ["Slides"]

    edited = ok(client.patch(f"/api/materials/{note['id']}", json={"title": "Motion", "body": "v = u", "assignment_id": assignment["id"]}))
    assert (edited["item"]["title"], edited["item"]["body"], edited["item"]["assignment_id"]) == ("Motion", "v = u", assignment["id"])
    detached = ok(client.patch(f"/api/materials/{note['id']}", json={"assignment_id": ""}))["item"]
    assert detached["assignment_id"] is None and detached["title"] == "Motion"

    deleted = ok(client.delete(f"/api/materials/{link['id']}"))
    assert titles(client, subject) == ["Motion"]
    undo(client, deleted)
    assert titles(client, subject) == ["Slides", "Motion"]


def test_repeated_save_keeps_one_note(client, subject):
    body = {"id": new_id(), "kind": "note", "title": "Once"}
    for _ in range(2):
        ok(client.post(f"/api/subjects/{subject['id']}/materials", json=body))
    assert titles(client, subject) == ["Once"]


@pytest.mark.parametrize("url", ["", "example.com", "javascript:alert(1)", "file:///c:/x", "data:text/html,x"])
def test_only_web_links(client, subject, url):
    body = {"id": new_id(), "kind": "link", "title": "Bad", "url": url}
    assert field_error(client.post(f"/api/subjects/{subject['id']}/materials", json=body), "url")
    link = add(client, subject, "link", url="https://example.com")
    assert field_error(client.patch(f"/api/materials/{link['id']}", json={"url": url}), "url")


def test_script_text_stays_text(client, subject):
    text = "<script>alert(1)</script><img src=x onerror=alert(1)>"
    add(client, subject, title=text, body=text)
    ok(add_topics(client, subject, text))
    result = page(client, subject)
    assert result["topics"][0]["title"] == result["resources"][0]["title"] == result["resources"][0]["body"] == text


def test_assignment_from_another_subject_is_refused(client, subject, other):
    url, note = f"/api/subjects/{subject['id']}/materials", add(client, subject)
    assert field_error(client.post(url, json={"id": new_id(), "kind": "note", "title": "x", "assignment_id": other["id"]}), "assignment_id")
    assert field_error(client.patch(f"/api/materials/{note['id']}", json={"assignment_id": other["id"]}), "assignment_id")
    assert field_error(upload(client, subject, assignment_id=other["id"]), "assignment_id")
    assert titles(client, subject) == ["Week 1"] and on_disk() == []


def test_search_treats_symbols_as_text(client, subject):
    add(client, subject, title="Score 100%")
    add(client, subject, title="Score 1000")
    add(client, subject, title="unit_2", body="back\\slash")
    add(client, subject, title="unit 2")
    ok(add_topics(client, subject, "50% rule\nOther"))
    assert titles(client, subject, q="100%") == ["Score 100%"]
    assert titles(client, subject, q="t_2") == ["unit_2"]
    assert titles(client, subject, q="K\\S") == ["unit_2"]         # note text, any letter case
    assert [t["title"] for t in page(client, subject, q="%")["topics"]] == ["50% rule"]
    assert titles(client, subject, q="nothing like this") == []


# ---------- files ----------

def file_name(value):
    """Name each test after its file. The bytes hold a timestamp, so they would change the name on every run."""
    return value if isinstance(value, str) else "data"


@pytest.mark.parametrize("name, data, mime", [("Unit 1.pdf", PDF, "application/pdf"), ("Lab.DOCX", docx(), materials.FILE_TYPES[".docx"]), ("Old.doc", DOC, "application/msword")], ids=file_name)
def test_upload_and_download(client, subject, assignment, name, data, mime):
    item = ok(upload(client, subject, name, data, assignment_id=assignment["id"]))["item"]
    assert (item["title"].lower(), item["size"], item["available"], item["assignment_id"]) == (name.lower(), len(data), True, assignment["id"])
    assert len(on_disk()) == 1 and "unit" not in on_disk()[0] and "lab" not in on_disk()[0]
    reply = client.get(f"/api/materials/{item['id']}/file")
    assert reply.content == data and reply.headers["content-type"] == mime
    assert reply.headers["content-disposition"].startswith("attachment") and reply.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("name, data", [
    ("page.html", b"<script>"), ("photo.png", b"\x89PNG"), ("macro.docm", docx()), ("noextension", PDF), ("notes.pdf.exe", PDF),       # wrong type
    ("fake.pdf", b"<script>alert(1)</script>"), ("empty.pdf", b""), ("fake.doc", PDF), ("fake.docx", DOC),                             # wrong content
    ("other.docx", docx(**{"readme.txt": "hi"})), ("broken.docx", docx()[:60])], ids=file_name)
def test_unsuitable_files_are_refused(client, subject, name, data):
    assert field_error(upload(client, subject, name, data), "file")
    assert titles(client, subject) == [] and on_disk() == []


def test_zip_bomb_is_refused(client, subject, monkeypatch):
    monkeypatch.setattr(materials, "MAX_UNPACKED", 1_000_000)
    bomb = docx(**{"word/document.xml": "0" * 1_000_001})
    assert len(bomb) < 5_000                                    # tiny until something unpacks it
    assert field_error(upload(client, subject, "bomb.docx", bomb), "file")


def test_size_limit(client, subject, monkeypatch):
    monkeypatch.setattr(materials, "MAX_BYTES", 50_000)
    ok(upload(client, subject, data=PDF.ljust(50_000)))                                             # exactly the limit
    assert "20 MB" in field_error(upload(client, subject, data=PDF.ljust(50_001)), "file", 413)     # one byte over
    assert "20 MB" in field_error(upload(client, subject, data=PDF.ljust(500_000)), "file", 413)    # stopped while reading
    assert len(on_disk()) == 1


def test_missing_file_field(client, subject):
    url = f"/api/subjects/{subject['id']}/materials/file"
    assert field_error(client.post(url, params={"id": new_id()}, files={"wrong": ("a.pdf", PDF)}), "file")
    assert field_error(client.post(url, params={"id": new_id()}, data={"file": "just text"}), "file")
    assert field_error(client.post(url, files={"file": ("a.pdf", PDF)}), "id")


def test_repeated_upload_keeps_one_file(client, subject):
    form_id = new_id()
    first, again = ok(upload(client, subject, id=form_id)), ok(upload(client, subject, id=form_id))
    assert again["item"] == first["item"] and again["change"] is None and len(on_disk()) == 1


def test_hostile_names_never_reach_the_disk_or_the_header(client, subject):
    item = ok(upload(client, subject, "..\\..\\..\\evil.pdf"))["item"]
    assert item["title"] == "evil.pdf"
    assert ok(upload(client, subject, "../../../etc/passwd.pdf"))["item"]["title"] == "passwd.pdf"
    assert all(len(name) == 36 for name in on_disk())           # 32 random characters and .pdf

    ok(client.patch(f"/api/materials/{item['id']}", json={"title": 'நோட்ஸ் "1"/../x'}))
    header = client.get(f"/api/materials/{item['id']}/file").headers["content-disposition"]
    assert header.lower() == f"attachment; filename*=utf-8''{quote('நோட்ஸ் -1--..-x.pdf')}".lower()     # .pdf is put back


def test_deleted_file_survives_undo_even_after_another_upload(client, subject):
    item = ok(upload(client, subject))["item"]
    deleted = ok(client.delete(f"/api/materials/{item['id']}"))
    assert client.get(f"/api/materials/{item['id']}/file").status_code == 404
    ok(upload(client, subject, "Unit 2.pdf"))                   # an upload also clears unused files
    undo(client, deleted)
    assert client.get(f"/api/materials/{item['id']}/file").content == PDF


def test_deleted_subject_brings_its_file_back(client, subject):
    item = ok(upload(client, subject))["item"]
    undo(client, ok(client.delete(f"/api/subjects/{subject['id']}")))
    assert client.get(f"/api/materials/{item['id']}/file").content == PDF


def test_unused_files_are_removed(client, subject):
    undo(client, ok(upload(client, subject)))                   # an undone upload can never come back
    item = ok(upload(client, subject, "Keep.pdf"))["item"]
    assert len(on_disk()) == 1
    ok(client.delete(f"/api/materials/{item['id']}"))
    (materials.files_dir() / "my own file.pdf").write_bytes(PDF)        # not ours, so never touched
    (materials.files_dir() / f"{'a' * 32}.pdf.part").write_bytes(PDF)   # left by a crash
    conn = db.connect()
    materials.remove_unused_files(conn)
    assert len(on_disk()) == 2                                  # Undo could still bring Keep.pdf back
    conn.execute("DELETE FROM change_log")
    materials.remove_unused_files(conn)
    conn.close()
    assert on_disk() == ["my own file.pdf"]


def test_failed_save_leaves_no_file(client, subject, monkeypatch):
    def broken(self, table, row):
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(db.Change, "insert", broken)
    assert upload(client, subject).status_code == 503
    assert on_disk() == [] and titles(client, subject) == []


def test_missing_file_on_disk_is_explained(client, subject):
    item = ok(upload(client, subject))["item"]
    (materials.files_dir() / on_disk()[0]).unlink()
    assert page(client, subject)["resources"][0]["available"] is False
    reply = client.get(f"/api/materials/{item['id']}/file")
    assert reply.status_code == 404 and "missing" in reply.json()["error"]
    note = add(client, subject)
    assert client.get(f"/api/materials/{note['id']}/file").status_code == 404
