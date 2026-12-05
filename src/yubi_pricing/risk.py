"""Risk measures from the reference pricer (DESIGN section 3), per 100 face.

With ``DF_k`` the discount factor of flow ``k`` and ``tau_k = e_k / f`` its time in years
(SIMPLE: ``t = DCF(S, N)``):

    P        = sum CF_k DF_k
    ModDur   = -(1/P) dP/dy
    MacDur   = sum tau_k CF_k DF_k / P   (PERIODIC: = ModDur * (1 + y/f))
    Convex   = (1/P) d2P/dy2, with d2DF/dy2 per mode:
               PERIODIC e(e+1)/f^2 (1+y/f)^-(e+2)   ANNUAL tau(tau+1)(1+y)^-(tau+2)
               CONTINUOUS tau^2 DF                   SIMPLE 2 t^2 DF^3
    DV01     = ModDur * P * 1e-4             (price change for a 1 bp fall in yield)

``bump_risk`` re-prices at ``y +/- h`` (central differences) as an independent check (RK-1).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from yubi_pricing.numeric import DEC, ONE, ZERO
from yubi_pricing.pricing import (
    Prepared,
    dirty_and_derivative,
    dirty_price,
    discount_factor,
    prepare,
)
from yubi_pricing.schema import Compounding, TermSheet

BP = Decimal("1e-4")
_TWO = Decimal(2)


@dataclass(frozen=True, slots=True)
class RiskResult:
    dirty: Decimal
    mod_duration: Decimal
    mac_duration: Decimal
    convexity: Decimal
    dv01: Decimal


@dataclass(frozen=True, slots=True)
class BumpRisk:
    mod_duration: Decimal
    convexity: Decimal


def _years(prep: Prepared, e: Decimal) -> Decimal:
    if prep.compounding is Compounding.SIMPLE:
        return prep.simple_time
    return DEC.divide(e, Decimal(prep.frequency))


def _second_derivative(prep: Prepared, y: Decimal, e: Decimal, df: Decimal) -> Decimal:
    tau = _years(prep, e)
    mode = prep.compounding
    if mode is Compounding.CONTINUOUS:
        return DEC.multiply(DEC.multiply(tau, tau), df)
    if mode is Compounding.SIMPLE:
        return DEC.multiply(DEC.multiply(_TWO, DEC.multiply(tau, tau)), DEC.power(df, 3))
    if mode is Compounding.ANNUAL:
        base, n, unit = DEC.add(ONE, y), tau, ONE
    else:
        f = Decimal(prep.frequency)
        base, n, unit = DEC.add(ONE, DEC.divide(y, f)), e, f
    # d2/dy2 base^-n = n (n + 1) / unit^2 * base^-(n + 2) = n (n + 1) / unit^2 * DF / base^2
    coeff = DEC.divide(DEC.multiply(n, DEC.add(n, ONE)), DEC.multiply(unit, unit))
    return DEC.multiply(coeff, DEC.divide(df, DEC.multiply(base, base)))


def risk_from_prepared(prep: Prepared, y: Decimal) -> RiskResult:
    """Analytic risk measures at yield ``y``."""
    dirty, slope = dirty_and_derivative(prep, y)
    weighted, curvature = ZERO, ZERO
    for amount, e in zip(prep.amounts, prep.exponents, strict=True):
        df = discount_factor(prep, y, e)
        pv = DEC.multiply(amount, df)
        weighted = DEC.add(weighted, DEC.multiply(_years(prep, e), pv))
        curvature = DEC.add(curvature, DEC.multiply(amount, _second_derivative(prep, y, e, df)))
    mod = DEC.divide(DEC.minus(slope), dirty)
    return RiskResult(
        dirty=dirty,
        mod_duration=mod,
        mac_duration=DEC.divide(weighted, dirty),
        convexity=DEC.divide(curvature, dirty),
        dv01=DEC.multiply(DEC.multiply(mod, dirty), BP),
    )


def risk(ts: TermSheet, settlement: dt.date, y: Decimal) -> RiskResult:
    return risk_from_prepared(prepare(ts, settlement), y)


def bump_risk(prep: Prepared, y: Decimal, h: Decimal = BP) -> BumpRisk:
    """Central-difference duration and convexity (bump and reprice, +/- ``h``)."""
    p0 = dirty_price(prep, y)
    up, down = dirty_price(prep, DEC.add(y, h)), dirty_price(prep, DEC.subtract(y, h))
    mod = DEC.divide(DEC.subtract(down, up), DEC.multiply(DEC.multiply(_TWO, h), p0))
    conv_num = DEC.subtract(DEC.add(up, down), DEC.multiply(_TWO, p0))
    return BumpRisk(
        mod_duration=mod, convexity=DEC.divide(conv_num, DEC.multiply(DEC.multiply(h, h), p0))
    )
