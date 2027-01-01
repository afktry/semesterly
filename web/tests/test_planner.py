"""Assignments, calendar, conflicts and undo, through the same URLs the browser uses."""
import uuid

import pytest
from conftest import ok, set_time


def new(client, subject, title="Lab report", due="2026-01-09", time="17:00", **more):
    row_id = str(uuid.uuid4())
    ok(client.post("/api/assignments", json={"id": row_id, "title": title, "subject_id": subject["id"], "due_date": due, "due_time": time, **more}))
    return row_id


def step(client, a, title="Draft", minutes=60):
    row_id = str(uuid.uuid4())
    ok(client.post(f"/api/assignments/{a}/steps/new", json={"id": row_id, "title": title, "estimated_minutes": minutes}))
    return row_id


def plan(client, a, date, time, minutes=60, step_id=None, **more):
    row_id = str(uuid.uuid4())
    reply = client.post("/api/sessions", json={"id": row_id, "assignment_id": a, "step_id": step_id, "date": date, "time": time, "minutes": minutes, **more})
    return row_id, reply


def busy(client, date, start, end, **more):
    return ok(client.post("/api/busy", json={"title": "Club", "start_date": date, "start_time": start, "end_time": end, **more}))


def add_class(client, subject, weekday=0, start="10:00", end="11:00", **more):
    row_id = str(uuid.uuid4())
    ok(client.post("/api/classes", json={"id": row_id, "subject_id": subject["id"], "weekday": weekday, "start_time": start, "end_time": end, **more}))
    return row_id


def items(client, start, end, kind):
    return [i for i in ok(client.get(f"/api/calendar?start={start}&end={end}")) if i["kind"] == kind]


# ---------- assignments ----------

@pytest.mark.parametrize("field, value", [("title", "   "), ("due_date", "2026-02-30"), ("due_date", ""), ("due_time", "25:00"), ("link", "javascript:alert(1)"), ("subject_id", "missing"), ("estimated_minutes", -5)])
def test_bad_input_names_the_field(client, subject, field, value):
    body = {"id": str(uuid.uuid4()), "title": "Essay", "subject_id": subject["id"], "due_date": "2026-01-09", field: value}
    reply = client.post("/api/assignments", json=body)
    assert reply.status_code == 422 and field in reply.json()["fields"]
    assert ok(client.get("/api/assignments")) == []


def test_same_id_twice_keeps_one_copy(client, subject):
    body = {"id": str(uuid.uuid4()), "title": "Essay", "subject_id": subject["id"], "due_date": "2026-01-09"}
    ok(client.post("/api/assignments", json=body))
    ok(client.post("/api/assignments", json=body))
    ok(client.post("/api/assignments", json={**body, "id": str(uuid.uuid4())}))     # a real second essay is allowed
    assert len(ok(client.get("/api/assignments"))) == 2


def test_date_only_stays_date_only(client, subject):
    a = new(client, subject, time=None, due="2026-01-31")
    found = items(client, "2026-01-26", "2026-02-01", "deadline")
    assert [(i["date"], i["start"]) for i in found] == [("2026-01-31", None)]
    set_time(client, "2026-01-31T23:58")
    assert ok(client.get(f"/api/assignments/{a}"))["overdue"] is False
    set_time(client, "2026-02-01T00:00")
    assert ok(client.get(f"/api/assignments/{a}"))["overdue"] is True


def test_progress_and_submission_are_separate_and_only_touch_one(client, subject):
    a, other = new(client, subject), new(client, subject, title="Essay")
    before = ok(client.get(f"/api/assignments/{other}"))
    s = step(client, a)
    ok(client.patch(f"/api/assignments/{a}", json={"due_date": "2026-01-10"}))
    ok(client.patch(f"/api/steps/{s}", json={"completed": True}))
    assert ok(client.get(f"/api/assignments/{a}"))["status_label"] == "To do"       # a step does not finish the assignment
    done = ok(client.post(f"/api/assignments/{a}/complete-work"))["item"]
    assert done["status_label"] == "Work complete, awaiting submission" and done["reminders"]
    sent = ok(client.post(f"/api/assignments/{a}/submit"))["item"]
    assert sent["status_label"] == "Submitted" and sent["reminders"] == []
    assert ok(client.get(f"/api/assignments/{other}")) == before


def test_changing_the_time_zone_keeps_dates(client, subject):
    new(client, subject)
    ok(client.patch("/api/settings", json={"timezone": "America/New_York"}))
    assert ok(client.get("/api/assignments"))[0]["due_label"] == "Fri 9 Jan, 5:00 pm"
    assert ok(client.get("/api/today"))["date"] == "2026-01-04"                     # still Sunday evening there
    assert client.patch("/api/settings", json={"timezone": "Mars/Base"}).status_code == 422


# ---------- calendar ----------

def test_one_week_and_every_week_are_different(client, subject):
    c = add_class(client, subject)
    ok(client.put(f"/api/occurrences/class/{c}/2026-01-12", json={"date": "2026-01-13", "start_time": "15:00", "end_time": "16:00"}))
    got = [(i["date"], i["start"]) for i in items(client, "2026-01-05", "2026-01-25", "class")]
    assert got == [("2026-01-05", "10:00"), ("2026-01-13", "15:00"), ("2026-01-19", "10:00")]
    ok(client.put(f"/api/occurrences/class/{c}/2026-01-19", json={"cancelled": True}))
    assert len(items(client, "2026-01-19", "2026-01-25", "class")) == 0
    ok(client.put(f"/api/classes/{c}", json={"subject_id": subject["id"], "weekday": 0, "start_time": "08:00", "end_time": "09:00"}))
    got = [(i["date"], i["start"]) for i in items(client, "2026-01-05", "2026-02-01", "class")]
    assert got == [("2026-01-05", "08:00"), ("2026-01-13", "15:00"), ("2026-01-26", "08:00")]
    assert client.put(f"/api/occurrences/class/{c}/2026-01-14", json={"cancelled": True}).status_code == 422


def test_an_occurrence_moved_into_another_week_shows_there(client, subject):
    c = add_class(client, subject)
    ok(client.put(f"/api/occurrences/class/{c}/2026-01-26", json={"date": "2026-02-03"}))
    assert [i["date"] for i in items(client, "2026-02-02", "2026-02-08", "class")] == ["2026-02-02", "2026-02-03"]


def test_class_change_flags_a_study_session(client, subject):
    c, a = add_class(client, subject), new(client, subject)
    plan(client, a, "2026-01-05", "14:00")
    reply = ok(client.put(f"/api/occurrences/class/{c}/2026-01-05", json={"start_time": "14:30", "end_time": "15:30"}))
    assert reply["conflicts"][0]["problems"] == ["Overlaps class Physics, 2:30 pm to 3:30 pm"]
    assert len(ok(client.get("/api/today"))["replan"]) == 1


def test_repeating_block_and_its_end_date(client):
    busy(client, "2026-01-05", "18:00", "19:00", weekdays=[0, 2], end_date="2026-01-12")
    assert [i["date"] for i in items(client, "2026-01-05", "2026-01-25", "busy")] == ["2026-01-05", "2026-01-07", "2026-01-12"]


def test_end_before_start_is_refused(client, subject):
    assert client.post("/api/busy", json={"title": "Nap", "start_date": "2026-01-05", "start_time": "19:00", "end_time": "18:00"}).status_code == 422


# ---------- planning ----------

def test_deadline_never_moves_with_a_session(client, subject):
    a = new(client, subject)
    s, _ = plan(client, a, "2026-01-07", "17:00")
    ok(client.patch(f"/api/sessions/{s}", json={"date": "2026-01-08", "time": "18:00", "minutes": 60}))
    got = ok(client.get(f"/api/assignments/{a}"))
    assert got["due_label"] == "Fri 9 Jan, 5:00 pm" and got["sessions"][0]["label"] == "Thu 8 Jan, 6:00 pm to 7:00 pm"


def test_manual_conflicts_need_a_second_yes(client, subject):
    a = new(client, subject)
    add_class(client, subject)
    _, reply = plan(client, a, "2026-01-05", "10:30")
    assert reply.status_code == 409 and "Overlaps class Physics" in reply.json()["problems"][0]
    _, reply = plan(client, a, "2026-01-09", "16:30")
    assert reply.status_code == 409 and "after the deadline" in reply.json()["problems"][0]
    _, reply = plan(client, a, "2026-01-09", "16:30", allow_problems=True)
    assert reply.status_code == 200 and reply.json()["item"]["problems"]


def test_suggestion_avoids_everything_and_ignores_the_session_being_moved(client, subject):
    a = new(client, subject)
    s, _ = plan(client, a, "2026-01-05", "09:00")
    ok(client.post("/api/exams", json={"subject_id": subject["id"], "title": "Quiz", "exam_date": "2026-01-05", "start_time": "10:00", "duration_minutes": 60}))
    url = f"/api/suggest?assignment_id={a}&minutes=60"
    assert ok(client.get(url))["slot"]["time"] == "11:00"
    assert ok(client.get(f"{url}&session_id={s}"))["slot"]["time"] == "09:00"
    assert ok(client.get(f"{url}&session_id={s}&declined=2026-01-05T09:00"))["slot"]["time"] == "11:00"


def test_unfinished_session_comes_back_until_replanned(client, subject):
    a = new(client, subject)
    d = step(client, a)
    plan(client, a, "2026-01-05", "09:00", step_id=d)
    set_time(client, "2026-01-05T10:00")
    assert [s["unfinished"] for s in ok(client.get("/api/today"))["replan"]] == [True]
    plan(client, a, "2026-01-06", "09:00", step_id=d)                               # a later session covers it
    assert ok(client.get("/api/today"))["replan"] == []
    set_time(client, "2026-01-06T12:00")
    assert len(ok(client.get("/api/today"))["replan"]) == 1
    ok(client.patch(f"/api/steps/{d}", json={"completed": True}))
    assert ok(client.get("/api/today"))["replan"] == []


def test_no_time_left_is_explained_and_can_be_split(client, subject):
    a = new(client, subject, due="2026-01-05", time="21:00")
    s, _ = plan(client, a, "2026-01-05", "09:00")
    busy(client, "2026-01-05", "09:30", "20:15")
    answer = ok(client.get(f"/api/suggest?assignment_id={a}&minutes=60&session_id={s}"))
    assert answer["slot"] is None and answer["shortfall"]["kind"] == "no_single_gap"
    parts = [{"id": str(uuid.uuid4()), **{k: p[k] for k in ("date", "time", "minutes")}} for p in answer["split"]]
    assert [p["minutes"] for p in parts] == [30, 30]
    ok(client.post("/api/sessions/split", json={"assignment_id": a, "replaces": s, "parts": parts}))
    assert [x["time"] for x in ok(client.get(f"/api/assignments/{a}"))["sessions"]] == ["09:00", "20:15"]
    busy(client, "2026-01-05", "20:15", "21:00")
    assert ok(client.get(f"/api/suggest?assignment_id={a}&minutes=90"))["shortfall"]["kind"] == "too_little"


def test_free_hour_offers_only_what_fits(client, subject):
    set_time(client, "2026-01-05T09:00")
    add_class(client, subject, start="10:00", end="11:00")
    a = new(client, subject)
    step(client, a, "Outline", 45)
    new(client, subject, title="Essay", time=None, estimated_minutes=120)
    free = ok(client.get("/api/today"))["free_now"]
    assert free["minutes"] == 60 and [f["title"] for f in free["fits"]] == ["Outline (Lab report)"]


def test_all_steps_done_asks_for_the_last_two_actions(client, subject):
    a = new(client, subject)
    ok(client.patch(f"/api/steps/{step(client, a)}", json={"completed": True}))
    set_time(client, "2026-01-09T15:00")
    top = ok(client.get("/api/today"))["actions"][0]
    assert top["reason"].startswith("All steps are done. Mark the work complete") and top["urgency"][0] == 1


def test_today_order_can_be_changed_and_reset(client, subject):
    a, b = new(client, subject), new(client, subject, title="Essay", due="2026-01-20")
    order = lambda: [x["assignment_id"] for x in ok(client.get("/api/today"))["actions"]]
    assert order() == [a, b]
    ok(client.put("/api/today/order", json={"ids": [b, a]}))
    assert order() == [b, a]
    set_time(client, "2026-01-06T08:00")                                            # a new day starts fresh
    assert order() == [a, b]


# ---------- undo ----------

def test_undo_restores_a_deleted_subject_with_everything_in_it(client, subject):
    c, a = add_class(client, subject), new(client, subject)
    s = step(client, a)
    plan(client, a, "2026-01-07", "17:00", step_id=s)
    ok(client.put(f"/api/occurrences/class/{c}/2026-01-12", json={"cancelled": True}))
    before = ok(client.get("/api/calendar?start=2026-01-05&end=2026-01-18")), ok(client.get(f"/api/assignments/{a}"))
    change = ok(client.delete(f"/api/subjects/{subject['id']}"))["change"]
    assert ok(client.get("/api/assignments")) == [] and ok(client.get("/api/calendar?start=2026-01-05&end=2026-01-18")) == []
    ok(client.post(f"/api/changes/{change['id']}/undo"))
    assert (ok(client.get("/api/calendar?start=2026-01-05&end=2026-01-18")), ok(client.get(f"/api/assignments/{a}"))) == before


def test_undo_will_not_overwrite_a_newer_edit(client, subject):
    a = new(client, subject)
    first = ok(client.patch(f"/api/assignments/{a}", json={"title": "One"}))["change"]["id"]
    second = ok(client.patch(f"/api/assignments/{a}", json={"title": "Two"}))["change"]["id"]
    assert client.post(f"/api/changes/{first}/undo").status_code == 409
    ok(client.post(f"/api/changes/{second}/undo"))
    ok(client.post(f"/api/changes/{first}/undo"))
    assert ok(client.get(f"/api/assignments/{a}"))["title"] == "Lab report"
    assert client.post(f"/api/changes/{first}/undo").status_code == 409             # only once


def test_undo_of_an_add_is_refused_once_something_depends_on_it(client, subject):
    row_id = str(uuid.uuid4())
    change = ok(client.post("/api/assignments", json={"id": row_id, "title": "Essay", "subject_id": subject["id"], "due_date": "2026-01-09"}))["change"]
    step(client, row_id)
    assert client.post(f"/api/changes/{change['id']}/undo").status_code == 409
    assert len(ok(client.get(f"/api/assignments/{row_id}"))["steps"]) == 1


def test_a_failed_save_changes_nothing(client, subject):
    import sqlite3
    from app.db import changing, connect, one_row
    conn = connect()
    with pytest.raises(sqlite3.IntegrityError):
        with changing(conn, "Broken") as change:
            change.update("subjects", subject["id"], {"name": "Changed"})
            change.insert("steps", {"id": "step-lost", "assignment_id": "nobody", "title": "x"})
    assert one_row(conn, "SELECT name FROM subjects")["name"] == "Physics"
    assert conn.execute("SELECT COUNT(*) FROM change_log WHERE label = 'Broken'").fetchone()[0] == 0
    conn.close()


# ---------- safety ----------

def test_other_sites_cannot_change_data(client):
    assert client.post("/api/sample", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/subjects", headers={"Host": "evil.example"}).status_code == 400


def test_the_clock_cannot_be_moved_in_normal_use(client, monkeypatch):
    monkeypatch.delenv("SEMESTERLY_TEST_CLOCK")
    assert client.post("/api/test/clock", json={"now": "2030-01-01T00:00"}).status_code == 404


def test_sample_data_is_labelled_and_removable(client, subject):
    ok(client.post("/api/sample"))
    names = [s["name"] for s in ok(client.get("/api/subjects")) if s["source"] == "sample"]
    assert len(names) == 4 and all(n.startswith("Sample: ") for n in names)
    assert client.post("/api/sample").status_code == 409
    ok(client.delete("/api/sample"))
    assert [s["name"] for s in ok(client.get("/api/subjects"))] == ["Physics"]
