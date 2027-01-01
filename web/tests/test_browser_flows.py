"""Shorter browser checks, each one from a "Test" line in the brief."""
import re

import pytest
from playwright.sync_api import expect
from test_browser_story import add_block, click, close, dialog, reload


@pytest.fixture
def physics(server):
    return server.call("POST", "/subjects", {"id": "physics-0001", "name": "Physics", "code": "TST101"})["item"]["id"]


def make(server, subject, title="Lab report", due="2026-01-09", time="17:00", row_id="report-0001"):
    server.call("POST", "/assignments", {"id": row_id, "title": title, "subject_id": subject, "due_date": due, "due_time": time})
    return row_id


def test_jump_and_manage_holidays(page, server, physics):
    server.call("POST", "/classes", {"subject_id": physics, "weekday": 0, "start_time":"11:00", "end_time":"12:00"})
    reload(page, server, "#/calendar?view=week")
    main = page.locator("main")
    picker = main.get_by_label("Go to date")
    picker.fill("2026-03-02")
    click(main, "Go")
    expect(main.locator(".page-head")).to_contain_text("Monday 2 March")
    expect(picker).to_have_value("2026-03-02")
    click(main, "Holiday or break")
    box = dialog(page)
    expect(box.locator("[name=start_date]")).to_have_value("2026-03-02")
    box.locator("[name=title]").fill("Spring break")
    box.locator("[name=end_date]").fill("2026-03-03")
    click(box, "Save holiday or break")
    expect(main.locator(".item.holiday")).to_have_count(2)
    expect(main.locator(".item.class")).to_have_count(0)
    click(main, "Month")
    expect(main.locator(".month-break")).to_have_count(2)
    main.locator(".month-break").first.click()
    box.locator("[name=end_date]").fill("")
    click(box, "Save changes")
    expect(main.locator(".month-break")).to_have_count(1)
    click(main, "Agenda")
    click(main, "Holiday or break")
    click(box, "Edit Spring break")
    click(box, "Remove")
    click(box, "Remove break")
    expect(main.locator(".agenda")).to_contain_text("Physics")
    picker.fill("2028-01-06")
    click(main, "Go")
    assert "2026-03-02" in page.url
    picker.fill("2028-01-05")
    click(main, "Go")
    expect(main.locator("[data-keep=next]")).to_be_disabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    reload(page, server, "#/calendar?view=month&date=2099-12-31")
    expect(picker).to_have_value("2028-01-05")
    expect(main.locator("[data-keep=next]")).to_be_disabled()
    click(main, "Today")
    expect(picker).to_have_value("2026-01-05")


def fill(page, title, date, time=""):
    click(page, "Add assignment")
    box = dialog(page)
    box.get_by_label("Title").fill(title)
    box.get_by_label("Due date").fill(date)
    box.get_by_label("Due time").fill(time)
    return box


def test_add_two_blank_title_double_click_and_next_week(page, server, physics):
    reload(page, server, "#/calendar?view=week&date=2026-01-05")
    box = fill(page, "  ", "2026-01-07", "17:00")
    click(box, "Save assignment")
    expect(box.locator("[data-field=title] .error")).to_have_text("This is required.")
    assert server.call("GET", "/assignments") == []
    box.get_by_label("Title").fill("Essay")
    box.get_by_role("button", name="Try again").dblclick()
    expect(page.locator(".week .deadline")).to_have_count(1)
    expect(page.get_by_role("button", name="Show in calendar")).to_have_count(0)        # already on screen

    box = fill(page, "Problem set", "2026-01-14")
    click(box, "Save assignment")
    click(page.locator("#toasts"), "Show in calendar")
    expect(page.locator("main")).to_contain_text("Problem set")
    assert [(a["title"], a["due_date"], a["due_time"]) for a in server.call("GET", "/assignments")] == [("Essay", "2026-01-07", "17:00"), ("Problem set", "2026-01-14", None)]
    page.locator("main").get_by_role("button", name=re.compile("Problem set")).first.click()
    expect(dialog(page)).to_contain_text("Wed 14 Jan (date only)")


def test_failed_save_keeps_the_input_and_retries_once(page, server, physics):
    box = fill(page, "Essay", "2026-01-09", "17:00")
    server.stop()
    click(box, "Save assignment")
    expect(box.locator(".form-error")).to_contain_text("nothing was saved")
    expect(box.get_by_label("Title")).to_have_value("Essay")
    server.start()
    click(box, "Try again")
    expect(page.locator("dialog[open]")).to_have_count(0)
    assert len(server.call("GET", "/assignments")) == 1


def test_move_across_a_month_then_undo_in_every_view(page, server, physics):
    a = make(server, physics, due="2026-01-30")
    reload(page, server, "#/calendar?view=month&date=2026-01-30")
    day = lambda d: page.locator(".cell", has=page.locator(f"[data-keep='date-{d}']")).last
    expect(day("2026-01-30")).to_contain_text("1 due")
    page.locator(".agenda").get_by_role("button", name=re.compile("Lab report")).click()
    click(dialog(page), "Change date or time")
    dialog(page).get_by_label("Due date").fill("2026-02-03")
    click(dialog(page), "Save date")
    expect(dialog(page)).to_contain_text("Tue 3 Feb, 5:00 pm")                          # the open details follow the edit
    close(page)
    for view in ("month", "week", "agenda"):
        reload(page, server, f"#/calendar?view={view}&date=2026-02-03")
        expect(page.locator("main").get_by_role("button", name=re.compile("Lab report")).first).to_be_attached()
        expect(page.locator(".page-head p")).to_have_text("Selected: Tuesday 3 February")
    reload(page, server, "#/settings")
    click(page.locator("main"), "Undo: Moved the deadline of Lab report")
    expect(page.locator("#toasts")).to_contain_text("Undone")
    reload(page, server, "#/calendar?view=week&date=2026-01-30")
    expect(page.locator(".week .deadline")).to_have_count(1)
    assert server.call("GET", f"/assignments/{a}")["due_date"] == "2026-01-30"


def test_view_switching_keeps_the_date_and_navigation_works(page, server, physics):
    reload(page, server, "#/calendar?view=week&date=2026-01-31")
    main = page.locator("main")
    for view in ("Month", "Agenda", "Week"):
        click(main, view)
        expect(page.locator(".page-head p")).to_have_text("Selected: Saturday 31 January")
    click(main, "Month")
    click(main, "Next month")
    expect(page.locator("h1")).to_have_text("February 2026")                            # 31 Jan becomes 28 Feb
    expect(page.locator(".page-head p")).to_have_text("Selected: Saturday 28 February")
    click(main, "Previous month")
    click(main, "Today")
    expect(page.locator(".page-head p")).to_have_text("Selected: Monday 5 January")
    expect(page.locator("[data-keep=today]")).to_be_focused()


def test_local_sign_in_and_existing_plan(page, server, physics):
    reload(page, server, "#/subjects")
    click(page, "Log in")
    box = dialog(page)
    box.get_by_label("Username").fill("demo_owner")
    box.get_by_label("Password", exact=True).fill("temporary test account")
    box.get_by_label("Confirm password").fill("temporary test account")
    box.get_by_role("checkbox").check()
    box.locator("button[type=submit]").click()
    expect(page.locator("#account")).to_have_accessible_name("Account")
    page.get_by_role("link", name="Subjects", exact=True).click()
    expect(page.locator("main")).to_contain_text("Physics")
    click(page, "Account")
    click(dialog(page), "Log out")
    expect(page.get_by_role("heading", name="Welcome to Semesterly")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text("Physics")
    page.get_by_label("Username").fill("demo_owner")
    page.get_by_label("Password", exact=True).fill("temporary test account")
    page.locator("button[type=submit]").click()
    expect(page.locator("#account")).to_have_accessible_name("Account")
    expect(page.locator(".page-today")).to_be_visible()


def test_one_continuous_lab_and_separate_period_edits(page, server):
    rows = [{"code": "TST101", "weekday": 0, "start_time": start, "end_time": end, "slot": slot, "source": "import"}
            for start, end, slot in [("11:40", "12:30", "L5"), ("12:30", "13:20", "L6")]]
    version = server.call("POST", "/timetable/preview", {"rows": rows})["version"]
    server.call("POST", "/timetable/confirm", {"rows": rows, "version": version})
    reload(page, server, "#/calendar?view=week&date=2026-01-05")
    main = page.locator("main")
    expect(main.locator(".date-jump")).not_to_contain_text("Up to")
    expect(main.get_by_label("Go to date")).to_have_attribute("max", "2028-01-05")
    expect(main.locator(".item.class")).to_have_count(1)
    expect(main.locator(".item.class")).to_contain_text("11:40 am – 1:20 pm")
    click(main, "Month")
    expect(main.locator(".cell.selected .rest")).to_have_text("1 class")
    click(main, "Agenda")
    expect(main.locator(".agenda .link")).to_have_count(1)
    main.locator(".agenda .link").click()
    click(dialog(page), "12:30 pm to 1:20 pm")
    expect(dialog(page).get_by_label("Start", exact=True)).to_have_value("12:30")
    click(dialog(page), "No class this day")
    expect(main.locator(".agenda")).to_contain_text("Until 12:30 pm")
    click(page.locator("#toasts"), "Undo")
    expect(main.locator(".agenda")).to_contain_text("Until 1:20 pm")
    reload(page, server, "#/subjects")
    expect(main.locator(".subject-grid")).to_contain_text("1 weekly class,")
    main.get_by_role("link", name="TST101 (Lab)").click()
    classes = main.get_by_role("region", name="Weekly classes")
    expect(classes.locator("li")).to_have_count(1)
    expect(classes).to_contain_text("11:40 am to 1:20 pm")
    expect(classes).to_contain_text("L5 + L6")
    classes.locator("li button").click()
    expect(dialog(page)).to_contain_text("12:30 pm to 1:20 pm")
    close(page)
    reload(page, server)
    schedule = main.locator("section").filter(has=page.get_by_role("heading", name="Today's plan"))
    expect(schedule.locator("li")).to_have_count(1)
    expect(schedule.locator(".when")).to_contain_text("11:40 am to 1:20 pm")


def test_change_one_class_only(page, server, physics):
    server.call("POST", "/classes", {"id": "class-0001", "subject_id": physics, "weekday": 0, "start_time": "10:00", "end_time": "11:00", "start_date": "2026-01-05"})
    reload(page, server, "#/calendar?view=agenda&date=2026-01-12")
    page.locator("main").get_by_role("button", name=re.compile("^Class, Physics")).click()
    dialog(page).get_by_label("Start").fill("14:00")
    dialog(page).get_by_label("End").fill("15:00")
    click(dialog(page), "Save this day only")
    expect(page.locator("main")).to_contain_text("Changed this week")
    got = [(i["date"], i["start"]) for i in server.call("GET", "/calendar?start=2026-01-05&end=2026-01-25")]
    assert got == [("2026-01-05", "10:00"), ("2026-01-12", "14:00"), ("2026-01-19", "10:00")]
    click(page.locator("#toasts"), "Undo")
    expect(page.locator("main")).not_to_contain_text("Changed this week")


def test_steps_and_submission_leave_the_other_alone(page, server, physics):
    make(server, physics)
    other = make(server, physics, "Essay", row_id="essay-00001")
    before = server.call("GET", f"/assignments/{other}")
    reload(page, server, "#/assignments")
    click(page.locator("main"), "Lab report")
    dialog(page).get_by_label("New step").fill("Read the manual")
    click(dialog(page), "Add step")
    dialog(page).get_by_role("checkbox", name=re.compile("Read the manual")).check()
    expect(dialog(page)).to_contain_text("All steps are done")
    click(dialog(page), "Mark submitted")
    expect(dialog(page)).to_contain_text("Submitted, so reminders are off")
    close(page)
    assert server.call("GET", f"/assignments/{other}") == before


def test_no_room_left_and_manual_overlap(page, server, physics):
    a = make(server, physics, due="2026-01-05", time="20:00")
    server.call("POST", "/sessions", {"id": "session-0001", "assignment_id": a, "date": "2026-01-05", "time": "15:00", "minutes": 60})
    add_block(page, "Family visit", "2026-01-05", "08:00", "20:00")
    reload(page, server)
    expect(page.locator(".suggest")).to_contain_text("only 0 min is free")
    click(page.locator(".suggest"), "Choose another time")
    page.locator(".suggest").get_by_label("Start").fill("16:00")
    click(page.locator(".suggest"), "Save this time")
    expect(page.locator(".suggest .form-error")).to_contain_text("Overlaps personal block Family visit")
    click(page.locator(".suggest"), "Save anyway")
    expect(page.locator("main")).to_contain_text("Planned for Mon 5 Jan, 4:00 pm to 5:00 pm")


def test_reminder_is_not_repeated_after_refresh(page, server, physics):
    make(server, physics)
    server.time("2026-01-08T17:00")
    reload(page, server)
    expect(page.locator("#toasts")).to_contain_text("Lab report. Due Fri 9 Jan")
    reload(page, server)
    expect(page.locator("#bell")).to_have_text("Reminders (1)")
    page.wait_for_timeout(500)
    expect(page.locator("#toasts .toast")).to_have_count(0)


def test_timer_ends_while_the_page_is_open(page, server, physics):
    a = make(server, physics)
    server.call("POST", "/focus", {"id": "focus-00001", "assignment_id": a, "minutes": 1})
    server.time("2026-01-05T08:00:58")
    reload(page, server)
    expect(dialog(page)).to_contain_text("1 minute focused", timeout=15000)
    assert server.call("GET", f"/assignments/{a}")["work_done"] is False


def test_an_open_tab_catches_up_when_you_return(page, server, physics):
    a = make(server, physics)
    server.call("POST", "/sessions", {"id": "session-0001", "assignment_id": a, "date": "2026-01-05", "time": "10:00", "minutes": 60})
    server.time("2026-01-05T09:30")
    reload(page, server)
    expect(page.locator("main")).not_to_contain_text("Needs a new time")
    server.time("2026-01-05T11:30")                     # no reload: the student only switches back to the tab
    come_back = lambda: page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    come_back()
    expect(page.locator("main")).to_contain_text("11:30 am")
    expect(page.locator("main")).to_contain_text("Unfinished")
    click(page.locator(".suggest"), "Choose another time")
    page.locator(".suggest").get_by_label("Minutes").fill("35")
    server.time("2026-01-05T12:00")
    come_back()
    page.wait_for_timeout(600)
    expect(page.locator(".suggest").get_by_label("Minutes")).to_have_value("35")     # half-typed input is left alone


def test_corrected_subject_name_and_messages_without_a_field(page, server):
    click(page, "Add assignment")
    box = dialog(page)
    box.get_by_label("New subject name").fill("Physcs")
    box.get_by_label("Due date").fill("2026-01-09")
    click(box, "Save assignment")
    expect(box.locator("[data-field=title] .error")).to_be_visible()
    box.get_by_label("Title").fill("Essay")
    box.get_by_label("New subject name").fill("Physics")
    click(box, "Try again")
    expect(page.locator("dialog[open]")).to_have_count(0)
    assert [s["name"] for s in server.call("GET", "/subjects")] == ["Physics"]
    reload(page, server, "#/settings")
    expect(page.get_by_label("Time zone")).to_have_count(0)
    expect(page.get_by_label("Weekdays, study from")).to_have_count(0)
    expect(page.get_by_label("Weekends, study until")).to_have_count(0)
    click(page.locator("main"), "Save settings")
    expect(page.locator(".toast")).to_contain_text("Settings saved")


def test_every_screen_fits_and_text_is_never_run(page, server, physics):
    make(server, physics, title='<img src=x onerror="window.hacked=1">' + "long" * 30)
    server.call("POST", "/sample")
    for hash in ("#/today", "#/calendar?view=week", "#/calendar?view=month", "#/calendar?view=agenda", "#/assignments", "#/subjects", "#/settings", "#/import"):
        reload(page, server, hash)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{hash} scrolls sideways"
        assert page.evaluate("window.hacked") is None
        unlabelled = page.evaluate("""[...document.querySelectorAll('button, a, input:not([type=hidden]), select, textarea')]
            .filter(e => e.checkVisibility() && !(e.innerText || e.getAttribute('aria-label') || e.labels?.length)).map(e => e.outerHTML)""")
        assert unlabelled == [], hash
