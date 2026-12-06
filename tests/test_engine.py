"""S10 tests: vectorised batch engine (INVARIANTS BT-1..BT-4, PR-8, error isolation)."""

from __future__ import annotations

import datetime as dt
import random
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import numpy as np
import pytest

from factories import make_ts
from yubi_pricing.engine import BatchResult, build_arrays, price_batch, run_batch
from yubi_pricing.pricing import dirty_price, prepare
from yubi_pricing.risk import risk
from yubi_pricing.schema import TermSheet
from yubi_pricing.solver import yield_from_price
from yubi_pricing.vector import price_derivs

DCS = ["ACT/360", "ACT/365F", "30/360 US", "30E/360", "ACT/ACT ISDA", "ACT/ACT ICMA"]
MODES = ["PERIODIC", "PERIODIC", "ANNUAL", "CONTINUOUS"]


def random_book(n: int, seed: int) -> tuple[list[TermSheet], list[dt.date], list[float]]:
    """Seeded random portfolio: mixed conventions, stubs, zeros, amortizers."""
    rng = random.Random(seed)
    sheets, setts, yields = [], [], []
    for i in range(n):
        issue = dt.date(2005, 1, 1) + dt.timedelta(days=rng.randrange(0, 7000))
        mat = issue + dt.timedelta(days=rng.randrange(30, 30 * 365))
        kw: dict[str, object] = {
            "bond_id": f"B{i}",
            "issue_date": issue,
            "maturity_date": mat,
            "frequency": rng.choice([1, 2, 4, 12]),
            "day_count": rng.choice(DCS),
            "compounding": rng.choice(MODES),
            "eom": rng.random() < 0.3,
            "bdc": rng.choice(["UNADJUSTED", "FOLLOWING", "MODIFIED_FOLLOWING", "PRECEDING"]),
            "coupon_rate": str(Decimal(rng.randrange(0, 1500)) / 10000),
        }
        if rng.random() < 0.1:
            kw |= {"coupon_type": "ZERO", "coupon_rate": "0"}
        elif rng.random() < 0.2 and (mat - issue).days > 60:
            kw["first_coupon_date"] = issue + dt.timedelta(
                days=rng.randrange(1, (mat - issue).days)
            )
        sheets.append(make_ts(**kw))
        setts.append(issue + dt.timedelta(days=rng.randrange(0, (mat - issue).days)))
        yields.append(rng.randrange(-100, 2500) / 10000)
    return sheets, setts, yields


def same(a: BatchResult, b: BatchResult) -> bool:
    cols = (
        "yield_",
        "dirty",
        "clean",
        "accrued",
        "mod_duration",
        "convexity",
        "dv01",
        "iterations",
    )
    return a.error == b.error and all(
        np.array_equal(getattr(a, c), getattr(b, c), equal_nan=True) for c in cols
    )


@pytest.fixture(scope="module")
def book() -> tuple[list[TermSheet], list[dt.date], list[float]]:
    sheets, setts, yields = random_book(300, seed=7)
    prices = [
        float(dirty_price(prepare(s, d), Decimal(str(y))) - prepare(s, d).accrued)
        for s, d, y in zip(sheets, setts, yields, strict=True)
    ]
    return sheets, setts, prices


# --- PR-8 parity: float64 batch vs Decimal reference on >= 10,000 bonds ---------------
@pytest.mark.slow
def test_PR_8_float_batch_matches_decimal_reference_10k() -> None:
    sheets, setts, yields = random_book(10_000, seed=2026)
    preps = [prepare(s, d) for s, d in zip(sheets, setts, strict=True)]
    arr = build_arrays(preps)
    batch = price_derivs(arr, np.asarray(yields))[0]
    worst = 0.0
    for i, (prep, y) in enumerate(zip(preps, yields, strict=True)):
        ref = dirty_price(prep, Decimal(str(y)))
        worst = max(worst, abs(float(Decimal(float(batch[i])) / ref - 1)))  # exact float->Decimal
    assert worst <= 1e-9, worst


# --- BT-1 batch == scalar ---------------------------------------------------------
def test_BT_1_batch_equals_scalar(book: tuple[list[TermSheet], list[dt.date], list[float]]) -> None:
    sheets, setts, prices = book
    res = run_batch(sheets, setts, prices)
    assert all(e is None for e in res.error)
    for i in range(0, len(sheets), 7):  # Decimal scalar path on a sample of rows
        y_ref = yield_from_price(sheets[i], setts[i], Decimal(repr(prices[i])), clean=True).value
        assert abs(res.yield_[i] - float(y_ref)) < 1e-9
        r = risk(sheets[i], setts[i], y_ref)
        assert abs(res.mod_duration[i] / float(r.mod_duration) - 1) < 1e-8
        assert abs(res.convexity[i] / float(r.convexity) - 1) < 1e-8
    assert int(res.iterations.max()) <= 60


def test_price_batch_matches_scalar(
    book: tuple[list[TermSheet], list[dt.date], list[float]],
) -> None:
    sheets, setts, _ = book
    ys = [0.031] * len(sheets)
    batch = price_batch(sheets, setts, ys)
    for i in range(0, len(sheets), 11):
        ref = dirty_price(prepare(sheets[i], setts[i]), Decimal("0.031"))
        assert abs(batch[i] / float(ref) - 1) < 1e-12


# --- BT-2 permutation, BT-3 chunking, BT-4 concurrency ------------------------------
def test_BT_2_permutation_invariance(
    book: tuple[list[TermSheet], list[dt.date], list[float]],
) -> None:
    sheets, setts, prices = book
    base = run_batch(sheets, setts, prices)
    perm = random.Random(3).sample(range(len(sheets)), len(sheets))
    shuffled = run_batch(
        [sheets[i] for i in perm], [setts[i] for i in perm], [prices[i] for i in perm]
    )
    assert np.array_equal(shuffled.yield_, base.yield_[perm], equal_nan=True)
    assert np.array_equal(shuffled.convexity, base.convexity[perm], equal_nan=True)


@pytest.mark.parametrize("chunk", [1, 7, 1024, 300])
def test_BT_3_chunk_size_invariance(
    book: tuple[list[TermSheet], list[dt.date], list[float]], chunk: int
) -> None:
    sheets, setts, prices = book
    assert same(
        run_batch(sheets, setts, prices, chunk_size=chunk),
        run_batch(sheets, setts, prices, chunk_size=64),
    )


def test_BT_4_threads_and_processes_identical(
    book: tuple[list[TermSheet], list[dt.date], list[float]],
) -> None:
    sheets, setts, prices = book
    base = run_batch(sheets, setts, prices, chunk_size=50)
    with ThreadPoolExecutor(max_workers=4) as pool:
        runs = list(pool.map(lambda _: run_batch(sheets, setts, prices, chunk_size=50), range(4)))
    assert all(same(r, base) for r in runs)
    assert same(run_batch(sheets, setts, prices, chunk_size=50, workers=2), base)


# --- error isolation (adversarial: huge batch with one invalid bond) -----------------
def test_one_invalid_row_does_not_break_batch(
    book: tuple[list[TermSheet], list[dt.date], list[float]],
) -> None:
    sheets, setts, prices = (list(x) for x in book)
    setts[5] = sheets[5].maturity_date + dt.timedelta(days=10)  # settles after maturity
    prices[9] = -50.0  # unattainable (a huge price is reachable near y = -0.99f)
    res = run_batch(sheets, setts, prices)
    assert res.error[5] is not None and res.error[5].startswith("TermSheetError")
    assert res.error[9] is not None and res.error[9].startswith("SolverError")
    assert np.isnan(res.yield_[5]) and np.isnan(res.yield_[9])
    ok = [i for i in range(len(sheets)) if i not in (5, 9)]
    assert all(res.error[i] is None for i in ok)
    assert np.all(np.isfinite(res.yield_[ok]))


def test_empty_batch() -> None:
    assert len(run_batch([], [], [])) == 0


def test_PR_7_batch_on_maturity() -> None:
    """D-001: price_batch prices S == M; run_batch reports the undefined yield per row."""
    ts = make_ts()
    on_m, before = ts.maturity_date, dt.date(2024, 3, 1)
    assert price_batch([ts], [on_m], [0.05])[0] == pytest.approx(102.5, abs=1e-12)
    res = run_batch([ts, ts], [on_m, before], [100.0, 100.0])
    assert np.isnan(res.yield_[0]) and res.error[0] is not None and "maturity" in res.error[0]
    assert res.error[1] is None and np.isfinite(res.yield_[1])
