"""Test helpers: term-sheet builders and Hypothesis strategies (tests only)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from hypothesis import strategies as st

from yubi_pricing.schema import (
    BusinessDayConvention,
    Compounding,
    DayCount,
    TermSheet,
    parse_term_sheet,
)


def make_ts(**overrides: Any) -> TermSheet:
    data: dict[str, Any] = {
        "bond_id": "T",
        "issue_date": "2020-01-15",
        "maturity_date": "2030-01-15",
        "coupon_rate": "0.05",
        "frequency": 2,
        "day_count": "ACT/ACT ICMA",
    }
    data.update({k: (v.isoformat() if isinstance(v, dt.date) else v) for k, v in overrides.items()})
    return parse_term_sheet(data)


@st.composite
def term_sheets(draw: st.DrawFn, *, stubs: bool = True) -> TermSheet:
    """Random valid fixed-rate bullet term sheets (with optional explicit stubs)."""
    issue = draw(st.dates(min_value=dt.date(1990, 1, 1), max_value=dt.date(2060, 12, 31)))
    maturity = issue + dt.timedelta(days=draw(st.integers(min_value=1, max_value=40 * 366)))
    freq = draw(st.sampled_from([1, 2, 4, 12]))
    fields: dict[str, Any] = {
        "issue_date": issue,
        "maturity_date": maturity,
        "frequency": freq,
        "eom": draw(st.booleans()),
        "bdc": draw(st.sampled_from(list(BusinessDayConvention))).value,
        "day_count": draw(st.sampled_from(list(DayCount))).value,
        # all modes (audit F-06); SIMPLE with > 1 flow is rejected by prepare(), so pricing
        # tests keep their SIMPLE single-flow `assume` guards
        "compounding": draw(st.sampled_from(list(Compounding))).value,
        "coupon_rate": str(Decimal(draw(st.integers(min_value=0, max_value=2000))).scaleb(-4)),
    }
    span = (maturity - issue).days
    if stubs and span > 2 and draw(st.booleans()):
        fields["first_coupon_date"] = issue + dt.timedelta(days=draw(st.integers(1, span)))
    if stubs and span > 2 and draw(st.booleans()):
        lo = fields.get("first_coupon_date", issue + dt.timedelta(days=1))
        if lo < maturity:
            pen = lo + dt.timedelta(days=draw(st.integers(0, (maturity - lo).days - 1)))
            if pen > issue:
                fields["penultimate_coupon_date"] = pen
    return make_ts(**fields)
