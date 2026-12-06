"""Vectorised batch engine (DESIGN section 4): many bonds -> yields, prices, risk in float64.

Pipeline per chunk of rows:
1. ``pricing.prepare`` (Decimal, per bond) gives cash flows, exponents and accrued: the
   *same* inputs as the reference path, so PR-8 parity tests only the arithmetic.
2. The inputs are padded into (N, K) float64 arrays (``vector.Arrays``).
3. ``vector.solve_yields`` runs a masked safeguarded Newton over all rows; risk then
   comes from the closed-form derivatives at the solved yield.

Errors are isolated per row: a bond that fails validation, pricing or the solver gets
an ``error`` message and NaN numbers. The rest of the batch is unaffected.
Rows are independent, so results do not depend on chunk size, row order or worker
count (BT-2/3/4). ``workers > 1`` uses a ``ProcessPoolExecutor`` (no shared state).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from numpy.typing import NDArray

from yubi_pricing.errors import PricingError
from yubi_pricing.pricing import Prepared, prepare
from yubi_pricing.schema import Compounding, TermSheet
from yubi_pricing.solver import undefined_yield_reason, yield_bracket, yield_defined
from yubi_pricing.vector import F64, Arrays, domain_ok, price_derivs, solve_yields

_STATUS_MESSAGES = {
    1: "SolverError: price outside the attainable range",
    2: "SolverError: no convergence",
}


@dataclass(frozen=True, slots=True)
class BatchResult:
    """Column arrays, one entry per input row (NaN wherever ``error`` is set)."""

    yield_: F64
    dirty: F64
    clean: F64
    accrued: F64
    mod_duration: F64
    convexity: F64
    dv01: F64
    iterations: NDArray[np.int64]
    error: tuple[str | None, ...]

    def __len__(self) -> int:
        return len(self.error)


def _row_params(prep: Prepared) -> tuple[float, bool, list[float]]:
    f = Decimal(prep.frequency)
    mode = prep.compounding
    if mode is Compounding.CONTINUOUS:
        return 0.0, True, [float(e / f) for e in prep.exponents]
    if mode is Compounding.SIMPLE:
        return float(prep.simple_time), False, [1.0]
    if mode is Compounding.ANNUAL:
        return 1.0, False, [float(e / f) for e in prep.exponents]
    return float(1 / f), False, [float(e) for e in prep.exponents]


def build_arrays(preps: Sequence[Prepared]) -> Arrays:
    """Pad prepared bonds into float64 arrays (Decimal -> float is the only conversion)."""
    n = len(preps)
    k = max((len(p.amounts) for p in preps), default=1)
    amounts, power = np.zeros((n, k)), np.zeros((n, k))
    a, cont = np.zeros(n), np.zeros(n, dtype=bool)
    accrued, lo, hi = np.zeros(n), np.zeros(n), np.zeros(n)
    for i, prep in enumerate(preps):
        a[i], cont[i], pw = _row_params(prep)
        m = len(prep.amounts)
        amounts[i, :m] = [float(x) for x in prep.amounts]
        power[i, :m] = pw
        accrued[i] = float(prep.accrued)
        b_lo, b_hi = yield_bracket(prep)
        lo[i], hi[i] = float(b_lo), float(b_hi)
    return Arrays(amounts, power, a, cont, accrued, lo, hi)


def _prepare_rows(
    sheets: Sequence[TermSheet], settlements: Sequence[dt.date]
) -> tuple[list[Prepared], list[int], list[str | None]]:
    preps: list[Prepared] = []
    ok_rows: list[int] = []
    errors: list[str | None] = [None] * len(sheets)
    for i, (ts, s) in enumerate(zip(sheets, settlements, strict=True)):
        try:
            preps.append(prepare(ts, s))
            ok_rows.append(i)
        except PricingError as exc:
            errors[i] = f"{type(exc).__name__}: {exc}"
        except ArithmeticError as exc:  # decimal Overflow/InvalidOperation: flag the row only
            errors[i] = (
                f"ArithmeticError: {type(exc).__name__} in Decimal arithmetic (values out of range)"
            )
    return preps, ok_rows, errors


def _empty(n: int) -> F64:
    return np.full(n, np.nan)


def _run_chunk(args: tuple[Sequence[TermSheet], Sequence[dt.date], Sequence[float]]) -> BatchResult:
    sheets, settlements, clean_prices = args
    n = len(sheets)
    preps, ok_rows, errors = _prepare_rows(sheets, settlements)
    for i, prep in zip(ok_rows, preps, strict=True):
        if not yield_defined(prep):
            reason = undefined_yield_reason(sheets[i], settlements[i])
            errors[i] = f"SolverError: {reason}: price is independent of yield"
    keep = [k for k, i in enumerate(ok_rows) if errors[i] is None]
    preps, ok_rows = [preps[k] for k in keep], [ok_rows[k] for k in keep]
    out = {name: _empty(n) for name in ("y", "dirty", "clean", "acc", "mod", "conv", "dv01")}
    iterations = np.zeros(n, dtype=np.int64)
    if preps:
        rows = np.asarray(ok_rows, dtype=np.intp)
        arr = build_arrays(preps)
        target = np.asarray([clean_prices[i] for i in ok_rows], dtype=np.float64) + arr.accrued
        guess = np.asarray([float(sheets[i].coupon_rate) for i in ok_rows], dtype=np.float64)
        solved = solve_yields(arr, target, guess)
        good = solved.status == 0
        y = np.where(good, solved.value, 0.5 * (arr.lo + arr.hi))
        p, dp, d2p = price_derivs(arr, y)
        mod = -dp / p
        values = {"y": y, "dirty": p, "clean": p - arr.accrued, "acc": arr.accrued, "mod": mod}
        values |= {"conv": d2p / p, "dv01": mod * p * 1e-4}
        for name, col in values.items():
            out[name][rows[good]] = col[good]
        iterations[rows] = solved.iterations
        for r, st in zip(rows[~good], solved.status[~good], strict=True):
            errors[r] = _STATUS_MESSAGES[int(st)]
    return BatchResult(
        out["y"], out["dirty"], out["clean"], out["acc"], out["mod"], out["conv"], out["dv01"],
        iterations, tuple(errors),
    )  # fmt: skip


def _concat(parts: Sequence[BatchResult]) -> BatchResult:
    def cat(name: str) -> F64:
        return np.concatenate([getattr(p, name) for p in parts])

    return BatchResult(
        yield_=cat("yield_"),
        dirty=cat("dirty"),
        clean=cat("clean"),
        accrued=cat("accrued"),
        mod_duration=cat("mod_duration"),
        convexity=cat("convexity"),
        dv01=cat("dv01"),
        iterations=np.concatenate([p.iterations for p in parts]),
        error=tuple(e for p in parts for e in p.error),
    )


def run_batch(
    sheets: Sequence[TermSheet],
    settlements: Sequence[dt.date],
    clean_prices: Sequence[float],
    *,
    chunk_size: int = 1024,
    workers: int = 1,
) -> BatchResult:
    """Yield + price + risk for every row from quoted clean prices (per 100 face)."""
    if not len(sheets) == len(settlements) == len(clean_prices):
        raise PricingError("sheets, settlements and prices must have the same length")
    if not sheets:
        return _run_chunk(([], [], []))
    if chunk_size < 1:
        raise PricingError("chunk_size must be >= 1")
    chunks = [
        (
            sheets[i : i + chunk_size],
            settlements[i : i + chunk_size],
            clean_prices[i : i + chunk_size],
        )
        for i in range(0, len(sheets), chunk_size)
    ]
    if workers > 1 and len(chunks) > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            return _concat(list(pool.map(_run_chunk, chunks)))
    return _concat([_run_chunk(c) for c in chunks])


def price_batch(
    sheets: Sequence[TermSheet], settlements: Sequence[dt.date], yields: Sequence[float]
) -> F64:
    """Dirty prices per 100 face at given yields (NaN + no exception for failing rows)."""
    preps, ok_rows, _ = _prepare_rows(sheets, settlements)
    out = _empty(len(sheets))
    if preps:
        arr = build_arrays(preps)
        y = np.asarray([yields[i] for i in ok_rows], dtype=np.float64)
        ok = domain_ok(arr, y)
        prices = price_derivs(arr, np.where(ok, y, 0.0))[0]
        out[np.asarray(ok_rows, dtype=np.intp)[ok]] = prices[ok]
    return out
