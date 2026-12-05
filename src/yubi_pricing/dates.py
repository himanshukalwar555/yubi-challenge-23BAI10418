"""Pure calendar-month arithmetic shared by day counts and schedule generation."""

from __future__ import annotations

import calendar
import datetime as dt

from yubi_pricing.errors import ScheduleError


def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def is_month_end(d: dt.date) -> bool:
    return d.day == days_in_month(d.year, d.month)


def is_last_of_february(d: dt.date) -> bool:
    return d.month == 2 and is_month_end(d)


def add_months(d: dt.date, months: int, *, eom: bool = False) -> dt.date:
    """Shift ``d`` by whole months, clamping the day to the target month's length.

    With ``eom=True`` and ``d`` a month-end, the result is the target month's end
    (end-of-month rule). Always compute from a fixed anchor (``add_months(anchor, k*step)``),
    never by repeated single steps, or clamping drifts (31 -> 30 -> 30 ...).
    """
    index = d.year * 12 + (d.month - 1) + months
    year, month0 = divmod(index, 12)
    if not dt.MINYEAR <= year <= dt.MAXYEAR:
        raise ScheduleError(f"date out of range: {d} + {months} months")
    last = days_in_month(year, month0 + 1)
    day = last if eom and is_month_end(d) else min(d.day, last)
    return dt.date(year, month0 + 1, day)
