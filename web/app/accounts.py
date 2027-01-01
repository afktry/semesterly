"""Local accounts. The first owner keeps the original database and files in place."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import closing
from threading import BoundedSemaphore

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from html import escape
from google.auth import exceptions
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel, Field

from . import db
from .config import setting
from .validation import fail

router = APIRouter(prefix="/api/account")
COOKIE = "semesterly_session"
LIFETIME = 12 * 3600
HASH_JOBS = BoundedSemaphore(2)


def hosted():
    return bool(setting("SEMESTERLY_PUBLIC_ORIGIN"))


def signer():
    key = setting("SEMESTERLY_SESSION_SECRET")
    if len(key) < 32:
        raise RuntimeError("Hosted Semesterly requires SEMESTERLY_SESSION_SECRET.")
    return URLSafeTimedSerializer(key, salt="semesterly-google-session-v1")


def registry():
    conn = sqlite3.connect(db.data_root() / "accounts.db", timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return closing(conn)


def initialize():
    with registry() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE NOT NULL,
                folder TEXT UNIQUE NOT NULL, salt BLOB NOT NULL, verifier BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                digest BLOB PRIMARY KEY, account_id TEXT REFERENCES accounts(id), expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS attempts (at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS google_accounts (
                subject TEXT PRIMARY KEY, account_id TEXT UNIQUE NOT NULL REFERENCES accounts(id)
            );
            CREATE TABLE IF NOT EXISTS google_nonces (digest BLOB PRIMARY KEY, expires INTEGER NOT NULL);
        """)
        for row in conn.execute("SELECT folder FROM accounts WHERE folder != ''"):
            token = db.profile.set(row["folder"])
            try:
                db.migrate()
            finally:
                db.profile.reset(token)


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def identify(token):
    if hosted():
        try:
            user = signer().loads(token, max_age=LIFETIME) if token else None
        except BadSignature:
            return None
        return user
    with registry() as conn:
        if token:
            user = db.one_row(conn, """SELECT a.id, a.username, a.folder, g.subject AS google_subject FROM sessions s
                             JOIN accounts a ON a.id=s.account_id
                             LEFT JOIN google_accounts g ON g.account_id=a.id WHERE s.digest=? AND s.expires>?""",
                              digest(token), int(time.time()))
            if user:
                return user
        if not setting("SEMESTERLY_PUBLIC_ORIGIN") and not conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            return {"id": "guest", "username": None, "folder": ""}
    return None


class Credentials(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=256)
    claim_existing: bool = False


def verifier(password, salt):
    with HASH_JOBS:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64*1024*1024, dklen=32)


def throttle():
    # One local installation. Keep the rate limit across process restarts.
    now = int(time.time())
    with registry() as conn, conn:
        conn.execute("DELETE FROM attempts WHERE at<=?", (now - 60,))
        if conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] >= 12:
            fail(429, "Too many sign-in attempts. Wait a minute and try again.")
        conn.execute("INSERT INTO attempts VALUES (?)", (now,))


def issue(conn, account_id, request, response):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    conn.execute("DELETE FROM sessions WHERE digest=? OR expires<=?", (digest(request.cookies.get(COOKIE, "")), now))
    conn.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token), account_id, now + LIFETIME))
    response.set_cookie(COOKIE, token, max_age=LIFETIME, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/")
    return {"ok": True}


@router.get("")
def status(request: Request):
    user = request.state.user
    return {"id": user["id"] if user else None, "username": user["username"] if user else None,
            "cloud": bool(user and user.get("google_subject") and setting("SUPABASE_SECRET_KEY")),
            "google_only": bool(setting("SEMESTERLY_PUBLIC_ORIGIN"))}


@router.post("/register")
def register(body: Credentials, request: Request, response: Response):
    if setting("SEMESTERLY_PUBLIC_ORIGIN"):
        fail(403, "Use Google to create an account on this site.")
    throttle()
    username = body.username.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", username):
        fail(422, "Use 3 to 40 letters, numbers, dots, underscores or hyphens for your username.")
    if len(body.password.strip()) < 15:
        fail(422, "Choose a passphrase with at least 15 characters.")
    salt = secrets.token_bytes(16)
    password_hash = verifier(body.password, salt)
    with registry() as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        account_id = create_account(conn, username, body.claim_existing, salt, password_hash)
        return issue(conn, account_id, request, response)


def create_account(conn, username, claim_existing, salt, password_hash):
    """Called in a write transaction so two logins can't claim the original planner."""
    first = not conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone()
    if first != claim_existing:
        fail(409, "The first account must take ownership of the existing local planner. Refresh and try again.")
    if conn.execute("SELECT 1 FROM accounts WHERE username=?", (username,)).fetchone():
        fail(409, "That username is already in use on this computer.")
    account_id = uuid.uuid4().hex
    folder = "" if first and not setting("SEMESTERLY_PUBLIC_ORIGIN") else account_id
    if folder:
        scope = db.profile.set(folder)
        try:
            db.migrate()
        finally:
            db.profile.reset(scope)
    conn.execute("INSERT INTO accounts VALUES (?,?,?,?,?)", (account_id, username, folder, salt, password_hash))
    return account_id


@router.post("/login")
def login(body: Credentials, request: Request, response: Response):
    if setting("SEMESTERLY_PUBLIC_ORIGIN"):
        fail(403, "Use Google to sign in to this site.")
    throttle()
    with registry() as conn, conn:
        user = db.one_row(conn, "SELECT * FROM accounts WHERE username=? AND length(verifier)>0", body.username.strip())
        candidate = verifier(body.password, user["salt"] if user else bytes(16))
        if not user or not hmac.compare_digest(candidate, user["verifier"]):
            fail(401, "Check your username and password.")
        return issue(conn, user["id"], request, response)


@router.post("/logout")
def logout(request: Request, response: Response):
    if not hosted():
        with registry() as conn, conn:
            conn.execute("DELETE FROM sessions WHERE digest=?", (digest(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return {"ok": True}


NONCE = "semesterly_google_nonce"


@router.get("/google")
def google_options(request: Request, response: Response):
    client_id = setting("GOOGLE_CLIENT_ID")
    if not client_id:
        return {"configured": False}
    nonce = secrets.token_urlsafe(32)
    now = int(time.time())
    if not hosted():
        with registry() as conn, conn:
            conn.execute("DELETE FROM google_nonces WHERE expires<=?", (now,))
            conn.execute("INSERT INTO google_nonces VALUES (?,?)", (digest(nonce), now + 600))
    response.set_cookie(NONCE, nonce, max_age=600, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/api/account/google")
    return {"configured": True, "client_id": client_id, "nonce": nonce}


class GoogleLogin(BaseModel):
    credential: str = Field(min_length=1, max_length=16384)
    claim_existing: bool = False


@router.get("/google-redirect")
def redirect_page(request: Request):
    if not hosted():
        fail(404, "Redirect sign-in is available on the hosted app.")
    client_id = escape(setting("GOOGLE_CLIENT_ID"), quote=True)
    nonce = secrets.token_urlsafe(32)
    target = escape(setting("SEMESTERLY_PUBLIC_ORIGIN").rstrip("/") + "/api/account/google-redirect", quote=True)
    page = HTMLResponse(f"""<!doctype html><html><head><title>Semesterly sign-in</title>
    <link rel="stylesheet" href="/css/base.css">
    <link rel="stylesheet" href="/css/design.css">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <script src="https://accounts.google.com/gsi/client" async defer></script></head>
    <body class="signin-page"><main class="card account-screen signin-card">
    <div class="signin-brand"><img src="/icon.svg" width="32" height="32" alt=""> Semesterly</div>
    <div class="signin-intro"><p class="signin-eyebrow">Student planner</p>
    <h1>Your semester, organized.</h1>
    <p>Bring your timetable, assignments and study plans together in one place.</p></div>
    <div id="g_id_onload" data-client_id="{client_id}" data-login_uri="{target}"
      data-ux_mode="redirect" data-nonce="{nonce}"></div>
    <div class="g_id_signin" data-type="standard" data-text="continue_with"></div>
    <p class="signin-note">Sign in with Google to access your saved planner.</p>
    </main></body></html>""")
    page.set_cookie(NONCE, nonce, max_age=600, httponly=True, secure=True, samesite="none",
                    path="/api/account/google-redirect")
    page.headers["Cache-Control"] = "no-store"
    page.headers["Referrer-Policy"] = "no-referrer-when-downgrade"
    page.headers["Content-Security-Policy"] = ("default-src 'self'; script-src https://accounts.google.com/gsi/client; "
        "img-src 'self' data:; frame-src https://accounts.google.com/gsi/; connect-src 'self' https://accounts.google.com/gsi/; "
        "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style")
    return page


@router.post("/google-redirect")
async def redirect_login(request: Request):
    if not hosted():
        fail(404, "Sign-in is unavailable.")
    form = await request.form()
    csrf = request.cookies.get("g_csrf_token")
    if not csrf or not hmac.compare_digest(csrf, str(form.get("g_csrf_token", ""))):
        fail(403, "Google sign-in verification failed. Start sign-in again.")
    nonce = request.cookies.get(NONCE)
    if not nonce:
        fail(401, "Sign-in expired. Start sign-in again.")
    response = RedirectResponse("/", status_code=303)
    # The redirect cookie has a different path from the popup cookie.
    await google_redirect_verify(str(form.get("credential", "")), nonce, response)
    response.delete_cookie(NONCE, path="/api/account/google-redirect", secure=True, httponly=True, samesite="none")
    return response


async def google_redirect_verify(credential, nonce, response):
    from starlette.concurrency import run_in_threadpool
    try:
        claims = await run_in_threadpool(id_token.verify_oauth2_token, credential, GoogleRequest(), setting("GOOGLE_CLIENT_ID"))
    except (ValueError, exceptions.GoogleAuthError, TypeError, KeyError):
        fail(401, "Google could not verify this sign-in. Start again.")
    subject, email = claims.get("sub"), claims.get("email")
    if claims.get("nonce") != nonce or claims.get("email_verified") is not True or not subject or not email:
        fail(401, "Google could not verify this account.")
    account_id = hashlib.sha256(("google:" + subject).encode()).hexdigest()
    token = signer().dumps({"id": account_id, "folder": account_id, "username": email, "google_subject": subject})
    response.set_cookie(COOKIE, token, max_age=LIFETIME, httponly=True, secure=True, samesite="lax", path="/")


@router.post("/google")
def google_login(body: GoogleLogin, request: Request, response: Response):
    client_id = setting("GOOGLE_CLIENT_ID")
    nonce = request.cookies.get(NONCE)
    if not client_id or not nonce:
        fail(401, "Reopen sign-in and choose your Google account again.")
    if not hosted():
        throttle()
    try:
        transport = GoogleRequest()
        claims = id_token.verify_oauth2_token(body.credential, lambda url, **kw: transport(url, timeout=10, **kw), client_id)
    except exceptions.TransportError:
        fail(503, "Could not reach Google. Check your connection and retry.")
    except (ValueError, exceptions.GoogleAuthError, TypeError, KeyError):
        fail(401, "Google could not verify this sign-in. Please try again.")
    subject, email = claims.get("sub"), claims.get("email")
    if (claims.get("nonce") != nonce or claims.get("email_verified") is not True
            or not isinstance(subject, str) or not subject or not isinstance(email, str) or "@" not in email):
        fail(401, "Choose a verified Google account and try again.")
    if hosted():
        account_id = hashlib.sha256(("google:" + subject).encode()).hexdigest()
        token = signer().dumps({"id": account_id, "folder": account_id, "username": email, "google_subject": subject})
        response.set_cookie(COOKIE, token, max_age=LIFETIME, httponly=True, secure=True, samesite="strict", path="/")
        response.delete_cookie(NONCE, path="/api/account/google", secure=True, httponly=True, samesite="strict")
        return {"ok": True}
    with registry() as conn, conn:
        used = conn.execute("DELETE FROM google_nonces WHERE digest=? AND expires>?", (digest(nonce), int(time.time())))
        if not used.rowcount:
            fail(401, "Sign-in expired. Reopen sign-in and try again.")
        row = conn.execute("SELECT account_id FROM google_accounts WHERE subject=?", (subject,)).fetchone()
        if row:
            account_id = row["account_id"]
        else:
            claim = body.claim_existing
            if setting("SEMESTERLY_PUBLIC_ORIGIN"):
                claim = not conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone()
            account_id = create_account(conn, email, claim, b"", b"")
            conn.execute("INSERT INTO google_accounts VALUES (?,?)", (subject, account_id))
        response.delete_cookie(NONCE, path="/api/account/google")
        return issue(conn, account_id, request, response)
