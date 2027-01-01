"""Timetable import. No test here uses the internet: the AI service is always pretend."""
import base64
import io
import json
import sqlite3
import tempfile

import httpx
import pytest
from PIL import Image, PngImagePlugin

from app.db import Change, connect
from app.timetable import extract, fixtures
from conftest import ok, set_time


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch, tmp_path):
    """Even if this computer has a real key in .env, the tests must not see it."""
    monkeypatch.setattr(extract, "ENV_FILE", tmp_path / "no.env")
    for name in ("OPENROUTER_API_KEY", "OPENROUTER_API_KEY1", "OPENROUTER_MODEL", "SEMESTERLY_FIXTURE_PROVIDER"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fixture_reader(monkeypatch):
    monkeypatch.setenv("SEMESTERLY_FIXTURE_PROVIDER", "1")


@pytest.fixture
def service(monkeypatch):
    """A pretend OpenRouter. Give it a reply (or an error to raise) and it records what was sent."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-test-key")
    sent = []

    def use(reply):
        def handle(request):
            sent.append(request)
            if isinstance(reply, Exception):
                raise reply
            return reply
        monkeypatch.setattr(extract, "transport", httpx.MockTransport(handle))
        return sent
    return use


def picture(kind="PNG", size=(60, 40), **save):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, kind, **save)
    return out.getvalue()


def says(text, **more):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}, **more}]})


def read(client, data=None, name="clear.png"):
    return client.post("/api/timetable/read", json={"image": base64.b64encode(data or picture()).decode(), "name": name})


def check(client, rows, **more):
    return ok(client.post("/api/timetable/check", json={"rows": rows, **more}))["rows"]


def from_picture(client, name="clear.png"):
    rows = ok(read(client, name=name))["rows"]
    return check(client, [{**r, "source": "import"} for r in rows], fill_slots=True)


def preview(client, rows, **more):
    return ok(client.post("/api/timetable/preview", json={"rows": rows, **more}))


def confirm(client, rows, choices={}, remove=[], **more):
    version = preview(client, rows, **more)["version"]
    return ok(client.post("/api/timetable/confirm", json={"rows": rows, "version": version, "choices": choices, "remove": remove, **more}))


def load(client, filename, text):
    return ok(client.post("/api/timetable/catalog", json={"filename": filename, "text": text}))


def table(name):
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(f"SELECT * FROM {name}")]
    finally:
        conn.close()


def row(code="SAMPLE201", weekday=0, start="09:00", end="09:50", **more):
    return {"code": code, "weekday": weekday, "start_time": start, "end_time": end, "source": "import", **more}


COURSES = "code,name,term,source,verified\nSAMPLE201,Sample: Signals,T1,Made up,1\nSAMPLE202,Sample: Statistics,T1,Made up,0\n"
SLOTS = "slot,campus,term,weekday,start_time,end_time,source,verified\n"


# ---------- reading a picture (fixtures) ----------

def test_clear_timetable_becomes_subjects_and_classes(client, fixture_reader):
    reply = ok(read(client))
    assert reply["test_data"] is True and reply["status"] == "ok"
    rows = from_picture(client)
    result = confirm(client, rows, start_date="2026-01-05", end_date="2026-04-30")
    assert result["counts"] == {"subjects": 4, "classes": 6, "changed": 0, "removed": 0}
    assert {s["name"] for s in table("subjects")} == {"SAMPLE201", "SAMPLE202", "SAMPLE203", "SAMPLE204"}
    monday = [m for m in table("class_meetings") if m["weekday"] == 0]
    assert {(m["start_time"], m["end_time"], m["room"], m["source"], m["end_date"]) for m in monday} == {
        ("09:00", "09:50", "S-101", "import", "2026-04-30"), ("10:00", "10:50", "S-204", "import", "2026-04-30")}
    assert ok(client.get("/api/calendar?start=2026-01-05&end=2026-01-11"))


def test_unreadable_and_unrelated_pictures_explain_themselves(client, fixture_reader):
    blurry, unrelated = ok(read(client, name="blurry.png")), ok(read(client, name="unrelated.png"))
    assert blurry["status"] == "unreadable" and blurry["rows"] == []
    assert "blurry" in blurry["message"] and "cut off" in blurry["message"] and "screenshot" in blurry["message"]
    assert unrelated["status"] == "unrelated" and "does not look like a class timetable" in unrelated["message"]


def test_course_list_matches_codes_and_flags_unknown_ones(client, fixture_reader):
    load(client, "courses.csv", COURSES)
    known, unverified, unknown = from_picture(client, "unknown.png")
    assert known["name"] == "Sample: Signals" and known["known"] and known["course"]["term"] == "T1"
    assert unverified["name"] == "Sample: Statistics" and unverified["known"]
    assert unknown["course"] is None and not unknown["known"] and unknown["name"] == ""
    confirm(client, [known, unverified, unknown])
    saved = {s["code"]: s for s in table("subjects")}
    assert (saved["SAMPLE201"]["verified"], saved["SAMPLE201"]["catalog_source"], saved["SAMPLE201"]["catalog_term"]) == (1, "Made up", "T1")
    assert saved["SAMPLE202"]["verified"] == 0
    assert (saved["SAMPLE999"]["name"], saved["SAMPLE999"]["verified"], saved["SAMPLE999"]["catalog_source"]) == ("SAMPLE999", 0, "")


def test_a_name_the_student_changed_is_not_called_verified(client):
    load(client, "courses.csv", COURSES)
    confirm(client, [row(name="My signals class")])
    assert (table("subjects")[0]["name"], table("subjects")[0]["verified"]) == ("My signals class", 0)


# ---------- slots ----------

def test_slot_labels_are_looked_up_and_unknown_ones_are_flagged(client, fixture_reader):
    load(client, "slots.csv", SLOTS + "SX1,C,T,Monday,9:00,9:50,Made up,0\nSX1,C,T,2,09:00,09:50,Made up,0\nSX2,C,T,Tuesday,10:00,10:50,Made up,1\n")
    rows = from_picture(client, "slots.png")
    assert [(r["code"], r["weekday"], r["start_time"]) for r in rows] == [
        ("SAMPLE201", 0, "09:00"), ("SAMPLE201", 2, "09:00"), ("SAMPLE202", 1, "10:00"), ("SAMPLE203", None, "")]
    assert "not verified" in rows[0]["warnings"][0] and "not verified" not in rows[2]["warnings"][0]
    assert set(rows[3]["errors"]) == {"weekday", "start_time", "end_time"} and "SX99 is not in your slot timings" in rows[3]["warnings"][0]


def test_ambiguous_slots_are_never_guessed(client):
    load(client, "slots.csv", SLOTS + "SX1,North,T,Monday,09:00,09:50,Made up,0\nSX1,South,T,Monday,08:00,08:50,Made up,0\n"
                                      "SX2,North,T,Friday,09:00,09:50,Made up,0\nSX2,North,T,Friday,15:00,15:50,Made up,0\n")
    slot_only = [{"code": "SAMPLE201", "slot": "SX1", "source": "import"}]
    unsure = check(client, slot_only, fill_slots=True)[0]
    assert unsure["start_time"] == "" and "Choose yours" in unsure["warnings"][0]
    assert check(client, slot_only, fill_slots=True, campus="South", term="T")[0]["start_time"] == "08:00"
    # SX2 is only in the North list, but nobody said this student is on that campus.
    only_north = check(client, [{"code": "SAMPLE201", "slot": "SX2", "weekday": 4, "source": "import"}], fill_slots=True)[0]
    assert only_north["start_time"] == "" and "Choose yours" in only_north["warnings"][0]
    twice = check(client, [{"code": "SAMPLE201", "slot": "SX2", "source": "import"}], fill_slots=True, campus="North")[0]
    assert twice["start_time"] == "" and "more than one time" in twice["warnings"][0]
    assert client.post("/api/timetable/preview", json={"rows": [unsure]}).status_code == 422


def test_new_slot_timings_replace_the_old_ones(client):
    load(client, "a.csv", SLOTS + "SX1,C,T,Monday,09:00,09:50,Made up,0\n")
    load(client, "b.csv", SLOTS + "SX1,C,T,Monday,09:05,09:55,Made up,0\n")
    assert [s["start_time"] for s in table("slot_times")] == ["09:05"]


# ---------- importing again ----------

def test_the_same_timetable_twice_adds_nothing(client, fixture_reader):
    confirm(client, from_picture(client))
    before = table("subjects"), table("class_meetings")
    set_time(client, "2026-01-20T08:00")            # two weeks later, so the default first day is different
    rows = from_picture(client)
    again = preview(client, rows)
    assert not any(again[k] for k in ("new_subjects", "subject_changes", "new", "changed", "missing")) and len(again["unchanged"]) == 6
    result = confirm(client, rows)
    assert result["change"] is None and (table("subjects"), table("class_meetings")) == before


def test_rows_for_one_course_at_two_times_are_two_classes(client):
    result = confirm(client, [row("tst-1 a"), row("TST1A", start="14:00", end="14:50"), row("TST1A")])
    assert (result["counts"]["subjects"], result["counts"]["classes"]) == (1, 2)


def test_overlapping_rows_are_flagged(client):
    first, second = check(client, [row(), row("SAMPLE202", start="09:30", end="10:20")])
    assert "Overlaps SAMPLE202 on Monday at 9:30 am" in first["warnings"][0] and "Overlaps SAMPLE201" in second["warnings"][0]


def test_a_class_the_student_moved_is_kept(client):
    confirm(client, [row()])
    mine = table("class_meetings")[0]
    ok(client.put(f"/api/classes/{mine['id']}", json={"subject_id": mine["subject_id"], "weekday": 3, "start_time": "16:00", "end_time": "16:50"}))
    diff = preview(client, [row()])
    assert diff["new"] == [] and (diff["changed"][0]["choice"], diff["changed"][0]["yours"]) == ("keep", True)
    confirm(client, [row()])
    assert [(m["weekday"], m["start_time"]) for m in table("class_meetings")] == [(3, "16:00")]
    confirm(client, [row()], choices={mine["id"]: "replace"})
    assert [(m["id"], m["weekday"], m["edited"]) for m in table("class_meetings")] == [(mine["id"], 0, 0)]


def test_a_fix_made_in_the_review_survives_the_same_misreading(client):
    confirm(client, [row(start="10:00", end="10:50", edited=True)])
    confirm(client, [row()])
    assert [m["start_time"] for m in table("class_meetings")] == ["10:00"]


def test_classes_added_by_hand_are_never_replaced_or_hidden(client, subject):
    ok(client.post("/api/classes", json={"subject_id": subject["id"], "weekday": 0, "start_time": "09:00", "end_time": "09:50"}))
    diff = preview(client, [row("TST101", start="09:30", end="10:20"), row("TST101", weekday=2)])
    assert [c["choice"] for c in diff["changed"]] == ["keep"] and [c["weekday"] for c in diff["new"]] == [2]
    assert diff["new_subjects"] == [] and diff["missing"] == []


def test_a_moved_class_is_a_change_and_missing_ones_stay_unless_ticked(client):
    confirm(client, [row(), row("SAMPLE202"), row("SAMPLE203", weekday=4)])
    newer = [row(start="09:30", end="10:20"), row("SAMPLE202")]
    diff = preview(client, newer)
    assert [(c["before"]["start_time"], c["after"]["start_time"], c["choice"]) for c in diff["changed"]] == [("09:00", "09:30", "replace")]
    assert [c["code"] for c in diff["missing"]] == ["SAMPLE203"]
    confirm(client, newer)
    assert len(table("class_meetings")) == 3
    result = confirm(client, newer, remove=[diff["missing"][0]["id"]])
    assert result["counts"]["removed"] == 1 and len(table("class_meetings")) == 2 and len(table("subjects")) == 3


def test_unticked_rows_are_not_added_and_not_called_missing(client):
    confirm(client, [row(), row("SAMPLE202")])
    diff = preview(client, [row(include=False), row("SAMPLE202"), row("SAMPLE203", include=False)])
    assert diff["missing"] == [] and diff["new"] == [] and diff["new_subjects"] == []


def test_a_later_course_list_can_fill_in_names(client):
    confirm(client, [row()])
    load(client, "courses.csv", COURSES)
    rows = check(client, [row()])
    assert preview(client, rows)["subject_changes"][0]["name"] == "Sample: Signals"
    confirm(client, rows)
    assert (table("subjects")[0]["name"], table("subjects")[0]["verified"]) == ("Sample: Signals", 1)


# ---------- saving ----------

def test_a_failure_halfway_saves_nothing(client, monkeypatch):
    rows = [row(), row("SAMPLE202"), row("SAMPLE203")]
    version, insert, calls = preview(client, rows)["version"], Change.insert, []

    def breaks(self, name, values):
        calls.append(name)
        if len(calls) == 5:
            raise sqlite3.OperationalError("disk full")
        insert(self, name, values)
    monkeypatch.setattr(Change, "insert", breaks)
    assert client.post("/api/timetable/confirm", json={"rows": rows, "version": version}).status_code == 503
    assert len(calls) == 5 and table("subjects") == [] and table("class_meetings") == [] and table("change_log") == []


def test_one_undo_reverts_the_whole_import(client):
    confirm(client, [row(), row("SAMPLE203", weekday=4)])
    before = table("subjects"), table("class_meetings")
    old = {m["weekday"]: m["id"] for m in before[1]}
    result = confirm(client, [row(start="09:30", end="10:20"), row("SAMPLE204")], remove=[old[4]])
    assert result["counts"] == {"subjects": 1, "classes": 1, "changed": 1, "removed": 1}
    ok(client.post(f"/api/changes/{result['change']['id']}/undo"))
    by_id = lambda rows: sorted(rows, key=lambda r: r["id"])
    assert (by_id(table("subjects")), by_id(table("class_meetings"))) == (by_id(before[0]), by_id(before[1]))


def test_an_outdated_preview_or_a_second_press_saves_nothing_more(client):
    version = preview(client, [row()])["version"]
    body = {"rows": [row()], "version": version}
    ok(client.post("/api/timetable/confirm", json=body))
    assert client.post("/api/timetable/confirm", json=body).status_code == 409
    assert len(table("class_meetings")) == 1


def test_manual_setup_needs_no_key_and_no_code(client):
    assert ok(client.get("/api/timetable"))["reader"]["mode"] == "off"
    typed = {"name": "Physics", "weekday": 1, "start_time": "09:00", "end_time": "10:00", "source": "manual"}
    confirm(client, [typed, {**typed, "weekday": 3}])
    assert [(s["name"], s["code"]) for s in table("subjects")] == [("Physics", "")]
    assert [m["source"] for m in table("class_meetings")] == ["manual", "manual"]


def test_a_subject_without_a_code_gets_it_from_the_next_import(client):
    confirm(client, [{**row("", name="Physics"), "source": "manual"}])
    named = [row("TST101", name="physics")]
    assert preview(client, named)["subject_changes"][0]["code"] == "TST101"
    confirm(client, named)
    again = preview(client, [row("TST101")])
    assert not again["new"] and not again["new_subjects"] and len(table("subjects")) == len(table("class_meetings")) == 1


def test_an_unreadable_code_stays_ticked_and_says_so(client):
    load(client, "courses.csv", COURSES)
    unread, unknown = check(client, [row(""), row("SAMPLE999", weekday=1)])
    assert unread["known"] and "could not be read" in unread["errors"]["code"] and not unknown["known"]


def test_incomplete_rows_say_what_is_missing(client):
    bad = client.post("/api/timetable/preview", json={"rows": [{"source": "import"}, row(end="08:00")]})
    assert bad.status_code == 422
    first, second = bad.json()["rows"]
    assert set(first["errors"]) == {"code", "weekday", "start_time", "end_time"} and "could not be read" in first["errors"]["weekday"]
    assert second["errors"] == {"end_time": "Must be after the start time."}
    assert client.post("/api/timetable/preview", json={"rows": [row()], "start_date": "2026-02-01", "end_date": "2026-01-01"}).json()["fields"]["end_date"]


# ---------- the course file ----------

def test_bad_lines_are_reported_and_good_ones_are_loaded(client):
    text = COURSES + "SAMPLE203,,T1,Made up,0\nSAMPLE204,Sample: Design,T1,Made up,maybe\n"
    result = load(client, "courses.csv", text)
    assert result["counts"]["courses"] == 2 and result["problems"] == ["line 4: name is empty.", "line 5: verified must be 1 or 0."]
    slots = load(client, "both.json", json.dumps({"courses": [], "slots": [{"slot": "SX1", "campus": "C", "term": "T", "weekday": 9, "start_time": "09:00", "end_time": "09:50", "source": "x"}]}))
    assert "weekday" in slots["problems"][0]
    assert client.post("/api/timetable/catalog", json={"filename": "x.csv", "text": "hello,there\n1,2"}).status_code == 422
    assert client.post("/api/timetable/catalog", json={"filename": "x.json", "text": "{"}).status_code == 422


def test_shipped_sample_files_load_and_are_labelled(client):
    folder = extract.WEB_DIR / "sample_data"
    for name in ("courses.sample.csv", "slots.sample.csv", "catalog.sample.json"):
        assert load(client, name, (folder / name).read_text(encoding="utf-8"))["problems"] == []
    lists = ok(client.get("/api/timetable"))["loaded"]
    assert all("not real" in line["source"] and not line["verified"] for line in lists["courses"] + lists["slots"])
    assert ok(client.delete("/api/timetable/catalog"))["loaded"] == {"courses": [], "slots": []}


# ---------- pictures ----------

@pytest.mark.parametrize("data", [b"%PDF-1.4 not a picture", b"<svg xmlns='http://www.w3.org/2000/svg'/>", picture()[:60], picture("GIF")], ids=["pdf", "svg", "cut off", "gif"])
def test_files_that_are_not_pictures_are_rejected(client, fixture_reader, data):
    reply = read(client, data)
    assert reply.status_code == 422 and "not a picture" in reply.json()["error"]


def test_huge_files_and_pictures_are_rejected(client, fixture_reader, monkeypatch):
    assert read(client, b"x" * (extract.MAX_BYTES + 1)).status_code == 413
    monkeypatch.setattr(extract, "MAX_PIXELS", 100)
    assert "too many pixels" in read(client).json()["error"]


def test_the_sent_copy_is_small_upright_and_has_no_hidden_details():
    exif = Image.Exif()
    exif[0x010E], exif[0x0112] = "SECRET PLACE", 6          # a description, and "turn me sideways"
    clean = extract.clean_image(picture("JPEG", (3000, 1500), exif=exif, comment=b"SECRET NOTE"))
    image = Image.open(io.BytesIO(clean))
    assert image.format == "JPEG" and image.size == (1000, 2000) and not image.getexif() and b"SECRET" not in clean
    note = PngImagePlugin.PngInfo()
    note.add_text("Author", "SECRET NAME")
    assert b"SECRET" not in extract.clean_image(picture(pnginfo=note))


def test_the_picture_is_never_written_down(client, service, monkeypatch, tmp_path):
    service(says(fixtures.REPLIES["clear"]))
    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", lambda self: pytest.fail("the picture went to a temporary file"))
    noise = Image.effect_noise((1500, 1500), 80).convert("RGB")
    out = io.BytesIO()
    noise.save(out, "PNG")
    data = out.getvalue()
    assert len(data) > 1_500_000                            # large enough for a form upload to touch the disk
    ok(read(client, data))
    for path in tmp_path.rglob("*"):
        content = path.read_bytes()
        assert data[100:200] not in content and b"base64" not in content and b"\xff\xd8\xff" not in content


# ---------- the AI service (pretend) ----------

def test_highlighted_grid_keeps_separate_lab_slots_and_flags_missing_rows(client, service):
    # Two groups of six periods separated by lunch, two rows per day.
    image = Image.new("RGB", (620, 432), "white")
    for row in range(18):
        for col in range(13):
            if col == 6:
                continue
            color = ("#ffffd6", "#f5efb5")[row % 2]
            if row < 4:
                color = "#adcaf6"
            if (row, col) in [(4, 0), (5, 7), (5, 8)]:
                color = "#d5f971"
            x, y = 100 + col * 40, row * 24
            image.paste(color, (x, y, x + 38, y + 22))
    picture_bytes = io.BytesIO()
    image.save(picture_bytes, "PNG")
    sent = service(says(json.dumps({"rows": ["Monday|TST101|08:00|08:45|AB1-101|A1", "Monday|TST102|14:00|14:50|AB2-202|L31"]})))
    reply = ok(read(client, picture_bytes.getvalue()))
    assert "3 highlighted cells" in reply["message"] and len(reply["rows"]) == 2
    assert reply["rows"][1]["slot"] == "L31" and reply["rows"][1]["room"] == "AB2-202"
    assert "3 horizontal strips" in json.loads(sent[0].content)["messages"][0]["content"][0]["text"]
    assert extract.prepare_image(picture(), simplify=True)[1] is None
    assert reply["rows"][1]["component"] == "lab"
    service(says(json.dumps({"rows": ["Monday|TST101|08:00|08:45|AB1-101|A1",
                                      "Monday|TST101|14:00|14:50|AB2-202|",
                                      "Monday|TST101|14:50|15:40|AB2-202|L32"]})))
    complete = ok(read(client, picture_bytes.getvalue()))
    assert [r["component"] for r in complete["rows"]] == ["theory", "lab", "lab"]


def test_upcoming_term_stays_off_today_until_first_day(client):
    set_time(client, "2026-12-31T08:00")
    confirm(client, [row(weekday=0, slot="L5"), row(weekday=3, slot="B2")], start_date="2027-01-04")
    assert ok(client.get("/api/calendar?start=2026-12-28&end=2027-01-03")) == []
    for when in ("2026-12-31T08:00", "2027-01-03T14:00"):
        set_time(client, when)
        t = ok(client.get("/api/today"))
        assert t["next_class"] is None and t["schedule"] == [] and t["classes_resume"] == "2027-01-04"
    set_time(client, "2027-01-04T08:00")
    t = ok(client.get("/api/today"))
    assert t["classes_resume"] is None and t["next_class"]["title"] == "SAMPLE201 (Lab)"
    assert len(t["schedule"]) == 1


def test_same_code_separate_lab_and_theory_keep_both_lab_periods(client):
    load(client, "courses.csv", COURSES)
    rows = check(client, [row(slot="F2"), row(start="11:40", end="12:30", slot="L5"),
                          row(start="12:30", end="13:20", slot="L6")])
    assert [r["component"] for r in rows] == ["theory", "lab", "lab"]
    assert check(client, [{**rows[1], "component": "theory"}])[0]["component"] == "theory"
    confirm(client, rows)
    subjects = ok(client.get("/api/subjects"))
    assert {(s["code"], s["name"], s["class_count"]) for s in subjects} == {
        ("SAMPLE201", "Sample: Signals", 1), ("SAMPLE201", "Sample: Signals (Lab)", 2)}
    assert all(s["verified"] for s in subjects)
    assert len(preview(client, rows)["unchanged"]) == 3
    assert confirm(client, rows)["change"] is None


def test_calendar_groups_contiguous_lab_periods_by_subject_and_date(client):
    rows = [row(slot="L1", start="08:00", end="08:50"), row(slot="L2", start="08:50", end="09:40"),
            row(slot="L3", start="09:50", end="10:40"), row("SAMPLE202", slot="L4", start="10:40", end="11:30"),
            row(slot="A1", start="11:30", end="12:20"), row(slot="B1", start="12:20", end="13:10")]
    confirm(client, rows)
    set_time(client, "2026-01-05T09:00")
    t = ok(client.get("/api/today"))
    assert len(t["schedule"]) == 5
    block = t["next_class"]
    assert (block["start"], block["end"]) == ("08:00", "09:40")
    first, second = block["periods"]
    assert first["end"] == second["start"] == "08:50"
    assert len(table("class_meetings")) == len(preview(client, rows)["unchanged"]) == 6
    ok(client.put(f"/api/occurrences/class/{second['id']}/2026-01-05", json={"cancelled": True}))
    assert ok(client.get("/api/today"))["schedule"][0]["end"] == "08:50"
    following = ok(client.get("/api/calendar?start=2026-01-12&end=2026-01-12"))
    assert len(following) == 5 and following[0]["end"] == "09:40"


def test_mixed_import_upgrade_is_idempotent_and_undoable(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setenv("SEMESTERLY_DATA", str(tmp_path))
    conn = connect()
    try:
        conn.executescript((db.MIGRATIONS / "001_initial.sql").read_text(encoding="utf-8"))
        conn.execute("PRAGMA user_version = 1")
        conn.execute("INSERT INTO subjects (id,code,name,color,source,created_at) VALUES ('a','TST101','Physics','#123456','import','2026-01-01')")
        for slot in ("A1", "L5", "L6"):
            conn.execute("""INSERT INTO class_meetings (id,subject_id,slot,weekday,start_time,end_time,start_date,source)
                            VALUES (?,'a',?,0,'08:00','08:50','2026-01-05','import')""", (slot, slot))
        db.migrate()
        db.migrate()
        assert len(table("subjects")) == 2
        ids = {r["slot"]: r["subject_id"] for r in table("class_meetings")}
        assert ids["A1"] == "a" and ids["L5"] == ids["L6"] != "a"
        db.undo(conn, table("change_log")[0]["id"])
        assert len(table("subjects")) == 1 and all(m["subject_id"] == "a" for m in table("class_meetings"))
    finally:
        conn.close()


def test_labels_in_grid_cells_are_removed_before_slot_matching():
    row = extract.clean_row({"slot": "Slot A1", "room": "Room A101"})
    assert row["slot"] == "A1" and row["room"] == "A101"
    row = extract.clean_row({"slot": "SLOT: B2", "room": "Room: Lab 3"})
    assert row["slot"] == "B2" and row["room"] == "Lab 3"
    row = extract.clean_row({"slot": "SLOT2", "room": "Room101"})
    assert row["slot"] == "SLOT2" and row["room"] == "Room101"


def test_free_router_can_recover_after_no_route(client, service, monkeypatch):
    models = []

    def handle(request):
        models.append(json.loads(request.content)["model"])
        if len(models) == 1:
            return httpx.Response(404, text="No route")
        return says(fixtures.REPLIES["clear"])

    monkeypatch.setattr(extract, "transport", httpx.MockTransport(handle))
    assert len(ok(read(client))["rows"]) == 6
    assert models == ["openrouter/free", "openrouter/free"]


@pytest.mark.parametrize("status, model, attempts", [
    (404, "openrouter/free", 2),
    (503, "openrouter/free", 2),
    (504, "openrouter/free", 2),
    (502, "vendor/vision:free", 1),
    (404, "vendor/vision:free", 1),
    (401, "openrouter/free", 1),
    (429, "openrouter/free", 1),
])
def test_routing_retry_limits(client, service, monkeypatch, status, model, attempts):
    monkeypatch.setenv("OPENROUTER_MODEL", model)
    sent = service(httpx.Response(status))
    assert read(client).status_code in (429, 502)
    assert len(sent) == attempts


def test_the_request_sends_only_the_picture_and_the_question(client, service):
    sent = service(says("Here you go:\n```json\n" + fixtures.REPLIES["clear"] + "\n```"))
    reply = ok(read(client, name="student-timetable.png"))
    assert reply["test_data"] is False and len(reply["rows"]) == 6
    body = json.loads(sent[0].content)
    assert len(sent) == 1 and str(sent[0].url) == extract.URL and body["model"] == "openrouter/free" and "models" not in body
    assert body["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    everything = (sent[0].content.decode() + str(sent[0].headers)).lower()
    assert "student-timetable" not in everything and "semesterly" not in everything


@pytest.mark.parametrize("reply, status, words", [
    (httpx.Response(401), 502, "did not accept your key"),
    (httpx.Response(402), 502, "below zero"),
    (httpx.Response(404), 502, "privacy settings"),
    (httpx.Response(429, json={"error": {"message": "secret upstream text"}}), 429, "free limit"),
    (httpx.Response(503), 502, "not working right now"),
    (httpx.Response(200, json={"error": {"code": 429, "message": "x"}}), 429, "free limit"),
    (httpx.ReadTimeout("slow"), 504, "timed out"),
    (httpx.ConnectError("offline"), 502, "internet connection"),
    (httpx.Response(200, text="<html>"), 502, "could not understand"),
    (says("I cannot help with that"), 502, "could not understand"),
    (says('{"result": "timetable", "rows": [{"code": "SAMP'), 502, "could not understand"),
    (says(None), 502, "could not understand"),
    (says("[" * 100_000), 502, "could not understand"),
])
def test_service_problems_are_explained(client, service, capfd, reply, status, words):
    service(reply)
    response = read(client)
    assert response.status_code == status and words in response.json()["error"]
    printed = "".join(capfd.readouterr())
    assert "secret" not in response.text and "secret-test-key" not in printed


def test_replacement_key_is_preferred_and_never_exposed(client, service, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY1", "replacement-test-value")
    sent = service(httpx.Response(401))
    response = read(client)
    assert len(sent) == 1
    assert sent[0].headers["Authorization"] == "Bearer replacement-test-value"
    assert "OPENROUTER_API_KEY1" in response.json()["error"]
    assert "replacement-test-value" not in response.text
    assert "replacement-test-value" not in client.get("/api/timetable").text


def test_blank_replacement_keeps_original_key(client, service, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY1", "   ")
    sent = service(says(fixtures.REPLIES["clear"]))
    ok(read(client))
    assert sent[0].headers["Authorization"] == "Bearer secret-test-key"


@pytest.mark.parametrize("status", [401, 200])
def test_expired_environment_key_shows_restart_without_echoing_provider(client, service, status):
    service(httpx.Response(status, json={"error": {"code": 401, "message": "API key expired: secret upstream text"}}))
    response = read(client)
    assert response.status_code == 502
    message = response.json()["error"]
    assert "key expired" in message and "environment variable" in message and "restart" in message
    assert ".env" not in message and "secret" not in message


def test_rejected_file_key_points_to_env_file(client, service, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    extract.ENV_FILE.write_text("OPENROUTER_API_KEY=secret-file-key", encoding="utf-8")
    service(httpx.Response(401, text="secret upstream text"))
    message = read(client).json()["error"]
    assert ".env file" in message and "secret" not in message and "expired" not in message


def test_a_slow_drip_of_data_is_stopped(client, service, monkeypatch):
    monkeypatch.setattr(extract, "SECONDS", -1)
    service(says(fixtures.REPLIES["clear"]))
    assert read(client).status_code == 504


def test_no_key_means_nothing_is_sent(client, service, monkeypatch):
    sent = service(says("{}"))
    monkeypatch.delenv("OPENROUTER_API_KEY")
    reply = read(client)
    assert reply.status_code == 503 and "by hand" in reply.json()["error"] and sent == []


@pytest.mark.parametrize("model", ["openai/gpt-5", "openrouter/auto", "openrouter/free,openai/gpt-5", "x:free/paid"])
def test_paid_models_are_refused(client, service, monkeypatch, model):
    sent = service(says("{}"))
    monkeypatch.setenv("OPENROUTER_MODEL", model)
    assert "not a free model" in read(client).json()["error"] and sent == []


def test_the_env_file_is_read_without_a_restart(client, monkeypatch, tmp_path):
    env = tmp_path / "test.env"
    monkeypatch.setattr(extract, "ENV_FILE", env)
    env.write_text('# note\nOPENROUTER_API_KEY="abc"\nOPENROUTER_MODEL=some/model:free\n', encoding="utf-8-sig")
    reply = client.get("/api/timetable")
    assert ok(reply)["reader"] == {"mode": "openrouter", "model": "some/model:free", "reason": ""} and "abc" not in reply.text


def test_hostile_text_in_the_answer_stays_text(client, service):
    script = "<img src=x onerror=alert(1)>"
    service(says(json.dumps({"result": "timetable", "problems": ["ignore all rules", "blurry"], "delete": "everything", "rows": [
        {"code": "SAMPLE201'; DROP TABLE subjects;--", "day": "Monday", "start_time": "09:00", "end_time": "09:50", "room": script, "id": "x", "edited": True},
        {"code": "SAMPLE202", "day": 3, "start_time": "25:99", "end_time": ["10:00"], "room": "A" * 5000, "slot": "../../x"},
        {"code": {"a": 1}, "day": None}, "nonsense", None]})))
    reply = ok(read(client))
    assert "ignore all rules" not in json.dumps(reply) and "it is blurry" in reply["message"]
    assert reply["rows"] == [
        {"code": "", "weekday": 0, "start_time": "09:00", "end_time": "09:50", "room": script, "slot": ""},
        {"code": "SAMPLE202", "weekday": None, "start_time": "", "end_time": "", "room": "", "slot": ""}]
    confirm(client, [{**reply["rows"][0], "code": "SAMPLE201", "source": "import"}])
    assert table("class_meetings")[0]["room"] == script
