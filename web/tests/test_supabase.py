import httpx
import pytest

from app import supabase


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co/")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_demo-value")


def test_check_is_explicit_and_sends_only_project_key(client, configured, monkeypatch):
    calls = []

    def read(url, **kwargs):
        calls.append(url)
        assert kwargs["headers"] == {"apikey": "sb_publishable_demo-value"}
        assert not kwargs["follow_redirects"] and "params" not in kwargs
        return httpx.Response(200, request=httpx.Request("GET", url), json={"external": {}, "other": "private"})

    monkeypatch.setattr(supabase.httpx, "get", read)
    assert client.get("/api/settings").status_code == 200
    assert not calls
    result = client.post("/api/supabase/check", json={"url": "https://wrong.invalid"})
    assert result.json() == {"connected": True, "project": "example"}
    assert calls == ["https://example.supabase.co/auth/v1/settings"]


@pytest.mark.parametrize("name,value", [
    ("SUPABASE_URL", "https://example.supabase.co.other.invalid"),
    ("SUPABASE_PUBLISHABLE_KEY", "sb_secret_rejected"),
])
def test_rejects_wrong_host_or_privileged_key(client, configured, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    monkeypatch.setattr(supabase.httpx, "get", lambda *a, **kw: pytest.fail("invalid configuration sent"))
    assert client.post("/api/supabase/check").status_code == 503


@pytest.mark.parametrize("code", [200, 302, 401, 500])
def test_never_echoes_provider_errors(client, configured, monkeypatch, code):
    def read(url, **kwargs):
        return httpx.Response(code, request=httpx.Request("GET", url), text="provider details")

    monkeypatch.setattr(supabase.httpx, "get", read)
    reply = client.post("/api/supabase/check")
    assert reply.status_code == 502 and "provider details" not in reply.text
