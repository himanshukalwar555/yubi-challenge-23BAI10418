"""S7 tests: yield solver (INVARIANTS PR-1, SV-1..SV-3 + edge table)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from factories import make_ts, term_sheets
from yubi_pricing.engine import run_batch
from yubi_pricing.errors import SolverError
from yubi_pricing.pricing import dirty_and_derivative, dirty_price, prepare, price
from yubi_pricing.schema import TermSheet
from yubi_pricing.solver import (
    MAX_ITERATIONS,
    solve_decreasing,
    yield_bracket,
    yield_defined,
    yield_from_price,
)

D = dt.date
yields = st.integers(min_value=-500, max_value=5000).map(lambda bp: Decimal(bp) / Decimal(10000))


@st.composite
def bond_and_settlement(draw: st.DrawFn) -> tuple[TermSheet, dt.date]:
    ts = draw(term_sheets())
    assume(ts.compounding.value != "SIMPLE")
    span = (ts.maturity_date - ts.issue_date).days
    s = ts.issue_date + dt.timedelta(days=draw(st.integers(0, span - 1)))
    # D-004: skip only where the solver itself reports the yield as undefined (the same
    # predicate yield_from_price checks); that case is pinned by test_D004_* below.
    assume(yield_defined(prepare(ts, s)))
    return ts, s


# --- PR-1 round trips ------------------------------------------------------------
@given(case=bond_and_settlement(), y=yields)
def test_PR_1_yield_of_price_round_trip(case: tuple[TermSheet, dt.date], y: Decimal) -> None:
    ts, s = case
    r = price(ts, s, y)
    res = yield_from_price(ts, s, r.clean, clean=True)
    assert abs(res.value - y) < Decimal("1e-10")
    assert abs(price(ts, s, res.value).clean - r.clean) < Decimal("1e-12")  # Decimal-path tol


@given(case=bond_and_settlement(), y=yields)
def test_PR_1_price_of_yield_round_trip_dirty(case: tuple[TermSheet, dt.date], y: Decimal) -> None:
    ts, s = case
    target = price(ts, s, y).dirty
    res = yield_from_price(ts, s, target, clean=False)
    assert abs(price(ts, s, res.value).dirty - target) < Decimal("1e-12")


# --- SV-1..SV-3 ------------------------------------------------------------------
@given(case=bond_and_settlement(), u=st.integers(min_value=1, max_value=999))
def test_SV_1_converges_anywhere_in_bracket_and_SV_3_bounded(
    case: tuple[TermSheet, dt.date], u: int
) -> None:
    ts, s = case
    prep = prepare(ts, s)
    lo, hi = yield_bracket(prep)
    y = lo + (hi - lo) * Decimal(u) / Decimal(1000)
    res = yield_from_price(ts, s, dirty_price(prep, y), clean=False)
    assert res.iterations <= MAX_ITERATIONS
    assert abs(res.value - y) < Decimal("1e-10")


def test_SV_2_price_outside_bracket_raises() -> None:
    ts, s = make_ts(), D(2024, 3, 1)
    prep = prepare(ts, s)
    lo, hi = yield_bracket(prep)
    for bad in (dirty_price(prep, lo) + 1, dirty_price(prep, hi) / 2, Decimal(0), Decimal(-5)):
        with pytest.raises(SolverError):
            yield_from_price(ts, s, bad, clean=False)


def test_SV_2_non_convergence_raises() -> None:
    # a function whose derivative lies (claims 0 slope) and a tiny iteration budget
    def f(y: Decimal) -> tuple[Decimal, Decimal]:
        return Decimal(1) - y, Decimal(0)

    with pytest.raises(SolverError):
        solve_decreasing(f, Decimal("0.3"), Decimal(-1), Decimal(1), max_iter=3)


def test_SV_3_iterations_reported_and_small_for_newton() -> None:
    ts, s = make_ts(), D(2024, 3, 1)
    res = yield_from_price(ts, s, Decimal(97), clean=True)
    assert 1 <= res.iterations <= 10  # Newton region: quadratic convergence


# --- derivative used by Newton is the true slope ----------------------------------
@given(case=bond_and_settlement(), y=yields)
def test_analytic_derivative_matches_central_difference(
    case: tuple[TermSheet, dt.date], y: Decimal
) -> None:
    ts, s = case
    prep = prepare(ts, s)
    h = Decimal("1e-8")
    _, d = dirty_and_derivative(prep, y)
    fd = (dirty_price(prep, y + h) - dirty_price(prep, y - h)) / (2 * h)
    assert abs(d - fd) <= Decimal("1e-6") * (1 + abs(d))


# --- edge table ----------------------------------------------------------------
@pytest.mark.parametrize(
    "y", [Decimal("-0.02"), Decimal(0), Decimal("1e-12"), Decimal(5), Decimal("9.5")]
)
def test_edge_yields_round_trip(y: Decimal) -> None:
    ts, s = make_ts(), D(2024, 3, 1)
    res = yield_from_price(ts, s, price(ts, s, y).clean, clean=True)
    assert abs(res.value - y) < Decimal("1e-10")


def test_very_low_and_high_prices() -> None:
    ts, s = make_ts(), D(2024, 3, 1)
    assert yield_from_price(ts, s, Decimal(5), clean=True).value > 1  # deep distress
    assert yield_from_price(ts, s, Decimal(140), clean=True).value < 0  # negative yield


def test_zero_coupon_yield() -> None:
    ts = make_ts(coupon_type="ZERO", coupon_rate="0")
    res = yield_from_price(ts, D(2024, 3, 1), Decimal(80), clean=True)
    assert abs(price(ts, D(2024, 3, 1), res.value).clean - 80) < Decimal("1e-12")


@pytest.mark.parametrize("quote", [Decimal("100"), Decimal("99"), Decimal("101")])
def test_PR_7_yield_undefined_on_maturity(quote: Decimal) -> None:
    """D-001: at S == M the price does not depend on y, so no yield is returned."""
    ts = make_ts()
    with pytest.raises(SolverError, match="maturity"):
        yield_from_price(ts, ts.maturity_date, quote, clean=True)


def test_D004_yield_undefined_when_30_360_time_to_last_flow_is_zero() -> None:
    """D-004 (audit F-21): S = Jul-30, N = M = Jul-31 under 30/360 US: DCF(S, N) = 0 while the
    period itself is not zero-length. Convention result (QuantLib 1.36 agrees): price is the
    final flow for every yield, and the yield is reported as undefined, scalar and batch."""
    ts = make_ts(
        issue_date=D(2000, 1, 5),
        maturity_date=D(2002, 7, 31),
        frequency=1,
        day_count="30/360 US",
        coupon_rate="0.05",
    )
    s = D(2002, 7, 30)
    assert price(ts, s, Decimal("0.01")).dirty == price(ts, s, Decimal("0.5")).dirty == 105
    message = "every cash flow is at time 0 from settlement 2002-07-30 under 30/360 US"
    with pytest.raises(SolverError, match=message):
        yield_from_price(ts, s, Decimal(105), clean=False)
    res = run_batch([ts], [s], [float(price(ts, s, Decimal("0.05")).clean)])
    assert res.error[0] is not None and message in res.error[0]
    assert res.error[0].startswith("SolverError")
