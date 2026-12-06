"""S6 tests: Decimal reference pricer (INVARIANTS PR-2..PR-7, PR-9, D-002, edge table)."""

from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from factories import make_ts, term_sheets
from yubi_pricing.cashflows import build_cashflows
from yubi_pricing.daycount import year_fraction
from yubi_pricing.engine import price_batch, run_batch
from yubi_pricing.errors import SolverError, TermSheetError
from yubi_pricing.pricing import prepare, price
from yubi_pricing.schedule import generate_schedule
from yubi_pricing.schema import CouponType, DayCount, TermSheet
from yubi_pricing.solver import yield_defined, yield_from_price

D = dt.date
TOL = Decimal("1e-12")  # INVARIANTS: Decimal path, price per 100 face
yields = st.integers(min_value=-300, max_value=3000).map(lambda bp: Decimal(bp) / Decimal(10000))


@st.composite
def bond_and_settlement(draw: st.DrawFn, stubs: bool = True) -> tuple[TermSheet, dt.date]:
    ts = draw(term_sheets(stubs=stubs))
    span = (ts.maturity_date - ts.issue_date).days
    settle = ts.issue_date + dt.timedelta(days=draw(st.integers(0, span - 1)))
    return ts, settle


# --- PR-2 monotone -------------------------------------------------------------
@given(case=bond_and_settlement(), y1=yields, y2=yields)
def test_PR_2_price_strictly_decreasing_in_yield(
    case: tuple[TermSheet, dt.date], y1: Decimal, y2: Decimal
) -> None:
    ts, s = case
    assume(y1 != y2 and ts.compounding.value != "SIMPLE")
    lo, hi = min(y1, y2), max(y1, y2)
    assert price(ts, s, lo).dirty > price(ts, s, hi).dirty


# --- PR-3 par at coupon date ---------------------------------------------------
@given(ts=term_sheets(stubs=False), pick=st.integers(min_value=0, max_value=10_000))
def test_PR_3_yield_equals_coupon_on_coupon_date_gives_par(ts: TermSheet, pick: int) -> None:
    data = ts.model_dump(mode="json") | {"day_count": "ACT/ACT ICMA", "compounding": "PERIODIC"}
    ts = TermSheet.model_validate(data)
    coupon_dates = generate_schedule(ts).dates[1:-1]
    assume(coupon_dates)
    s = coupon_dates[pick % len(coupon_dates)]
    r = price(ts, s, ts.coupon_rate)
    assert r.accrued == 0
    assert abs(r.clean - 100) < TOL


# --- PR-4, PR-5 -------------------------------------------------------------------
@given(case=bond_and_settlement(), y=yields)
def test_PR_4_clean_plus_accrued_equals_dirty_exactly(
    case: tuple[TermSheet, dt.date], y: Decimal
) -> None:
    ts, s = case
    assume(ts.compounding.value != "SIMPLE")
    r = price(ts, s, y)
    assert r.clean + r.accrued == r.dirty


@given(case=bond_and_settlement())
def test_PR_5_accrued_between_zero_and_next_coupon(case: tuple[TermSheet, dt.date]) -> None:
    ts, s = case
    assume(ts.compounding.value != "SIMPLE")
    r = price(ts, s, Decimal("0.05"))
    nxt = next(f for f in build_cashflows(ts).flows if f.period.end > s)
    assert 0 <= r.accrued <= nxt.coupon * 100 / ts.face


# --- PR-6 zero coupon closed form --------------------------------------------
@given(
    case=bond_and_settlement(stubs=False),
    y=yields,
    dc=st.sampled_from(
        [DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ISDA, DayCount.THIRTY_E_360]
    ),
)
def test_PR_6_zero_coupon_closed_form(
    case: tuple[TermSheet, dt.date], y: Decimal, dc: DayCount
) -> None:
    ts0, s = case
    data = ts0.model_dump(mode="json") | {
        "coupon_type": "ZERO",
        "coupon_rate": "0",
        "day_count": dc.value,
        "compounding": "PERIODIC",
        "amortization": [],
    }
    ts = TermSheet.model_validate(data)
    f = int(ts.frequency)
    t = year_fraction(s, ts.maturity_date, dc)
    expected = Decimal(100) / (1 + y / f) ** (f * t)
    r = price(ts, s, y)
    assert ts.coupon_type is CouponType.ZERO
    assert abs(r.dirty - expected) < TOL
    assert r.accrued == 0 and r.clean == r.dirty


# --- PR-7 settlement on maturity (D-001: priced; S > M rejected) ---------------------
@pytest.mark.parametrize(
    "dc", ["ACT/360", "ACT/365F", "30/360 US", "30E/360", "ACT/ACT ISDA", "ACT/ACT ICMA"]
)
@pytest.mark.parametrize("mode", ["PERIODIC", "ANNUAL", "CONTINUOUS", "SIMPLE"])
@pytest.mark.parametrize("y", [Decimal("-0.01"), Decimal("0.05"), Decimal(3)])
def test_PR_7_settlement_on_maturity(dc: str, mode: str, y: Decimal) -> None:
    ts = make_ts(day_count=dc, compounding=mode)
    final = build_cashflows(ts).flows[-1]
    r = price(ts, ts.maturity_date, y)
    assert abs(r.dirty - final.amount) < TOL  # dirty = final cash flow, whatever the yield
    assert abs(r.clean - 100) < TOL  # the whole last coupon has accrued
    assert abs(r.accrued + 100 - final.amount) < TOL


def test_PR_7_zero_coupon_on_maturity() -> None:
    ts = make_ts(coupon_type="ZERO", coupon_rate="0")
    r = price(ts, ts.maturity_date, Decimal("0.07"))
    assert r.dirty == 100 and r.clean == 100 and r.accrued == 0


@given(ts=term_sheets(), y=yields)
def test_PR_7_any_bond_on_maturity_prices_final_flows(ts: TermSheet, y: Decimal) -> None:
    scale = Decimal(100) / ts.face
    due = sum(cf.amount for cf in build_cashflows(ts).flows if cf.period.end == ts.maturity_date)
    r = price(ts, ts.maturity_date, y)
    assert abs(r.dirty - due * scale) < TOL
    assert r.clean + r.accrued == r.dirty
    assert all(e == 0 for e in prepare(ts, ts.maturity_date).exponents)


# --- PR-9 determinism across processes and hash seeds --------------------------
def test_PR_9_byte_identical_across_hash_seeds() -> None:
    code = (
        "import datetime as dt; from decimal import Decimal;"
        "from factories import make_ts; from yubi_pricing.pricing import price;"
        "ts = make_ts(holidays=['2025-01-15','2024-07-15','2026-07-15'],"
        " bdc='FOLLOWING', day_count='ACT/360');"
        "print(price(ts, dt.date(2024, 3, 1), Decimal('0.0437')))"
    )
    root = Path(__file__).resolve().parents[1]
    env_path = os.pathsep.join([str(root / "src"), str(root / "tests")])
    outs = {
        subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONPATH": env_path, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("0", "1", "12345")
    }
    assert len(outs) == 1 and "dirty" in next(iter(outs))


# --- golden / hand-computed --------------------------------------------------------
def test_golden_textbook_bond_on_coupon_date() -> None:
    # 5 % semi-annual, 2 years left, yield 6 %: 2.5 * sum(1.03^-k, k=1..4) + 100 * 1.03^-4
    ts = make_ts(issue_date=D(2022, 1, 15), maturity_date=D(2026, 1, 15), coupon_rate="0.05")
    v = Fraction(100, 103)
    exact = sum(Fraction(5, 2) * v**k for k in range(1, 5)) + 100 * v**4
    r = price(ts, D(2024, 1, 15), Decimal("0.06"))
    assert abs(Fraction(r.dirty) - exact) < Fraction(1, 10**18)
    assert str(r.dirty)[:12] == "98.141450798"


def test_golden_accrued_30_360_mid_period() -> None:
    ts = make_ts(issue_date=D(2020, 1, 15), coupon_rate="0.06", day_count="30/360 US")
    r = price(ts, D(2024, 3, 1), Decimal("0.06"))
    assert r.accrued == (Decimal(100) * Decimal("0.06") * Decimal(46) / Decimal(360)).quantize(
        Decimal("1e-20")
    )


def test_face_scaling_prices_per_100() -> None:
    a = price(make_ts(face="100"), D(2024, 3, 1), Decimal("0.05"))
    b = price(make_ts(face="1000000"), D(2024, 3, 1), Decimal("0.05"))
    assert a == b


# --- D-002: stub exponents ---------------------------------------------------------
def test_D002_long_first_stub_exponent() -> None:
    # issue 2020-03-01, long first coupon 2021-01-15, semi-annual. At issue the first flow is
    # L1 = 1 + 136/182 notional periods away, not 1.0.
    ts = make_ts(
        issue_date=D(2020, 3, 1), maturity_date=D(2022, 1, 15), first_coupon_date=D(2021, 1, 15)
    )
    prep = prepare(ts, D(2020, 3, 1))
    l1 = Decimal(1) + Decimal(136) / Decimal(182)  # 2020-03-01..07-15 = 136 d of the 182-d period
    assert abs(prep.exponents[0] - l1) < Decimal("1e-26")
    assert [e - prep.exponents[0] for e in prep.exponents] == [0, 1, 2]


def test_D002_short_last_stub_exponent() -> None:
    ts = make_ts(
        issue_date=D(2020, 1, 15),
        maturity_date=D(2021, 3, 1),
        penultimate_coupon_date=D(2021, 1, 15),
    )
    prep = prepare(ts, D(2020, 1, 15))
    stub = Decimal(45) / Decimal(181)  # 2021-01-15..03-01 = 45 d of forward period to 07-15 (181 d)
    assert prep.exponents[:2] == (Decimal(1), Decimal(2))
    assert abs(prep.exponents[2] - (2 + stub)) < Decimal("1e-26")


# --- compounding modes and edges --------------------------------------------------
def test_zero_coupon_continuous_and_annual() -> None:
    base = {
        "coupon_type": "ZERO",
        "coupon_rate": "0",
        "issue_date": D(2020, 1, 15),
        "day_count": "ACT/365F",
    }
    s, y = D(2021, 1, 15), Decimal("0.04")
    t = year_fraction(s, D(2030, 1, 15), DayCount.ACT_365F)
    cont = price(make_ts(**base, compounding="CONTINUOUS"), s, y)
    assert abs(cont.dirty - 100 * (-y * t).exp()) < TOL
    ann = price(make_ts(**base, compounding="ANNUAL"), s, y)
    assert abs(ann.dirty - 100 / (1 + y) ** t) < TOL


def test_simple_compounding_single_flow() -> None:
    ts = make_ts(
        issue_date=D(2023, 7, 15),
        maturity_date=D(2024, 7, 15),
        frequency=1,
        day_count="ACT/360",
        compounding="SIMPLE",
    )
    s, y = D(2024, 1, 15), Decimal("0.05")
    t = Decimal(182) / Decimal(360)
    flow = 100 + 100 * Decimal("0.05") * Decimal(366) / Decimal(360)  # ACT/360 coupon over 366 days
    assert abs(price(ts, s, y).dirty - flow / (1 + y * t)) < TOL


def test_simple_compounding_multiple_flows_rejected() -> None:
    with pytest.raises(TermSheetError) as exc:
        price(make_ts(compounding="SIMPLE"), D(2024, 3, 1), Decimal("0.05"))
    assert "simple_compounding_multiple_flows" in exc.value.rules


@pytest.mark.parametrize(
    ("settle", "rule"),
    [(D(2019, 1, 1), "settlement_before_issue"), (D(2030, 1, 16), "settlement_after_maturity")],
)
def test_settlement_out_of_range_rejected(settle: dt.date, rule: str) -> None:
    with pytest.raises(TermSheetError) as exc:
        price(make_ts(), settle, Decimal("0.05"))
    assert rule in exc.value.rules


@pytest.mark.parametrize("y", [Decimal("-2"), Decimal("-2.5")])
def test_yield_outside_domain_rejected(y: Decimal) -> None:
    with pytest.raises(TermSheetError) as exc:
        price(make_ts(frequency=2), D(2024, 3, 1), y)
    assert "yield_out_of_domain" in exc.value.rules


def test_edge_yields_finite() -> None:
    ts = make_ts()
    s = D(2024, 3, 1)
    zero = price(ts, s, Decimal(0))
    flows = sum(f.amount for f in build_cashflows(ts).flows if f.period.end > s)
    assert abs(zero.dirty - flows) < TOL  # y = 0: undiscounted sum
    assert (
        0 < price(ts, s, Decimal(5)).dirty < price(ts, s, Decimal("-0.01")).dirty
    )  # 500 % and negative


def test_settlement_on_coupon_date_and_day_after() -> None:
    ts = make_ts(day_count="ACT/ACT ICMA")
    on = price(ts, D(2024, 1, 15), Decimal("0.05"))
    after = price(ts, D(2024, 1, 16), Decimal("0.05"))
    assert on.accrued == 0
    assert after.accrued == (Decimal(5) / Decimal(2) / Decimal(182)).quantize(Decimal("1e-20"))


def test_one_coupon_left() -> None:
    ts = make_ts(day_count="ACT/ACT ICMA")
    s = D(2029, 10, 1)  # last period 2029-07-15..2030-01-15 (184 d), 106 d to go
    w = Decimal(106) / Decimal(184)
    expected = Decimal("102.5") / (Decimal("1.025") ** w)
    assert abs(price(ts, s, Decimal("0.05")).dirty - expected) < TOL


def test_zero_length_30_360_period_is_priced() -> None:
    # Hypothesis-found (AI-003): Jan-30..Jan-31 has 30/360 length 0 -> w = 0/0.
    # A valid bond, so it must price.
    ts = make_ts(
        issue_date=D(2000, 1, 30), maturity_date=D(2000, 1, 31), frequency=1, day_count="30/360 US"
    )
    r = price(ts, D(2000, 1, 30), Decimal("0.05"))
    assert r.accrued == 0 and 0 < r.dirty <= 100


def test_zero_coupon_zero_length_30_360_is_priced() -> None:
    # Audit F-04: a ZERO bond Jan-30..Jan-31 has 30/360 time 0 although S < M. It must still
    # depend on yield (actual-days fallback, as AI-003), and the yield must round-trip on both
    # the Decimal scalar path and the float64 batch path.
    ts = make_ts(
        issue_date=D(2000, 1, 30),
        maturity_date=D(2000, 1, 31),
        frequency=1,
        day_count="30/360 US",
        coupon_type="ZERO",
        coupon_rate="0",
    )
    s = D(2000, 1, 30)
    r5, r50 = price(ts, s, Decimal("0.05")), price(ts, s, Decimal("0.50"))
    assert r5.dirty > r50.dirty
    assert abs(r5.dirty - Decimal(100) / Decimal("1.05") ** (Decimal(1) / Decimal(365))) < TOL
    assert abs(yield_from_price(ts, s, r5.clean, clean=True).value - Decimal("0.05")) < Decimal(
        "1e-10"
    )
    batch = price_batch([ts, ts], [s, s], [0.05, 0.50])
    assert batch[0] > batch[1]
    res = run_batch([ts], [s], [float(r5.clean)])
    assert res.error[0] is None, res.error[0]
    assert abs(res.yield_[0] - 0.05) < 1e-9


ZERO_TIME_DATES = [
    # (issue, maturity, settlement): whole period zero under 30/360 (F-04, fallback) ...
    (D(2000, 1, 30), D(2000, 1, 31), D(2000, 1, 30)),
    # ... and only DCF(S, M) zero, the period itself is not (D-004, yield undefined)
    (D(2000, 4, 28), D(2004, 12, 31), D(2004, 12, 30)),
]


def _zero_and_fixed(issue: dt.date, maturity: dt.date) -> tuple[TermSheet, TermSheet]:
    kw = {"issue_date": issue, "maturity_date": maturity, "frequency": 1, "day_count": "30/360 US"}
    return make_ts(coupon_type="ZERO", coupon_rate="0", **kw), make_ts(coupon_rate="0", **kw)


def test_D004_zero_coupon_settling_day_before_31st_maturity_has_undefined_yield() -> None:
    # F-04 narrowed: the actual-days fallback is for a zero-length WHOLE period only (as AI-003).
    zero, _ = _zero_and_fixed(D(2000, 4, 28), D(2004, 12, 31))
    s = D(2004, 12, 30)
    assert price(zero, s, Decimal("0.01")).dirty == price(zero, s, Decimal("0.5")).dirty == 100
    assert not yield_defined(prepare(zero, s))
    with pytest.raises(SolverError, match="every cash flow is at time 0"):
        yield_from_price(zero, s, Decimal(100), clean=True)


@pytest.mark.parametrize(("issue", "maturity", "settle"), ZERO_TIME_DATES)
def test_zero_and_fixed_zero_coupon_consistent(
    issue: dt.date, maturity: dt.date, settle: dt.date
) -> None:
    # Same dates, same single cash flow of 100: a ZERO and a FIXED 0 % bond must agree.
    zero, fixed = _zero_and_fixed(issue, maturity)
    for y in (Decimal("0.01"), Decimal("0.5")):
        assert price(zero, settle, y) == price(fixed, settle, y)
    assert yield_defined(prepare(zero, settle)) == yield_defined(prepare(fixed, settle))
    batch_prices = price_batch([zero, fixed], [settle, settle], [0.01, 0.01])
    assert batch_prices[0] == batch_prices[1]
    res = run_batch([zero, fixed], [settle, settle], [99.0, 99.0])
    assert res.error[0] == res.error[1]
    assert np.array_equal(res.yield_[:1], res.yield_[1:], equal_nan=True)
