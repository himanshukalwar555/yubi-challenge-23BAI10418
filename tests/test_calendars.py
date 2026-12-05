"""S3 tests: business-day calendars and adjustment (INVARIANTS SCH-3 + adversarial table)."""

from __future__ import annotations

import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from yubi_pricing.calendars import WEEKENDS_ONLY, HolidayCalendar, adjust, calendar_for
from yubi_pricing.errors import CalendarError
from yubi_pricing.schema import BusinessDayConvention as BDC
from yubi_pricing.schema import parse_term_sheet

SAT, SUN = dt.date(2024, 6, 29), dt.date(2024, 6, 30)
ROLLING = [BDC.FOLLOWING, BDC.MODIFIED_FOLLOWING, BDC.PRECEDING]


def test_weekends_only_calendar() -> None:
    assert not WEEKENDS_ONLY.is_business_day(SAT)
    assert not WEEKENDS_ONLY.is_business_day(SUN)
    assert WEEKENDS_ONLY.is_business_day(dt.date(2024, 7, 1))


@pytest.mark.parametrize(
    ("day", "bdc", "expected"),
    [
        (SAT, BDC.FOLLOWING, dt.date(2024, 7, 1)),
        (SAT, BDC.MODIFIED_FOLLOWING, dt.date(2024, 6, 28)),  # following = Mon 1 Jul -> back to Fri
        (SUN, BDC.PRECEDING, dt.date(2024, 6, 28)),
        (SAT, BDC.UNADJUSTED, SAT),
        (dt.date(2024, 8, 31), BDC.FOLLOWING, dt.date(2024, 9, 2)),
        (
            dt.date(2024, 8, 31),
            BDC.MODIFIED_FOLLOWING,
            dt.date(2024, 8, 30),
        ),  # month boundary -> back
        (dt.date(2024, 6, 1), BDC.PRECEDING, dt.date(2024, 5, 31)),  # PRECEDING may cross a month
        (
            dt.date(2024, 6, 15),
            BDC.MODIFIED_FOLLOWING,
            dt.date(2024, 6, 17),
        ),  # mid-month: = FOLLOWING
        (dt.date(2024, 7, 3), BDC.FOLLOWING, dt.date(2024, 7, 3)),  # business day unchanged
    ],
)
def test_adjust_weekend_each_bdc(day: dt.date, bdc: BDC, expected: dt.date) -> None:
    assert adjust(day, bdc, WEEKENDS_ONLY) == expected


def test_adjust_holiday_on_pay_date_each_bdc() -> None:
    # Mon 1 Jul and Fri 28 Jun are holidays; pay date Sat 29 Jun
    cal = HolidayCalendar(holidays=frozenset({dt.date(2024, 7, 1), dt.date(2024, 6, 28)}))
    assert adjust(SAT, BDC.FOLLOWING, cal) == dt.date(2024, 7, 2)
    assert adjust(SAT, BDC.PRECEDING, cal) == dt.date(2024, 6, 27)
    assert adjust(SAT, BDC.MODIFIED_FOLLOWING, cal) == dt.date(2024, 6, 27)
    assert adjust(SAT, BDC.UNADJUSTED, cal) == SAT


def test_calendar_from_term_sheet_duplicate_holidays() -> None:
    ts = parse_term_sheet(
        {
            "bond_id": "X",
            "issue_date": "2020-01-15",
            "maturity_date": "2030-01-15",
            "coupon_rate": "0.05",
            "frequency": 2,
            "day_count": "ACT/360",
            "holidays": ["2025-01-15", "2025-01-15", "2025-01-16"],
        }
    )
    cal = calendar_for(ts)
    assert not cal.is_business_day(dt.date(2025, 1, 15))
    assert adjust(dt.date(2025, 1, 15), BDC.FOLLOWING, cal) == dt.date(2025, 1, 17)


def test_invalid_weekend_rejected() -> None:
    with pytest.raises(CalendarError):
        HolidayCalendar(weekend=frozenset(range(7)))
    with pytest.raises(CalendarError):
        HolidayCalendar(weekend=frozenset({7}))


def test_no_business_day_found_raises() -> None:
    start = dt.date(2024, 1, 1)
    cal = HolidayCalendar(
        holidays=frozenset(start + dt.timedelta(days=i) for i in range(-400, 400))
    )
    for bdc in ROLLING:
        with pytest.raises(CalendarError):
            adjust(start, bdc, cal)


# --- SCH-3 property: adjusted dates are business days; adjustment is idempotent ----
@given(
    day=st.dates(min_value=dt.date(1990, 1, 1), max_value=dt.date(2090, 12, 31)),
    offsets=st.sets(st.integers(min_value=-10, max_value=10), max_size=12),
    bdc=st.sampled_from(ROLLING),
    weekend=st.sampled_from([frozenset({5, 6}), frozenset({4, 5}), frozenset({6}), frozenset()]),
)
def test_SCH_3_adjusted_is_business_day_and_idempotent(
    day: dt.date, offsets: set[int], bdc: BDC, weekend: frozenset[int]
) -> None:
    cal = HolidayCalendar(
        holidays=frozenset(day + dt.timedelta(days=o) for o in offsets), weekend=weekend
    )
    once = adjust(day, bdc, cal)
    assert cal.is_business_day(once)
    assert adjust(once, bdc, cal) == once
    if bdc is BDC.MODIFIED_FOLLOWING:
        # holidays span at most 21 days, so every month keeps a business day
        assert once.month == day.month
