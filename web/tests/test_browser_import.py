"""Import a timetable through the interface. The picture reader is a stand-in with made-up classes."""
import io

import pytest
from conftest import Server
from PIL import Image
from playwright.sync_api import expect
from test_browser_story import click, reload


@pytest.fixture
def server(tmp_path):
    s = Server(tmp_path, SEMESTERLY_FIXTURE_PROVIDER="1").start()
    s.time("2026-01-05T08:00")
    yield s
    s.stop()


def read_picture(page, server):
    picture = io.BytesIO()
    Image.new("RGB", (900, 600), "white").save(picture, "PNG")
    reload(page, server, "#/import")
    page.set_input_files("input[type=file]", files=[{"name": "clear.png", "mimeType": "image/png", "buffer": picture.getvalue()}])
    click(page.locator("main"), "Read it in test mode")
    expect(page.locator("main")).to_contain_text("These classes are made up for testing")
    click(page.locator("main"), "Preview changes")


def test_import_then_repeat_then_undo(page, server):
    classes = lambda: [i for i in server.call("GET", "/calendar?start=2026-01-05&end=2026-01-11") if i["kind"] == "class"]
    read_picture(page, server)
    expect(page.locator("main")).to_contain_text("New classes (6)")
    assert classes() == []                              # a preview saves nothing
    click(page.locator("main"), "Save to my calendar")
    expect(page.locator(".page-calendar")).to_contain_text("SAMPLE201")
    assert len(classes()) == 6 and len(server.call("GET", "/subjects")) == 4

    read_picture(page, server)                          # the same picture again adds nothing
    expect(page.locator("main")).not_to_contain_text("New classes")
    assert len(classes()) == 6

    reload(page, server, "#/settings")
    click(page.locator("main"), "Undo: Imported timetable")
    expect(page.locator("#toasts")).to_contain_text("Undone")
    assert classes() == [] and server.call("GET", "/subjects") == []


def test_read_progress_cancel_timeout_and_retry(page, server):
    picture = io.BytesIO()
    Image.new("RGB", (480, 210), "white").save(picture, "PNG")
    reload(page, server, "#/import")
    page.set_input_files("input[type=file]", {"name": "clear.png", "mimeType": "image/png", "buffer": picture.getvalue()})
    held = []
    page.route("**/api/timetable/read", lambda route: held.append(route))
    click(page.locator("main"), "Read it in test mode")
    expect(page.locator(".read-spinner")).to_be_visible()
    expect(page.locator(".read-progress [role=timer]")).not_to_have_text("0:00")
    assert page.locator(".read-progress").evaluate("el => el.getBoundingClientRect().bottom < innerHeight")
    assert len(held) == 1
    click(page.locator("main"), "Stop waiting")
    expect(page.locator(".read-spinner")).to_have_count(0)
    held[0].abort()
    page.unroute("**/api/timetable/read")
    page.emulate_media(reduced_motion="reduce")
    page.route("**/api/timetable/read", lambda route: route.fulfill(status=504, json={"error": "Reader timeout"}), times=1)
    click(page.locator("main"), "Read it in test mode")
    expect(page.locator("main")).to_contain_text("Reader timeout")
    expect(page.locator(".import-picture")).to_be_visible()
    expect(page.locator(".read-spinner")).to_have_count(0)
    click(page.locator("main"), "Read it in test mode")
    expect(page.locator(".import-rows fieldset")).to_have_count(6)
    expect(page.locator(".read-progress")).to_have_count(0)
    assert server.call("GET", "/subjects") == []


def test_choose_lab_independently_of_theory(page, server):
    reload(page, server, "#/import")
    main = page.locator("main")
    click(main, "Enter classes by hand")
    for i, kind in enumerate(("theory", "lab")):
        fields = main.locator(".import-rows fieldset").nth(i)
        fields.locator("[name=code]").fill("TST101")
        fields.locator("[name=component]").select_option(kind)
        fields.locator("[name=weekday]").select_option(str(i))
        fields.locator("[name=start_time]").fill("09:00")
        fields.locator("[name=end_time]").fill("09:50")
    main.locator("[name=name]").nth(1).fill("Practical")
    click(main, "Preview changes")
    expect(main).to_contain_text("New subjects (2)")
    expect(main).to_contain_text("Practical (Lab)")
    click(main, "Save to my calendar")
    expect(page.locator(".page-calendar")).to_contain_text("Practical (Lab)")
    assert {s["name"] for s in server.call("GET", "/subjects")} == {"TST101", "Practical (Lab)"}


def test_other_work_does_not_lose_the_review(page, server):
    reload(page, server, "#/import")
    click(page.locator("main"), "Enter classes by hand")
    page.locator("main").get_by_label("Course code").first.fill("TST101")
    click(page, "Add assignment")
    box = page.locator("dialog[open]")
    box.get_by_label("Title").fill("Essay")
    box.get_by_label("New subject name").fill("English")
    box.get_by_label("Due date").fill("2026-01-09")
    click(box, "Save assignment")
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(page.locator("main").get_by_label("Course code").first).to_have_value("TST101")
