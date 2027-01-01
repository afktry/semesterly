"""Server-only Supabase storage for SQLite planners, with optimistic concurrency."""
import base64
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from starlette.responses import JSONResponse

from . import db
from .config import setting


def enabled():
    return bool(setting("SUPABASE_SECRET_KEY"))


def file_request(method, filename, **kwargs):
    """Transfer an authorized document through the private Supabase bucket."""
    from .validation import fail

    url = setting("SUPABASE_URL").rstrip("/")
    key = setting("SUPABASE_SECRET_KEY")
    folder = db.profile.get()
    if (not re.fullmatch(r"https://[a-z0-9]+\.supabase\.co", url)
            or not key.startswith("sb_secret_") or not re.fullmatch(r"[0-9a-f]{64}", folder)
            or not re.fullmatch(r"[0-9a-f]{32}\.(pdf|doc|docx)", filename)):
        fail(503, "Cloud file storage is unavailable.")
    try:
        result = httpx.request(method, f"{url}/storage/v1/object/semesterly-files/{folder}/{filename}",
                               headers={"apikey": key}, timeout=15, **kwargs)
        if result.status_code == 404:
            fail(404, "This file is unavailable in cloud storage.")
        result.raise_for_status()
        return result.content
    except httpx.HTTPError:
        fail(503, "Could not reach cloud file storage. Please try again.")


class Unavailable(Exception):
    pass


def api(method, params, **kwargs):
    url = setting("SUPABASE_URL").rstrip("/")
    key = setting("SUPABASE_SECRET_KEY")
    if not re.fullmatch(r"https://[a-z0-9]+\.supabase\.co", url) or not key.startswith("sb_secret_"):
        raise Unavailable()
    try:
        response = httpx.request(method, url + "/rest/v1/semesterly_planners", params=params,
                                 headers={"apikey": key, "Prefer": "return=representation"},
                                 timeout=15, **kwargs)
        if response.status_code == 409:
            return []
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise Unavailable() from None


def copy_local(path):
    if setting("SEMESTERLY_PUBLIC_ORIGIN"):
        # A new hosted planner starts empty. Existing planners load from Supabase.
        return
    source = db.connect()
    target = sqlite3.connect(path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def snapshot(path):
    with closing(sqlite3.connect(path)) as conn:
        return base64.b64encode(conn.serialize()).decode("ascii")


async def serve(request, call_next, subject):
    from starlette.concurrency import run_in_threadpool

    where = {"google_subject": "eq." + subject}
    try:
        rows = await run_in_threadpool(api, "GET", {**where, "select": "revision,snapshot"})
        with TemporaryDirectory(prefix="semesterly-") as temporary:
            path = Path(temporary) / "planner.db"
            previous = rows[0]["revision"] if rows else None
            if previous:
                path.write_bytes(base64.b64decode(rows[0]["snapshot"], validate=True))
            else:
                await run_in_threadpool(copy_local, path)
            scope = db.database_override.set(path)
            try:
                await run_in_threadpool(db.migrate)
                before = await run_in_threadpool(snapshot, path)
                response = await call_next(request)
                if response.status_code >= 400:
                    return response
                after = await run_in_threadpool(snapshot, path)
                if previous and before == after:
                    return response
                body = {"revision": str(uuid.uuid4()), "snapshot": after}
                if previous:
                    saved = await run_in_threadpool(api, "PATCH",
                                                    {**where, "revision": "eq." + previous}, json=body)
                else:
                    saved = await run_in_threadpool(api, "POST", {}, json={**body, "google_subject": subject})
                if not saved:
                    return JSONResponse({"error": "Your planner changed on another device. Refresh and try again."}, 409)
                return response
            finally:
                db.database_override.reset(scope)
    except (Unavailable, ValueError, sqlite3.Error):
        return JSONResponse({"error": "Cloud planner unavailable. Please retry shortly."}, 503)
