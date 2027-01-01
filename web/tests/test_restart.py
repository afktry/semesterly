"""Close the program and open it again: the whole plan must come back."""


def test_everything_survives_a_restart(server):
    call = server.call
    subject = call("POST", "/subjects", {"name": "Physics", "code": "TST101"})["item"]["id"]
    rows = [{"key": "1", "code": "TST202", "name": "Chemistry", "weekday": 1, "start_time": "10:00", "end_time": "10:50", "source": "import"}]
    preview = call("POST", "/timetable/preview", {"rows": rows})
    call("POST", "/timetable/confirm", {"rows": rows, "version": preview["version"]})
    imported = next(i for i in call("GET", "/calendar?start=2026-01-05&end=2026-01-11") if i["kind"] == "class")
    call("PUT", f"/occurrences/class/{imported['id']}/2026-01-13", {"cancelled": True})
    call("POST", "/busy", {"title": "Football", "weekdays": [2], "start_date": "2026-01-05", "start_time": "18:00", "end_time": "19:00"})
    call("POST", "/exams", {"subject_id": subject, "title": "Quiz", "exam_date": "2026-01-15"})
    call("POST", f"/subjects/{subject}/topics", {"id": "topics-0001", "text": "Optics\nWaves"})
    topic = call("GET", f"/subjects/{subject}/materials")["topics"][0]["id"]
    call("PATCH", f"/topics/{topic}", {"covered": True})
    call("POST", "/assignments", {"id": "report-0001", "title": "Lab report", "subject_id": subject, "due_date": "2026-01-09", "due_time": "17:00"})
    call("POST", "/assignments/report-0001/steps/new", {"id": "outline-0001", "title": "Outline", "estimated_minutes": 45})
    call("PATCH", "/steps/outline-0001", {"completed": True})
    call("PATCH", "/assignments/report-0001", {"reminder_offsets": [30]})
    call("POST", "/sessions", {"id": "session-0001", "assignment_id": "report-0001", "date": "2026-01-08", "time": "10:00", "minutes": 60})
    call("POST", "/assignments", {"id": "essay-00001", "title": "Essay", "subject_id": subject, "due_date": "2026-01-12"})
    call("POST", "/assignments/essay-00001/submit")
    call("PATCH", "/settings", {"session_offset": 25, "study_hours": {"weekday": ["10:00", "20:00"], "weekend": ["11:00", "15:00"]}})
    call("POST", "/focus", {"id": "focus-00001", "assignment_id": "report-0001", "minutes": 45})
    call("POST", "/focus/focus-00001/pause")

    def everything():
        found = {path: call("GET", path) for path in ("/subjects", "/assignments", "/assignments/report-0001", "/calendar?start=2026-01-05&end=2026-01-25",
                                                      f"/subjects/{subject}", f"/subjects/{subject}/materials", "/focus", "/changes", "/settings")}
        found["/settings"].pop("now")
        return found

    before = everything()
    server.stop()
    server.start()
    server.time("2026-01-05T08:00")
    assert everything() == before
    assert before["/focus"]["focus"]["state"] == "paused"
