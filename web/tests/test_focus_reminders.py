"""Reminders and the focus timer, checked with a clock the test can move."""
import uuid

from conftest import ok, set_time
from test_planner import new, plan, step


def reminders(client):
    return [(r["kind"], r["message"], r["missed"]) for r in ok(client.get("/api/reminders"))]


def start(client, a, step_id=None, minutes=25):
    return ok(client.post("/api/focus", json={"id": str(uuid.uuid4()), "assignment_id": a, "step_id": step_id, "minutes": minutes}))["focus"]


def test_deadline_reminders_arrive_one_at_a_time(client, subject):
    new(client, subject)                                    # due Fri 5 pm, reminders 1 day and 2 hours before
    set_time(client, "2026-01-08T16:59")
    assert reminders(client) == []
    set_time(client, "2026-01-08T17:00")
    assert reminders(client) == [("deadline", "Due Fri 9 Jan, 5:00 pm", False)]
    set_time(client, "2026-01-09T15:01")
    assert len(reminders(client)) == 1
    set_time(client, "2026-01-09T17:00")
    assert reminders(client) == [("deadline", "Overdue since Fri 9 Jan, 5:00 pm", False)]


def test_moving_a_deadline_replaces_its_reminders(client, subject):
    a = new(client, subject)
    set_time(client, "2026-01-08T17:00")
    old = ok(client.get("/api/reminders"))[0]["key"]
    ok(client.patch(f"/api/assignments/{a}", json={"due_date": "2026-01-12"}))
    assert reminders(client) == []
    set_time(client, "2026-01-11T17:00")
    fresh = ok(client.get("/api/reminders"))
    assert len(fresh) == 1 and fresh[0]["key"] != old and fresh[0]["seen"] is False


def test_shown_once_then_marked_seen_and_missed_when_late(client, subject):
    new(client, subject)
    set_time(client, "2026-01-08T17:00")
    r = ok(client.get("/api/reminders"))[0]
    ok(client.post("/api/reminders/seen", json={"keys": [r["key"]]}))
    set_time(client, "2026-01-08T20:00")
    again = ok(client.get("/api/reminders"))[0]
    assert again["seen"] is True and again["missed"] is False       # it was seen on time
    set_time(client, "2026-01-09T16:00")
    late = ok(client.get("/api/reminders"))[0]                      # the 3 pm one, first seen an hour late
    assert late["seen"] is False and late["missed"] is True


def test_deadline_reminder_only_snoozes_until_submitted(client, subject):
    a = new(client, subject)
    set_time(client, "2026-01-08T17:00")
    ok(client.post("/api/reminders/hide", json={"key": ok(client.get("/api/reminders"))[0]["key"], "minutes": 60}))
    assert reminders(client) == []
    set_time(client, "2026-01-08T18:01")
    assert len(reminders(client)) == 1
    ok(client.post(f"/api/assignments/{a}/complete-work"))
    assert len(reminders(client)) == 1                              # finished work is not submitted work
    change = ok(client.post(f"/api/assignments/{a}/submit"))["change"]
    assert reminders(client) == []
    ok(client.post(f"/api/changes/{change['id']}/undo"))
    assert len(reminders(client)) == 1


def test_own_reminder_times(client, subject):
    a = new(client, subject)
    ok(client.patch(f"/api/assignments/{a}", json={"reminder_offsets": [30]}))
    set_time(client, "2026-01-09T16:29")
    assert reminders(client) == []
    set_time(client, "2026-01-09T16:30")
    assert len(reminders(client)) == 1


def test_date_only_reminder_comes_in_the_morning_and_is_not_overdue(client, subject):
    new(client, subject, time=None)
    set_time(client, "2026-01-09T09:30")
    assert reminders(client)[0][1] == "Due Fri 9 Jan (date only)"


def test_session_reminder_follows_the_session(client, subject):
    a = new(client, subject)
    s, _ = plan(client, a, "2026-01-05", "10:00")
    set_time(client, "2026-01-05T09:50")
    assert reminders(client) == [("session", "Planned for 10:00 am, 1 h", False)]
    ok(client.patch(f"/api/sessions/{s}", json={"date": "2026-01-06", "time": "10:00", "minutes": 60}))
    assert reminders(client) == []
    set_time(client, "2026-01-06T12:00")
    assert reminders(client) == [("session", "Planned session ended Tue 6 Jan at 11:00 am", True)]
    ok(client.post(f"/api/assignments/{a}/complete-work"))
    assert reminders(client) == []


def test_starting_moves_to_in_progress_and_only_one_timer_runs(client, subject):
    a, b = new(client, subject), new(client, subject, title="Essay")
    start(client, a)
    assert ok(client.get(f"/api/assignments/{a}"))["status"] == "in_progress"
    assert client.post("/api/focus", json={"id": str(uuid.uuid4()), "assignment_id": b, "minutes": 25}).status_code == 409
    assert ok(client.get(f"/api/assignments/{b}"))["status"] == "todo"


def test_pause_and_resume_keep_true_time(client, subject):
    f = start(client, new(client, subject))
    set_time(client, "2026-01-05T08:10")
    ok(client.post(f"/api/focus/{f['id']}/pause"))
    set_time(client, "2026-01-05T09:00")
    assert abs(ok(client.get("/api/focus"))["focus"]["seconds_left"] - 900) <= 2
    ok(client.post(f"/api/focus/{f['id']}/resume"))
    set_time(client, "2026-01-05T09:05")
    now = ok(client.get("/api/focus"))["focus"]
    assert now["state"] == "running" and abs(now["seconds_left"] - 600) <= 3


def test_expiry_finishes_nothing(client, subject):
    a = new(client, subject)
    d = step(client, a)
    f = start(client, a, d)
    set_time(client, "2026-01-05T11:00")
    over = ok(client.get("/api/focus"))["focus"]
    assert over["state"] == "expired" and over["elapsed_seconds"] == 1500 and over["work_done"] is False
    ok(client.post(f"/api/focus/{f['id']}/end"))
    got = ok(client.get(f"/api/assignments/{a}"))
    assert got["status"] == "in_progress" and not got["work_done"] and not got["steps"][0]["completed_at"] and got["focused_minutes"] == 25
    assert ok(client.get("/api/today"))["grown"] == [25]


def test_finishing_early_applies_to_the_step_only(client, subject):
    a = new(client, subject)
    d = step(client, a)
    f = start(client, a, d)
    set_time(client, "2026-01-05T08:12")
    ok(client.post(f"/api/focus/{f['id']}/complete-work"))
    got = ok(client.get(f"/api/assignments/{a}"))
    assert got["steps"][0]["completed_at"] and got["status_label"] == "In progress" and got["reminders"]
    assert ok(client.get("/api/focus"))["focus"] is None
    assert all(x["step_id"] != d for x in ok(client.get("/api/today"))["actions"])
