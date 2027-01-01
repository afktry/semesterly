import app.cloud as cloud
from app import accounts
from conftest import ok


def test_planner_across_installations(client, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_test")
    store = {}

    def api(method, params, **kwargs):
        if method == "POST":
            body = kwargs["json"]
            if body["google_subject"] in store:
                return []
            store[body["google_subject"]] = body
            return [body]
        subject = params["google_subject"][3:]
        current = store.get(subject)
        if method == "PATCH":
            if params["revision"] != "eq." + current["revision"]:
                return []
            current.update(kwargs["json"])
        return [current] if current else []

    monkeypatch.setattr(cloud, "api", api)
    claims = {}
    monkeypatch.setattr(accounts.id_token, "verify_oauth2_token", lambda *args: claims)

    def sign_in(browser, identity, first):
        nonce = ok(browser.get("/api/account/google"))["nonce"]
        claims.update(sub=identity, email=identity+"@example.org", email_verified=True, nonce=nonce)
        ok(browser.post("/api/account/google", json={"credential":"test", "claim_existing":first}))

    sign_in(client, "alice", True)
    ok(client.post("/api/subjects", json={"name":"Physics"}))
    assert [row["name"] for row in ok(client.get("/api/subjects"))] == ["Physics"]
    first_work = store["alice"]["revision"]
    ok(client.get("/api/subjects"))
    assert store["alice"]["revision"] == first_work
    monkeypatch.setenv("SEMESTERLY_DATA", str(tmp_path / "other-installation"))
    with TestClient(app) as other:
        sign_in(other, "alice", True)
        assert [row["name"] for row in ok(other.get("/api/subjects"))] == ["Physics"]
        ok(other.post("/api/account/logout"))
        sign_in(other, "bob", False)
        assert ok(other.get("/api/subjects")) == []
        assert store["alice"]["revision"] == first_work
