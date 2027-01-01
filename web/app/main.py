"""Semesterly's web server. Run it with run.bat, or:

    python -m uvicorn app.main:app --port 8000     (from the web folder)
"""
import mimetypes
import sqlite3
from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from starlette.concurrency import run_in_threadpool

from . import accounts, cloud, db
from .config import setting

# Windows can have the wrong type registered for .js, which stops modules loading.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")

STATIC = Path(__file__).resolve().parent.parent / "static"
PUBLIC_ORIGIN = setting("SEMESTERLY_PUBLIC_ORIGIN").rstrip("/")
if PUBLIC_ORIGIN and (not PUBLIC_ORIGIN.startswith("https://") or
                      not urlsplit(PUBLIC_ORIGIN).hostname or urlsplit(PUBLIC_ORIGIN).path):
    raise RuntimeError("SEMESTERLY_PUBLIC_ORIGIN must be the public HTTPS origin.")


@asynccontextmanager
async def lifespan(app):
    if PUBLIC_ORIGIN:
        if not (cloud.enabled() and setting("GOOGLE_CLIENT_ID")):
            raise RuntimeError("Hosted Semesterly requires Google sign-in and a Supabase secret key.")
        accounts.signer()
    if not PUBLIC_ORIGIN:
        db.migrate()
        accounts.initialize()
    yield


app = FastAPI(title="Semesterly", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=(
    [urlsplit(PUBLIC_ORIGIN).hostname] if PUBLIC_ORIGIN else ["localhost", "127.0.0.1", "testserver"]
))
app.include_router(accounts.router)


@app.middleware("http")
async def protect(request: Request, call_next):
    """Select the account before any dependency opens a database or private file."""
    # Keep existing signed-in sessions on their original host. Start new visits
    # on the local origin accepted by Google, without redirecting API requests.
    if (request.method == "GET" and request.url.path in ("/", "/index.html")
            and request.url.netloc == "127.0.0.1:8000" and request.url.scheme == "http"
            and not request.cookies.get(accounts.COOKIE) and setting("GOOGLE_CLIENT_ID")):
        return RedirectResponse("http://localhost:8000/", headers={"Cache-Control": "no-store"})
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and origin != (PUBLIC_ORIGIN or str(request.base_url).rstrip("/")) and not (PUBLIC_ORIGIN and request.url.path == "/api/account/google-redirect"):
        return JSONResponse({"error": "Requests from other sites are not allowed."}, 403)
    scope = None
    if request.url.path.startswith("/api/"):
        user = await run_in_threadpool(accounts.identify, request.cookies.get(accounts.COOKIE))
        request.state.user = user
        public = request.url.path in ("/api/account", "/api/account/login", "/api/account/register",
                                      "/api/account/logout", "/api/account/google", "/api/account/google-redirect")
        expected = request.headers.get("x-semesterly-account")
        if not public and (not user or (expected and expected != user["id"])):
            return JSONResponse({"error": "Please sign in again."}, 401, headers={"Cache-Control": "no-store"})
        if user:
            scope = db.profile.set(user["folder"])
    try:
        needs_planner = request.url.path.startswith("/api/") and request.url.path != "/api/supabase/check" and not public
        if needs_planner and user and user.get("google_subject") and cloud.enabled():
            response = await cloud.serve(request, call_next, user["google_subject"])
        else:
            response = await call_next(request)
    finally:
        if scope is not None:
            db.profile.reset(scope)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    # Google Identity Services requires a referrer for HTTP localhost testing.
    page = request.url.path in ("/", "/index.html")
    response.headers.setdefault("Referrer-Policy", "no-referrer-when-downgrade" if page else "no-referrer")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
    if not request.url.path.startswith("/api/docs"):
        policy = "default-src 'self'; img-src 'self' blob: data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        if page:
            policy += ("; script-src 'self' https://accounts.google.com/gsi/client"
                       "; frame-src 'self' https://accounts.google.com/gsi/"
                       "; connect-src 'self' https://accounts.google.com/gsi/"
                       "; style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style")
        response.headers.setdefault("Content-Security-Policy", policy)
    response.headers.setdefault("Cache-Control", "no-store" if request.url.path.startswith("/api/") else "no-cache")
    return response


# Every error reaches the browser in one shape: {"error": "...", "fields": {...}}

@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return JSONResponse(exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}, exc.status_code)


FRIENDLY = {"missing": "This is required.", "string_too_short": "This is required.", "string_too_long": "This is too long.",
            "int_parsing": "Enter a whole number.", "greater_than_equal": "This is too small.", "less_than_equal": "This is too large."}


@app.exception_handler(RequestValidationError)
async def form_error(request, exc):
    fields = {}
    for problem in exc.errors():
        name = next((str(p) for p in reversed(problem["loc"]) if isinstance(p, str) and p not in ("body", "query")), "form")
        fields[name] = FRIENDLY.get(problem["type"]) or problem["msg"].removeprefix("Value error, ")
    return JSONResponse({"error": "Check the highlighted fields.", "fields": fields}, 422)


@app.exception_handler(sqlite3.OperationalError)
async def database_error(request, exc):
    print("Database error:", exc)
    return JSONResponse({"error": "The database could not save that. Your input is still here, so try again."}, 503)


# Routes are matched top to bottom, and each file holds one part of the app.
for name in ("subjects", "materials", "timetable", "assignments", "calendar", "today", "system", "tools"):
    if (Path(__file__).parent / "routes" / f"{name}.py").exists():
        app.include_router(import_module(f".routes.{name}", __package__).router)


@app.get("/")
def home(request: Request):
    if PUBLIC_ORIGIN and not accounts.identify(request.cookies.get(accounts.COOKIE)):
        return RedirectResponse("/api/account/google-redirect", status_code=303)
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")
