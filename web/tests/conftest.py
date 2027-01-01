"""Shared test setup. Every test gets a new, empty database in a temporary folder."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["SEMESTERLY_TEST_CLOCK"] = "1"
os.environ["GOOGLE_CLIENT_ID"] = " "  # Never load the developer's Google client in test browsers.
for name in ("OPENROUTER_API_KEY", "OPENROUTER_API_KEY1"):
    os.environ.pop(name, None)  # keep real credentials out of test servers


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SEMESTERLY_DATA", str(tmp_path))
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        set_time(c, "2026-01-05T08:00")         # a Monday
        yield c


def set_time(client, local):
    """Move the test clock to a time in Asia/Kolkata."""
    assert client.post("/api/test/clock", json={"now": local}).status_code == 200


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def subject(client):
    return ok(client.post("/api/subjects", json={"name": "Physics", "code": "TST101"}))["item"]


# ---------- browser tests: a real server on a spare port, and a real browser ----------

class Server:
    """Runs Semesterly as a separate program, so tests can restart it."""

    def __init__(self, folder, **env):
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.env = {**os.environ, "SEMESTERLY_DATA": str(folder), "SEMESTERLY_TEST_CLOCK": "1", **env}
        self.process = None

    def start(self):
        import subprocess
        import time
        import httpx
        self.process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(self.port), "--log-level", "warning"],
                                        cwd=Path(__file__).resolve().parent.parent, env=self.env)
        for _ in range(100):
            try:
                httpx.get(self.url + "/api/settings", timeout=1)
                return self
            except httpx.HTTPError:
                time.sleep(0.1)
        raise RuntimeError("The test server did not start.")

    def stop(self):
        if self.process:
            self.process.terminate()
            self.process.wait(10)
            self.process = None

    def call(self, method, path, body=None):
        import httpx
        reply = httpx.request(method, f"{self.url}/api{path}", json=body, timeout=10)
        assert reply.status_code == 200, reply.text
        return reply.json()

    def time(self, local):
        self.call("POST", "/test/clock", {"now": local})


@pytest.fixture
def server(tmp_path):
    s = Server(tmp_path).start()
    s.time("2026-01-05T08:00")
    yield s
    s.stop()


@pytest.fixture(scope="session")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        for channel in ("chrome", "msedge"):        # uses a browser you already have
            try:
                b = p.chromium.launch(channel=channel, headless=True)
                break
            except sync_api.Error:
                continue
        else:
            pytest.skip("Chrome or Edge is needed for the browser tests.")
        yield b
        b.close()


@pytest.fixture(params=[(1280, 800), (375, 760)], ids=["laptop", "phone"])
def page(request, browser, server):
    """A page at laptop size, then again at phone size. Fails on any script error."""
    context = browser.new_context(viewport={"width": request.param[0], "height": request.param[1]}, timezone_id="America/New_York")
    p = context.new_page()
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    p.set_default_timeout(8000)
    p.goto(server.url)
    p.wait_for_selector("#main[data-ready]")
    yield p
    context.close()
    assert not errors, errors
