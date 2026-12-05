"""Demand elasticity of RFQ/order flow to price (DESIGN section 6).

Model: ``Q(P) = Q0 * (P/P0)^-eps``, i.e. ``ln Q = a - eps ln P``, fitted by OLS.
``eps`` is a positive magnitude (demand falls as price rises when ``eps > 0``).
Confidence interval: percentile bootstrap over rows with a **seeded** generator
(``numpy.random.default_rng(seed)``), so the same seed gives the same CI (EL-2).

Elasticity w.r.t. yield (magnitude convention, as DESIGN):
``eps_y = -dlnQ/dln y = eps * (dP/dy) * (y/P) = -eps * ModDur * y``.

Quote optimisation: maximise ``(P - c) * Q(P)``. The first-order condition gives
``P* = c * eps / (eps - 1)``, which is an interior maximum **only if eps > 1**.
Otherwise revenue keeps rising as P rises (or the problem is degenerate), so
``NoInteriorOptimum`` is raised instead of a nonsense number. A minimum-spread
guard-rail clamps ``P* >= c + min_spread``.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from yubi_pricing.errors import ElasticityError, NoInteriorOptimum

F64 = NDArray[np.float64]
N_BOOT = 1000
_EPS_TOL = 1e-9


@dataclass(frozen=True, slots=True)
class ElasticityFit:
    epsilon: float
    intercept: float  # a in ln Q = a - eps ln P
    ci_low: float
    ci_high: float
    n: int
    price_min: float  # observed price range: the model is only supported inside it
    price_max: float


def _validate(prices: F64, quantities: F64) -> None:
    if prices.shape != quantities.shape or prices.ndim != 1:
        raise ElasticityError("prices and quantities must be 1-D arrays of equal length")
    if prices.size < 3:
        raise ElasticityError("need at least 3 observations")
    if not (np.all(np.isfinite(prices)) and np.all(np.isfinite(quantities))):
        raise ElasticityError("prices and quantities must be finite")
    if np.any(prices <= 0) or np.any(quantities <= 0):
        raise ElasticityError("prices and quantities must be > 0 (log model)")
    if np.ptp(prices) == 0:
        raise ElasticityError("prices must vary to identify an elasticity")


def _slopes(x: F64, y: F64) -> F64:
    """OLS slope of y on x for each row of (B, n) arrays; NaN where x has no variance."""
    xc = x - x.mean(axis=-1, keepdims=True)
    yc = y - y.mean(axis=-1, keepdims=True)
    sxx = (xc * xc).sum(axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(sxx > 0, (xc * yc).sum(axis=-1) / sxx, np.nan)


def fit_elasticity(
    prices: F64, quantities: F64, *, seed: int, n_boot: int = N_BOOT, ci: float = 0.95
) -> ElasticityFit:
    """Fit ``ln Q = a - eps ln P`` and a seeded percentile-bootstrap CI for ``eps``."""
    prices = np.asarray(prices, dtype=np.float64)
    quantities = np.asarray(quantities, dtype=np.float64)
    _validate(prices, quantities)
    x, y = np.log(prices), np.log(quantities)
    slope = float(_slopes(x, y))
    intercept = float(y.mean() - slope * x.mean())
    idx = np.random.default_rng(seed).integers(0, x.size, size=(n_boot, x.size))
    boot = -_slopes(x[idx], y[idx])
    boot = boot[np.isfinite(boot)]  # resamples with a single distinct price carry no slope
    if boot.size == 0:
        raise ElasticityError("bootstrap produced no usable resamples")
    tail = (1.0 - ci) / 2.0
    low, high = np.quantile(boot, [tail, 1.0 - tail])
    return ElasticityFit(
        -slope,
        intercept,
        float(low),
        float(high),
        int(x.size),
        float(prices.min()),
        float(prices.max()),
    )


def demand_at(fit: ElasticityFit, price: float) -> float:
    """``Q(P) = exp(a) * P^-eps``."""
    return float(np.exp(fit.intercept) * price ** (-fit.epsilon))


def yield_elasticity(fit: ElasticityFit, y: float, mod_duration: float) -> float:
    """``eps_y = eps * (dP/dy) * (y/P) = -eps * ModDur * y``."""
    return -fit.epsilon * mod_duration * y


def optimal_quote(fit: ElasticityFit, cost: float, min_spread: float = 0.0) -> float:
    """Revenue-maximising price ``c * eps / (eps - 1)``, clamped to ``>= cost + min_spread``."""
    if fit.epsilon <= 1.0 + _EPS_TOL:
        raise NoInteriorOptimum(f"elasticity {fit.epsilon:.6g} <= 1: no interior revenue maximum")
    return max(cost * fit.epsilon / (fit.epsilon - 1.0), cost + min_spread)


def load_demand_csv(text: str) -> tuple[F64, F64]:
    """Parse ``price,quantity`` CSV (header row required)."""
    prices: list[float] = []
    quantities: list[float] = []
    for row in list(csv.reader(io.StringIO(text)))[1:]:
        if not row:
            continue
        try:
            p, q = (float(v) for v in row)
        except ValueError as exc:
            raise ElasticityError(f"bad demand row {row}") from exc
        prices.append(p)
        quantities.append(q)
    return np.asarray(prices), np.asarray(quantities)
