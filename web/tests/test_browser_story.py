"""The running example from the brief, done entirely through the interface.

A lab report is due Friday at 5 pm. The outline is planned for Wednesday, then
Wednesday fills up. Only the test clock is moved from outside the page.
"""
import re

from playwright.sync_api import expect


def dialog(page):
    return page.locator("dialog[open]").last


def click(where, name, exact=True):
    where.get_by_role("button", name=name, exact=exact).first.click()


def close(page):
    while page.locator("dialog[open]").count():
        dialog(page).get_by_role("button", name="Close").click()


def reload(page, server, hash="#/today"):
    page.goto("about:blank")
    page.goto(f"{server.url}/{hash}")
    page.wait_for_selector("#main[data-ready]")


def add_block(page, title, date, start, end):
    page.goto(page.url.split("#")[0] + f"#/calendar?view=agenda&date={date}")
    page.locator(".page-head", has_text="Selected").wait_for()
    click(page.locator("main"), "Personal block")
    box = dialog(page)
    box.get_by_label("What is it?").fill(title)
    box.get_by_label("Start").fill(start)
    box.get_by_label("End").fill(end)
    box.get_by_label("First day").fill(date)
    click(box, "Add personal block")
    expect(page.locator("dialog[open]")).to_have_count(0)


def test_lab_report_story(page, server):
    server.time("2026-01-06T08:00")                     # Tuesday morning
    reload(page, server)

    # Add the report from an empty planner, creating the subject on the way.
    click(page, "Add assignment")
    box = dialog(page)
    box.get_by_label("Title").fill("Lab report")
    box.get_by_label("New subject name").fill("Physics")
    box.get_by_label("Due date").fill("2026-01-09")
    box.get_by_label("Due time").fill("17:00")
    click(box, "Save assignment")
    click(page.locator("#toasts"), "Show in calendar")
    expect(page.locator("main")).to_contain_text("Lab report")

    # Break it into steps and plan the outline for Wednesday at 5 pm.
    page.locator("main").get_by_role("button", name=re.compile("Lab report")).first.click()
    box = dialog(page)
    for title, minutes in (("Draft the outline", "45"), ("Write it up", "90")):
        box.get_by_label("New step").fill(title)
        box.get_by_role("spinbutton", name="Minutes (optional)", exact=True).fill(minutes)
        click(box, "Add step")
        expect(box.get_by_text(title)).to_be_visible()
    click(box, "Plan time for Draft the outline")
    box = dialog(page)
    click(box, "Choose another time")
    box.get_by_label("Day").fill("2026-01-07")
    box.get_by_label("Start").fill("17:00")
    click(box, "Save this time")
    expect(dialog(page)).to_contain_text("Wed 7 Jan, 5:00 pm to 5:45 pm")
    close(page)

    # Wednesday fills up completely.
    server.time("2026-01-07T08:00")
    reload(page, server)
    add_block(page, "Robotics event", "2026-01-07", "08:30", "21:30")

    # Today offers Thursday, explains it, and has not moved anything yet.
    reload(page, server)
    card = page.locator(".suggest")
    expect(card).to_contain_text("Thu 8 Jan, 9:00 am to 9:45 am")
    expect(card).to_contain_text("earliest free 45 min")
    expect(page.locator("main")).to_contain_text("Overlaps personal block Robotics event")
    report = server.call("GET", "/assignments")[0]["id"]
    session = lambda: server.call("GET", f"/assignments/{report}")["sessions"]
    assert [s["date"] for s in session()] == ["2026-01-07"]

    # Say no to it, then accept a different one.
    click(card, "Not this time")
    expect(card).to_contain_text("Thu 8 Jan, 9:45 am to 10:30 am")
    assert [s["date"] for s in session()] == ["2026-01-07"]
    click(card, "Accept this time")
    expect(page.locator("main")).not_to_contain_text("Needs a new time")
    assert [(s["date"], s["time"]) for s in session()] == [("2026-01-08", "09:45")]
    assert server.call("GET", "/assignments")[0]["due_label"] == "Fri 9 Jan, 5:00 pm"

    # Thursday: a reminder for the session, then start work from the calendar.
    server.time("2026-01-08T09:45")
    reload(page, server, "#/calendar?view=agenda&date=2026-01-08")
    expect(page.locator("#bell")).to_have_text("Reminders (1)")
    page.locator("main").get_by_role("button", name=re.compile("^Work, Draft the outline")).click()
    click(dialog(page), "Start work")
    click(dialog(page), "25 minutes")
    expect(page.locator("dialog .time")).to_have_text(re.compile(r"2[45]:\d\d"))
    click(dialog(page), "Pause")
    click(dialog(page), "Resume")

    # Refresh halfway. The time left is still right.
    server.time("2026-01-08T09:57")
    reload(page, server)
    expect(page.locator("#focus-pill")).to_have_text(re.compile(r"Focus 1[23]:\d\d"))
    page.locator("#focus-pill").click()
    click(dialog(page), "Mark work complete")
    expect(dialog(page)).to_contain_text("This step is complete")
    click(dialog(page), "Done for now")

    # The other step runs out of time: nothing is finished for the student.
    server.time("2026-01-08T18:00")
    reload(page, server)
    expect(page.locator(".actions")).to_contain_text("Next step: Write it up")
    page.locator(".actions").get_by_role("button", name="Start work").click()
    click(dialog(page), "45 minutes")
    expect(page.locator("dialog .time")).to_be_visible()
    server.time("2026-01-08T18:50")
    reload(page, server)
    expect(dialog(page)).to_contain_text("45 minutes focused")
    expect(dialog(page)).to_contain_text("does not finish the work")
    click(dialog(page), "Schedule more time")
    expect(dialog(page)).to_contain_text("Suggested time")
    click(dialog(page), "Accept this time")
    expect(page.locator("dialog[open]")).to_have_count(0)

    # Finish the report. The deadline reminder stays.
    server.time("2026-01-09T14:00")
    reload(page, server, "#/assignments")
    click(page.locator("main"), "Mark work complete")
    expect(page.locator("main")).to_contain_text("Work complete, awaiting submission")
    page.locator("#bell").click()
    expect(dialog(page)).to_contain_text("Due Fri 9 Jan, 5:00 pm")
    expect(dialog(page)).to_contain_text("Submit it, then mark it submitted here")
    close(page)

    # Restart the whole program. Everything is still there.
    before = server.call("GET", "/calendar?start=2026-01-05&end=2026-01-11")
    server.stop()
    server.start()
    server.time("2026-01-09T16:00")
    reload(page, server, "#/assignments")
    assert server.call("GET", "/calendar?start=2026-01-05&end=2026-01-11") == before
    expect(page.locator("#bell")).to_have_text("Reminders (1)")

    # Only Mark submitted clears the reminder.
    click(page.locator("main"), "Mark submitted")
    expect(page.locator("#bell")).to_have_text("Reminders")
    expect(page.locator("main")).to_contain_text("Everything is submitted")
    server.time("2026-01-09T18:00")
    reload(page, server)
    expect(page.locator("#bell")).to_have_text("Reminders")
