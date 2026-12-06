"""Safeguarded Newton root finder (Numerical Recipes ``rtsafe``) and the yield solver.

For positive cash flows, price is strictly decreasing and convex in ``y`` on the
compounding domain, so the root is unique. Each iteration keeps a bracket
``[lo, hi]`` with ``g(lo) > 0 > g(hi)``. It takes the Newton step
``y - g/g'`` when that step stays inside the bracket and at least halves the
previous step; otherwise it bisects. Stops when ``|step| < tol``; after
``MAX_ITERATIONS`` it raises ``SolverError``, never returning an unconverged number.

``tol = 1e-15`` on the yield, tighter than DESIGN's 1e-12 (D-003), so that the price
round trip ``price(yield(p)) == p`` meets the 1e-12 Decimal tolerance (PR-1).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from yubi_pricing.errors import SolverError
from yubi_pricing.numeric import DEC
from yubi_pricing.pricing import Prepared, dirty_and_derivative, prepare
from yubi_pricing.schema import Compounding, TermSheet

MAX_ITERATIONS = 60
TOL = Decimal("1e-15")
UPPER_YIELD = Decimal(10)  # 1000 %
_TWO = Decimal(2)
_LOWER_FRACTION = Decimal("-0.99")


@dataclass(frozen=True, slots=True)
class SolveResult:
    value: Decimal
    iterations: int


def solve_decreasing(
    func: Callable[[Decimal], tuple[Decimal, Decimal]],
    target: Decimal,
    lo: Decimal,
    hi: Decimal,
    *,
    guess: Decimal | None = None,
    tol: Decimal = TOL,
    max_iter: int = MAX_ITERATIONS,
) -> SolveResult:
    """Find ``y`` in ``[lo, hi]`` with ``func(y)[0] == target`` for a decreasing ``func``.

    ``func`` returns ``(value, derivative)``.
    """
    g_lo = DEC.subtract(func(lo)[0], target)
    g_hi = DEC.subtract(func(hi)[0], target)
    if g_lo < 0 or g_hi > 0:
        raise SolverError(f"target {target} outside the range of the bracket [{lo}, {hi}]")
    if g_lo == 0:
        return SolveResult(lo, 0)
    if g_hi == 0:
        return SolveResult(hi, 0)
    y = guess if guess is not None and lo < guess < hi else DEC.divide(DEC.add(lo, hi), _TWO)
    dx_old = DEC.subtract(hi, lo)
    for iteration in range(1, max_iter + 1):
        value, slope = func(y)
        g = DEC.subtract(value, target)
        if g == 0:
            return SolveResult(y, iteration)
        if g > 0:
            lo = y
        else:
            hi = y
        step = DEC.divide(g, slope) if slope < 0 else None
        candidate = DEC.subtract(y, step) if step is not None else None
        halves = step is not None and DEC.abs(step) <= DEC.divide(DEC.abs(dx_old), _TWO)
        if step is not None and candidate is not None and lo < candidate < hi and halves:
            dx, y_new = step, candidate
        else:
            dx = DEC.divide(DEC.subtract(hi, lo), _TWO)
            y_new = DEC.add(lo, dx)
        dx_old = dx
        if DEC.abs(dx) < tol:
            return SolveResult(y_new, iteration)
        y = y_new
    raise SolverError(f"no convergence in {max_iter} iterations (bracket [{lo}, {hi}])")


def yield_bracket(prep: Prepared) -> tuple[Decimal, Decimal]:
    """Search interval inside the compounding domain (DESIGN: ``[-0.99 f, 10]``)."""
    if prep.compounding is Compounding.PERIODIC:
        return DEC.multiply(_LOWER_FRACTION, Decimal(prep.frequency)), UPPER_YIELD
    if prep.compounding is Compounding.SIMPLE and prep.simple_time > 1:
        return DEC.divide(_LOWER_FRACTION, prep.simple_time), UPPER_YIELD
    return _LOWER_FRACTION, UPPER_YIELD


def yield_defined(prep: Prepared) -> bool:
    """False when every exponent is 0, so price does not depend on y: S == M (PR-7, D-001),
    or a day count giving DCF(S, N) = 0 for the last flow with S < N (30/360 Jul-30, D-004)."""
    return any(e > 0 for e in prep.exponents)


def undefined_yield_reason(ts: TermSheet, settlement: dt.date) -> str:
    """Why ``yield_defined`` is False; "maturity date" is said only when S == M."""
    if settlement == ts.maturity_date:
        return f"settlement {settlement} is the maturity date"
    return f"every cash flow is at time 0 from settlement {settlement} under {ts.day_count}"


def yield_from_price(
    ts: TermSheet, settlement: dt.date, quote: Decimal, *, clean: bool
) -> SolveResult:
    """Yield for a clean or dirty price per 100 face (``SolverError`` if unattainable)."""
    prep = prepare(ts, settlement)
    if not yield_defined(prep):
        raise SolverError(
            f"{undefined_yield_reason(ts, settlement)}: price is independent of yield"
        )
    target = DEC.add(quote, prep.accrued) if clean else quote
    if target <= 0:
        raise SolverError(f"price {quote} implies a non-positive dirty price")
    lo, hi = yield_bracket(prep)
    return solve_decreasing(
        lambda y: dirty_and_derivative(prep, y), target, lo, hi, guess=ts.coupon_rate
    )
