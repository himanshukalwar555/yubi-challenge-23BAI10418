"""Scalar reference pricer in exact Decimal arithmetic (DESIGN section 3, D-002).

Settlement on maturity (S == M, PR-7, D-001): the flows due on M get ``e = 0``.

Notation: settlement ``S``; current period ``[P, N)`` with ``P <= S < N``; future flows
``CF_k`` (per 100 face) on unadjusted coupon dates ``d_k > S``; frequency ``f``.

Exponents (notional coupon periods from S to each flow, D-002):
    L_j = f * DCF_ICMA(period_j)        exactly 1 for a regular period
    w   = DCF(S, N) / DCF(P, N) * L_1   (DCF in the bond's day count; for 30/360 and 30E/360
                                         w = (1 - DCF(P, S) / DCF(P, N)) * L_1, "E - A", D-006)
    e_k = w + L_2 + ... + L_k           (= w + k - 1 when all periods are regular)

Discount factor by compounding mode (``t_k = e_k / f`` years):
    PERIODIC (street) (1 + y/f)^-e_k   ANNUAL (1 + y)^-t_k   CONTINUOUS exp(-y t_k)
    SIMPLE   1 / (1 + y DCF(S, N)), only when a single flow remains
Zero-coupon: one flow of 100 with ``t = DCF(S, M)``, ``e = f t`` (closed form, PR-6).

Accrued = O * c * DCF(P, S) per 100 face; Clean = Dirty - Accrued.
Rounding rule: dirty and accrued are quantized to 20 decimal places
(ROUND_HALF_EVEN), so ``clean + accrued == dirty`` holds exactly (PR-4).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, DivisionByZero, InvalidOperation, Overflow

from yubi_pricing.cashflows import CashFlow, build_cashflows
from yubi_pricing.daycount import IcmaPeriod, year_fraction
from yubi_pricing.errors import TermSheetError
from yubi_pricing.numeric import DEC, ONE, ZERO, ratio
from yubi_pricing.schema import Compounding, CouponType, DayCount, TermSheet

HUNDRED = Decimal(100)
QUANTUM = Decimal("1e-20")
_THIRTY_360 = frozenset({DayCount.THIRTY_360_US, DayCount.THIRTY_E_360})
_QCTX = Context(
    prec=60, rounding=ROUND_HALF_EVEN, traps=[InvalidOperation, DivisionByZero, Overflow]
)


@dataclass(frozen=True, slots=True)
class Prepared:
    """Yield-independent pricing inputs for one bond at one settlement date."""

    amounts: tuple[Decimal, ...]  # future cash flows per 100 face
    exponents: tuple[Decimal, ...]  # e_k, notional coupon periods from S
    frequency: int
    compounding: Compounding
    accrued: Decimal  # per 100 face, unrounded
    simple_time: Decimal  # DCF(S, N): years to the next flow (SIMPLE mode)


@dataclass(frozen=True, slots=True)
class PriceResult:
    dirty: Decimal
    clean: Decimal
    accrued: Decimal


def _invalid(rule: str, message: str) -> TermSheetError:
    return TermSheetError(message, (rule,))


def prepare(ts: TermSheet, settlement: dt.date) -> Prepared:
    """Cash flows, exponents and accrued interest for ``ts`` settled on ``settlement``."""
    if settlement < ts.issue_date:
        raise _invalid("settlement_before_issue", f"settlement {settlement} before issue")
    if settlement > ts.maturity_date:  # D-001: S == M is priced (PR-7), S > M is not
        raise _invalid("settlement_after_maturity", f"settlement {settlement} after maturity")
    f = int(ts.frequency)
    scale = DEC.divide(HUNDRED, ts.face)
    flows = build_cashflows(ts).flows

    if ts.coupon_type is CouponType.ZERO:
        t = _zero_time(ts, settlement)
        return Prepared((HUNDRED,), (DEC.multiply(Decimal(f), t),), f, ts.compounding, ZERO, t)

    if settlement == ts.maturity_date:
        return _on_maturity(ts, flows, scale)
    future = [cf for cf in flows if cf.period.end > settlement]
    if ts.compounding is Compounding.SIMPLE and len(future) > 1:
        raise _invalid(
            "simple_compounding_multiple_flows", "SIMPLE yield needs a single remaining flow"
        )
    first = future[0].period
    dc, eom = ts.day_count, ts.eom
    to_next = year_fraction(settlement, first.end, dc, eom=eom, icma=first.icma)
    whole = year_fraction(first.start, first.end, dc, eom=eom, icma=first.icma)
    if whole > 0 and dc in _THIRTY_360:
        # D-006: 30/360 is not additive (Jul-31..Sep-01 is 31 days, Sep-01..Jul-31 is 330 of 360),
        # so the fraction left is 1 - DCF(P,S)/DCF(P,N) ("E - A", QuantLib / Excel COUPDAYSNC).
        accrued_part = year_fraction(first.start, settlement, dc, eom=eom, icma=first.icma)
        remaining = DEC.subtract(ONE, DEC.divide(accrued_part, whole))
    elif whole > 0:
        remaining = DEC.divide(to_next, whole)
    else:
        # 30/360 can give a real period zero length (e.g. Jan-30..Jan-31: the 31st counts
        # as the 30th). The fraction of the period left is then measured in actual days.
        remaining = ratio((first.end - settlement).days, (first.end - first.start).days)
    exponents: list[Decimal] = []
    e = DEC.multiply(remaining, _notional_length(first.start, first.end, first.icma, f))
    for i, cf in enumerate(future):
        if i > 0:
            e = DEC.add(e, _notional_length(cf.period.start, cf.period.end, cf.period.icma, f))
        exponents.append(e)
    accrued_dcf = year_fraction(first.start, settlement, dc, eom=eom, icma=first.icma)
    accrued = DEC.multiply(
        DEC.multiply(DEC.multiply(future[0].outstanding, ts.coupon_rate), accrued_dcf), scale
    )
    amounts = tuple(DEC.multiply(cf.amount, scale) for cf in future)
    return Prepared(amounts, tuple(exponents), f, ts.compounding, accrued, to_next)


def _on_maturity(ts: TermSheet, flows: tuple[CashFlow, ...], scale: Decimal) -> Prepared:
    """PR-7 (D-001): S == M. The flows due on M are paid now (e = 0, DF = 1 in every mode),
    so Dirty = final cash flow for any yield, and the whole last coupon has accrued:
    Accrued = O * c * DCF(P, M), hence Clean = outstanding principal (100 for a bullet)."""
    due = [cf for cf in flows if cf.period.end == ts.maturity_date]
    last = due[-1]
    dcf = year_fraction(
        last.period.start, last.period.end, ts.day_count, eom=ts.eom, icma=last.period.icma
    )
    accrued = DEC.multiply(DEC.multiply(DEC.multiply(last.outstanding, ts.coupon_rate), dcf), scale)
    amounts = tuple(DEC.multiply(cf.amount, scale) for cf in due)
    return Prepared(amounts, (ZERO,) * len(due), int(ts.frequency), ts.compounding, accrued, ZERO)


def _notional_length(start: dt.date, end: dt.date, icma: IcmaPeriod, f: int) -> Decimal:
    """``f * DCF_ICMA(start, end)``: length in notional coupon periods (1 if regular)."""
    return DEC.multiply(Decimal(f), year_fraction(start, end, DayCount.ACT_ACT_ICMA, icma=icma))


def _zero_time(ts: TermSheet, settlement: dt.date) -> Decimal:
    """``DCF(S, M)``; for ACT/ACT ICMA, summed over the schedule's periods.

    30/360 can give the WHOLE issue..maturity period day-count length 0 (Jan-30..Jan-31).
    As for a zero-length coupon period (AI-003, D-004), the time is then measured in actual
    days: ACT/ACT ICMA over the schedule's periods. If only ``DCF(S, M)`` is 0 (S = Dec-30,
    M = Dec-31, period otherwise normal), the convention result 0 stands (D-004).
    """
    if ts.day_count is not DayCount.ACT_ACT_ICMA:
        dc, eom, mat = ts.day_count, ts.eom, ts.maturity_date
        t = year_fraction(settlement, mat, dc, eom=eom)
        if t > 0 or settlement == mat or year_fraction(ts.issue_date, mat, dc, eom=eom) > 0:
            return t
    total = ZERO
    for cf in build_cashflows(ts).schedule.periods:
        if cf.end > settlement:
            start = max(cf.start, settlement)
            fraction = year_fraction(start, cf.end, DayCount.ACT_ACT_ICMA, icma=cf.icma)
            total = DEC.add(total, fraction)
    return total


def discount_factor(prep: Prepared, y: Decimal, e: Decimal) -> Decimal:
    """Discount factor for exponent ``e`` at yield ``y`` (see module docstring)."""
    f = Decimal(prep.frequency)
    mode = prep.compounding
    if mode is Compounding.CONTINUOUS:
        return DEC.exp(DEC.minus(DEC.multiply(y, DEC.divide(e, f))))
    if mode is Compounding.SIMPLE:
        base = DEC.add(ONE, DEC.multiply(y, prep.simple_time))
        _check_base(base, y)
        return DEC.divide(ONE, base)
    if mode is Compounding.ANNUAL:
        base, power = DEC.add(ONE, y), DEC.divide(e, f)
    else:
        base, power = DEC.add(ONE, DEC.divide(y, f)), e
    _check_base(base, y)
    return DEC.power(base, DEC.minus(power))


def _check_base(base: Decimal, y: Decimal) -> None:
    if base <= 0:
        raise _invalid("yield_out_of_domain", f"yield {y} makes the compounding base {base} <= 0")


def dirty_price(prep: Prepared, y: Decimal) -> Decimal:
    """``Dirty(y) = sum_k CF_k * DF(y, e_k)`` per 100 face (unrounded)."""
    total = ZERO
    for amount, e in zip(prep.amounts, prep.exponents, strict=True):
        total = DEC.add(total, DEC.multiply(amount, discount_factor(prep, y, e)))
    return total


def price(ts: TermSheet, settlement: dt.date, y: Decimal) -> PriceResult:
    """Dirty, clean and accrued per 100 face, quantized to 20 dp (PR-4 exact)."""
    prep = prepare(ts, settlement)
    dirty = dirty_price(prep, y).quantize(QUANTUM, context=_QCTX)
    accrued = prep.accrued.quantize(QUANTUM, context=_QCTX)
    return PriceResult(dirty=dirty, clean=_QCTX.subtract(dirty, accrued), accrued=accrued)


def _df_and_slope(prep: Prepared, y: Decimal, e: Decimal) -> tuple[Decimal, Decimal]:
    """``(DF, dDF/dy)``. PERIODIC: dDF/dy = -(e/f) DF / (1 + y/f); ANNUAL: -(e/f) DF / (1 + y);
    CONTINUOUS: -(e/f) DF; SIMPLE: -t DF^2."""
    df = discount_factor(prep, y, e)
    f = Decimal(prep.frequency)
    mode = prep.compounding
    if mode is Compounding.SIMPLE:
        return df, DEC.minus(DEC.multiply(prep.simple_time, DEC.multiply(df, df)))
    years = DEC.divide(e, f)
    if mode is Compounding.CONTINUOUS:
        return df, DEC.minus(DEC.multiply(years, df))
    base = DEC.add(ONE, y) if mode is Compounding.ANNUAL else DEC.add(ONE, DEC.divide(y, f))
    return df, DEC.minus(DEC.divide(DEC.multiply(years, df), base))


def dirty_and_derivative(prep: Prepared, y: Decimal) -> tuple[Decimal, Decimal]:
    """``(Dirty(y), dDirty/dy)`` per 100 face; the slope is negative for positive flows."""
    total, slope = ZERO, ZERO
    for amount, e in zip(prep.amounts, prep.exponents, strict=True):
        df, d = _df_and_slope(prep, y, e)
        total = DEC.add(total, DEC.multiply(amount, df))
        slope = DEC.add(slope, DEC.multiply(amount, d))
    return total, slope
