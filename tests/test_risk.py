"""S8 tests: risk measures (INVARIANTS RK-1..RK-4)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from hypothesis import assume, given
from hypothesis import strategies as st

from factories import make_ts, term_sheets
from yubi_pricing.errors import TermSheetError
from yubi_pricing.pricing import dirty_price, prepare
from yubi_pricing.risk import bump_risk, risk, risk_from_prepared
from yubi_pricing.schema import TermSheet
from yubi_pricing.solver import yield_defined

D = dt.date
yields = st.integers(min_value=-100, max_value=3000).map(lambda bp: Decimal(bp) / Decimal(10000))


@st.composite
def bond_and_settlement(draw: st.DrawFn) -> tuple[TermSheet, dt.date]:
    ts = draw(term_sheets())
    span = (ts.maturity_date - ts.issue_date).days
    s = ts.issue_date + dt.timedelta(days=draw(st.integers(0, span - 1)))
    try:  # SIMPLE is defined only for a single remaining flow (DESIGN section 3)
        prep = prepare(ts, s)
    except TermSheetError as exc:
        assume("simple_compounding_multiple_flows" not in exc.rules)  # skip exactly that case
        raise
    # D-004: skip only where the solver reports the yield as undefined (same predicate as
    # solver.yield_from_price / engine); that case is pinned by test_D004_* in test_solver.
    assume(yield_defined(prep))
    return ts, s


@given(case=bond_and_settlement(), y=yields)
def test_RK_1_analytic_duration_matches_central_bump(
    case: tuple[TermSheet, dt.date], y: Decimal
) -> None:
    ts, s = case
    prep = prepare(ts, s)
    r = risk_from_prepared(prep, y)
    # h = 1e-6, not 1 bp: the central difference has truncation error ~ h^2 tau^3 / 6, which
    # is ~2e-5 for a 24-year zero at 1 bp (> rel 1e-6). 28-digit Decimal keeps round-off ~1e-20.
    b = bump_risk(prep, y, h=Decimal("1e-6"))
    assert abs(r.mod_duration - b.mod_duration) <= Decimal("1e-6") * (1 + abs(r.mod_duration))
    assert abs(r.convexity - b.convexity) <= Decimal("1e-6") * (1 + abs(r.convexity))


@given(case=bond_and_settlement(), y=yields)
def test_RK_1_one_bp_bump_within_truncation_bound(
    case: tuple[TermSheet, dt.date], y: Decimal
) -> None:
    ts, s = case
    prep = prepare(ts, s)
    r = risk_from_prepared(prep, y)
    b = bump_risk(prep, y)  # market convention: +/- 1 bp
    horizon = max(prep.exponents) / prep.frequency + 1
    bound = Decimal("1e-8") * horizon**3 / Decimal("0.9") ** 4  # h^2 |P'''| / (6 P), generous
    assert abs(r.mod_duration - b.mod_duration) <= bound


@given(case=bond_and_settlement(), y=yields)
def test_RK_2_dv01_positive_and_consistent(case: tuple[TermSheet, dt.date], y: Decimal) -> None:
    ts, s = case
    r = risk(ts, s, y)
    assert r.dv01 > 0
    assert r.dv01 == r.mod_duration * r.dirty * Decimal("1e-4")


@given(case=bond_and_settlement(), y=yields)
def test_RK_3_convexity_positive(case: tuple[TermSheet, dt.date], y: Decimal) -> None:
    ts, s = case
    assert risk(ts, s, y).convexity > 0


@given(case=bond_and_settlement(), y=yields, bp=st.integers(min_value=-25, max_value=25))
def test_RK_4_second_order_taylor(case: tuple[TermSheet, dt.date], y: Decimal, bp: int) -> None:
    ts, s = case
    assume(bp != 0)
    prep = prepare(ts, s)
    r = risk_from_prepared(prep, y)
    dy = Decimal(bp) / Decimal(10000)
    actual = dirty_price(prep, y + dy) - r.dirty
    approx = -r.mod_duration * r.dirty * dy + r.convexity * r.dirty * dy * dy / 2
    # remainder is third order: |P'''| / 6 * |dy|^3 <= P * (T + 1)^3 * |dy|^3
    # (T = longest time to a flow, in years)
    horizon = max(prep.exponents) / prep.frequency + 1
    assert abs(actual - approx) <= r.dirty * horizon**3 * abs(dy) ** 3


def test_macaulay_vs_modified_periodic() -> None:
    ts = make_ts(coupon_rate="0.05", frequency=2)
    y = Decimal("0.06")
    r = risk(ts, D(2024, 3, 1), y)
    assert abs(r.mac_duration - r.mod_duration * (1 + y / 2)) < Decimal("1e-20")


def test_zero_coupon_macaulay_is_time_to_maturity() -> None:
    ts = make_ts(
        coupon_type="ZERO", coupon_rate="0", day_count="ACT/365F", compounding="CONTINUOUS"
    )
    s = D(2024, 1, 15)
    r = risk(ts, s, Decimal("0.03"))
    t = Decimal((D(2030, 1, 15) - s).days) / Decimal(365)
    assert abs(r.mac_duration - t) < Decimal("1e-20")
    assert abs(r.mod_duration - t) < Decimal("1e-20")  # continuous: Mod == Mac
    assert abs(r.convexity - t * t) < Decimal("1e-18")


def test_golden_textbook_duration() -> None:
    # 2-year 5 % semi-annual at 6 % on a coupon date: MacD = sum(t_k w_k), hand-computed below
    ts = make_ts(issue_date=D(2022, 1, 15), maturity_date=D(2026, 1, 15), coupon_rate="0.05")
    r = risk(ts, D(2024, 1, 15), Decimal("0.06"))
    v = Decimal(1) / Decimal("1.03")
    flows = [(Decimal(k) / 2, Decimal("2.5") + (100 if k == 4 else 0)) for k in range(1, 5)]
    pv = [cf * v ** (2 * t) for t, cf in flows]
    mac = sum(t * p for (t, _), p in zip(flows, pv, strict=True)) / sum(pv)
    assert abs(r.mac_duration - mac) < Decimal("1e-20")
    assert str(r.mac_duration)[:10] == "1.92723570"  # exact rational: 1.9272357043...


def test_PR_7_risk_on_maturity_is_zero() -> None:
    """D-001: the final flow is paid at t = 0, so it has no rate sensitivity."""
    ts = make_ts()
    r = risk(ts, ts.maturity_date, Decimal("0.05"))
    assert r.mac_duration == 0 and r.mod_duration == 0 and r.convexity == 0 and r.dv01 == 0
