"""Cash-flow generation for fixed, zero-coupon and amortizing bonds (exact Decimal).

For each accrual period ``[start, end]`` with outstanding principal ``O``:

    coupon    = O * coupon_rate * DCF(start, end)          (INVARIANTS CF-3)
    principal = scheduled amortization on ``end``; the remaining principal
                (balloon) is repaid at maturity           (CF-1: sum == face)

Amounts are in currency units of ``face`` and are NOT rounded here; rounding is an
output concern. A zero-coupon bond has one flow (``face`` at maturity); its
coupon schedule is still generated because the periodic (street) yield needs it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from yubi_pricing.daycount import year_fraction
from yubi_pricing.errors import ScheduleError
from yubi_pricing.numeric import DEC, ZERO
from yubi_pricing.schedule import Period, Schedule, generate_schedule
from yubi_pricing.schema import CouponType, TermSheet


@dataclass(frozen=True, slots=True)
class CashFlow:
    period: Period
    outstanding: Decimal  # principal outstanding during the period
    dcf: Decimal
    coupon: Decimal
    principal: Decimal

    @property
    def amount(self) -> Decimal:
        return DEC.add(self.coupon, self.principal)


@dataclass(frozen=True, slots=True)
class CashFlowSet:
    schedule: Schedule
    flows: tuple[CashFlow, ...]


def build_cashflows(ts: TermSheet) -> CashFlowSet:
    """Schedule + coupon/principal amounts for every period of ``ts``."""
    schedule = generate_schedule(ts)
    if ts.coupon_type is CouponType.ZERO:
        last = schedule.periods[-1]
        whole = Period(ts.issue_date, ts.maturity_date, last.pay_date, False, last.icma)
        return CashFlowSet(schedule, (CashFlow(whole, ts.face, ZERO, ZERO, ts.face),))

    repayments = {a.date: a.amount for a in ts.amortization}
    coupon_dates = set(schedule.dates[1:])
    missing = sorted(d for d in repayments if d not in coupon_dates)
    if missing:
        raise ScheduleError(f"amortization dates {missing} are not coupon dates")

    flows: list[CashFlow] = []
    outstanding = ts.face
    last_index = len(schedule.periods) - 1
    for i, p in enumerate(schedule.periods):
        dcf = year_fraction(p.start, p.end, ts.day_count, eom=ts.eom, icma=p.icma)
        coupon = DEC.multiply(DEC.multiply(outstanding, ts.coupon_rate), dcf)
        principal = outstanding if i == last_index else repayments.get(p.end, ZERO)
        flows.append(CashFlow(p, outstanding, dcf, coupon, principal))
        outstanding = DEC.subtract(outstanding, principal)
    return CashFlowSet(schedule, tuple(flows))
