"""Seeded generator for the sample data set in ``data/sample/`` (no hand-typed data).

Writes:
- ``portfolio.json``  term sheets (mixed day counts, frequencies, stubs, zeros, amortizers)
- ``quotes.csv``      bond_id, settlement_date, clean_price (priced off a hidden yield;
                      two rows are deliberately invalid to show per-row error isolation)
- ``curve.csv``       tenor, zero_rate (Nelson-Siegel shape, continuous compounding)
- ``demand.csv``      price, quantity (log-log demand with known elasticity + noise)

Everything comes from ``random.Random(seed)`` / ``numpy.random.default_rng(seed)``, so
the same seed gives byte-identical files.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import random
from decimal import Decimal
from pathlib import Path

import numpy as np

from yubi_pricing.dates import add_months
from yubi_pricing.pricing import price
from yubi_pricing.schema import TermSheet, dump_term_sheet, parse_term_sheet

SETTLEMENT = dt.date(2026, 12, 7)  # fixed demo settlement date (never "today": determinism)
DAY_COUNTS = ["30/360 US", "30E/360", "ACT/360", "ACT/365F", "ACT/ACT ISDA", "ACT/ACT ICMA"]
TRUE_ELASTICITY = 2.2


def _term_sheet(rng: random.Random, i: int) -> dict[str, object]:
    freq = rng.choice([1, 2, 2, 2, 4, 12])
    years = rng.choice([1, 2, 3, 5, 7, 10, 15, 20, 30])
    maturity = add_months(SETTLEMENT, 12 * years + rng.randrange(-5, 6)) + dt.timedelta(
        days=rng.randrange(0, 28)
    )
    issue = SETTLEMENT - dt.timedelta(days=rng.randrange(1, 3 * 365))
    sheet: dict[str, object] = {
        "bond_id": f"SAMPLE-{i:04d}",
        "issue_date": issue.isoformat(),
        "maturity_date": maturity.isoformat(),
        "coupon_rate": str(Decimal(rng.randrange(25, 1200)) / Decimal(10000)),
        "face": rng.choice(["100", "1000", "1000000"]),
        "frequency": freq,
        "day_count": rng.choice(DAY_COUNTS),
        "eom": rng.random() < 0.2,
        "bdc": rng.choice(["UNADJUSTED", "FOLLOWING", "MODIFIED_FOLLOWING"]),
        "holidays": [f"{y}-12-25" for y in range(2026, 2060)]
        + [f"{y}-01-01" for y in range(2027, 2060)],
    }
    kind = rng.random()
    if kind < 0.10:
        sheet |= {"coupon_type": "ZERO", "coupon_rate": "0"}
    elif kind < 0.18 and years >= 5:
        face = Decimal(str(sheet["face"]))
        months = 12 // freq
        eom = bool(sheet["eom"])
        dates = [add_months(maturity, -months * k, eom=eom) for k in range(2, 2 + min(2 * freq, 8))]
        sheet["amortization"] = [
            {"date": d.isoformat(), "amount": str(face / 20)}
            for d in sorted(d for d in dates if d > issue)
        ]
    return sheet


def _curve_csv() -> str:
    tenors = [("1M", 1 / 12), ("3M", 0.25), ("6M", 0.5), ("1Y", 1), ("2Y", 2), ("3Y", 3), ("5Y", 5)]
    tenors += [("7Y", 7), ("10Y", 10), ("15Y", 15), ("20Y", 20), ("30Y", 30)]
    b0, b1, b2, tau = 0.045, -0.015, 0.01, 2.0  # Nelson-Siegel
    lines = ["tenor,zero_rate"]
    for name, t in tenors:
        x = t / tau
        rate = b0 + b1 * (1 - math.exp(-x)) / x + b2 * ((1 - math.exp(-x)) / x - math.exp(-x))
        lines.append(f"{name},{rate:.6f}")
    return "\n".join(lines) + "\n"


def _demand_csv(seed: int, n: int = 250) -> str:
    rng = np.random.default_rng(seed)
    p = rng.uniform(96.0, 104.0, n)
    q = 5_000_000.0 * (p / 100.0) ** (-TRUE_ELASTICITY) * np.exp(rng.normal(0.0, 0.08, n))
    return "price,quantity\n" + "".join(f"{a:.4f},{b:.2f}\n" for a, b in zip(p, q, strict=True))


def make_portfolio(seed: int, n_bonds: int) -> list[TermSheet]:
    """Seeded random term sheets (same generator as the sample data set)."""
    rng = random.Random(seed)
    return [parse_term_sheet(_term_sheet(rng, i)) for i in range(n_bonds)]


def generate(out_dir: Path, *, seed: int = 20261206, n_bonds: int = 400) -> None:
    """Write the four sample files into ``out_dir`` (deterministic for a given seed)."""
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    sheets = [parse_term_sheet(_term_sheet(rng, i)) for i in range(n_bonds)]
    rows = ["bond_id,settlement_date,clean_price"]
    for ts in sheets:
        hidden_yield = Decimal(rng.randrange(-50, 1500)) / Decimal(10000)
        clean = price(ts, SETTLEMENT, hidden_yield).clean
        rows.append(f"{ts.bond_id},{SETTLEMENT.isoformat()},{clean.quantize(Decimal('1e-6'))}")
    # two deliberately bad quotes: a negative price and a settlement after maturity
    rows.append(f"{sheets[0].bond_id},{SETTLEMENT.isoformat()},-5")
    rows.append(
        f"{sheets[1].bond_id},{(sheets[1].maturity_date + dt.timedelta(days=1)).isoformat()},100"
    )
    portfolio = "[\n" + ",\n".join(dump_term_sheet(ts) for ts in sheets) + "\n]\n"
    (out_dir / "portfolio.json").write_text(portfolio, encoding="utf-8", newline="\n")
    (out_dir / "quotes.csv").write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    (out_dir / "curve.csv").write_text(_curve_csv(), encoding="utf-8", newline="\n")
    (out_dir / "demand.csv").write_text(_demand_csv(seed), encoding="utf-8", newline="\n")
    json.loads(portfolio)  # sanity: valid JSON


if __name__ == "__main__":  # pragma: no cover
    generate(Path("data/sample"))
