"""Keep theory and practical work distinct without altering official course codes."""
import re
import uuid

from ..db import all_rows


def slot_component(slot):
    return "lab" if re.fullmatch(r"L\d+(?:[ +/,]+L\d+)*", slot.strip(), re.I) else "theory"


def subject_name(name, component):
    if component == "lab" and name and not re.search(r"\b(?:lab|laboratory)\)?$", name, re.I):
        return f"{name} (Lab)"
    return name


def split_legacy_labs(change):
    """Upgrade existing imports once. Retain meeting IDs, exceptions and dates."""
    from ..routes.subjects import next_color

    conn = change.conn
    for subject in all_rows(conn, "SELECT * FROM subjects WHERE source = 'import' AND component = 'theory'"):
        meetings = all_rows(conn, "SELECT id, slot, source FROM class_meetings WHERE subject_id = ?", subject["id"])
        labs = [m for m in meetings if m["source"] == "import" and slot_component(m["slot"]) == "lab"]
        if not labs:
            continue
        fields = {"component": "lab", "name": subject_name(subject["name"], "lab")}
        if len(labs) == len(meetings):
            change.update("subjects", subject["id"], fields)
            continue
        lab_id = uuid.uuid4().hex
        change.insert("subjects", {**subject, **fields, "id": lab_id, "color": next_color(conn)})
        for meeting in labs:
            change.update("class_meetings", meeting["id"], {"subject_id": lab_id})
