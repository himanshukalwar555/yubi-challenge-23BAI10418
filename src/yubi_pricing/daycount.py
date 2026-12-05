"""Day-count fractions (ISDA 2006 Definitions, Section 4.16; ICMA Rule 251).

``year_fraction(start, end, dc)`` returns a ``Decimal`` (28 significant digits,
correctly rounded) for ``start <= end``. ``ACT/ACT ICMA`` needs the coupon period it
is measured in (:class:`IcmaPeriod`), because the denominator is the length of the
(reference) coupon period, not the calendar year.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from yubi_pricing.dates import add_months, is_last_of_february
from yubi_pricing.errors import DayCountError
from yubi_pricing.numeric import DEC, ZERO, ratio
from yubi_pricing.schema import DayCount

_MAX_QUASI_PERIODS = 1200  # 100 years of monthly periods; guards against bad input


@dataclass(frozen=True, slots=True)
class IcmaPeriod:
    """Accrual period ``[start, end]`` for ACT/ACT ICMA.

    Reference (quasi-coupon) periods lie on the schedule's grid
    ``add_months(anchor, -k*step)`` (backward generation, anchor >= end) or
    ``add_months(anchor, +k*step)`` (forward, anchor <= start). ``anchor`` defaults to
    ``end`` (backward) / ``start`` (forward). The schedule passes its own anchor: with
    month-end clamping, re-deriving the grid from each period's own end gives different
    dates (Aug-31 grid: Jun-30, May-31; but Jun-30 - 1m = May-30).
    A regular period is exactly one reference period, so its DCF is exactly ``1/f``.
    """

    start: dt.date
    end: dt.date
    frequency: int
    eom: bool = False
    backward: bool = True
    anchor: dt.date | None = None


def year_fraction(
    start: dt.date,
    end: dt.date,
    dc: DayCount,
    *,
    eom: bool = False,
    icma: IcmaPeriod | None = None,
) -> Decimal:
    """Day-count fraction between ``start`` and ``end`` (``start <= end``).

    - ACT/360: ``days / 360``.  ACT/365F: ``days / 365``.
    - 30/360 US (SIA, with end-of-February rules applied when ``eom``) and
      30E/360 (Eurobond basis): ``(360*(Y2-Y1) + 30*(M2-M1) + (D2-D1)) / 360``
      after the convention's day adjustments.
    - ACT/ACT ISDA: days in leap years / 366 + days in non-leap years / 365.
    - ACT/ACT ICMA: sum over reference periods ``[q0, q1]`` of
      ``overlap_days / (f * days(q0, q1))``.
    """
    if end < start:
        raise DayCountError(f"end {end} is before start {start}")
    if dc is DayCount.ACT_360:
        return ratio((end - start).days, 360)
    if dc is DayCount.ACT_365F:
        return ratio((end - start).days, 365)
    if dc is DayCount.THIRTY_360_US:
        return ratio(_thirty_360_us_days(start, end, eom), 360)
    if dc is DayCount.THIRTY_E_360:
        return ratio(_thirty_e_360_days(start, end), 360)
    if dc is DayCount.ACT_ACT_ISDA:
        return _act_act_isda(start, end)
    if icma is None:
        raise DayCountError("ACT/ACT ICMA needs the coupon period (IcmaPeriod)")
    return _act_act_icma(start, end, icma)


def _thirty_days(start: dt.date, end: dt.date, d1: int, d2: int) -> int:
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def _thirty_360_us_days(start: dt.date, end: dt.date, eom: bool) -> int:
    """30/360 US (SIA). Rules applied in order, each seeing earlier changes."""
    d1, d2 = start.day, end.day
    if eom and is_last_of_february(start) and is_last_of_february(end):
        d2 = 30
    if eom and is_last_of_february(start):
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if d1 == 31:
        d1 = 30
    return _thirty_days(start, end, d1, d2)


def _thirty_e_360_days(start: dt.date, end: dt.date) -> int:
    """30E/360 (ISDA 4.16(g), Eurobond basis): any 31st becomes the 30th."""
    return _thirty_days(start, end, min(start.day, 30), min(end.day, 30))


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _act_act_isda(start: dt.date, end: dt.date) -> Decimal:
    leap_days = 0
    other_days = 0
    for year in range(start.year, end.year + 1):
        lo = max(start, dt.date(year, 1, 1))
        hi = min(end, dt.date(year + 1, 1, 1)) if year < dt.MAXYEAR else end
        days = max((hi - lo).days, 0)
        if _is_leap(year):
            leap_days += days
        else:
            other_days += days
    return DEC.add(ratio(leap_days, 366), ratio(other_days, 365))


def _months(d: dt.date) -> int:
    return d.year * 12 + d.month


def _act_act_icma(start: dt.date, end: dt.date, p: IcmaPeriod) -> Decimal:
    if not p.start <= start <= end <= p.end:
        raise DayCountError(f"[{start}, {end}] is not inside ICMA period [{p.start}, {p.end}]")
    if p.frequency not in (1, 2, 3, 4, 6, 12):
        raise DayCountError(f"unsupported ICMA frequency {p.frequency}")
    step = 12 // p.frequency
    sign = -1 if p.backward else 1
    anchor = p.anchor if p.anchor is not None else (p.end if p.backward else p.start)
    if (p.backward and anchor < p.end) or (not p.backward and anchor > p.start):
        raise DayCountError(f"ICMA anchor {anchor} is on the wrong side of [{p.start}, {p.end}]")
    # skip grid periods that lie entirely beyond the accrual period (O(1), not O(n))
    gap = abs(_months(anchor) - _months(p.end if p.backward else p.start))
    k0 = max(gap // step - 1, 0)
    total = ZERO
    for k in range(k0, k0 + _MAX_QUASI_PERIODS):
        a = add_months(anchor, sign * k * step, eom=p.eom)
        b = add_months(anchor, sign * (k + 1) * step, eom=p.eom)
        q0, q1 = (b, a) if p.backward else (a, b)
        overlap = (min(end, q1) - max(start, q0)).days
        if overlap > 0:
            total = DEC.add(total, ratio(overlap, p.frequency * (q1 - q0).days))
        if (p.backward and q0 <= p.start) or (not p.backward and q1 >= p.end):
            return total
    raise DayCountError("ICMA period spans too many reference periods")
