"""Decimal arithmetic context for the reference (exact) path.

One explicit, immutable-by-convention context is passed to every Decimal operation
instead of relying on the thread-local default context (which any caller could change).
Precision 28 significant digits, banker's rounding (ROUND_HALF_EVEN) for intermediate
results; invalid operations, division by zero and overflow raise instead of returning
NaN/inf.
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Context, Decimal, DivisionByZero, InvalidOperation, Overflow

DEC = Context(prec=28, rounding=ROUND_HALF_EVEN, traps=[InvalidOperation, DivisionByZero, Overflow])

ZERO = Decimal(0)
ONE = Decimal(1)


def ratio(numerator: int, denominator: int) -> Decimal:
    """``numerator / denominator`` correctly rounded to 28 significant digits."""
    return DEC.divide(Decimal(numerator), Decimal(denominator))
