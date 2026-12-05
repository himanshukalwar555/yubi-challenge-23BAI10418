"""float64 kernels for the batch engine: price, derivatives and a masked rtsafe solver.

Every compounding mode is written as ``DF = exp(-p * L(y))`` per flow:

    PERIODIC   L = log1p(y/f), p = e          ANNUAL  L = log1p(y),   p = e/f
    SIMPLE     L = log1p(y t), p = 1          CONTINUOUS  L = y,      p = e/f

so ``dDF/dy = -p L' DF`` and ``d2DF/dy2 = (p^2 L'^2 - p L'') DF`` for all rows at once.
Sums are accumulated column by column (elementwise IEEE adds), never with ``np.sum``,
whose pairwise reduction order depends on the padded width K. Results therefore do
not depend on chunking or padding (INVARIANTS BT-3).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

F64 = NDArray[np.float64]
BOOL = NDArray[np.bool_]

MAX_ITERATIONS = 60
TOL = 1e-12  # float64 path (Decimal path uses 1e-15, D-003)


@dataclass(frozen=True, slots=True)
class Arrays:
    """Padded (N, K) cash-flow arrays; padded cells have amount 0 and power 0."""

    amounts: F64  # (N, K) per 100 face
    power: F64  # (N, K)
    a: F64  # (N,) coefficient in L = log1p(a y); unused for continuous rows
    continuous: BOOL  # (N,)
    accrued: F64  # (N,)
    lo: F64  # (N,) solver bracket
    hi: F64  # (N,)

    def take(self, rows: NDArray[np.intp]) -> Arrays:
        return Arrays(
            self.amounts[rows],
            self.power[rows],
            self.a[rows],
            self.continuous[rows],
            self.accrued[rows],
            self.lo[rows],
            self.hi[rows],
        )


def domain_ok(arr: Arrays, y: F64) -> BOOL:
    """``1 + a y > 0`` (compounding base positive); always true for continuous rows."""
    return arr.continuous | (1.0 + arr.a * y > 0.0)


def _log_terms(arr: Arrays, y: F64) -> tuple[F64, F64, F64]:
    base = np.where(arr.continuous, 1.0, 1.0 + arr.a * y)
    log_l = np.where(arr.continuous, y, np.log1p(np.where(arr.continuous, 0.0, arr.a * y)))
    d1 = np.where(arr.continuous, 1.0, arr.a / base)
    d2 = np.where(arr.continuous, 0.0, -(arr.a * arr.a) / (base * base))
    return log_l, d1, d2


def price_derivs(arr: Arrays, y: F64) -> tuple[F64, F64, F64]:
    """``(P, dP/dy, d2P/dy2)`` per row at yields ``y`` (requires ``domain_ok``)."""
    log_l, d1, d2 = _log_terms(arr, y)
    n, k = arr.amounts.shape
    p0, p1, p2 = np.zeros(n), np.zeros(n), np.zeros(n)
    for j in range(k):
        pw = arr.power[:, j]
        cf_df = arr.amounts[:, j] * np.exp(-pw * log_l)
        p0 = p0 + cf_df
        p1 = p1 - pw * d1 * cf_df
        p2 = p2 + (pw * pw * d1 * d1 - pw * d2) * cf_df
    return p0, p1, p2


@dataclass(frozen=True, slots=True)
class Solved:
    value: F64
    iterations: NDArray[np.int64]
    status: NDArray[np.int8]  # 0 ok, 1 target outside bracket, 2 no convergence


def solve_yields(arr: Arrays, target: F64, guess: F64) -> Solved:
    """Masked safeguarded Newton (same rules as ``solver.solve_decreasing``), all rows at once.

    Near the bracket's lower end the price can overflow to +inf (e.g. (1 + y/12)^-360 with
    1 + y/12 = 0.01). Only the sign of ``g`` is used there, and a NaN Newton step falls back
    to bisection, so float overflow is expected and silenced here only.
    """
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        return _solve(arr, target, guess)


def _solve(arr: Arrays, target: F64, guess: F64) -> Solved:
    n = target.shape[0]
    value = np.full(n, np.nan)
    iters = np.zeros(n, dtype=np.int64)
    status = np.full(n, 2, dtype=np.int8)
    lo, hi = arr.lo.copy(), arr.hi.copy()
    g_lo = price_derivs(arr, lo)[0] - target
    g_hi = price_derivs(arr, hi)[0] - target
    outside = (g_lo < 0) | (g_hi > 0)
    status[outside] = 1
    y = np.where((guess > lo) & (guess < hi), guess, 0.5 * (lo + hi))
    dx_old = hi - lo
    live = np.flatnonzero(~outside)
    for it in range(1, MAX_ITERATIONS + 1):
        if live.size == 0:
            break
        sub = arr.take(live)
        p, dp, _ = price_derivs(sub, y[live])
        g = p - target[live]
        yl, lol, hil = y[live], lo[live], hi[live]
        lol = np.where(g > 0, yl, lol)
        hil = np.where(g < 0, yl, hil)
        step = np.where(dp < 0, g / dp, np.nan)
        cand = yl - step
        newton = (
            (dp < 0) & (cand > lol) & (cand < hil) & (np.abs(step) <= 0.5 * np.abs(dx_old[live]))
        )
        dx = np.where(newton, step, 0.5 * (hil - lol))
        y_new = np.where(newton, cand, lol + dx)
        done = (g == 0) | (np.abs(dx) < TOL)
        result = np.where(g == 0, yl, y_new)
        finished = live[done]
        value[finished] = result[done]
        iters[finished] = it
        status[finished] = 0
        y[live], lo[live], hi[live], dx_old[live] = y_new, lol, hil, dx
        live = live[~done]
    return Solved(value, iters, status)
