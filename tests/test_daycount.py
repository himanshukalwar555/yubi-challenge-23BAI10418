"""S2 tests: day-count fractions (INVARIANTS DC-1..DC-5) and month arithmetic."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from yubi_pricing.dates import add_months, is_month_end
from yubi_pricing.daycount import IcmaPeriod, year_fraction
from yubi_pricing.errors import DayCountError
from yubi_pricing.schema import DayCount

GOLDEN = json.loads((Path(__file__).parent / "golden" / "daycount.json").read_text("utf-8"))
NON_ICMA = [dc for dc in DayCount if dc is not DayCount.ACT_ACT_ICMA]
dates = st.dates(min_value=dt.date(1950, 1, 1), max_value=dt.date(2100, 12, 31))


def d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def icma_from(spec: dict[str, Any]) -> IcmaPeriod:
    return IcmaPeriod(
        start=d(spec["start"]),
        end=d(spec["end"]),
        frequency=spec["frequency"],
        eom=spec.get("eom", False),
        backward=spec["backward"],
    )


# --- DC-1 golden table ------------------------------------------------------------
@pytest.mark.parametrize(
    "row", GOLDEN["rows"], ids=[f"{r['dc']}:{r['start']}" for r in GOLDEN["rows"]]
)
def test_DC_1_golden_values(row: dict[str, Any]) -> None:
    icma = icma_from(row["icma"]) if "icma" in row else None
    got = year_fraction(
        d(row["start"]), d(row["end"]), DayCount(row["dc"]), eom=row.get("eom", False), icma=icma
    )
    assert abs(got - Decimal(row["expected"])) < Decimal("1e-12"), (got, row["note"])


def test_DC_1_exact_rationals() -> None:
    # 28-digit Decimal result equals the exact rational to the last digit
    got = year_fraction(dt.date(2003, 11, 1), dt.date(2004, 5, 1), DayCount.ACT_ACT_ISDA)
    exact = Fraction(61, 365) + Fraction(121, 366)
    assert abs(Fraction(got) - exact) < Fraction(1, 10**26)


# --- DC-2 -------------------------------------------------------------------------
@given(a=dates, b=dates, dc=st.sampled_from(NON_ICMA), eom=st.booleans())
def test_DC_2_zero_and_non_negative(a: dt.date, b: dt.date, dc: DayCount, eom: bool) -> None:
    lo, hi = min(a, b), max(a, b)
    assert year_fraction(lo, lo, dc, eom=eom) == 0
    assert year_fraction(lo, hi, dc, eom=eom) >= 0


def test_DC_2_reversed_dates_raise() -> None:
    with pytest.raises(DayCountError):
        year_fraction(dt.date(2024, 2, 1), dt.date(2024, 1, 1), DayCount.ACT_360)


# --- DC-3 additivity --------------------------------------------------------------
@given(
    x=dates,
    y=dates,
    z=dates,
    dc=st.sampled_from([DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ISDA]),
)
def test_DC_3_additivity(x: dt.date, y: dt.date, z: dt.date, dc: DayCount) -> None:
    a, b, c = sorted((x, y, z))
    total = year_fraction(a, b, dc) + year_fraction(b, c, dc)
    whole = year_fraction(a, c, dc)
    # each term is rounded to 28 significant digits -> relative error ~1e-27 per term
    # (INVARIANTS Decimal tolerance is 1e-12; this is far tighter)
    assert abs(total - whole) <= Decimal("1e-26") * (1 + whole)


# --- DC-4 30/360 US vs 30E/360 ----------------------------------------------------
CASES_30 = [
    # (start, end, eom, US days, 30E days, why)
    ("2024-01-31", "2024-03-31", False, 60, 60, "both: D1 31->30, D2 31->30 (D1>=30)"),
    ("2024-01-15", "2024-03-31", False, 76, 75, "US keeps D2=31 when D1<30; 30E always caps"),
    ("2024-02-29", "2024-08-31", True, 180, 181, "US EOM: last-of-Feb D1 -> 30"),
    ("2023-02-28", "2023-08-28", False, 180, 180, "non-EOM: no Feb rule"),
    ("2023-02-28", "2023-08-28", True, 178, 180, "US EOM: D1=Feb-28 (last of Feb, non-leap) -> 30"),
    ("2023-02-28", "2024-02-29", True, 360, 361, "US EOM: both last of Feb -> D2=30, D1=30"),
    ("2024-02-28", "2024-02-29", True, 1, 1, "Feb-28 in a leap year is NOT last of Feb"),
]


@pytest.mark.parametrize(
    ("start", "end", "eom", "us", "e30", "why"), CASES_30, ids=[c[5] for c in CASES_30]
)
def test_DC_4_thirty_360_us_vs_30e(
    start: str, end: str, eom: bool, us: int, e30: int, why: str
) -> None:
    got_us = year_fraction(d(start), d(end), DayCount.THIRTY_360_US, eom=eom)
    got_e = year_fraction(d(start), d(end), DayCount.THIRTY_E_360, eom=eom)
    assert got_us == Decimal(us) / Decimal(360), why
    assert got_e == Decimal(e30) / Decimal(360), why


# --- DC-5 ICMA regular period = 1/f exactly -------------------------------------
@given(anchor=dates, f=st.sampled_from([1, 2, 4, 12]), eom=st.booleans(), backward=st.booleans())
def test_DC_5_icma_regular_period_is_one_over_f(
    anchor: dt.date, f: int, eom: bool, backward: bool
) -> None:
    # A regular period is one step from its anchor: backward schedules anchor on the period
    # end, forward ones on the start. (Jan-31 + 1m = Feb-29 but Feb-29 - 1m = Jan-29, so a
    # period built from one anchor is NOT regular when measured from the other.)
    step = 12 // f
    if backward:
        start, end = add_months(anchor, -step, eom=eom), anchor
    else:
        start, end = anchor, add_months(anchor, step, eom=eom)
    period = IcmaPeriod(start=start, end=end, frequency=f, eom=eom, backward=backward)
    assert year_fraction(start, end, DayCount.ACT_ACT_ICMA, icma=period) == Decimal(1) / Decimal(f)


def test_DC_5_icma_partial_period_and_additivity() -> None:
    p = IcmaPeriod(start=dt.date(2024, 1, 15), end=dt.date(2024, 7, 15), frequency=2)
    mid = dt.date(2024, 3, 1)
    a = year_fraction(p.start, mid, DayCount.ACT_ACT_ICMA, icma=p)
    b = year_fraction(mid, p.end, DayCount.ACT_ACT_ICMA, icma=p)
    assert a == Decimal(46) / Decimal(2 * 182)
    assert abs(a + b - Decimal("0.5")) < Decimal("1e-27")


def test_icma_without_context_raises() -> None:
    with pytest.raises(DayCountError):
        year_fraction(dt.date(2024, 1, 1), dt.date(2024, 2, 1), DayCount.ACT_ACT_ICMA)


def test_icma_dates_outside_period_raise() -> None:
    p = IcmaPeriod(start=dt.date(2024, 1, 15), end=dt.date(2024, 7, 15), frequency=2)
    with pytest.raises(DayCountError):
        year_fraction(dt.date(2024, 1, 1), dt.date(2024, 3, 1), DayCount.ACT_ACT_ICMA, icma=p)


# --- month arithmetic (used by ICMA reference periods and schedules) --------------
def test_add_months_clamps_and_eom() -> None:
    assert add_months(dt.date(2024, 1, 31), 1) == dt.date(2024, 2, 29)
    assert add_months(dt.date(2023, 1, 31), 1) == dt.date(2023, 2, 28)
    assert add_months(dt.date(2024, 2, 29), 12) == dt.date(2025, 2, 28)
    assert add_months(dt.date(2024, 2, 29), 1) == dt.date(2024, 3, 29)
    assert add_months(dt.date(2024, 2, 29), 1, eom=True) == dt.date(2024, 3, 31)
    assert add_months(dt.date(2024, 3, 31), -1) == dt.date(2024, 2, 29)
    assert add_months(dt.date(2024, 4, 30), -2, eom=True) == dt.date(2024, 2, 29)
    assert is_month_end(dt.date(2023, 2, 28)) and not is_month_end(dt.date(2024, 2, 28))


@given(start=dates, n=st.integers(min_value=-600, max_value=600))
def test_add_months_round_trip_on_day_le_28(start: dt.date, n: int) -> None:
    s = start.replace(day=min(start.day, 28))
    assert add_months(add_months(s, n), -n) == s


def test_DC_5_icma_uses_schedule_anchor_not_period_end() -> None:
    # Monthly grid anchored on Aug-31 (no EOM): ..., May-31, Jun-30, Jul-31, Aug-31.
    # [May-31, Jun-30] is a regular grid period -> exactly 1/12, but only when the reference
    # periods come from the anchor (Jun-30 - 1 month = May-30 would make it irregular).
    anchor = dt.date(2024, 8, 31)
    p = IcmaPeriod(
        start=dt.date(2024, 5, 31), end=dt.date(2024, 6, 30), frequency=12, anchor=anchor
    )
    assert year_fraction(p.start, p.end, DayCount.ACT_ACT_ICMA, icma=p) == Decimal(1) / Decimal(12)
    naive = IcmaPeriod(start=p.start, end=p.end, frequency=12)
    assert year_fraction(p.start, p.end, DayCount.ACT_ACT_ICMA, icma=naive) != Decimal(1) / Decimal(
        12
    )


def test_icma_anchor_on_wrong_side_raises() -> None:
    p = IcmaPeriod(
        start=dt.date(2024, 1, 15),
        end=dt.date(2024, 7, 15),
        frequency=2,
        anchor=dt.date(2024, 3, 15),
    )
    with pytest.raises(DayCountError):
        year_fraction(p.start, p.end, DayCount.ACT_ACT_ICMA, icma=p)
