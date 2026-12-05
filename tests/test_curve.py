"""S9 tests: zero curve, discount factors, price-from-curve, z-spread (INVARIANTS CV-1..CV-3)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from itertools import pairwise

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from factories import make_ts
from yubi_pricing.curve import Interpolation, ZeroCurve, load_curve_csv, price_from_curve, z_spread
from yubi_pricing.errors import CurveError, SolverError
from yubi_pricing.numeric import DEC

D = dt.date
INTERPS = list(Interpolation)


@st.composite
def curves(draw: st.DrawFn) -> ZeroCurve:
    """Curves built from positive forward rates (so r(t)*t increases between knots)."""
    n = draw(st.integers(min_value=1, max_value=12))
    gaps = draw(st.lists(st.integers(1, 120), min_size=n, max_size=n))  # months between knots
    fwds = draw(st.lists(st.integers(1, 1500), min_size=n, max_size=n))  # bp
    times, zeros, acc, t = [], [], Decimal(0), Decimal(0)
    for g, fbp in zip(gaps, fwds, strict=True):
        dt_ = Decimal(g) / Decimal(12)
        t += dt_
        acc += Decimal(fbp) / Decimal(10000) * dt_
        times.append(t)
        zeros.append(DEC.divide(acc, t))
    return ZeroCurve(tuple(times), tuple(zeros), draw(st.sampled_from(INTERPS)))


@given(curve=curves(), a=st.integers(0, 5000), b=st.integers(0, 5000))
def test_CV_1_df_zero_is_one_and_decreasing(curve: ZeroCurve, a: int, b: int) -> None:
    assert curve.discount(Decimal(0)) == 1
    if curve.interpolation is Interpolation.LINEAR_ZERO:
        # linear-on-zero is only monotone for non-inverted segments (see counterexample below)
        assume(all(x <= y for x, y in pairwise(curve.zeros)))
    t1, t2 = sorted((Decimal(a) / 100, Decimal(b) / 100))
    if t1 < t2:
        assert curve.discount(t1) > curve.discount(t2)


@given(curve=curves())
def test_CV_2_interpolation_reproduces_knots_exactly(curve: ZeroCurve) -> None:
    for t, r in zip(curve.times, curve.zeros, strict=True):
        assert curve.zero_rate(t) == r
        assert curve.discount(t) == DEC.exp(-r * t)


def test_linear_zero_can_create_negative_forwards() -> None:
    # Known limitation (Hagan & West 2006): both knot-to-knot forwards are positive
    # (r*t: 0.15 -> 0.150008), yet r(t)*t is concave on the inverted segment and DF RISES
    # just before the second knot. Log-linear-on-DF keeps DF monotone on the same knots.
    t1, t2 = Decimal(1), Decimal(13) / Decimal(12)
    r1 = Decimal("0.15")
    r2 = (r1 * t1 + Decimal("0.0001") * (t2 - t1)) / t2
    knots = ((t1, t2), (r1, r2))
    lin = ZeroCurve(*knots, Interpolation.LINEAR_ZERO)
    near = t2 - Decimal("0.001")
    assert lin.discount(near) < lin.discount(t2)  # DF increases: negative instantaneous forward
    log = ZeroCurve(*knots, Interpolation.LOG_LINEAR_DF)
    assert log.discount(near) > log.discount(t2)


def test_interpolation_between_knots() -> None:
    lin = ZeroCurve(
        (Decimal(1), Decimal(3)), (Decimal("0.02"), Decimal("0.04")), Interpolation.LINEAR_ZERO
    )
    assert lin.zero_rate(Decimal(2)) == Decimal("0.03")
    loglin = ZeroCurve(
        (Decimal(1), Decimal(3)), (Decimal("0.02"), Decimal("0.04")), Interpolation.LOG_LINEAR_DF
    )
    # ln DF(2) = mean of ln DF(1) = -0.02 and ln DF(3) = -0.12
    assert abs(loglin.discount(Decimal(2)) - DEC.exp(Decimal("-0.07"))) < Decimal("1e-26")
    assert lin.zero_rate(Decimal("0.5")) == Decimal("0.02")  # flat before first knot
    assert lin.zero_rate(Decimal(10)) == Decimal("0.04")  # flat after last knot


def test_load_curve_csv_tenors() -> None:
    text = "tenor,zero_rate\n1M,0.030\n6M,0.031\n1Y,0.032\n18M,0.033\n2Y,0.034\n10,0.040\n"
    c = load_curve_csv(text)
    assert c.times == (
        Decimal(1) / 12,
        Decimal("0.5"),
        Decimal(1),
        Decimal("1.5"),
        Decimal(2),
        Decimal(10),
    )
    assert c.zeros[0] == Decimal("0.030")


@pytest.mark.parametrize(
    "text",
    [
        "tenor,zero_rate\n",  # no knots
        "tenor,zero_rate\n1Y,0.03\n1Y,0.04\n",  # duplicate tenor
        "tenor,zero_rate\n2Y,0.03\n1Y,0.04\n",  # not increasing
        "tenor,zero_rate\n0,0.03\n",  # zero tenor
        "tenor,zero_rate\n1Q,0.03\n",  # bad unit
        "tenor,zero_rate\n1Y,abc\n",  # bad rate
        "tenor,zero_rate\n1Y,NaN\n",  # non-finite
        "tenor,zero_rate\n1Y\n",  # missing column
    ],
)
def test_invalid_curve_rejected(text: str) -> None:
    with pytest.raises(CurveError):
        load_curve_csv(text)


# --- CV-3 -------------------------------------------------------------------------
def flat(rate: str) -> ZeroCurve:
    return ZeroCurve(
        (Decimal(1), Decimal(30)), (Decimal(rate), Decimal(rate)), Interpolation.LINEAR_ZERO
    )


@given(z_bp=st.integers(min_value=-200, max_value=2000), interp=st.sampled_from(INTERPS))
def test_CV_3_z_spread_round_trip(z_bp: int, interp: Interpolation) -> None:
    ts, s = make_ts(), D(2024, 3, 1)
    curve = ZeroCurve(
        (Decimal("0.5"), Decimal(2), Decimal(10)),
        (Decimal("0.03"), Decimal("0.035"), Decimal("0.04")),
        interp,
    )
    z = Decimal(z_bp) / Decimal(10000)
    p = price_from_curve(ts, s, curve, z)
    res = z_spread(ts, s, curve, p)
    assert abs(res.value - z) < Decimal("1e-10")


def test_CV_3_zero_spread_on_curve_implied_price() -> None:
    ts, s = make_ts(), D(2024, 3, 1)
    curve = flat("0.04")
    assert abs(z_spread(ts, s, curve, price_from_curve(ts, s, curve)).value) < Decimal("1e-12")


def test_price_from_flat_curve_closed_form() -> None:
    # zero coupon: 100 * exp(-(r + z) * t), t = ACT/365F from settlement to pay date
    ts = make_ts(coupon_type="ZERO", coupon_rate="0")
    s = D(2024, 3, 1)
    t = Decimal((D(2030, 1, 15) - s).days) / Decimal(365)
    got = price_from_curve(ts, s, flat("0.04"), Decimal("0.01"))
    assert abs(got - 100 * DEC.exp(Decimal("-0.05") * t)) < Decimal("1e-20")


@pytest.mark.parametrize("dirty", [Decimal(0), Decimal(10**9)])
def test_z_spread_unattainable_price_raises(dirty: Decimal) -> None:
    # z in [-0.99, 10]: a 6-year bond reaches ~e^(0.99*6) * 100 at the low end, so only
    # truly unreachable targets raise
    with pytest.raises(SolverError):
        z_spread(make_ts(), D(2024, 3, 1), flat("0.04"), dirty)
