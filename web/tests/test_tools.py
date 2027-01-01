import io
import zipfile
from conftest import ok
from playwright.sync_api import expect


def test_tools(client):
    assert client.get("/api/tools/digest").status_code == 403
    data = {"entries": [{"date":"2026-01-05","text":"8 hours","kind":"Sleep"}]}
    result = ok(client.put("/api/tools", json=data))
    assert ok(client.get("/api/settings"))["tools"] == result
    assert client.put("/api/tools", json=data).status_code == 409


def test_two_universities(client):
    text = "code,name,source,term,university\nCS1,Networks,Dept,Fall,East\nCS1,Physics,Dept,Fall,West"
    result = ok(client.post("/api/timetable/catalog", json={"filename":"uni.csv","text":text}))
    assert {r["term"] for r in result["loaded"]["courses"]} == {"East / Fall","West / Fall"}


def test_docx():
    from app.routes.tools import document_text
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="word"><w:t>Recursion</w:t></w:document>')
    assert document_text(data.getvalue(), "a.docx") == "Recursion"


def test_student_tools(page):
    page.get_by_text("Student tools", exact=True).click()
    page.get_by_text("Exam preparation", exact=True).click()
    page.get_by_label("Topics, one per line").fill("Recursion\nArrays")
    page.get_by_label("Past questions").fill("CAT | Explain recursion\nFAT | Recursion examples")
    page.get_by_label("Exam date").fill("2026-01-10")
    page.get_by_text("Build revision plan").click()
    expect(page.locator("main")).to_contain_text("2 papers")
    page.get_by_text("Save plan").click()
    expect(page.locator("main")).to_contain_text("Revision ·")
    page.reload()
    expect(page.locator("main")).to_contain_text("Recursion")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_search_uploaded_document(client, subject):
    from test_materials import docx, upload
    data = docx(**{"word/document.xml": '<w:document xmlns:w="word"><w:t>Recursion</w:t></w:document>'})
    key = ok(upload(client, subject, "Notes.docx", data))["item"]["id"]
    assert ok(client.post("/api/tools/search/" + key, json={"query":"recursion"})) == ["Recursion"]


def test_email_deduplicates(client, subject):
    from app import db
    from email_reminders import deliver
    from test_planner import new
    new(client, subject, due="2026-01-05", time="09:00")
    conn = db.connect()
    sent = []
    try:
        assert deliver(conn, sent.append) == 1
        assert deliver(conn, sent.append) == 0
        assert len(sent) == 1
    finally:
        conn.close()


def test_drag_session(page, server):
    from test_browser_story import reload
    sid = server.call("POST","/subjects",{"name":"Physics"})["item"]["id"]
    server.call("POST","/assignments",{"id":"report-001","title":"Report","subject_id":sid,"due_date":"2026-01-09"})
    server.call("POST","/sessions",{"id":"session-001","assignment_id":"report-001","date":"2026-01-05","time":"10:00","minutes":45})
    reload(page, server, "#/calendar?view=week&date=2026-01-05")
    page.locator(".week-scroll").evaluate("el => window.scrollBy(0, el.getBoundingClientRect().top - 90)")
    page.locator(".col .item.session").drag_to(page.locator(".col").nth(1), target_position={"x":40,"y":200})
    page.get_by_role("button",name="Move session",exact=True).click()
    expect(page.locator(".col").nth(1).locator(".session")).to_have_count(1)
    assert server.call("GET","/assignments")[0]["due_date"] == "2026-01-09"

def test_ollama_local_only(monkeypatch):
    from app.timetable import extract
    monkeypatch.setenv("OLLAMA_MODEL", "local-vision")
    monkeypatch.setenv("SEMESTERLY_PUBLIC_ORIGIN", " ")
    monkeypatch.delenv("VERCEL", raising=False)
    assert extract.reader()["mode"] == "ollama"
    monkeypatch.setenv("SEMESTERLY_PUBLIC_ORIGIN", "https://example.org")
    assert extract.reader()["mode"] != "ollama"


def test_practice_free_only(client, monkeypatch):
    from app.routes import tools
    monkeypatch.setenv("OPENROUTER_API_KEY1", "fixture")
    complete = "\n".join(f"{i}. How does recursion work in example {i}?" for i in range(1, 6))
    replies = iter([("length", "1. What is rec"), ("stop", complete)])
    def reply(url, **kwargs):
        reason, content = next(replies)
        assert kwargs["json"]["model"] == "openrouter/free"
        return tools.httpx.Response(200, request=tools.httpx.Request("POST",url),
            json={"choices":[{"finish_reason":reason,"message":{"content":content}}]})
    monkeypatch.setattr(tools.httpx, "post", reply)
    assert ok(client.post("/api/tools/practice", json={"topics":"Recursion","papers":""}))["draft"] == complete.replace("\n", "\n\n")


def test_logs_and_attendance(page):
    page.get_by_text("Student tools", exact=True).click()
    page.get_by_text("Sleep, meals, fitness and budget", exact=True).click()
    page.get_by_label("Category").select_option("Budget")
    page.get_by_label("Expense in rupees").fill("125")
    page.get_by_label("Details", exact=True).fill("Lunch")
    page.get_by_text("Save entry").click()
    expect(page.locator("main")).to_contain_text("125.00")
    page.get_by_text("Attendance", exact=True).click()
    page.get_by_label("Course", exact=True).fill("Physics")
    page.get_by_label("Attended", exact=True).fill("8")
    page.get_by_label("Classes held").fill("10")
    page.get_by_label("College minimum").fill("75")
    page.get_by_text("Save attendance estimate").click()
    expect(page.locator("main")).to_contain_text("80.00%")
    page.get_by_text("Delete", exact=True).first.click()
    page.locator("dialog").get_by_text("Delete", exact=True).click()
    expect(page.locator("main")).not_to_contain_text("80.00%")


def test_hosted_documents_without_local_folder(client, subject, monkeypatch):
    from app import accounts, cloud
    from app.routes import materials
    from test_materials import upload, docx
    store = {}
    def request(method, name, **kwargs):
        if method == "POST":
            store[name] = kwargs["content"]
        return store[name]
    monkeypatch.setattr(accounts, "identify", lambda token: {"id":"guest","username":None,"folder":""})
    monkeypatch.setattr(accounts, "hosted", lambda: True)
    monkeypatch.setattr(cloud, "file_request", request)
    monkeypatch.setattr(materials, "files_dir", lambda: (_ for _ in ()).throw(AssertionError("local files")))
    data = docx(**{"word/document.xml": '<w:document xmlns:w="word"><w:p><w:t>Recur</w:t><w:t>sion</w:t></w:p></w:document>'})
    item = ok(upload(client, subject, "Notes.docx", data))["item"]
    assert item["available"]
    assert client.get("/api/materials/" + item["id"] + "/file").content == data
    assert ok(client.post("/api/tools/search/" + item["id"], json={"query":"recursion"})) == ["Recursion"]


def test_personal_entries(page):
    page.get_by_text("Student tools", exact=True).click()
    page.get_by_text("Sleep, meals, fitness and budget", exact=True).click()
    for category, value in [("Meal","Rice"), ("Fitness","3 km"), ("Sleep","7 hours")]:
        page.get_by_label("Category").select_option(category)
        page.get_by_label("Details", exact=True).fill(value)
        page.get_by_text("Save entry").click()
        expect(page.locator("main li").first).to_contain_text(value)
    page.reload()
    expect(page.locator("main li")).to_have_count(3)


def test_text_pdf(client, subject):
    from test_materials import upload
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject, DictionaryObject
    writer = PdfWriter()
    sheet = writer.add_blank_page(width=400,height=400)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    sheet[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 40 150 Td (Test syllabus) Tj ET")
    sheet[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    item = ok(upload(client, subject, "Sample.pdf", buf.getvalue()))["item"]
    assert ok(client.post("/api/tools/search/" + item["id"], json={"query":"syllabus"})) == ["Test syllabus"]
