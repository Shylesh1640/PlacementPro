"""Request validation helpers."""
import json
import math
import re
import time

from flask import request


_hits: dict[str, list[float]] = {}


def rate_limit(key: str, limit: int, seconds: int, message="Too many attempts. Please try again later."):
    """Allow `limit` calls per `seconds` for `key` (in memory: enough for one server process)."""
    now = time.time()
    recent = [t for t in _hits.get(key, []) if now - t < seconds]
    if len(recent) >= limit:
        _hits[key] = recent
        raise ApiError(message, 429)
    _hits[key] = recent + [now]


class ApiError(Exception):
    def __init__(self, message, status=400, code=None):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


def body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Invalid request body.")
    return data


FIELD_NAMES = {"cgpa": "CGPA", "tenth_pct": "10th percentage", "twelfth_pct": "12th percentage",
               "register_no": "Register number", "confirm_password": "Confirm Password"}


def nice(key: str) -> str:
    return FIELD_NAMES.get(key) or key.replace("_", " ").capitalize()


def require(data, key, max_len=500, strip=True) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ApiError(f"{nice(key)} is required.")
    value = value.strip() if strip else value
    if len(value) > max_len:
        raise ApiError(f"{nice(key)} is too long.")
    return value


def number(data, key, lo, hi, integer=False, default=None):
    value = data.get(key, default)
    label = nice(key)
    if value is None or value == "":
        if default is None:
            raise ApiError(f"{label} is required.")
        value = default
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ApiError(f"{label} must be a number.")
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ApiError(f"{label} must be between {lo} and {hi}.")
    if integer:
        if value != int(value):
            raise ApiError(f"{label} must be a whole number.")
        return int(value)
    return value


def valid_email(email):
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ApiError("Enter a valid email address.")


def string_list(value, max_items=40, max_len=60) -> list[str]:
    """Clean, de-duplicate (case-insensitive) a list of short strings."""
    if not isinstance(value, list):
        raise ApiError("Expected a list.")
    out, seen = [], set()
    for item in value:
        text = str(item).strip()[:max_len]
        if text and text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
    return out[:max_items]


def loads(row: dict, *keys) -> dict:
    """Decode JSON columns in place."""
    for key in keys:
        if row is not None and isinstance(row.get(key), str):
            row[key] = json.loads(row[key])
    return row
