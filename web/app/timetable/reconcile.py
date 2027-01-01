"""Compare the reviewed timetable with the calendar, then save it.

describe()  adds what the review screen shows beside each row
compare()   works out what would change, without changing anything
apply()     saves it, inside one undoable change
"""
import hashlib
import json
import uuid
from datetime import time

from .. import clock
from ..db import all_rows, one_row
from ..removal import delete_repeating
from ..routes.subjects import next_color
from .catalog import DAYS, clean_time, find_courses, normalize, slot_times
from .components import slot_component, subject_name

CLASS_FIELDS = ("weekday", "start_time", "end_time", "room", "slot")


def overlaps(a, b):
    return a["weekday"] == b["weekday"] and a["start_time"] < b["end_time"] and b["start_time"] < a["end_time"]


def own_subjects(conn):
    # Sample subjects are left out: removing the sample would remove real classes too.
    return all_rows(conn, "SELECT * FROM subjects WHERE source != 'sample' ORDER BY created_at")


def find_subject(subjects, row):
    """Use the code within a component. Fall back to the name if a code is missing."""
    subjects = [s for s in subjects if s["component"] == row["component"]]
    code, name = row["code"], subject_name(row["name"], row["component"])
    code, name = normalize(code), name.casefold()
    for s in subjects:
        if code and normalize(s["code"]) == code:
            return s
    for s in subjects:
        if name and s["name"].casefold() == name and not (code and s["code"]):
            return s
    return None


# ---------- step 1: what to show beside each row ----------

def row_errors(row):
    """What must be fixed before saving, as {field: sentence}."""
    from_picture = row["source"] == "import"
    errors = {}
    if not normalize(row["code"]) and not row["name"]:
        errors["code"] = "The course code could not be read. Type it." if from_picture else "Type a course code or a name."
    if row["weekday"] is None:
        errors["weekday"] = "The day could not be read. Choose it." if from_picture else "Choose a day."
    for field, word in (("start_time", "start"), ("end_time", "end")):
        if not row[field]:
            errors[field] = f"The {word} time could not be read. Type it." if from_picture else f"Type the {word} time."
    if row["start_time"] and row["end_time"] and row["end_time"] <= row["start_time"]:
        errors["end_time"] = "Must be after the start time."
    return errors


def say_time(text):
    return time.fromisoformat(text).strftime("%I:%M %p").lstrip("0").lower()


def row_warnings(conn, row, rows, matches, campus, term):
    """Things worth checking that do not stop the student from saving."""
    warnings = []
    if len(matches) > 1:
        warnings.append("This code is in your course list for more than one term. Choose your term above.")
    if row["slot"] and (row["weekday"] is None or not row["start_time"] or not row["end_time"]):
        _, reason = slot_times(conn, row["slot"], row["weekday"], campus, term)
        warnings += [reason] if reason else []
    elif row["filled"]:
        found = one_row(conn, """SELECT source, verified FROM slot_times WHERE slot = ? AND weekday = ? AND start_time = ? AND end_time = ?
                                 AND (? = '' OR campus = ?) AND (? = '' OR term = ?) ORDER BY verified""",
                        normalize(row["slot"]), row["weekday"], row["start_time"], row["end_time"], campus, campus, term, term)
        if found:
            warnings.append(f"Time taken from slot {row['slot']} in: {found['source']}{'' if found['verified'] else ' (not verified)'}.")
    if row["include"] and not row["errors"]:
        for other in rows:
            if other is not row and other["include"] and not other["errors"] and overlaps(row, other):
                warnings.append(f"Overlaps {other['code'] or other['name']} on {DAYS[other['weekday']]} at {say_time(other['start_time'])}. Check which is right.")
    return warnings


def describe(conn, rows, campus, term):
    """Tidy each row and add its course match, errors and warnings."""
    subjects = own_subjects(conn)
    no_list = not one_row(conn, "SELECT 1 FROM catalog_courses LIMIT 1")
    matched = []
    for row in rows:
        row["code"] = row["code"].upper()
        row["component"] = row.get("component") or slot_component(row["slot"])
        row["start_time"], row["end_time"] = clean_time(row["start_time"]), clean_time(row["end_time"])
        matches = find_courses(conn, row["code"], term) if normalize(row["code"]) else []
        course = matches[0] if len(matches) == 1 else None
        subject = find_subject(subjects, row)
        if not row["name"] and subject:
            base = subject["name"].removesuffix(" (Lab)") if row["component"] == "lab" else subject["name"]
            if base != subject["code"]:
                row["name"] = base
        if not row["name"] and course:
            row["name"] = course["name"]
        row["course"] = course
        # Unknown codes start unticked in the review. A code that could not be read has its own message.
        row["known"] = bool(course or subject or no_list or not normalize(row["code"]))
        row["errors"] = row_errors(row)
        matched.append(matches)
    for row, matches in zip(rows, matched):
        row["warnings"] = row_warnings(conn, row, rows, matches, campus, term)
    return rows


# ---------- step 2: what would change ----------

def likeness(old, new):
    """How likely it is that two different times are the same weekly class. 0 means they are not."""
    if overlaps(old, new):
        return 4
    if old["source"] == "import" and old["weekday"] == new["weekday"] and old["slot"] and old["slot"] == new["slot"]:
        return 3
    if old["source"] == "import" and old["edited"]:         # the student moved it, so it can be anywhere in the week
        return 2 if old["start_time"] == new["start_time"] else 1
    return 0


def catalog_fields(row):
    """Remember which list confirmed the code. Only an unchanged, verified name counts as verified."""
    course = row["course"]
    if not course:
        return {"catalog_source": "", "catalog_term": "", "verified": 0}
    return {"catalog_source": course["source"], "catalog_term": course["term"], "verified": int(bool(course["verified"]) and row["name"] == course["name"])}


def compare(conn, rows, start_date, end_date):
    """Match reviewed rows to the calendar. Uses rows from describe() that have no errors."""
    subjects = own_subjects(conn)
    # Classes that ended before this timetable starts belong to an older term.
    classes = all_rows(conn, """
        SELECT m.*, s.code, s.name, s.component FROM class_meetings m JOIN subjects s ON s.id = m.subject_id
        WHERE s.source != 'sample' AND (m.end_date IS NULL OR m.end_date >= ?) AND m.start_date <= ?
        ORDER BY m.weekday, m.start_time""", start_date, end_date or "9999")
    left = {c["id"]: c for c in classes}
    diff = {"new_subjects": [], "subject_changes": [], "new": [], "changed": [], "missing": [], "unchanged": []}
    waiting, seen = [], set()

    def show(c):
        return {k: c[k] for k in ("subject_id", "code", "name", "component", "source", "edited", *CLASS_FIELDS)}

    def changed(old, new):
        mine = bool(old["edited"]) or old["source"] == "manual"
        diff["changed"].append({"id": old["id"], "before": show(old), "after": show(new), "yours": mine,
                                "choice": "keep" if mine else "replace", "can_keep_both": not overlaps(old, new)})

    for row in rows:
        subject = find_subject(subjects, row)
        name = subject_name(row["name"] or row["code"], row["component"])
        if not row["include"]:
            if not subject or row["errors"]:
                continue
        elif not subject:
            subject = {"id": f"new-{len(diff['new_subjects']) + 1}", "code": row["code"], "name": name,
                       "component": row["component"], **catalog_fields(row)}
            subjects.append(subject)
            diff["new_subjects"].append(subject)
        else:
            # A subject can get a better name, or the code it was missing. Without
            # the code, the next import would not recognise it and add it again.
            better = {"name": subject["name"] if not row["name"] or row["name"] == row["code"] else name, "code": subject["code"] or row["code"]}
            before = {"name": subject["name"], "code": subject["code"]}
            if better != before:
                subject.update({**better, **catalog_fields(row)})
                if not subject["id"].startswith("new-"):
                    diff["subject_changes"].append({"id": subject["id"], "before": before, **better, **catalog_fields(row)})
        new = {**row, "subject_id": subject["id"], "name": subject["name"], "edited": int(row["edited"])}
        key = (subject["id"], row["weekday"], row["start_time"], row["end_time"])
        if key in seen:
            continue
        seen.add(key)
        same = next((c for c in left.values() if (c["subject_id"], c["weekday"], c["start_time"], c["end_time"]) == key), None)
        if not same:
            waiting.append(new)
            continue
        del left[same["id"]]
        if row["include"] and row["room"] and row["room"].casefold() != same["room"].casefold():
            changed(same, new)
        elif row["include"]:
            diff["unchanged"].append(show(same))

    # Pair what is left, most alike first. Rows without a partner are new classes.
    pairs = sorted(((likeness(c, new), n, c["id"]) for n, new in enumerate(waiting) for c in left.values() if c["subject_id"] == new["subject_id"]), key=lambda p: -p[0])
    paired = set()
    for score, n, class_id in pairs:
        if score and n not in paired and class_id in left:
            paired.add(n)
            old = left.pop(class_id)
            if waiting[n]["include"]:
                changed(old, waiting[n])
    diff["new"] = [show(new) for n, new in enumerate(waiting) if n not in paired and new["include"]]

    # Only a picture shows a whole timetable, so typed rows never count as "missing the rest".
    if any(row["source"] == "import" for row in rows):
        diff["missing"] = [{"id": c["id"], **show(c)} for c in left.values() if c["source"] == "import"]
    return diff


def fingerprint(diff, start_date, end_date):
    """Changes whenever the preview would look different, so nobody confirms an outdated one."""
    return hashlib.sha256(json.dumps([diff, start_date, end_date], sort_keys=True).encode()).hexdigest()[:16]


# ---------- step 3: save ----------

def apply(change, diff, choices, remove, start_date, end_date):
    """Save the preview. Returns how much was saved, for the message."""
    ids, counts = {}, {"subjects": 0, "classes": 0, "changed": 0, "removed": 0}
    for s in diff["new_subjects"]:
        ids[s["id"]] = uuid.uuid4().hex
        change.insert("subjects", {**s, "id": ids[s["id"]], "color": next_color(change.conn), "source": "import", "created_at": clock.stamp()})
        counts["subjects"] += 1
    for s in diff["subject_changes"]:
        change.update("subjects", s["id"], {k: s[k] for k in ("name", "code", "catalog_source", "catalog_term", "verified")})

    def add(c):
        change.insert("class_meetings", {"id": uuid.uuid4().hex, "subject_id": ids.get(c["subject_id"], c["subject_id"]), **{k: c[k] for k in CLASS_FIELDS},
                                         "start_date": start_date, "end_date": end_date, "source": c["source"], "edited": c["edited"]})
        counts["classes"] += 1

    for c in diff["new"]:
        add(c)
    for item in diff["changed"]:
        choice, new = choices.get(item["id"], item["choice"]), item["after"]
        if choice == "both":
            add(new)
        if choice == "replace":
            fields = {k: new[k] for k in CLASS_FIELDS} | {"source": new["source"], "edited": new["edited"]}
            fields["room"] = new["room"] or item["before"]["room"]       # a room missing from the picture is not a change
            change.update("class_meetings", item["id"], fields)
            if new["weekday"] != item["before"]["weekday"]:              # one-week changes were tied to the old day
                for row in all_rows(change.conn, "SELECT id FROM occurrence_exceptions WHERE owner_type = 'class' AND owner_id = ?", item["id"]):
                    change.delete("occurrence_exceptions", row["id"])
            counts["changed"] += 1
    for class_id in remove:
        delete_repeating(change, "class", "class_meetings", class_id)
        counts["removed"] += 1
    return counts
