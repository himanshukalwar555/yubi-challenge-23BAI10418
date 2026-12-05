"""S11 tests: demand elasticity (INVARIANTS EL-1..EL-3 + validation)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from yubi_pricing.elasticity import (
    demand_at,
    fit_elasticity,
    load_demand_csv,
    optimal_quote,
    yield_elasticity,
)
from yubi_pricing.errors import ElasticityError, NoInteriorOptimum


def synthetic(
    eps: float, seed: int, n: int = 200, noise: float = 0.05
) -> tuple[np.ndarray, np.ndarray]:
    """Q = 1000 * (P/100)^-eps * exp(N(0, noise)) on prices 95..105 (seeded)."""
    rng = np.random.default_rng(seed)
    p = rng.uniform(95.0, 105.0, n)
    q = 1000.0 * (p / 100.0) ** (-eps) * np.exp(rng.normal(0.0, noise, n))
    return p, q


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
@pytest.mark.parametrize("eps", [0.6, 1.8, 3.5])
def test_EL_1_recovers_known_elasticity_within_ci(eps: float, seed: int) -> None:
    p, q = synthetic(eps, seed)
    fit = fit_elasticity(p, q, seed=seed)
    assert fit.ci_low <= eps <= fit.ci_high, (fit.ci_low, fit.epsilon, fit.ci_high)
    assert fit.ci_low < fit.epsilon < fit.ci_high


def test_EL_2_same_seed_identical_ci() -> None:
    p, q = synthetic(1.8, 11)
    a, b = fit_elasticity(p, q, seed=42), fit_elasticity(p, q, seed=42)
    assert (a.ci_low, a.ci_high, a.epsilon) == (b.ci_low, b.ci_high, b.epsilon)
    c = fit_elasticity(p, q, seed=43)
    assert (c.ci_low, c.ci_high) != (a.ci_low, a.ci_high)  # the seed matters
    assert c.epsilon == a.epsilon  # the point estimate does not


@pytest.mark.parametrize("eps", [0.5, 1.0])
def test_EL_3_inelastic_demand_has_no_interior_optimum(eps: float) -> None:
    p, q = synthetic(eps, 5, noise=0.0)
    fit = fit_elasticity(p, q, seed=0)
    with pytest.raises(NoInteriorOptimum):
        optimal_quote(fit, cost=99.0)


def test_optimal_quote_markup_and_guard_rail() -> None:
    p, q = synthetic(3.0, 6, noise=0.0)
    fit = fit_elasticity(p, q, seed=0)
    assert math.isclose(fit.epsilon, 3.0, rel_tol=1e-9)
    assert math.isclose(optimal_quote(fit, cost=99.0), 99.0 * 3.0 / 2.0, rel_tol=1e-9)
    # P* = c * eps/(eps-1) -> 1.0 + tiny for huge eps; the guard-rail enforces a minimum spread
    p2, q2 = synthetic(500.0, 6, noise=0.0)
    steep = fit_elasticity(p2, q2, seed=0)
    assert optimal_quote(steep, cost=99.0, min_spread=0.25) == pytest.approx(99.25)


def test_demand_at_and_yield_elasticity() -> None:
    p, q = synthetic(2.0, 7, noise=0.0)
    fit = fit_elasticity(p, q, seed=0)
    assert demand_at(fit, 100.0) == pytest.approx(1000.0, rel=1e-9)
    assert demand_at(fit, 110.0) == pytest.approx(1000.0 * 1.1**-2.0, rel=1e-9)
    # eps_y = eps * (dP/dy) * (y/P) = -eps * ModDur * y
    assert yield_elasticity(fit, y=0.05, mod_duration=7.0) == pytest.approx(-2.0 * 7.0 * 0.05)


@pytest.mark.parametrize(
    ("prices", "quantities"),
    [
        ([100.0, 101.0], [10.0, 9.0]),  # too few points
        ([100.0, 100.0, 100.0], [10.0, 9.0, 8.0]),  # no price variation
        ([100.0, -1.0, 102.0], [10.0, 9.0, 8.0]),  # non-positive price
        ([100.0, 101.0, 102.0], [10.0, 0.0, 8.0]),  # non-positive quantity
        ([100.0, float("nan"), 102.0], [10.0, 9.0, 8.0]),  # NaN
        ([100.0, 101.0, 102.0], [10.0, 9.0]),  # length mismatch
    ],
)
def test_invalid_demand_data_raises(prices: list[float], quantities: list[float]) -> None:
    with pytest.raises(ElasticityError):
        fit_elasticity(np.asarray(prices), np.asarray(quantities), seed=0)


def test_load_demand_csv() -> None:
    p, q = load_demand_csv("price,quantity\n99.5,120\n100.25,100\n101,80\n")
    assert p.tolist() == [99.5, 100.25, 101.0] and q.tolist() == [120.0, 100.0, 80.0]
    with pytest.raises(ElasticityError):
        load_demand_csv("price,quantity\n99.5,abc\n")
