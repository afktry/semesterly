"""Checks shared by every form. The browser checks too, but the server decides."""
import re
from datetime import date, time
from typing import Annotated
from urllib.parse import urlparse

from fastapi import HTTPException
from pydantic import AfterValidator, StringConstraints


def _date(text):
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError
        day = date.fromisoformat(text)
    except ValueError:
        raise ValueError("Enter a real date.")
    if not 2000 <= day.year <= 2100:
        raise ValueError("Check the year.")
    return text


def _time(text):
    try:
        if not re.fullmatch(r"\d{2}:\d{2}", text):
            raise ValueError
        time.fromisoformat(text)
    except ValueError:
        raise ValueError("Enter a time, for example 17:00.")
    return text


def _link(text):
    if text and (urlparse(text).scheme not in ("http", "https") or not urlparse(text).netloc):
        raise ValueError("Use a full web link that starts with https://")
    return text


DateText = Annotated[str, AfterValidator(_date)]
TimeText = Annotated[str, AfterValidator(_time)]
Link = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000), AfterValidator(_link)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
LongText = Annotated[str, StringConstraints(max_length=20000)]
NewId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{8,64}$")]


def fail(status, message, **more):
    """Stop the request with a message the interface can show as it is."""
    raise HTTPException(status, {"error": message, **more})


def check_order(start, end):
    if end <= start:
        fail(422, "The end time must be after the start time.", fields={"end_time": "Must be after the start time."})
