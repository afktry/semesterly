"""Only an explicit connection check. No local account, planner or file access."""
import re

import httpx

from .config import setting
from .validation import fail


def check_connection():
    url = setting("SUPABASE_URL").rstrip("/")
    key = setting("SUPABASE_PUBLISHABLE_KEY")
    host = re.fullmatch(r"https://([a-z0-9]+)\.supabase\.co", url)
    if not host or not re.fullmatch(r"sb_publishable_[a-zA-Z0-9_-]+", key):
        fail(503, "Check the Supabase project URL and publishable key in .env.")
    try:
        response = httpx.get(url + "/auth/v1/settings", headers={"apikey": key},
                             timeout=8, follow_redirects=False)
        if response.status_code in (401, 403):
            fail(502, "Supabase rejected this project's publishable key.")
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("external"), dict):
            fail(502, "Unexpected reply from Supabase. Check the project URL.")
    except (httpx.HTTPError, ValueError):
        fail(502, "Could not verify Supabase. Check your internet connection and project status.")
    return {"connected": True, "project": host.group(1)}
