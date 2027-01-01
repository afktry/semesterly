"""Database access: connecting, schema updates, settings, and undoable changes."""
import json
import os
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from . import clock

WEB_DIR = Path(__file__).resolve().parent.parent
MIGRATIONS = Path(__file__).resolve().parent / "migrations"

DEFAULT_SETTINGS = {
    "timezone": "Asia/Kolkata",
    "study_hours": {"weekday": ["09:00", "21:00"], "weekend": ["10:00", "20:00"]},
    "deadline_offsets": [1440, 120],   # minutes before a deadline
    "session_offset": 10,              # minutes before a planned session
    "session_minutes": 60,             # used when the student has not given an estimate
    "today_order": {"date": "", "ids": []},
}


profile = ContextVar("profile", default="")
database_override = ContextVar("database_override", default=None)


def data_root():
    return Path(os.environ.get("SEMESTERLY_DATA") or WEB_DIR / "data")


def data_dir():
    """A request's database and uploads always live together."""
    folder = profile.get()
    return data_root() / "profiles" / folder if folder else data_root()


def connect():
    path = database_override.get() or data_dir() / "semesterly.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    """FastAPI gives each request its own connection and closes it afterwards."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def migrate():
    """Run any schema files this database has not seen yet, in number order."""
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for path in sorted(MIGRATIONS.glob("*.sql")):
            number = int(path.name.split("_")[0])
            if number > version:
                script = path.read_text(encoding="utf-8")
                conn.executescript(f"BEGIN IMMEDIATE;\n{script}")
                if number == 2:
                    from .timetable.components import split_legacy_labs
                    change = Change(conn, "Separated lab subjects")
                    split_legacy_labs(change)
                    change.record()
                conn.execute(f"PRAGMA user_version = {number}")
                conn.execute("COMMIT")
    finally:
        conn.close()


def all_rows(conn, sql, *args):
    return [dict(row) for row in conn.execute(sql, args)]


def one_row(conn, sql, *args):
    row = conn.execute(sql, args).fetchone()
    return dict(row) if row else None


def get_settings(conn):
    saved = {row["key"]: json.loads(row["value"]) for row in conn.execute("SELECT key, value FROM settings")}
    return {**DEFAULT_SETTINGS, **saved}


def save_setting(conn, key, value):
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )


class Change:
    """Every edit to the plan goes through here, so it can be undone.

    Before a row is touched, a copy of how it looked is kept. Undo puts those
    copies back. A row that did not exist before is remembered as None.
    """

    def __init__(self, conn, label):
        self.conn = conn
        self.label = label
        self.rows = []
        self.id = None

    def _remember(self, table, row_id):
        if any(r["table"] == table and r["id"] == row_id for r in self.rows):
            return
        before = one_row(self.conn, f"SELECT * FROM {table} WHERE id = ?", row_id)
        self.rows.append({"table": table, "id": row_id, "before": before})

    def insert(self, table, row):
        self._remember(table, row["id"])
        _insert(self.conn, table, row)

    def update(self, table, row_id, fields):
        if not fields:
            return
        self._remember(table, row_id)
        columns = ", ".join(f"{name} = ?" for name in fields)
        self.conn.execute(f"UPDATE {table} SET {columns} WHERE id = ?", (*fields.values(), row_id))

    def delete(self, table, row_id):
        self._remember(table, row_id)
        self.conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))

    def delete_where(self, table, column, value):
        for row in all_rows(self.conn, f"SELECT id FROM {table} WHERE {column} = ?", value):
            self.delete(table, row["id"])

    def summary(self):
        return {"id": self.id, "label": self.label} if self.id else None

    def record(self):
        if self.rows:
            cursor = self.conn.execute(
                "INSERT INTO change_log (label, rows, created_at) VALUES (?, ?, ?)",
                (self.label, json.dumps(self.rows), clock.stamp()),
            )
            self.id = cursor.lastrowid
            self.conn.execute("DELETE FROM change_log WHERE id <= ?", (self.id - 50,))


def _insert(conn, table, row):
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})", tuple(row.values()))


@contextmanager
def changing(conn, label):
    """Group edits so they are all saved together, or not at all."""
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("PRAGMA defer_foreign_keys = ON")
    change = Change(conn, label)
    try:
        yield change
        change.record()
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


class UndoBlocked(Exception):
    pass


def undo(conn, change_id):
    """Put back every row one change touched. Refuses if newer edits depend on them."""
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("PRAGMA defer_foreign_keys = ON")
    try:
        entry = one_row(conn, "SELECT * FROM change_log WHERE id = ? AND undone_at IS NULL", change_id)
        if not entry:
            raise UndoBlocked("That change was already undone or is too old to undo.")
        rows = json.loads(entry["rows"])
        touched = {(r["table"], r["id"]) for r in rows}
        for later in all_rows(conn, "SELECT label, rows FROM change_log WHERE id > ? AND undone_at IS NULL ORDER BY id DESC", change_id):
            if touched & {(r["table"], r["id"]) for r in json.loads(later["rows"])}:
                raise UndoBlocked(f'Undo the newer change first: "{later["label"]}".')
        for row in reversed(rows):
            table, row_id, before = row["table"], row["id"], row["before"]
            exists = conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (row_id,)).fetchone()
            if before is None:
                conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
            elif exists:
                columns = ", ".join(f"{name} = ?" for name in before)
                conn.execute(f"UPDATE {table} SET {columns} WHERE id = ?", (*before.values(), row_id))
            else:
                _insert(conn, table, before)
        conn.execute("UPDATE change_log SET undone_at = ? WHERE id = ?", (clock.stamp(), change_id))
        try:
            conn.execute("COMMIT")
        except sqlite3.IntegrityError:
            raise UndoBlocked("Something you added later depends on this. Remove that first, then undo.")
        return entry["label"]
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
