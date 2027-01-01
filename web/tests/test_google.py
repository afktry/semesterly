from app import accounts
from conftest import ok


def test_google_origin(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client")
    url = "http://127.0.0.1:8000/"
    assert str(client.get(url).url) == "http://localhost:8000/"
    assert client.get(url + "api/account").status_code == 200
    client.cookies.set(accounts.COOKIE, "existing")
    assert str(client.get(url).url) == url


def test_google_planners(client, subject, monkeypatch):
    path = "/api/account/google"
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client")
    claims = {}
    def verify(token, transport, audience):
        assert audience == "test-client"
        return claims
    monkeypatch.setattr(accounts.id_token, "verify_oauth2_token", verify)
    def login(first=False):
        return client.post(path, json={"credential":"test", "claim_existing":first})
    for name, first in [("one", True), ("two", False), ("one", False)]:
        nonce = ok(client.get(path))["nonce"]
        claims.update(sub=name, email=name+"@example.org", email_verified=True, nonce="wrong")
        assert login(first).status_code == 401
        claims["nonce"] = nonce
        if first:
            assert login().status_code == 409
        ok(login(first))
        assert bool(ok(client.get("/api/subjects"))) == (name == "one")
        ok(client.post("/api/account/logout"))
        assert login(first).status_code == 401
