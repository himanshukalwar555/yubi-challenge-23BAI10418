"""Zero curve, discount factors, price-from-curve and z-spread (DESIGN section 3).

Zero rates are continuously compounded; time ``t`` is in years (ACT/365F from the
curve date = settlement). ``DF(t) = exp(-r(t) t)``.

Interpolation:
- LINEAR_ZERO (default): ``r(t)`` linear between knots, flat outside.
  Caveat: on an inverted segment ``r(t) t`` is concave and can fall just before a knot,
  i.e. a negative instantaneous forward, even when knot-to-knot forwards are positive.
- LOG_LINEAR_DF: ``ln DF`` linear between knots, including ``(0, 0)``; flat zero rate
  after the last knot. Piecewise-constant forwards: DF is monotone whenever the
  knot-to-knot forwards are positive.

Curve price with spread ``z``: ``P = sum CF_k DF(t_k) exp(-z t_k)`` per 100 face, where
``t_k`` runs to the (adjusted) pay date. The z-spread is solved with the yield solver's
safeguarded Newton.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from bisect import bisect_left
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from yubi_pricing.cashflows import build_cashflows
from yubi_pricing.errors import CurveError, TermSheetError
from yubi_pricing.numeric import DEC, ONE, ZERO, ratio
from yubi_pricing.schema import TermSheet
from yubi_pricing.solver import SolveResult, solve_decreasing

_TENOR = re.compile(r"^(\d+(?:\.\d+)?)([DWMY]?)$")
_UNIT_YEARS = {"D": ratio(1, 365), "W": ratio(7, 365), "M": ratio(1, 12), "Y": ONE, "": ONE}
_SPREAD_BRACKET = (Decimal("-0.99"), Decimal(10))


class Interpolation(StrEnum):
    LINEAR_ZERO = "LINEAR_ZERO"
    LOG_LINEAR_DF = "LOG_LINEAR_DF"


@dataclass(frozen=True, slots=True)
class ZeroCurve:
    times: tuple[Decimal, ...]
    zeros: tuple[Decimal, ...]
    interpolation: Interpolation = Interpolation.LINEAR_ZERO

    def __post_init__(self) -> None:
        if not self.times or len(self.times) != len(self.zeros):
            raise CurveError("curve needs >= 1 knot and one rate per tenor")
        if not all(v.is_finite() for v in self.times + self.zeros):
            raise CurveError("curve tenors and rates must be finite")
        if self.times[0] <= 0 or any(
            a >= b for a, b in zip(self.times, self.times[1:], strict=False)
        ):
            raise CurveError("curve tenors must be > 0 and strictly increasing")

    def _log_df_knot(self, i: int) -> Decimal:
        return DEC.minus(DEC.multiply(self.zeros[i], self.times[i]))

    def zero_rate(self, t: Decimal) -> Decimal:
        """Continuously compounded zero rate at ``t`` years (exact at knots)."""
        i = bisect_left(self.times, t)
        if i < len(self.times) and self.times[i] == t:
            return self.zeros[i]
        if t <= 0 or i == 0:
            return self.zeros[0]
        if i == len(self.times):
            return self.zeros[-1]
        if self.interpolation is Interpolation.LOG_LINEAR_DF:
            return DEC.divide(DEC.minus(self._log_df(t, i)), t)
        t0, t1, r0, r1 = self.times[i - 1], self.times[i], self.zeros[i - 1], self.zeros[i]
        weight = DEC.divide(DEC.subtract(t, t0), DEC.subtract(t1, t0))
        return DEC.add(r0, DEC.multiply(weight, DEC.subtract(r1, r0)))

    def _log_df(self, t: Decimal, i: int) -> Decimal:
        """Log-linear ``ln DF(t)`` for ``times[i-1] < t < times[i]`` (``i >= 1``)."""
        t0, t1 = self.times[i - 1], self.times[i]
        l0, l1 = self._log_df_knot(i - 1), self._log_df_knot(i)
        weight = DEC.divide(DEC.subtract(t, t0), DEC.subtract(t1, t0))
        return DEC.add(l0, DEC.multiply(weight, DEC.subtract(l1, l0)))

    def discount(self, t: Decimal) -> Decimal:
        """``DF(t) = exp(-r(t) t)``; ``DF(0) = 1``."""
        if t <= 0:
            return ONE
        return DEC.exp(DEC.minus(DEC.multiply(self.zero_rate(t), t)))


def _parse_tenor(text: str) -> Decimal:
    match = _TENOR.match(text.strip().upper())
    if match is None:
        raise CurveError(f"bad tenor {text!r} (use e.g. 3M, 2Y, 10, 1W, 30D)")
    return DEC.multiply(Decimal(match.group(1)), _UNIT_YEARS[match.group(2)])


def load_curve_csv(
    text: str, interpolation: Interpolation = Interpolation.LINEAR_ZERO
) -> ZeroCurve:
    """Parse ``tenor,zero_rate`` CSV (header row required) into a :class:`ZeroCurve`."""
    rows = list(csv.reader(io.StringIO(text)))
    times: list[Decimal] = []
    zeros: list[Decimal] = []
    for row in rows[1:]:
        if not row:
            continue
        if len(row) != 2:
            raise CurveError(f"expected 2 columns (tenor,zero_rate), got {row}")
        try:
            rate = Decimal(row[1].strip())
        except InvalidOperation as exc:
            raise CurveError(f"bad rate {row[1]!r}") from exc
        times.append(_parse_tenor(row[0]))
        zeros.append(rate)
    return ZeroCurve(tuple(times), tuple(zeros), interpolation)


def _curve_flows(
    ts: TermSheet, settlement: dt.date, curve: ZeroCurve
) -> list[tuple[Decimal, Decimal, Decimal]]:
    """``(amount per 100, t years to pay date, DF(t))`` for flows after settlement."""
    if not ts.issue_date <= settlement < ts.maturity_date:
        raise TermSheetError(
            f"settlement {settlement} outside [issue, maturity)", ("settlement_out_of_range",)
        )
    scale = DEC.divide(Decimal(100), ts.face)
    out = []
    for cf in build_cashflows(ts).flows:
        if cf.period.end > settlement:
            t = ratio(max((cf.period.pay_date - settlement).days, 0), 365)
            out.append((DEC.multiply(cf.amount, scale), t, curve.discount(t)))
    return out


def _price_and_slope(
    flows: list[tuple[Decimal, Decimal, Decimal]], z: Decimal
) -> tuple[Decimal, Decimal]:
    total, slope = ZERO, ZERO
    for amount, t, df in flows:
        pv = DEC.multiply(DEC.multiply(amount, df), DEC.exp(DEC.minus(DEC.multiply(z, t))))
        total = DEC.add(total, pv)
        slope = DEC.subtract(slope, DEC.multiply(t, pv))
    return total, slope


def price_from_curve(
    ts: TermSheet, settlement: dt.date, curve: ZeroCurve, spread: Decimal = ZERO
) -> Decimal:
    """Dirty price per 100 face from the curve plus a continuous spread ``z``."""
    return _price_and_slope(_curve_flows(ts, settlement, curve), spread)[0]


def z_spread(ts: TermSheet, settlement: dt.date, curve: ZeroCurve, dirty: Decimal) -> SolveResult:
    """Constant continuous spread over ``curve`` that reprices to ``dirty`` (per 100)."""
    flows = _curve_flows(ts, settlement, curve)
    lo, hi = _SPREAD_BRACKET
    return solve_decreasing(lambda z: _price_and_slope(flows, z), dirty, lo, hi, guess=ZERO)
