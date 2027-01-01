"""Read local service settings without changing the process environment."""
import os

from .db import WEB_DIR

ENV_FILE = WEB_DIR.parent / ".env"


def setting(name, path=None):
    if os.environ.get(name):
        return os.environ[name].strip()
    path = path or ENV_FILE
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip().strip("\"'")
    return ""
