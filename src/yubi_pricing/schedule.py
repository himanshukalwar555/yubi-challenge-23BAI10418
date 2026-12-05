"""Coupon schedule generation (backward from maturity, ICMA/ISDA stub conventions).

Algorithm (all dates unadjusted; only payment dates are business-day adjusted):

1. Backward anchor ``A`` = ``penultimate_coupon_date`` if given, else maturity.
   Lower bound ``L`` = ``first_coupon_date`` if given, else issue.
2. Regular grid: ``g_k = add_months(A, -k*step, eom)`` for k = 0, 1, ... while
   ``g_k > L`` (always computed from the anchor, never step by step, so
   month-end clamping cannot drift).
3. Dates = issue, [first_coupon_date], grid ascending, [maturity if a
   penultimate date was given]. Without explicit dates the only possible stub is
   a SHORT first period; a long first / short or long last stub needs the explicit
   ``first_coupon_date`` / ``penultimate_coupon_date``.
4. Each period carries its ACT/ACT ICMA reference context: backward from the anchor
   (first stub anchored on ``first_coupon_date``), forward from the penultimate
   date for a final stub.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from itertools import pairwise

from yubi_pricing.calendars import adjust, calendar_for
from yubi_pricing.dates import add_months
from yubi_pricing.daycount import IcmaPeriod
from yubi_pricing.errors import ScheduleError
from yubi_pricing.schema import TermSheet

_MAX_PERIODS = 1200  # 100 years monthly


@dataclass(frozen=True, slots=True)
class Period:
    """Accrual period ``[start, end]`` (unadjusted) paid on ``pay_date`` (adjusted)."""

    start: dt.date
    end: dt.date
    pay_date: dt.date
    regular: bool
    icma: IcmaPeriod


@dataclass(frozen=True, slots=True)
class Schedule:
    dates: tuple[dt.date, ...]  # issue, coupon dates..., maturity (unadjusted)
    periods: tuple[Period, ...]


def _months(d: dt.date) -> int:
    return d.year * 12 + d.month


def _is_grid_pair(a: dt.date, b: dt.date, ctx: IcmaPeriod) -> bool:
    """True if ``a`` and ``b`` are consecutive points of the context's grid."""
    step = 12 // ctx.frequency
    anchor = ctx.anchor if ctx.anchor is not None else (ctx.end if ctx.backward else ctx.start)
    sign = -1 if ctx.backward else 1
    near = b if ctx.backward else a
    k, rem = divmod(abs(_months(anchor) - _months(near)), step)
    if rem:
        return False
    g0 = add_months(anchor, sign * k * step, eom=ctx.eom)
    g1 = add_months(anchor, sign * (k + 1) * step, eom=ctx.eom)
    return (g1, g0) == (a, b) if ctx.backward else (g0, g1) == (a, b)


def _backward_grid(anchor: dt.date, lower: dt.date, step: int, eom: bool) -> list[dt.date]:
    grid: list[dt.date] = []
    for k in range(_MAX_PERIODS + 1):
        d = add_months(anchor, -k * step, eom=eom)
        if d <= lower:
            grid.reverse()
            return grid
        grid.append(d)
    raise ScheduleError(f"schedule exceeds {_MAX_PERIODS} periods")


def generate_schedule(ts: TermSheet) -> Schedule:
    """Build the unadjusted coupon dates and accrual periods for ``ts``."""
    f = int(ts.frequency)
    step = 12 // f
    first, pen = ts.first_coupon_date, ts.penultimate_coupon_date
    anchor = pen if pen is not None else ts.maturity_date
    grid = _backward_grid(anchor, first if first is not None else ts.issue_date, step, ts.eom)

    dates = [ts.issue_date]
    if first is not None:
        dates.append(first)
    dates.extend(grid)
    if pen is not None:
        if dates[-1] != pen:  # pen == first leaves the grid empty
            dates.append(pen)
        dates.append(ts.maturity_date)

    cal = calendar_for(ts)
    periods: list[Period] = []
    for a, b in pairwise(dates):
        if pen is not None and a == pen:
            ctx = IcmaPeriod(a, b, f, eom=ts.eom, backward=False, anchor=pen)
        elif first is not None and b == first:
            ctx = IcmaPeriod(a, b, f, eom=ts.eom, backward=True, anchor=first)
        else:
            ctx = IcmaPeriod(a, b, f, eom=ts.eom, backward=True, anchor=anchor)
        periods.append(Period(a, b, adjust(b, ts.bdc, cal), _is_grid_pair(a, b, ctx), ctx))
    return Schedule(dates=tuple(dates), periods=tuple(periods))
