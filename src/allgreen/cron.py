"""Five-field cron for moments.

``minute hour day-of-month month day-of-week``. Sunday is 0 or 7. A ``?`` is
the same as ``*``. When both the day of the month and the day of the week are
restricted, a date matches if either one matches. Fires are at minute
resolution. Names such as ``MON`` and ``JAN`` are accepted.
"""

import datetime

from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_VALIDATION

# Long enough to reach the previous 29 February.
_HORIZON_DAYS = 366 * 8

_DOW = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


class Cron:
    """One validated expression. Star flags drive the day-of-month / weekday rule."""

    def __init__(self, minutes, hours, dom, months, dow, dom_star: bool, dow_star: bool):
        self.minutes = minutes
        self.hours = hours
        self.dom = dom
        self.months = months
        self.dow = dow
        self.dom_star = dom_star
        self.dow_star = dow_star


def normalize_cron(expression: str) -> str:
    """Return the expression with the fields trimmed. Rejects anything that is not five fields."""
    parse_cron(expression)
    parts = (expression or "").replace("?", "*").split()
    return " ".join(part.strip() for part in parts)


def parse_cron(expression: str) -> Cron:
    """Parse a five-field cron expression."""
    text = (expression or "").strip()
    if not text:
        raise CoreException(message="Cron expression is empty", reason=ERR_REASON_VALIDATION)
    parts = text.replace("?", "*").split()
    if len(parts) != 5:
        raise CoreException(
            message="Cron must be five fields: minute hour day month weekday",
            reason=ERR_REASON_VALIDATION,
        )
    try:
        minutes, _minute_star = _field(parts[0], 0, 59, None)
        hours, _hour_star = _field(parts[1], 0, 23, None)
        dom, dom_star = _field(parts[2], 1, 31, None)
        months, _month_star = _field(parts[3], 1, 12, _MONTHS)
        dow, dow_star = _field(parts[4], 0, 7, _DOW)
    except ValueError as ex:
        raise CoreException(message=str(ex), reason=ERR_REASON_VALIDATION) from None
    if 7 in dow:
        dow = set(dow)
        dow.discard(7)
        dow.add(0)
    return Cron(minutes, hours, dom, months, dow, dom_star, dow_star)


def previous_fire(expression: str, instant: datetime.datetime) -> datetime.datetime | None:
    """Latest fire at or before ``instant``, or None inside the look-back horizon."""
    parsed = parse_cron(expression)
    cursor = instant.replace(second=0, microsecond=0)
    day = cursor.date()
    for offset in range(_HORIZON_DAYS + 1):
        current = day - datetime.timedelta(days=offset)
        fires = _fires_on(parsed, current)
        if offset == 0:
            fires = [item for item in fires if item <= cursor]
        if fires:
            return fires[-1]
    return None


def next_fire(expression: str, instant: datetime.datetime) -> datetime.datetime | None:
    """Earliest fire strictly after ``instant``."""
    parsed = parse_cron(expression)
    cursor = instant.replace(second=0, microsecond=0)
    day = cursor.date()
    for offset in range(_HORIZON_DAYS + 1):
        current = day + datetime.timedelta(days=offset)
        fires = _fires_on(parsed, current)
        if offset == 0:
            fires = [item for item in fires if item > cursor]
        if fires:
            return fires[0]
    return None


def cron_fires(
        expression: str,
        start: datetime.datetime,
        end: datetime.datetime,
        limit: int = 336,
) -> list[datetime.datetime]:
    """Fires in ``[start, end)``, at most ``limit`` of them, in order."""
    if end <= start or limit <= 0:
        return []
    parsed = parse_cron(expression)
    found = []
    day = start.date()
    last = end.date()
    while day <= last and len(found) < limit:
        for fire in _fires_on(parsed, day):
            if fire < start or fire >= end:
                continue
            found.append(fire)
            if len(found) >= limit:
                break
        day += datetime.timedelta(days=1)
    return found


def _fires_on(parsed: Cron, day: datetime.date) -> list[datetime.datetime]:
    if day.month not in parsed.months:
        return []
    # Cron Sunday is 0. Python Monday is 0.
    cron_dow = (day.weekday() + 1) % 7
    dom_ok = day.day in parsed.dom
    dow_ok = cron_dow in parsed.dow
    if parsed.dom_star and parsed.dow_star:
        matched = True
    elif parsed.dom_star:
        matched = dow_ok
    elif parsed.dow_star:
        matched = dom_ok
    else:
        matched = dom_ok or dow_ok
    if not matched:
        return []
    return [
        datetime.datetime(day.year, day.month, day.day, hour, minute)
        for hour in sorted(parsed.hours)
        for minute in sorted(parsed.minutes)
    ]


def _field(text: str, low: int, high: int, names: dict | None):
    """Values the field allows, and whether the field is unrestricted (``*`` or ``?``)."""
    raw = (text or "").strip().lower()
    if raw in ("*", "?"):
        return set(range(low, high + 1)), True
    values = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            raise ValueError("Cron field is empty")
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            step = int(step_text)
            if step <= 0:
                raise ValueError("Cron step must be greater than zero")
        if part in ("*", "?"):
            start, stop = low, high
        elif "-" in part:
            left, right = part.split("-", 1)
            start = _token(left, low, high, names)
            stop = _token(right, low, high, names)
        else:
            start = stop = _token(part, low, high, names)
        if start > stop:
            raise ValueError(f"Cron range {start}-{stop} is backwards")
        if start < low or stop > high:
            raise ValueError(f"Cron value {start}-{stop} is outside {low}-{high}")
        values.update(range(start, stop + 1, step))
    if not values:
        raise ValueError("Cron field has no values")
    return values, False


def _token(text: str, low: int, high: int, names: dict | None) -> int:
    token = text.strip().lower()
    if names and token in names:
        return names[token]
    if names and len(token) >= 3 and token[:3] in names:
        return names[token[:3]]
    try:
        return int(token)
    except ValueError:
        raise ValueError(f"Cron value '{text}' is not a number") from None
