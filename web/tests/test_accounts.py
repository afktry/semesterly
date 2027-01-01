import sqlite3

from conftest import ok
from test_materials import upload


def test_local_account_isolation_logout_and_expiry(client, subject, tmp_path):
    attachment = ok(upload(client, subject))["item"]
    link = f"/api/materials/{attachment['id']}/file"
    first = {"username": "owner", "password": "test only passphrase 345", "claim_existing": True}
    second = {"username": "guest2", "password": "another local test only"}
    assert client.post("/api/account/register", json=second).status_code == 409
    assert client.post("/api/account/register", json={**first, "password":"short"}).status_code == 422
    result = client.post("/api/account/register", json=first)
    ok(result)
    assert "HttpOnly" in result.headers["set-cookie"] and "samesite=strict" in result.headers["set-cookie"].lower()
    assert ok(client.get("/api/subjects"))[0]["id"] == subject["id"]
    assert client.get(link).status_code == 200
    owner = ok(client.get("/api/account"))
    session = client.cookies["semesterly_session"]
    ok(client.post("/api/account/logout"))
    for path in (link, "/api/subjects", "/api/settings", "/api/changes", "/api/today"):
        assert client.get(path, headers={"cookie": "semesterly_session=" + session}).status_code == 401
    assert client.post("/api/account/register", json=first).status_code == 409
    ok(client.post("/api/account/register", json=second))
    assert ok(client.get("/api/subjects")) == []
    assert client.get(link).status_code == 404
    assert client.post("/api/subjects", headers={"X-Semesterly-Account": owner["id"]}, json={"name":"wrong tab"}).status_code == 401
    ok(client.post("/api/subjects", json={"name":"Music"}))
    ok(client.post("/api/account/logout"))
    assert client.post("/api/account/login", json={**first,"password":"wrong"}).status_code == 401
    ok(client.post("/api/account/login", json=first))
    assert [s["name"] for s in ok(client.get("/api/subjects"))] == [subject["name"]]
    assert client.get(link).status_code == 200
    conn = sqlite3.connect(tmp_path/"accounts.db")
    conn.execute("UPDATE sessions SET expires=0")
    conn.commit()
    conn.close()
    assert client.get("/api/subjects").status_code == 401
    raw = (tmp_path/"accounts.db").read_bytes()
    assert first["password"].encode() not in raw and session.encode() not in raw


def test_local_account_rate_limit_and_origin(client):
    body = {"username":"owner", "password":"a test password only", "claim_existing":True}
    assert client.post("/api/account/register", json=body, headers={"origin":"https://elsewhere.example"}).status_code == 403
    for _ in range(12):
        assert client.post("/api/account/register", json={**body, "password":"short"}).status_code == 422
    assert client.post("/api/account/register", json=body).status_code == 429
