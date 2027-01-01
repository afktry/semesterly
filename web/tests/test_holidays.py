"""Breaks affect actual class dates, regardless of where the timetable came from."""
from conftest import ok, set_time
from test_planner import add_class, busy, items, new, plan


def test_range_skips_classes_only_and_restore_conflicts(client, subject):
    for day in (0, 1, 2):
        add_class(client, subject, day)
    a = new(client, subject, due="2026-01-06")
    busy(client, "2026-01-05", "12:00", "13:00")
    ok(client.post("/api/exams", json={"subject_id": subject["id"], "title": "Quiz", "exam_date": "2026-01-06"}))
    holiday = {"id": "break-0001", "start_date": "2026-01-05", "end_date": "2026-01-06"}
    ok(client.post("/api/holidays", json=holiday))
    assert ok(client.post("/api/holidays", json=holiday))["change"] is None
    t = ok(client.get("/api/today"))
    assert t["classes_resume"] == "2026-01-07" and t["next_class"] is None
    assert [i["kind"] for i in t["schedule"]] == ["busy"]
    assert t["holidays"][0]["title"] == "Semester break"
    _, reply = plan(client, a, "2026-01-05", "10:00")
    ok(reply)
    week = ok(client.get("/api/calendar?start=2026-01-05&end=2026-01-12"))
    assert [i["date"] for i in week if i["kind"] == "class"] == ["2026-01-07", "2026-01-12"]
    assert [i["date"] for i in week if i["kind"] == "holiday"] == ["2026-01-05", "2026-01-06"]
    assert {"busy", "deadline", "exam", "session"} <= {i["kind"] for i in week}
    result = ok(client.delete("/api/holidays/break-0001"))
    assert len(result["conflicts"]) == 1
    ok(client.post(f"/api/changes/{result['change']['id']}/undo"))
    assert not items(client, "2026-01-05", "2026-01-06", "class")


def test_overlap_single_day_and_moved_classes(client, subject):
    one = ok(client.post("/api/holidays", json={"start_date": "2026-01-05"}))["id"]
    two = ok(client.post("/api/holidays", json={"start_date": "2026-01-05", "end_date": "2026-01-06"}))["id"]
    # Even a class added after the holiday is suppressed.
    monday = add_class(client, subject)
    wed = add_class(client, subject, 2)
    ok(client.delete(f"/api/holidays/{one}"))
    assert not items(client, "2026-01-05", "2026-01-06", "class")
    ok(client.put(f"/api/occurrences/class/{monday}/2026-01-05", json={"date": "2026-01-08"}))
    ok(client.put(f"/api/occurrences/class/{wed}/2026-01-07", json={"date": "2026-01-06"}))
    classes = lambda: [c["date"] for c in items(client, "2026-01-05", "2026-01-09", "class")]
    assert classes() == ["2026-01-08"]
    ok(client.put(f"/api/holidays/{two}", json={"title": "Festival", "start_date": "2026-01-05"}))
    assert classes() == ["2026-01-06", "2026-01-08"]
    assert ok(client.get("/api/holidays"))[0]["title"] == "Festival"


def test_holiday_limits_and_leap_day(client):
    set_time(client, "2028-02-29T08:00")
    for dates in ({"start_date":"2028-02-30"}, {"start_date":"2030-03-01"},
                  {"start_date":"2028-03-02", "end_date":"2028-03-01"}):
        assert client.post("/api/holidays", json=dates).status_code == 422
    assert ok(client.get("/api/holidays")) == []
    ok(client.post("/api/holidays", json={"start_date":"2030-02-28"}))
