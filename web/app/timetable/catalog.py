"""Course names and slot timings, loaded from a file the student chooses.

Semesterly never makes these up. Every line says where it came from (source),
which term it is for, and whether someone checked it (verified). The file format
is explained in web/sample_data/README.md.
"""
import csv
import io
import json
import re

from ..db import all_rows
from ..validation import fail

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def normalize(code):
    """'tst-101 l' and 'TST101L' are the same code."""
    return "".join(c for c in code.upper() if c.isalnum())


def clean_time(text):
    """'9:05' and '09:05' become '09:05'. Anything that is not a time becomes ''."""
    match = re.fullmatch(r"([01]?[0-9]|2[0-3]):([0-5][0-9])", str(text or "").strip())
    return f"{int(match[1]):02}:{match[2]}" if match else ""


# ---------- loading a file ----------

def cells(raw, names):
    if not isinstance(raw, dict):
        raise ValueError("this is not a set of named values")
    return {n: "" if raw.get(n) is None else " ".join(str(raw[n]).split()) for n in names}


def need(row, *names):
    for name in names:
        if not row[name]:
            raise ValueError(f"{name} is empty")
    if any(len(value) > 200 for value in row.values()):
        raise ValueError("a value is too long")


def read_verified(text):
    if text.lower() in ("1", "true", "yes"):
        return 1
    if text.lower() in ("", "0", "false", "no"):
        return 0
    raise ValueError("verified must be 1 or 0")


def clean_course(raw):
    row = cells(raw, ("code", "name", "term", "source", "verified"))
    need(row, "code", "name", "term", "source")
    if not normalize(row["code"]):
        raise ValueError("code needs letters or numbers")
    return {**row, "code": normalize(row["code"]), "verified": read_verified(row["verified"])}


def clean_slot(raw):
    row = cells(raw, ("slot", "campus", "term", "weekday", "start_time", "end_time", "source", "verified"))
    need(row, "slot", "campus", "term", "weekday", "source")
    day = row["weekday"].capitalize()
    if day in DAYS:
        weekday = DAYS.index(day)
    elif day in tuple("0123456"):
        weekday = int(day)
    else:
        raise ValueError("weekday must be a day name, or 0 (Monday) to 6 (Sunday)")
    start, end = clean_time(row["start_time"]), clean_time(row["end_time"])
    if not start or not end or end <= start:
        raise ValueError("start_time and end_time must be 24-hour times like 09:00, and the end must be later")
    if not normalize(row["slot"]):
        raise ValueError("slot needs letters or numbers")
    return {**row, "slot": normalize(row["slot"]), "weekday": weekday, "start_time": start, "end_time": end, "verified": read_verified(row["verified"])}


def read_file(filename, text):
    """Split a file into [(where it is in the file, 'courses' or 'slots', raw row)]."""
    text = text.lstrip("\ufeff")
    if filename.lower().endswith(".json"):
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            fail(422, "This JSON file is not complete or has a typing mistake in it.")
        if not isinstance(data, dict) or not all(isinstance(data.get(kind, []), list) for kind in ("courses", "slots")):
            fail(422, 'A JSON file must look like {"courses": [...], "slots": [...]}.')
        return [(f"{kind} item {n}", kind, raw) for kind in ("courses", "slots") for n, raw in enumerate(data.get(kind, []), 1)]
    reader = csv.DictReader(io.StringIO(text, newline=""))
    try:
        reader.fieldnames = [name.strip().lower() for name in reader.fieldnames or []]
        kind = "slots" if "slot" in reader.fieldnames else "courses" if "code" in reader.fieldnames else None
        if not kind:
            fail(422, "The first line must name the columns. See web/sample_data/README.md for the two formats.")
        return [(f"line {reader.line_num}", kind, raw) for raw in reader]
    except csv.Error:
        fail(422, "This file could not be read as CSV.")


def load_file(conn, filename, text):
    """Save the good rows and report the bad ones. Returns (counts, problems)."""
    good, problems = {"courses": [], "slots": []}, []
    for where, kind, raw in read_file(filename, text):
        try:
            row = clean_course(raw) if kind == "courses" else clean_slot(raw)
            university = str(raw.get("university") or "").strip()
            if university:
                row["term"] = university + " / " + row["term"]
                if len(row["term"]) > 200:
                    raise ValueError("university and term exceed 200 characters")
            good[kind].append(row)
        except ValueError as problem:
            problems.append(f"{where}: {problem}.")
    # These tables are not part of the plan (they have no id), so they are saved
    # here in their own transaction and not through changing().
    conn.execute("BEGIN IMMEDIATE")
    try:
        # New slot timings replace all older ones for the same campus and term.
        # Otherwise a corrected time would sit beside the wrong one.
        for campus, term in {(r["campus"], r["term"]) for r in good["slots"]}:
            conn.execute("DELETE FROM slot_times WHERE campus = ? AND term = ?", (campus, term))
        for table, rows in (("catalog_courses", good["courses"]), ("slot_times", good["slots"])):
            for row in rows:
                conn.execute(f"INSERT OR REPLACE INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})", tuple(row.values()))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return {kind: len(rows) for kind, rows in good.items()}, problems


def loaded(conn):
    """What is loaded now, one line per list."""
    return {
        "courses": all_rows(conn, "SELECT term, source, verified, COUNT(*) AS count FROM catalog_courses GROUP BY term, source, verified ORDER BY term"),
        "slots": all_rows(conn, "SELECT campus, term, source, verified, COUNT(*) AS count FROM slot_times GROUP BY campus, term, source, verified ORDER BY campus, term"),
    }


def clear(conn):
    conn.executescript("BEGIN; DELETE FROM catalog_courses; DELETE FROM slot_times; COMMIT;")


# ---------- looking things up ----------

def find_courses(conn, code, term):
    """Usually one course. More than one means the student must choose a term."""
    return all_rows(conn, "SELECT * FROM catalog_courses WHERE code = ? AND (? = '' OR term = ?)", normalize(code), term, term)


def slot_times(conn, slot, weekday, campus, term):
    """The weekly (weekday, start, end) times of one slot, or a sentence saying why we cannot tell."""
    chosen = "(? = '' OR campus = ?) AND (? = '' OR term = ?)"
    if len(all_rows(conn, f"SELECT DISTINCT campus, term FROM slot_times WHERE {chosen}", campus, campus, term, term)) > 1:
        return [], f"Slot {slot} can have different times on different campuses or terms. Choose yours above."
    rows = all_rows(conn, f"SELECT * FROM slot_times WHERE {chosen} AND slot = ? ORDER BY weekday, start_time", campus, campus, term, term, normalize(slot))
    if not rows:
        return [], f"Slot {slot} is not in your slot timings, so its time is not known."
    if weekday is not None:
        rows = [r for r in rows if r["weekday"] == weekday]
        if not rows:
            return [], f"Your slot timings do not have slot {slot} on {DAYS[weekday]}."
    if len({r["weekday"] for r in rows}) < len(rows):
        return [], f"Slot {slot} has more than one time on the same day, so type the right one."
    return [(r["weekday"], r["start_time"], r["end_time"]) for r in rows], ""


def fill_from_slots(conn, rows, campus, term):
    """Give rows that only have a slot label their day and time, when the slot timings are clear.

    A slot can meet on several days, so one row can become several. Rows that
    cannot be worked out stay incomplete and are never guessed.
    """
    result, seen = [], set()
    for row in rows:
        options = [row]
        if row["slot"] and not (row["start_time"] and row["end_time"] and row["weekday"] is not None):
            options = []
            for label in re.split(r"[^A-Z0-9]+", row["slot"].upper().strip()):      # "L1+L2" is two slots
                times, _ = slot_times(conn, label, row["weekday"], campus, term)
                filled = "time" if row["weekday"] is not None else "day"
                options += [{**row, "slot": label, "weekday": d, "start_time": s, "end_time": e, "filled": filled} for d, s, e in times] or [{**row, "slot": label}]
        for number, option in enumerate(options):
            same = (normalize(option["code"]), option["weekday"], option["start_time"], option["end_time"], option["slot"])
            if option["code"] and same in seen:
                continue                                    # the same class was read twice
            seen.add(same)
            result.append({**option, "key": option["key"] if number == 0 else ""})
    return result
