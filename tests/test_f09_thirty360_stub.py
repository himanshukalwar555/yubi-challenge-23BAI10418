"""Audit F-09: 30/360 remaining fraction of the current period, checked against QuantLib 1.36.

Clean prices were produced by QuantLib (``FixedRateBond.cleanPrice(y, Thirty360.USA, Compounded,
f, S)``, regular backward schedule, unadjusted) from the hidden yields below
(audit_tmp/gen_oos.py, seed 424242). The engine must recover those yields.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from yubi_pricing.engine import run_batch
from yubi_pricing.schema import TermSheet, parse_term_sheet
from yubi_pricing.solver import yield_from_price

# (issue, maturity, coupon, face, frequency, settlement, QuantLib clean, hidden yield)
CASES = {
    "OOS-00175": (
        "2037-08-31", "2041-09-01", "0.0452", "25000", 1, "2041-07-31", "98.4956288094", "0.2435"
    ),
    "OOS-00253": (
        "2027-08-21", "2039-08-28", "0.1105", "10000000", 4, "2032-04-19", "60.5310379359", "0.2202"
    ),
    "OOS-00053": (
        "2024-03-13", "2038-03-28", "0.1141", "1000", 12, "2027-08-19", "91.4278082517", "0.1290"
    ),
}  # fmt: skip


def _sheet(bond_id: str) -> TermSheet:
    issue, mat, cpn, face, freq, *_ = CASES[bond_id]
    return parse_term_sheet(
        {
            "bond_id": bond_id,
            "issue_date": issue,
            "maturity_date": mat,
            "coupon_rate": cpn,
            "face": face,
            "frequency": freq,
            "day_count": "30/360 US",
        }
    )


# QuantLib Thirty360.BondBasis yields for the same clean prices (no February rule; the engine
# applies the February end-of-month rule only when ``eom`` is true, as SIA does).
BOND_BASIS = {"OOS-00253": "0.219890490760", "OOS-00053": "0.128966353346"}


def _check(bond_id: str, expected: Decimal, tol: Decimal) -> None:
    ts = _sheet(bond_id)
    settle = dt.date.fromisoformat(CASES[bond_id][5])
    clean = Decimal(CASES[bond_id][6])
    y_ref = yield_from_price(ts, settle, clean, clean=True).value
    assert abs(y_ref - expected) < tol
    res = run_batch([ts], [settle], [float(clean)])
    assert res.error[0] is None
    assert abs(res.yield_[0] - float(expected)) < float(tol)


def test_F09_settlement_on_31st_matches_quantlib_usa() -> None:
    """E - A stub (D-006): S = 2041-07-31 accrues 330/360, so 30/360 of the period remains."""
    _check("OOS-00175", Decimal(CASES["OOS-00175"][7]), Decimal("1e-8"))


@pytest.mark.parametrize("bond_id", sorted(BOND_BASIS))
def test_F09_feb_end_without_eom_matches_quantlib_bond_basis(bond_id: str) -> None:
    _check(bond_id, Decimal(BOND_BASIS[bond_id]), Decimal("1e-10"))


@pytest.mark.xfail(
    strict=True,
    reason="OPEN (D-006): QuantLib Thirty360.USA applies the February EOM rule even when eom is "
    "false; the engine applies it only when eom is true (SIA). Changing that needs a decision.",
)
@pytest.mark.parametrize("bond_id", sorted(BOND_BASIS))
def test_F09_feb_end_without_eom_vs_quantlib_usa(bond_id: str) -> None:
    _check(bond_id, Decimal(CASES[bond_id][7]), Decimal("1e-8"))
