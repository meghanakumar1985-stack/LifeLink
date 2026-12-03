"""Server-side input validation helpers aligned with MySQL table constraints."""

import re
from datetime import date, datetime
from typing import Optional

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_REGEX = re.compile(r"^[0-9+\-\s]{7,20}$")
ALLOWED_GENDERS = {"Male", "Female", "Other"}
ALLOWED_URGENCIES = {"Normal", "Urgent", "Critical"}
ALLOWED_STATUSES = {"Pending", "Approved", "Fulfilled", "Rejected", "Cancelled"}


def clean_str(value: Optional[str]) -> str:
    """Trim whitespace safely."""
    return (value or "").strip()


def validate_email(email: str) -> bool:
    return bool(EMAIL_REGEX.match(email)) and len(email) <= 120


def validate_phone(phone: str) -> bool:
    return bool(PHONE_REGEX.match(phone))


def parse_int(value: Optional[str], minimum: int, maximum: int) -> Optional[int]:
    try:
        num = int(clean_str(value))
    except (TypeError, ValueError):
        return None
    if minimum <= num <= maximum:
        return num
    return None


def parse_float(value: Optional[str], minimum: float, maximum: float) -> Optional[float]:
    try:
        num = float(clean_str(value))
    except (TypeError, ValueError):
        return None
    if minimum <= num <= maximum:
        return num
    return None


def parse_iso_date(value: Optional[str]) -> Optional[date]:
    raw = clean_str(value)
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None
