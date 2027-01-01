"""Made-up answers for the tests, so they never need a key or the internet.

Used only when the environment variable SEMESTERLY_FIXTURE_PROVIDER is 1. The
name of the chosen picture picks the answer: "blurry.png", "unrelated.png",
"unknown.png", "slots.png", "quota.png", and anything else gets the clear
timetable. Every code and time here is invented.
"""
import json


def answer(rows, result="timetable", problems=()):
    names = ("code", "day", "start_time", "end_time", "room", "slot")
    return json.dumps({"result": result, "problems": list(problems), "rows": [dict(zip(names, row)) for row in rows]})


CLEAR = [
    ("SAMPLE201", "Monday", "09:00", "09:50", "S-101", None),
    ("SAMPLE202", "Monday", "10:00", "10:50", "S-204", None),
    ("SAMPLE203", "Tuesday", "11:00", "12:40", "Lab 3", None),
    ("SAMPLE201", "Wednesday", "09:00", "09:50", "S-101", None),
    ("SAMPLE202", "Thursday", "10:00", "10:50", "S-204", None),
    ("SAMPLE204", "Friday", "14:00", "15:40", None, None),
]

REPLIES = {
    "blurry": answer([], "unreadable", ["blurry", "cropped"]),
    "unrelated": answer([], "not_a_timetable"),
    "unknown": answer(CLEAR[:2] + [("SAMPLE999", "Friday", "16:00", "16:50", "S-110", None)]),
    "slots": answer([("SAMPLE201", None, None, None, "S-101", "SX1"), ("SAMPLE202", "Tuesday", None, None, "S-204", "SX2"),
                     ("SAMPLE203", None, None, None, None, "SX99")]),
    "clear": answer(CLEAR),
}


def reply_for(name):
    return next((text for hint, text in REPLIES.items() if hint in name.lower()), REPLIES["clear"])
