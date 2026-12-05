"""Business-day calendars and adjustment conventions (ISDA 2006 Section 4.12).

Holidays are *input data* (from the term sheet), never hardcoded here.
The holiday set is used only for membership tests, never iterated, so its
hash-seed-dependent order cannot leak into output.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Protocol

from yubi_pricing.errors import CalendarError
from yubi_pricing.schema import BusinessDayConvention, TermSheet

_MAX_ROLL_DAYS = 366  # a calendar with no business day within a year is invalid input
_ONE_DAY = dt.timedelta(days=1)


class Calendar(Protocol):
    def is_business_day(self, d: dt.date) -> bool: ...


@dataclass(frozen=True, slots=True)
class HolidayCalendar:
    """Weekend days (``date.weekday()``: Mon=0 .. Sun=6) plus an explicit holiday set."""

    holidays: frozenset[dt.date] = frozenset()
    weekend: frozenset[int] = frozenset({5, 6})

    def __post_init__(self) -> None:
        if not self.weekend <= frozenset(range(7)):
            raise CalendarError(f"weekend days must be in 0..6, got {sorted(self.weekend)}")
        if len(self.weekend) == 7:
            raise CalendarError("weekend cannot cover all seven days")

    def is_business_day(self, d: dt.date) -> bool:
        return d.weekday() not in self.weekend and d not in self.holidays


WEEKENDS_ONLY = HolidayCalendar()


def calendar_for(ts: TermSheet) -> HolidayCalendar:
    """Saturday/Sunday weekend plus the term sheet's holiday list."""
    return HolidayCalendar(holidays=frozenset(ts.holidays))


def _roll(d: dt.date, step: dt.timedelta, cal: Calendar) -> dt.date:
    for _ in range(_MAX_ROLL_DAYS):
        if cal.is_business_day(d):
            return d
        d += step
    raise CalendarError(f"no business day within {_MAX_ROLL_DAYS} days of {d}")


def adjust(d: dt.date, bdc: BusinessDayConvention, cal: Calendar) -> dt.date:
    """Move ``d`` to a business day.

    FOLLOWING: next business day. PRECEDING: previous business day.
    MODIFIED_FOLLOWING: next business day unless that is in a later month, then
    the previous business day. UNADJUSTED: ``d`` unchanged.
    Idempotent: adjusting an adjusted date returns it unchanged (SCH-3).
    """
    if bdc is BusinessDayConvention.UNADJUSTED:
        return d
    if bdc is BusinessDayConvention.PRECEDING:
        return _roll(d, -_ONE_DAY, cal)
    following = _roll(d, _ONE_DAY, cal)
    if bdc is BusinessDayConvention.MODIFIED_FOLLOWING and following.month != d.month:
        return _roll(d, -_ONE_DAY, cal)
    return following
