"""S4 tests: coupon schedule generation (INVARIANTS SCH-1..SCH-5 + stub/edge table)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from itertools import pairwise

import pytest
from hypothesis import given

from factories import make_ts, term_sheets
from yubi_pricing.calendars import calendar_for
from yubi_pricing.dates import add_months, is_month_end
from yubi_pricing.daycount import year_fraction
from yubi_pricing.schedule import generate_schedule
from yubi_pricing.schema import BusinessDayConvention, DayCount, TermSheet

D = dt.date


# --- SCH-1, SCH-2, SCH-3 properties ------------------------------------------------
@given(ts=term_sheets())
def test_SCH_1_dates_strictly_increasing(ts: TermSheet) -> None:
    dates = generate_schedule(ts).dates
    assert all(a < b for a, b in pairwise(dates))
    assert dates[0] == ts.issue_date


@given(ts=term_sheets())
def test_SCH_2_last_unadjusted_date_is_maturity(ts: TermSheet) -> None:
    sched = generate_schedule(ts)
    assert sched.dates[-1] == ts.maturity_date
    assert sched.periods[-1].end == ts.maturity_date


@given(ts=term_sheets())
def test_SCH_3_pay_dates_are_business_days(ts: TermSheet) -> None:
    cal = calendar_for(ts)
    for p in generate_schedule(ts).periods:
        if ts.bdc is BusinessDayConvention.UNADJUSTED:
            assert p.pay_date == p.end
        else:
            assert cal.is_business_day(p.pay_date)


# --- SCH-4 grid property ---------------------------------------------------------
@given(ts=term_sheets(stubs=False))
def test_SCH_4_dates_on_month_grid_from_maturity(ts: TermSheet) -> None:
    step = 12 // ts.frequency
    coupon_dates = generate_schedule(ts).dates[1:]  # everything after issue
    n = len(coupon_dates)
    for k, d in enumerate(reversed(coupon_dates)):
        assert d == add_months(ts.maturity_date, -k * step, eom=ts.eom), (k, n)


# --- SCH-5 EOM ---------------------------------------------------------------------
@pytest.mark.parametrize(
    "maturity", [D(2030, 2, 28), D(2028, 2, 29), D(2030, 4, 30), D(2030, 8, 31)]
)
@pytest.mark.parametrize("freq", [1, 2, 4, 12])
def test_SCH_5_eom_rule_all_dates_month_end(maturity: dt.date, freq: int) -> None:
    ts = make_ts(issue_date=D(2020, 1, 10), maturity_date=maturity, frequency=freq, eom=True)
    assert all(is_month_end(d) for d in generate_schedule(ts).dates[1:])


# --- edge table --------------------------------------------------------------------
def test_feb29_maturity_without_eom() -> None:
    ts = make_ts(issue_date=D(2026, 2, 28), maturity_date=D(2028, 2, 29), frequency=2)
    assert generate_schedule(ts).dates == (
        D(2026, 2, 28),
        D(2026, 8, 29),
        D(2027, 2, 28),
        D(2027, 8, 29),
        D(2028, 2, 29),
    )


def test_feb29_maturity_with_eom() -> None:
    ts = make_ts(issue_date=D(2026, 2, 28), maturity_date=D(2028, 2, 29), frequency=2, eom=True)
    assert generate_schedule(ts).dates[1:] == (
        D(2026, 8, 31),
        D(2027, 2, 28),
        D(2027, 8, 31),
        D(2028, 2, 29),
    )


def test_31st_maturity_eom_off_no_drift() -> None:
    # computed from the anchor: Jul-31, Apr-30, Jan-31 (not Jan-30 after an Apr-30 step)
    ts = make_ts(issue_date=D(2029, 10, 31), maturity_date=D(2030, 10, 31), frequency=4)
    assert generate_schedule(ts).dates == (
        D(2029, 10, 31),
        D(2030, 1, 31),
        D(2030, 4, 30),
        D(2030, 7, 31),
        D(2030, 10, 31),
    )


def test_31st_maturity_eom_on() -> None:
    ts = make_ts(issue_date=D(2029, 10, 31), maturity_date=D(2030, 10, 31), frequency=4, eom=True)
    assert generate_schedule(ts).dates[1:] == (
        D(2030, 1, 31),
        D(2030, 4, 30),
        D(2030, 7, 31),
        D(2030, 10, 31),
    )


def test_short_first_stub_is_irregular_others_regular() -> None:
    ts = make_ts(issue_date=D(2020, 3, 1), maturity_date=D(2022, 1, 15))
    sched = generate_schedule(ts)
    assert sched.dates == (
        D(2020, 3, 1),
        D(2020, 7, 15),
        D(2021, 1, 15),
        D(2021, 7, 15),
        D(2022, 1, 15),
    )
    assert [p.regular for p in sched.periods] == [False, True, True, True]
    first = sched.periods[0]
    # ICMA short stub: actual days / (f * days of the notional period 2020-01-15..2020-07-15)
    expected = Decimal((D(2020, 7, 15) - D(2020, 3, 1)).days) / Decimal(
        2 * (D(2020, 7, 15) - D(2020, 1, 15)).days
    )
    assert year_fraction(first.start, first.end, DayCount.ACT_ACT_ICMA, icma=first.icma) == expected


def test_long_first_stub_via_first_coupon_date() -> None:
    ts = make_ts(
        issue_date=D(2020, 3, 1), maturity_date=D(2022, 1, 15), first_coupon_date=D(2021, 1, 15)
    )
    sched = generate_schedule(ts)
    assert sched.dates == (D(2020, 3, 1), D(2021, 1, 15), D(2021, 7, 15), D(2022, 1, 15))
    assert [p.regular for p in sched.periods] == [False, True, True]
    first = sched.periods[0]
    dcf = year_fraction(first.start, first.end, DayCount.ACT_ACT_ICMA, icma=first.icma)
    full = Decimal("0.5")  # 2020-07-15..2021-01-15 is one whole notional period
    part = Decimal((D(2020, 7, 15) - D(2020, 3, 1)).days) / Decimal(
        2 * (D(2020, 7, 15) - D(2020, 1, 15)).days
    )
    assert abs(dcf - (full + part)) < Decimal("1e-27")


def test_short_last_stub_via_penultimate_date() -> None:
    ts = make_ts(
        issue_date=D(2020, 1, 15),
        maturity_date=D(2021, 3, 1),
        penultimate_coupon_date=D(2021, 1, 15),
    )
    sched = generate_schedule(ts)
    assert sched.dates == (D(2020, 1, 15), D(2020, 7, 15), D(2021, 1, 15), D(2021, 3, 1))
    assert [p.regular for p in sched.periods] == [True, True, False]
    last = sched.periods[-1]
    # ICMA final stub: notional period runs FORWARD from 2021-01-15 to 2021-07-15
    expected = Decimal((D(2021, 3, 1) - D(2021, 1, 15)).days) / Decimal(
        2 * (D(2021, 7, 15) - D(2021, 1, 15)).days
    )
    assert year_fraction(last.start, last.end, DayCount.ACT_ACT_ICMA, icma=last.icma) == expected


def test_long_last_stub() -> None:
    ts = make_ts(
        issue_date=D(2020, 1, 15),
        maturity_date=D(2021, 9, 1),
        penultimate_coupon_date=D(2021, 1, 15),
    )
    sched = generate_schedule(ts)
    assert sched.dates[-2:] == (D(2021, 1, 15), D(2021, 9, 1))
    assert sched.periods[-1].regular is False


def test_single_period_bond() -> None:
    ts = make_ts(issue_date=D(2024, 1, 15), maturity_date=D(2024, 4, 1))
    sched = generate_schedule(ts)
    assert sched.dates == (D(2024, 1, 15), D(2024, 4, 1))
    assert len(sched.periods) == 1 and not sched.periods[0].regular


def test_pay_date_adjusted_accrual_not() -> None:
    # 2025-03-15 is a Saturday: accrual ends on the 15th, payment is Monday the 17th
    ts = make_ts(issue_date=D(2024, 9, 15), maturity_date=D(2025, 9, 15), bdc="FOLLOWING")
    p = generate_schedule(ts).periods[0]
    assert (p.end, p.pay_date) == (D(2025, 3, 15), D(2025, 3, 17))


@given(ts=term_sheets(stubs=False))
def test_regular_icma_periods_are_exactly_one_over_f(ts: TermSheet) -> None:
    one_over_f = Decimal(1) / Decimal(ts.frequency)
    for p in generate_schedule(ts).periods:
        dcf = year_fraction(p.start, p.end, DayCount.ACT_ACT_ICMA, icma=p.icma)
        if p.regular:
            assert dcf == one_over_f
        else:
            assert 0 < dcf < one_over_f  # backward generation -> only a SHORT first stub


def test_schedule_is_deterministic_and_cached_shape() -> None:
    ts = make_ts()
    assert generate_schedule(ts) == generate_schedule(ts)
    assert len(generate_schedule(ts).periods) == 20
