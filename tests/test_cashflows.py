"""S5 tests: cash flows (INVARIANTS CF-1..CF-3 + amortizing/zero edge cases)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from factories import make_ts, term_sheets
from yubi_pricing.cashflows import build_cashflows
from yubi_pricing.daycount import year_fraction
from yubi_pricing.errors import ScheduleError
from yubi_pricing.numeric import DEC
from yubi_pricing.schedule import generate_schedule
from yubi_pricing.schema import CouponType, DayCount, TermSheet

D = dt.date


@st.composite
def amortizing_sheets(draw: st.DrawFn) -> TermSheet:
    """Random bond, then random principal repayments on some of its coupon dates."""
    base = draw(term_sheets())
    coupon_dates = generate_schedule(base).dates[1:-1]
    chosen = (
        sorted(draw(st.sets(st.sampled_from(coupon_dates), max_size=8))) if coupon_dates else []
    )
    face = base.face
    amort = []
    left = face
    for d in chosen:
        amount = DEC.multiply(left, Decimal(draw(st.integers(1, 60))) / Decimal(100))
        if amount <= 0 or left - amount <= 0:
            break
        amort.append({"date": d.isoformat(), "amount": str(amount)})
        left -= amount
    data = base.model_dump(mode="json")
    data["amortization"] = amort
    return TermSheet.model_validate(data)


@given(ts=amortizing_sheets())
def test_CF_1_principal_sums_to_face(ts: TermSheet) -> None:
    flows = build_cashflows(ts).flows
    assert sum((f.principal for f in flows), Decimal(0)) == ts.face


@given(ts=amortizing_sheets())
def test_CF_2_outstanding_never_negative(ts: TermSheet) -> None:
    for f in build_cashflows(ts).flows:
        assert f.outstanding > 0
        assert 0 <= f.principal <= f.outstanding


@given(ts=amortizing_sheets())
def test_CF_3_coupon_is_outstanding_rate_dcf(ts: TermSheet) -> None:
    for f in build_cashflows(ts).flows:
        p = f.period
        dcf = year_fraction(p.start, p.end, ts.day_count, eom=ts.eom, icma=p.icma)
        assert f.dcf == dcf
        assert f.coupon == DEC.multiply(DEC.multiply(f.outstanding, ts.coupon_rate), dcf)
        assert f.amount == f.coupon + f.principal


def test_plain_bullet_regular_coupons() -> None:
    ts = make_ts(coupon_rate="0.05", frequency=2, day_count="30/360 US")
    flows = build_cashflows(ts).flows
    assert len(flows) == 20
    assert all(f.coupon == Decimal("2.5") for f in flows)
    assert [f.principal for f in flows] == [Decimal(0)] * 19 + [Decimal(100)]
    assert flows[-1].amount == Decimal("102.5")


def test_amortizing_with_balloon() -> None:
    ts = make_ts(
        issue_date=D(2020, 1, 15),
        maturity_date=D(2023, 1, 15),
        frequency=1,
        day_count="30/360 US",
        coupon_rate="0.04",
        face="1000",
        amortization=[
            {"date": "2021-01-15", "amount": "250"},
            {"date": "2022-01-15", "amount": "250"},
        ],
    )
    flows = build_cashflows(ts).flows
    assert [f.outstanding for f in flows] == [Decimal(1000), Decimal(750), Decimal(500)]
    assert [f.principal for f in flows] == [
        Decimal(250),
        Decimal(250),
        Decimal(500),
    ]  # 500 = balloon
    assert [f.coupon for f in flows] == [Decimal(40), Decimal(30), Decimal(20)]


def test_amortization_not_on_coupon_date_raises() -> None:
    ts = make_ts(amortization=[{"date": "2021-03-01", "amount": "10"}])
    with pytest.raises(ScheduleError):
        build_cashflows(ts)


@pytest.mark.parametrize("maturity", [D(2020, 6, 30), D(2025, 6, 30)])  # < 1y and > 1y
def test_zero_coupon_single_flow(maturity: dt.date) -> None:
    ts = make_ts(
        issue_date=D(2020, 1, 15),
        maturity_date=maturity,
        coupon_type="ZERO",
        coupon_rate="0",
        face="500",
    )
    cfs = build_cashflows(ts)
    assert ts.coupon_type is CouponType.ZERO
    assert len(cfs.flows) == 1
    (f,) = cfs.flows
    assert (f.coupon, f.principal, f.amount, f.period.end) == (
        Decimal(0),
        Decimal(500),
        Decimal(500),
        maturity,
    )


def test_zero_rate_fixed_bond_has_zero_coupons() -> None:
    flows = build_cashflows(make_ts(coupon_rate="0")).flows
    assert all(f.coupon == 0 for f in flows)


def test_icma_regular_coupon_is_rate_over_f() -> None:
    ts = make_ts(
        day_count=DayCount.ACT_ACT_ICMA.value,
        frequency=4,
        coupon_rate="0.06",
        maturity_date=D(2021, 1, 15),
    )
    flows = build_cashflows(ts).flows
    assert all(f.coupon == Decimal("1.5") for f in flows)
