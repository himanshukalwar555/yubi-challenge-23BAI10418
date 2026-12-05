"""S13: QuantLib as an independent oracle (test-only; skipped if QuantLib is absent).

Scope (where both libraries define the same quantity): fixed-rate bullet bonds,
ACT/ACT ICMA, backward schedule (implicit short first stub), unadjusted dates, periodic
(street) yield. Compared on >= 2,000 seeded random bonds: schedule dates, accrued interest,
and clean price from yield.

Known, documented divergence (DEFENSE_NOTES F-26): in a first stub, QuantLib takes the
ICMA reference start as ``stub_end - tenor``. We take the previous date on the bond's own
coupon grid (anchored on maturity). They differ only when month-end clamping moves the grid
(e.g. maturity Oct-31 without EOM: grid date Oct-31, QuantLib Apr-30 - 6M = Oct-30).
Such rows are counted, required to be rare, and excluded from the numeric comparison.
"""

from __future__ import annotations

import datetime as dt
import random
from decimal import Decimal

import pytest

from factories import make_ts
from yubi_pricing.dates import add_months
from yubi_pricing.pricing import price
from yubi_pricing.schedule import generate_schedule

ql = pytest.importorskip("QuantLib")
pytestmark = pytest.mark.oracle

N_BONDS = 2000
FREQ = {1: "Annual", 2: "Semiannual", 4: "Quarterly", 12: "Monthly"}


def qd(d: dt.date) -> object:
    return ql.Date(d.day, d.month, d.year)


def ql_bond(issue: dt.date, mat: dt.date, f: int, rate: float, eom: bool) -> tuple[object, object]:
    freq = getattr(ql, FREQ[f])
    sched = ql.Schedule(
        qd(issue), qd(mat), ql.Period(freq), ql.NullCalendar(), ql.Unadjusted, ql.Unadjusted,
        ql.DateGeneration.Backward, eom,
    )  # fmt: skip
    dc = ql.ActualActual(ql.ActualActual.ISMA, sched)
    bond = ql.FixedRateBond(0, 100.0, sched, [rate], dc)
    return bond, dc


def test_oracle_quantlib_icma_bullets() -> None:
    rng = random.Random(1234)
    worst_price = worst_acc = 0.0
    divergent = 0
    for _ in range(N_BONDS):
        f = rng.choice([1, 2, 4, 12])
        eom = rng.random() < 0.3
        issue = dt.date(2000, 1, 1) + dt.timedelta(days=rng.randrange(0, 8000))
        mat = issue + dt.timedelta(days=rng.randrange(400, 30 * 365))
        rate_bp = rng.randrange(0, 1500)
        y_bp = rng.randrange(-50, 1500)
        rate = str(Decimal(rate_bp) / 10000)
        ts = make_ts(
            issue_date=issue,
            maturity_date=mat,
            frequency=f,
            eom=eom,
            coupon_rate=rate,
            day_count="ACT/ACT ICMA",
        )
        settle = issue + dt.timedelta(days=rng.randrange(0, (mat - issue).days))
        bond, dc = ql_bond(issue, mat, f, rate_bp / 10000, eom)
        ours_dates = [qd(d) for d in generate_schedule(ts).dates[1:]]
        theirs = [c.date() for c in bond.cashflows()][:-1]  # last entry: redemption
        assert ours_dates == theirs
        sched = generate_schedule(ts)
        period = next(p for p in sched.periods if p.end > settle)
        if not period.regular:
            step = 12 // f
            k = len(sched.dates) - 1 - sched.dates.index(period.end)
            grid_ref = add_months(mat, -(k + 1) * step, eom=eom)
            if grid_ref != add_months(period.end, -step, eom=eom):
                divergent += 1
                continue
        r = price(ts, settle, Decimal(y_bp) / 10000)
        freq = getattr(ql, FREQ[f])
        clean = ql.BondFunctions.cleanPrice(bond, y_bp / 10000, dc, ql.Compounded, freq, qd(settle))
        accrued = ql.BondFunctions.accruedAmount(bond, qd(settle))
        worst_price = max(worst_price, abs(float(r.clean) - clean))
        worst_acc = max(worst_acc, abs(float(r.accrued) - accrued))
    assert divergent <= N_BONDS // 100, divergent  # rare, and only the documented case
    assert worst_acc < 1e-9, worst_acc
    assert worst_price < 1e-8, worst_price
